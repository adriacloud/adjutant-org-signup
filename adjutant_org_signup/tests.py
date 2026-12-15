# Copyright 2026, Adria Cloud Services
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from unittest import mock

from confspirator.tests import utils as conf_utils

from adjutant import actions as adj_actions
from adjutant import api as adj_api
from adjutant import tasks as adj_tasks
from adjutant.api.models import Task
from adjutant.common.tests import fake_clients
from adjutant.common.tests.fake_clients import FakeManager
from adjutant.common.tests.fake_clients import FakeProject
from adjutant.common.tests.fake_clients import setup_identity_cache
from adjutant.common.tests.utils import AdjutantTestCase
from adjutant.config import CONF

from adjutant_org_signup.actions import normalize_domain_name
from adjutant_org_signup.actions import OrgProjectWithUserAction
from adjutant_org_signup.actions import RegistrationDetailsAction
from adjutant_org_signup.serializers import OrgProjectWithUserSerializer
from adjutant_org_signup.serializers import RegistrationDetailsSerializer


class _FakeDomainsClient:
    def create(self, name, description=""):
        domain = FakeProject(
            name=name,
            description=description,
            is_domain=True,
        )
        fake_clients.identity_cache["domains"][domain.id] = domain
        fake_clients.identity_cache["projects"][domain.id] = domain
        return domain


class _FakeUsersClient:
    def update(self, user_id, **kwargs):
        user = fake_clients.identity_cache["users"][user_id]
        for key, value in kwargs.items():
            setattr(user, key, value)
        return user


class _FakeKsClient:
    def __init__(self):
        self.domains = _FakeDomainsClient()
        self.users = _FakeUsersClient()


class FakeOrgManager(FakeManager):
    def __init__(self):
        super().__init__()
        self.ks_client = _FakeKsClient()


class RegistrationDetailsSerializerTests(AdjutantTestCase):

    def test_valid_full_payload(self):
        serializer = RegistrationDetailsSerializer(
            data={
                "first_name": "Alice",
                "last_name": "Smith",
                "organization": "Acme Corp",
                "phone": "+1-555-0100",
                "job_title": "Cloud Architect",
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_optional_fields_default_blank(self):
        serializer = RegistrationDetailsSerializer(
            data={
                "first_name": "Alice",
                "last_name": "Smith",
                "organization": "Acme Corp",
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["phone"], "")
        self.assertEqual(serializer.validated_data["job_title"], "")

    def test_missing_required_fields_fails(self):
        serializer = RegistrationDetailsSerializer(data={"phone": "123"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("first_name", serializer.errors)
        self.assertIn("last_name", serializer.errors)
        self.assertIn("organization", serializer.errors)

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.fields": [
                {
                    "operation": "override",
                    "value": {
                        "company": {"type": "char", "required": True},
                        "country": {
                            "type": "choice",
                            "required": True,
                            "choices": ["NZ", "DE"],
                        },
                        "newsletter": {"type": "boolean", "required": False},
                    },
                },
            ],
        },
    )
    def test_custom_configured_fields(self):
        invalid = RegistrationDetailsSerializer(
            data={"first_name": "Alice", "country": "FR"}
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("company", invalid.errors)
        self.assertIn("country", invalid.errors)

        valid = RegistrationDetailsSerializer(
            data={"company": "Acme", "country": "DE"}
        )
        self.assertTrue(valid.is_valid(), valid.errors)
        self.assertEqual(
            valid.validated_data,
            {"company": "Acme", "country": "DE", "newsletter": False},
        )

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.fields": [
                {
                    "operation": "override",
                    "value": {
                        "code": {
                            "type": "char",
                            "required": True,
                            "min_length": 3,
                        },
                        "phone": {
                            "type": "tel",
                            "required": False,
                            "pattern": r"^\+?[0-9\s().-]{7,25}$",
                        },
                    },
                },
            ],
        },
    )
    def test_char_field_pattern_validation(self):
        invalid_phone = RegistrationDetailsSerializer(
            data={"code": "ABC", "phone": "not-a-phone"}
        )
        self.assertFalse(invalid_phone.is_valid())
        self.assertIn("phone", invalid_phone.errors)

        short_code = RegistrationDetailsSerializer(data={"code": "ab"})
        self.assertFalse(short_code.is_valid())
        self.assertIn("code", short_code.errors)

        valid_with_phone = RegistrationDetailsSerializer(
            data={"code": "ABC", "phone": "+49 (89) 1234-5678"}
        )
        self.assertTrue(valid_with_phone.is_valid(), valid_with_phone.errors)

        valid_blank_phone = RegistrationDetailsSerializer(
            data={"code": "ABC", "phone": ""}
        )
        self.assertTrue(valid_blank_phone.is_valid(), valid_blank_phone.errors)

        valid_omitted_phone = RegistrationDetailsSerializer(
            data={"code": "ABC"}
        )
        self.assertTrue(
            valid_omitted_phone.is_valid(), valid_omitted_phone.errors
        )

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.fields": [
                {
                    "operation": "override",
                    "value": {
                        "privacy_agreed": {
                            "type": "boolean",
                            "required": True,
                            "must_be_true": True,
                        },
                    },
                },
            ],
        },
    )
    def test_boolean_must_be_true(self):
        missing = RegistrationDetailsSerializer(data={})
        self.assertFalse(missing.is_valid())
        self.assertIn("privacy_agreed", missing.errors)

        rejected = RegistrationDetailsSerializer(
            data={"privacy_agreed": False}
        )
        self.assertFalse(rejected.is_valid())
        self.assertIn("privacy_agreed", rejected.errors)

        accepted = RegistrationDetailsSerializer(
            data={"privacy_agreed": True}
        )
        self.assertTrue(accepted.is_valid(), accepted.errors)


