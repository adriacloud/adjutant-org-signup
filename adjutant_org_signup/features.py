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

from adjutant.feature_set import BaseFeatureSet

from adjutant_org_signup import actions
from adjutant_org_signup import api
from adjutant_org_signup import tasks


class OrgSignUpFeatureSet(BaseFeatureSet):
    """Feature set for organization signup metadata and per-org domains."""

    actions = [
        actions.RegistrationDetailsAction,
        actions.OrgProjectWithUserAction,
    ]

    tasks = [
        tasks.OrgCreateProjectAndUser,
    ]

    delegate_apis = [
        api.OrgSignUp,
    ]
