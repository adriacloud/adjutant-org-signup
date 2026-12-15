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

from adjutant.actions.v1.serializers import NewProjectWithUserSerializer
from adjutant.config import CONF
from rest_framework import serializers


DEFAULT_REGISTRATION_FIELDS = {
    "first_name": {"type": "char", "required": True, "max_length": 100},
    "last_name": {"type": "char", "required": True, "max_length": 100},
    "organization": {"type": "char", "required": True, "max_length": 200},
    "phone": {"type": "tel", "required": False, "max_length": 50},
    "job_title": {"type": "char", "required": False, "max_length": 100},
}


def get_configured_registration_fields():
    """Return configured registration fields or defaults."""
    try:
        configured = (
            CONF.workflow.action_defaults.RegistrationDetailsAction.fields
        )
    except (AttributeError, KeyError):
        return DEFAULT_REGISTRATION_FIELDS

    return configured or DEFAULT_REGISTRATION_FIELDS


def _validate_must_be_true(value):
    """Validator requiring a boolean field to be True."""
    if value is not True:
        raise serializers.ValidationError("This field must be accepted.")


def _build_serializer_field(spec):
    """Build a DRF serializer field from a config specification dict."""
    field_type = spec.get("type", "char")
    required = spec.get("required", True)
    kwargs = {"required": required}

    if field_type in ("char", "tel"):
        if "max_length" in spec:
            kwargs["max_length"] = spec["max_length"]
        if "min_length" in spec:
            kwargs["min_length"] = spec["min_length"]
        if not required:
            kwargs["allow_blank"] = True
            kwargs["default"] = spec.get("default", "")
        if "pattern" in spec:
            return serializers.RegexField(spec["pattern"], **kwargs)
        return serializers.CharField(**kwargs)

    if field_type == "email":
        if not required:
            kwargs["allow_blank"] = True
            kwargs["default"] = spec.get("default", "")
        return serializers.EmailField(**kwargs)

    if field_type == "boolean":
        if not required:
            kwargs["default"] = spec.get("default", False)
        if spec.get("must_be_true"):
            kwargs["validators"] = [_validate_must_be_true]
        return serializers.BooleanField(**kwargs)

    if field_type == "integer":
        if not required:
            kwargs["allow_null"] = True
            kwargs["default"] = spec.get("default", None)
        return serializers.IntegerField(**kwargs)

    if field_type == "choice":
        kwargs["choices"] = spec.get("choices", [])
        if not required:
            kwargs["allow_blank"] = True
            kwargs["default"] = spec.get("default", "")
        return serializers.ChoiceField(**kwargs)

    raise ValueError("Unsupported field type: %s" % field_type)


class RegistrationDetailsSerializer(serializers.Serializer):
    """Serializer for configurable registration contact and org fields."""

    def __init__(self, *args, **kwargs):
        super(RegistrationDetailsSerializer, self).__init__(*args, **kwargs)
        for name, spec in get_configured_registration_fields().items():
            self.fields[name] = _build_serializer_field(spec)


def _get_org_project_config():
    """Return (create_domain_per_org, org_field) from action config."""
    try:
        action_conf = CONF.workflow.action_defaults.OrgProjectWithUserAction
        return (
            bool(action_conf.create_domain_per_org),
            action_conf.org_field or "organization",
        )
    except (AttributeError, KeyError):
        return False, "organization"


class OrgProjectWithUserSerializer(NewProjectWithUserSerializer):
    """Serializer for project/user creation scoped to an organization."""

    def __init__(self, *args, **kwargs):
        super(OrgProjectWithUserSerializer, self).__init__(*args, **kwargs)
        create_domain_per_org, org_field = _get_org_project_config()
        if create_domain_per_org and org_field not in self.fields:
            self.fields[org_field] = serializers.CharField(max_length=200)