@mock.patch("adjutant.common.user_store.IdentityManager", FakeOrgManager)
class RegistrationDetailsActionTests(AdjutantTestCase):

    def _make_data(self):
        return {
            "first_name": "Alice",
            "last_name": "Smith",
            "organization": "Acme Corp",
            "phone": "+1-555-0100",
            "job_title": "Engineer",
        }

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.store_in_keystone": [
                {"operation": "override", "value": True},
            ],
        },
    )
    def test_prepare_and_approve_updates_keystone_user(self):
        setup_identity_cache()
        admin = next(iter(fake_clients.identity_cache["users"].values()))
        task = Task.objects.create(keystone_user={})
        task.cache["user_id"] = admin.id

        action = RegistrationDetailsAction(
            self._make_data(), task=task, order=1
        )
        action.prepare()
        self.assertTrue(action.valid)

        action.approve()
        self.assertEqual(admin.first_name, "Alice")
        self.assertEqual(admin.last_name, "Smith")
        self.assertEqual(admin.organization, "Acme Corp")
        self.assertEqual(admin.phone, "+1-555-0100")
        self.assertEqual(admin.job_title, "Engineer")
        self.assertTrue(action.get_cache("keystone_updated"))

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.store_in_keystone": [
                {"operation": "override", "value": False},
            ],
        },
    )
    def test_approve_skips_keystone_when_disabled(self):
        setup_identity_cache()
        admin = next(iter(fake_clients.identity_cache["users"].values()))
        task = Task.objects.create(keystone_user={})
        task.cache["user_id"] = admin.id

        action = RegistrationDetailsAction(
            self._make_data(), task=task, order=1
        )
        action.prepare()
        action.approve()

        self.assertFalse(hasattr(admin, "organization"))
        self.assertIsNone(action.get_cache("keystone_updated"))

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.store_in_keystone": [
                {"operation": "override", "value": True},
            ],
            "adjutant.workflow.action_defaults."
            "RegistrationDetailsAction.fields": [
                {
                    "operation": "override",
                    "value": {
                        "company": {"type": "char", "required": True},
                        "country": {
                            "type": "choice",
                            "required": False,
                            "choices": ["NZ", "DE"],
                        },
                        "newsletter": {"type": "boolean", "required": False},
                    },
                },
            ],
        },
    )
    def test_custom_fields_persisted_to_keystone(self):
        setup_identity_cache()
        admin = next(iter(fake_clients.identity_cache["users"].values()))
        task = Task.objects.create(keystone_user={})
        task.cache["user_id"] = admin.id

        serializer = RegistrationDetailsSerializer(
            data={"company": "Acme", "country": "NZ", "newsletter": True}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)

        action = RegistrationDetailsAction(
            serializer.validated_data, task=task, order=1
        )
        action.prepare()
        self.assertTrue(action.valid)

        action.approve()
        self.assertEqual(admin.company, "Acme")
        self.assertEqual(admin.country, "NZ")
        self.assertTrue(admin.newsletter)
        self.assertTrue(action.get_cache("keystone_updated"))


