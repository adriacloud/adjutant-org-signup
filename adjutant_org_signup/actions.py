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

import re
import unicodedata

from confspirator import fields
from confspirator import groups

from adjutant.actions.utils import validate_steps
from adjutant.actions.v1.base import BaseAction
from adjutant.actions.v1.projects import NewProjectWithUserAction
from adjutant.common import user_store

from adjutant_org_signup import serializers


def normalize_domain_name(name, max_length=64):
    """Normalize an organization name into a Keystone-safe domain slug."""
    normalized = (
        unicodedata.normalize("NFKD", str(name))
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    return slug[:max_length].rstrip("-")


class RegistrationDetailsAction(BaseAction):
    """Captures extended registration metadata and persists it on approval."""

    required = []

    serializer = serializers.RegistrationDetailsSerializer

    config_group = groups.DynamicNameConfigGroup(
        children=[
            fields.BoolConfig(
                "store_in_keystone",
                help_text="Persist registration metadata as extra fields on "
                "the Keystone user during approval.",
                default=True,
            ),
            fields.DictConfig(
                "fields",
                help_text="Mapping of registration field names to serializer "
                "field definitions (type, required, max_length, default, "
                "choices).",
                is_json=True,
                default=serializers.DEFAULT_REGISTRATION_FIELDS,
            ),
        ]
    )

    def _prepare(self):
        self.action.valid = True
        self.action.save()
        summary = ", ".join(
            "%s='%s'" % (key, value)
            for key, value in sorted(self.action.action_data.items())
        )
        self.add_note("Registration details: %s." % summary)

    def _approve(self):
        if not self.valid:
            return

        if (
            not self.config.store_in_keystone
            or self.get_cache("keystone_updated")
        ):
            return

        user_id = self.action.task.cache.get("user_id")
        if not user_id:
            self.add_note(
                "No user_id in task cache; skipping Keystone metadata update."
            )
            return

        metadata = dict(self.action.action_data)
        if not metadata:
            self.add_note(
                "No registration metadata present; skipping Keystone update."
            )
            return

        id_manager = user_store.IdentityManager()
        try:
            id_manager.ks_client.users.update(user_id, **metadata)
        except Exception as e:
            self.add_note(
                "Error: '%s' while updating registration metadata for "
                "user '%s'." % (e, user_id)
            )
            raise

        self.set_cache("keystone_updated", True)
        self.add_note(
            "Updated Keystone registration metadata for user '%s'." % user_id
        )

    def _submit(self, token_data, keystone_user=None):
        pass


class OrgProjectWithUserAction(NewProjectWithUserAction):
    """Creates a project and user, optionally in a domain per organization."""

    required = [
        "domain_id",
        "parent_id",
        "project_name",
        "username",
        "email",
    ]

    serializer = serializers.OrgProjectWithUserSerializer

    config_group = groups.DynamicNameConfigGroup(
        children=[
            fields.ListConfig(
                "default_roles",
                help_text="Roles to be given on project for the user.",
                default=[],
                sample_default=["member", "project_admin"],
            ),
            fields.BoolConfig(
                "create_domain_per_org",
                help_text="Resolve or create a dedicated Keystone domain "
                "matching the organization name.",
                default=False,
            ),
            fields.StrConfig(
                "org_field",
                help_text="Action data field name used as the "
                "organization/domain name when create_domain_per_org is "
                "enabled.",
                default="organization",
            ),
        ]
    )

    def _get_org_name(self):
        return self.action.action_data.get(self.config.org_field, "")

    def _get_domain_name(self):
        return normalize_domain_name(self._get_org_name())

    def _find_org_domain(self):
        domain_name = self._get_domain_name()
        if not domain_name:
            return None
        id_manager = user_store.IdentityManager()
        return id_manager.find_domain(domain_name)

    def _validate(self):
        if not self.config.create_domain_per_org:
            super(OrgProjectWithUserAction, self)._validate()
            return

        org_name = self._get_org_name()
        if not org_name:
            self.add_note(
                "Missing required '%s' field for domain creation."
                % self.config.org_field
            )
            self.action.valid = False
            self.action.save()
            return

        domain_name = self._get_domain_name()
        if not domain_name:
            self.add_note(
                "Cannot derive a valid domain name from '%s'."
                % self.config.org_field
            )
            self.action.valid = False
            self.action.save()
            return

        domain = self._find_org_domain()
        if domain:
            self.domain_id = domain.id
            self.set_cache("org_domain_id", domain.id)
            self.add_note(
                "Matched existing domain '%s' (%s) for organization '%s'."
                % (domain.name, domain.id, org_name)
            )
            self.action.valid = validate_steps(
                [
                    self._validate_parent_project,
                    self._validate_project_absent,
                    self._validate_user,
                ]
            )
            self.action.save()
            return

        id_manager = user_store.IdentityManager()
        if not id_manager.can_edit_users:
            self.add_note(
                "Identity backend does not support user editing, "
                "cannot create user in new organization domain."
            )
            self.action.valid = False
            self.action.save()
            return

        self.add_note(
            "No domain '%s' found for organization '%s'. "
            "A new domain will be created on approval."
            % (domain_name, org_name)
        )
        self.action.task.cache["user_state"] = "default"
        self.action.need_token = True
        self.set_token_fields(["password"])
        self.action.valid = self._validate_parent_project()
        self.action.save()

    def _ensure_org_domain(self):
        org_name = self._get_org_name()
        domain_name = self._get_domain_name()
        id_manager = user_store.IdentityManager()
        domain_id = self.get_cache("org_domain_id")

        if not domain_id:
            domain = id_manager.find_domain(domain_name)
            if domain:
                domain_id = domain.id
                self.add_note(
                    "Using existing domain '%s' (%s) for organization '%s'."
                    % (domain.name, domain.id, org_name)
                )
            else:
                try:
                    domain = id_manager.ks_client.domains.create(
                        name=domain_name,
                        description=(
                            "Domain for organization %s" % org_name
                        ),
                    )
                except Exception as e:
                    self.add_note(
                        "Error: '%s' while creating domain for "
                        "organization '%s'." % (e, org_name)
                    )
                    raise
                domain_id = domain.id
                self.add_note(
                    "Created domain '%s' (%s) for organization '%s'."
                    % (domain.name, domain.id, org_name)
                )
            self.set_cache("org_domain_id", domain_id)

        self.domain_id = domain_id
        self.action.task.cache["domain_id"] = domain_id
        self.action.task.cache["domain_name"] = domain_name

    def _approve(self):
        if not self.valid:
            return

        if self.config.create_domain_per_org:
            self._ensure_org_domain()

        super(OrgProjectWithUserAction, self)._approve()
