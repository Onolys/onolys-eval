# Isolated eval project (eval sections)

Copy of the eval parts of `docs/implementation/isolated-environments.md` from `Onolys/onolys` at tag `engine-v0`; synced by hand. Staging and prod sections and relative links to `infra/` stay in the main repo.

| Environment | GCP project ID | Project number | Terraform configuration/state |
|---|---|---|---|
| eval | `onolys-eval` | `976672392004` | New common root, `gs://onolys-eval-tfstate/environment` |

The eval Hosting site `onolys-eval-staging` and its custom domain `eval.onolys.com` are removed from the legacy root; the domain moves to the isolated eval root (see [Eval own sign-in and eval.onolys.com](#eval-own-sign-in-and-eval-onolyscom)).

Eval uses the same module with the public API and voice disabled, and enables the eval backend, worker and eval mode. Runtime config remains `ENV=staging`; Firestore database is `eval`. Its smoke site is `onolys-eval-app`. `auth_project` defaults to the runtime project for both environments: eval signs in through `onolys-eval`, never through prod `onolys`. The root never manages an external identity project (`manage_identity=true` requires `auth_project` = the runtime project); it creates email/password Identity Platform configuration and a Firebase web app in that project. OAuth-provider setup (Google sign-in) and email template policy remain separate reviewed owner operations.

Eval defaults to a new `onolys-eval-datasets` bucket with read-only access for its backend. It starts empty; dataset upload or copying is a separate validated operation. Alternatively set `datasets_source_bucket` to reference existing data. In that mode this root neither owns the source bucket nor changes its IAM; the source owner must separately grant the new eval API identity read access. No dataset objects or existing bucket policies are copied automatically.

## Eval own sign-in and eval.onolys.com

Eval signs in through its own project, like isolated staging: `environment-eval.tfvars.example` sets `auth_project = "onolys-eval"` and `manage_identity = true`. The root then creates, in `onolys-eval`: Identity Platform (email/password, authorized domains `localhost`, `onolys-eval.firebaseapp.com`, `onolys-eval.web.app`, `onolys-eval-app.web.app` and `eval.onolys.com`), a Firebase web app `onolys-eval`, and the Hosting custom domain `eval.onolys.com` on site `onolys-eval-app` (eval only; `count = 0` for staging). The eval backend and worker run with `AUTH_PROJECT=onolys-eval`. Eval has no sign-up: the operator creates users with `infra/scripts/create-test-user.py` (see [eval site](../reference/eval-site.md)); no users are migrated. The eval backend's CORS origins include `https://eval.onolys.com`, the Hosting site and localhost.

Prod (`onolys`) no longer authorizes eval hosts: `eval.onolys.com`, `onolys-eval-staging.web.app` and `onolys-eval-app.web.app` moved from `authorized_domains` to `local.retired_authorized_domains` in `infra/identity.tf`, and `identity-config.py` removes them on the legacy apply. Its `web_env_eval` output was removed; the eval web build values come from the eval root's `web_env` output.

Apply order (a Firebase custom domain belongs to one site only):

Note: Firebase Hosting custom domains are soft-deleted for about 30 days after the legacy destroy. If creating `eval.onolys.com` on `onolys-eval-app` in step 2 fails because the domain is still held, undelete it or wait, or add the domain once in the Hosting console of `onolys-eval` and import it (`google_firebase_hosting_custom_domain.eval[0]`).

1. Legacy root (`infra/`), reviewed targeted apply as described above. It destroys the `onolys-eval-staging` site and its `eval.onolys.com` custom domain and (via the replaced `terraform_data.identity_policy`) removes the three eval hosts from prod's authorized domains. Preview the identity PATCH first: `python3 infra/scripts/identity-config.py --dry-run --domains-only --remove-domain eval.onolys.com --remove-domain onolys-eval-staging.web.app --remove-domain onolys-eval-app.web.app`.
2. Eval root (`infra/isolated-environment/` with `backend-eval.hcl` and the updated `eval.tfvars`: `auth_project = "onolys-eval"`, `manage_identity = true`). It adds Identity Platform, the web app and the custom domain. Read `terraform output required_dns_updates` and `custom_domain_status`, and `terraform output -json web_env`.
3. Owner steps below, then dispatch `deploy-eval`.

Owner steps:

- Update the durable operator tfvars `/root/.cache/onolys-terraform/eval.tfvars` (`auth_project`, `manage_identity`) before the eval apply.
- Set GitHub variables (repo level, or the `staging` environment that deploy-eval uses): `EVAL_VITE_FIREBASE_API_KEY` (= `web_env.VITE_FIREBASE_API_KEY`), `EVAL_VITE_FIREBASE_AUTH_DOMAIN` (must be `onolys-eval.firebaseapp.com`), `EVAL_VITE_FIREBASE_APP_ID` (= `web_env.VITE_FIREBASE_APP_ID`). The existing `EVAL_GCP_PROJECT`, `EVAL_WIF_PROVIDER`, `EVAL_DEPLOYER_SA` and `EVAL_HOSTING_SITE` must be set; `deploy-eval` has no legacy fallback any more. The old `PROD_VITE_FIREBASE_*` values are no longer read by eval.
- DNS: at Namecheap, repoint `eval.onolys.com` to the records Firebase shows (`required_dns_updates` / Hosting console for `onolys-eval-app`), including the `_acme-challenge` TXT record if listed. Remove the old records for that host first. Expect `OWNERSHIP_ACTIVE`, `HOST_ACTIVE`, `CERT_ACTIVE` in `custom_domain_status`; until then eval is reachable at `https://onolys-eval-app.web.app`.
- Eval has no Google sign-in, no self sign-up (`disabled_user_signup = true`) and sends no email: the login page hides Google, and accounts are created verified by `infra/scripts/create-test-user.py` (admin API, not subject to the sign-up switch). Authorized domains need no manual step.
- Allowlisted eval emails (`eval-allowed-emails-eval`) must be addresses of accounts the operator created in `onolys-eval` with `create-test-user.py`.