@mock.patch("adjutant.common.user_store.IdentityManager", FakeOrgManager)
@conf_utils.modify_conf(
    CONF,
    operations={
        "adjutant.workflow.action_defaults."
        "OrgProjectWithUserAction.default_roles": [
            {"operation": "override", "value": ["member", "project_admin"]},
        ],
    },
)
class OrgProjectWithUserActionTests(AdjutantTestCase):

    def _make_data(self, organization="Acme Corp"):
        return {
            "domain_id": "default",
            "parent_id": None,
            "email": "alice@acme.example",
            "project_name": "acme-demo",
            "organization": organization,
        }

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": False},
            ],
        },
    )
    def test_single_domain_mode_uses_default_domain(self):
        setup_identity_cache()
        task = Task.objects.create(keystone_user={})
        data = self._make_data()
        data.pop("organization")

        action = OrgProjectWithUserAction(data, task=task, order=0)
        action.prepare()
        self.assertTrue(action.valid)

        action.approve()
        self.assertTrue(action.valid)

        new_project = fake_clients.identity_cache["new_projects"][0]
        new_user = fake_clients.identity_cache["new_users"][0]
        self.assertEqual(new_project.domain_id, "default")
        self.assertEqual(new_user.domain_id, "default")
        self.assertEqual(len(fake_clients.identity_cache["domains"]), 1)

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": True},
            ],
        },
    )
    def test_domain_per_org_creates_new_domain(self):
        setup_identity_cache()
        task = Task.objects.create(keystone_user={})

        action = OrgProjectWithUserAction(
            self._make_data("Acme Corp"), task=task, order=0
        )
        action.prepare()
        self.assertTrue(action.valid)
        self.assertTrue(action.need_token)

        action.approve()
        self.assertTrue(action.valid)

        org_domain = FakeOrgManager().find_domain("acme-corp")
        self.assertIsNotNone(org_domain)
        self.assertEqual(org_domain.name, "acme-corp")
        self.assertEqual(
            org_domain.description, "Domain for organization Acme Corp"
        )
        new_project = fake_clients.identity_cache["new_projects"][0]
        new_user = fake_clients.identity_cache["new_users"][0]
        self.assertEqual(new_project.domain_id, org_domain.id)
        self.assertEqual(new_user.domain_id, org_domain.id)
        self.assertEqual(task.cache["domain_id"], org_domain.id)
        self.assertEqual(task.cache["domain_name"], "acme-corp")

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": True},
            ],
        },
    )
    def test_domain_per_org_reuses_existing_domain(self):
        setup_identity_cache()
        existing = _FakeDomainsClient().create("acme-corp")
        task = Task.objects.create(keystone_user={})

        action = OrgProjectWithUserAction(
            self._make_data("  ACME   Corp. "), task=task, order=0
        )
        action.prepare()
        self.assertTrue(action.valid)

        action.approve()
        self.assertTrue(action.valid)

        new_project = fake_clients.identity_cache["new_projects"][0]
        new_user = fake_clients.identity_cache["new_users"][0]
        self.assertEqual(new_project.domain_id, existing.id)
        self.assertEqual(new_user.domain_id, existing.id)
        self.assertEqual(len(fake_clients.identity_cache["domains"]), 2)

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": True},
            ],
        },
    )
    def test_domain_per_org_invalid_org_name_fails_validation(self):
        setup_identity_cache()
        task = Task.objects.create(keystone_user={})

        action = OrgProjectWithUserAction(
            self._make_data("---"), task=task, order=0
        )
        action.prepare()
        self.assertFalse(action.valid)

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": True},
            ],
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.org_field": [
                {"operation": "override", "value": "company"},
            ],
        },
    )
    def test_domain_per_org_custom_org_field(self):
        setup_identity_cache()
        task = Task.objects.create(keystone_user={})
        data = {
            "domain_id": "default",
            "parent_id": None,
            "email": "alice@acme.example",
            "project_name": "acme-demo",
            "company": "Custom Co",
        }

        action = OrgProjectWithUserAction(data, task=task, order=0)
        action.prepare()
        self.assertTrue(action.valid)

        action.approve()
        self.assertTrue(action.valid)

        org_domain = FakeOrgManager().find_domain("custom-co")
        self.assertIsNotNone(org_domain)
        self.assertEqual(task.cache["domain_name"], "custom-co")


