# adjutant-org-signup

An Adjutant Feature Set plugin that captures configurable user registration
metadata (defaulting to `first_name`, `last_name`, `organization`, `phone`,
and `job_title`) and optionally provisions a dedicated Keystone domain per
organization.

For UI implementation check the companion Horizon `adjutant-ui` form plugin
[adjutant-ui-org-signup](https://github.com/adriacloud/adjutant-ui-org-signup).

## Installation

Install the package into Adjutant's Python environment:

```bash
pip install adjutant-org-signup
```

Adjutant automatically discovers the `OrgSignUpFeatureSet` entry point under
`adjutant.feature_sets`.

## Configuration

### Option 1: Single Default Domain

Keep Adjutant's built-in `SignUp` DelegateAPI and attach
`RegistrationDetailsAction` to `create_project_and_user` in `adjutant.yaml`:

```yaml
workflow:
  tasks:
    create_project_and_user:
      additional_actions:
        - RegistrationDetailsAction
```

### Option 2: Domain per Organization

Replace `SignUp` with `OrgSignUp` in `api.active_delegate_apis` and enable
`create_domain_per_org` in `adjutant.yaml`:

```yaml
api:
  active_delegate_apis:
    - OrgSignUp
    # keep the rest of your active delegate APIs, removing SignUp

workflow:
  action_defaults:
    OrgProjectWithUserAction:
      create_domain_per_org: true
      org_field: organization
      default_roles:
        - member
        - project_admin
```

When `create_domain_per_org` is `true`:
- The field specified by `org_field` (default `organization`) is required on
  signup and used as the Keystone domain name.
- On signup submission (`_prepare`), `OrgProjectWithUserAction` checks Keystone
  for a domain matching `org_field`. If none exists yet, the task remains
  valid with a note that a new domain will be created upon approval.
- On admin approval (`_approve`), if no domain matches `org_field`, a new
  Keystone domain named after `org_field` is created before creating the
  project and user inside that domain.

### Customizing Registration Fields

Both options use `RegistrationDetailsAction` (included by default in Option 2's
`OrgCreateProjectAndUser` task). By default, signups are validated for required
`first_name`, `last_name`, and `organization` (with optional `phone` and
`job_title`), stored on the task for admin review/follow-up, and written onto the
Keystone user on approval.

Both behavior and fields are configurable under
`workflow.action_defaults.RegistrationDetailsAction`:

```yaml
workflow:
  action_defaults:
    RegistrationDetailsAction:
      store_in_keystone: true
      fields:
        first_name:
          type: char
          required: true
          max_length: 100
        last_name:
          type: char
          required: true
          max_length: 100
        organization:
          type: char
          required: true
          max_length: 200
        phone:
          type: tel
          required: false
          max_length: 50
        job_title:
          type: char
          required: false
          max_length: 100
```

Supported `type` values are `char` (default), `tel`, `email`, `boolean`,
`integer`, and `choice` (with a `choices` list). `char` and `tel` fields also
support optional `min_length`, `max_length`, and `pattern` (a regular expression
string). `boolean` fields support optional `must_be_true: true` (useful for
Terms of Service / GDPR consent checkboxes, since DRF accepts `false` for a
plain `required: true` boolean), and optional fields of any type accept
`default`. Set `store_in_keystone: false` to keep registration metadata only in
Adjutant task records without updating Keystone user attributes.