class NormalizeDomainNameTests(AdjutantTestCase):

    def test_whitespace_case_and_punctuation(self):
        self.assertEqual(normalize_domain_name("  ACME   Corp. "), "acme-corp")

    def test_unicode_folded_to_ascii(self):
        self.assertEqual(
            normalize_domain_name("München Cloud GmbH"),
            "munchen-cloud-gmbh",
        )

    def test_truncates_to_max_length_without_trailing_hyphen(self):
        name = ("a" * 63) + "-bbbb"
        result = normalize_domain_name(name)
        self.assertEqual(len(result), 63)
        self.assertFalse(result.endswith("-"))

    def test_punctuation_only_returns_empty(self):
        self.assertEqual(normalize_domain_name("---"), "")


class OrgProjectWithUserSerializerTests(AdjutantTestCase):

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": False},
            ],
        },
    )
    def test_org_field_not_required_when_domain_per_org_disabled(self):
        serializer = OrgProjectWithUserSerializer(
            data={
                "email": "alice@acme.example",
                "project_name": "acme-demo",
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertNotIn("organization", serializer.fields)

    @conf_utils.modify_conf(
        CONF,
        operations={
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.create_domain_per_org": [
                {"operation": "override", "value": True},
            ],
            "adjutant.workflow.action_defaults."
            "OrgProjectWithUserAction.org_field": [
                {"operation": "override", "value": "company"},
            ],
        },
    )
    def test_custom_org_field_required_when_domain_per_org_enabled(self):
        invalid = OrgProjectWithUserSerializer(
            data={
                "email": "alice@acme.example",
                "project_name": "acme-demo",
            }
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("company", invalid.errors)

        valid = OrgProjectWithUserSerializer(
            data={
                "email": "alice@acme.example",
                "project_name": "acme-demo",
                "company": "Custom Co",
            }
        )
        self.assertTrue(valid.is_valid(), valid.errors)


class OrgSignUpFeatureSetTests(AdjutantTestCase):

    def test_feature_set_components_registered(self):
        self.assertIn("RegistrationDetailsAction", adj_actions.ACTION_CLASSES)
        self.assertIn("OrgProjectWithUserAction", adj_actions.ACTION_CLASSES)
        self.assertIn("org_create_project_and_user", adj_tasks.TASK_CLASSES)
        self.assertIn("OrgSignUp", adj_api.DELEGATE_API_CLASSES)
