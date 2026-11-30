# Isolated eval project

Eval runs in GCP project `onolys-eval` (project number `976672392004`), with
Terraform state at `gs://onolys-eval-tfstate/environment`. The Terraform root
is `infra/isolated-environment/` and accepts only this project. The
`github_repository` input defaults to `Onolys/onolys-eval`, which the deployer
Workload Identity Federation binding trusts. The site uses Hosting target
`eval` and serves `onolys-eval-app.web.app` and `eval.onolys.com`.
[Terraform reference](../../infra/isolated-environment/README.md)

## Runtime and data

`deploy-eval` builds `backend/Dockerfile` once and deploys the same image
digest and `GIT_SHA` to `onolys-worker-eval` and `onolys-eval-backend-eval`.
The public backend uses Firebase sign-in and the email allowlist. Cloud Tasks
and Cloud Scheduler send OIDC-authenticated work to the worker, which is
private under Cloud Run IAM. Cloud Scheduler calls `/tasks/sweep` for bounded
stale-work reconciliation. [API routes and settings](../reference/backend-api.md)

Both services use `ENV=staging` and load routing and transcription
configuration in `config/staging/`. The shared `onolys-api` runtime accepts
`local`, `test`, `staging` and `prod`, with `staging` for deployed non-production
services. The shared environment includes `MAX_PER_PROVIDER`, and both services
mount `ALLOWED_EMAILS` and `UID_HMAC_KEY`. The worker mounts provider credentials
from the Terraform-owned `llm_secrets` map of Secret Manager IDs.
[Runtime configuration](../../infra/modules/environment/services.tf)

Eval uses the Firebase project's `(default)` Firestore database with
server-side access through the Admin SDK. Runtime identities have read
access to the Terraform-managed dataset bucket. When using an external
`datasets_source_bucket`, the bucket owner grants read access to both
runtime identities. Recordings and result artifacts use `AUDIO_BUCKET`.

## Release configuration

Set these seven GitHub repository variables for the eval workflow.

| Variable | Value |
|---|---|
| `GCP_PROJECT` | `onolys-eval` |
| `WIF_PROVIDER` | Workload Identity Federation provider resource name |
| `DEPLOYER_SA` | Deployment service account email |
| `HOSTING_SITE` | Eval Firebase Hosting site ID |
| `VITE_FIREBASE_API_KEY` | Eval Firebase web app API key |
| `VITE_FIREBASE_AUTH_DOMAIN` | Eval Firebase web app auth domain |
| `VITE_FIREBASE_APP_ID` | Eval Firebase web app ID |

`GCP_REGION` defaults to `us-central1`. The workflow admits only current
`main` with a successful push CI run for the exact commit. It checks that
the `(default)` database and both services have the expected runtime
configuration, then deploys the worker, backend, Hosting, and Firestore
rules and indexes. Manual dispatch uses the same release checks.
[Deployment workflow](../../.github/workflows/deploy-eval.yml)

The deployment workflow owns `GIT_SHA` for both services.
`infra/scripts/live-tfvars.py` reads it from the deployed backend via
Application Default Credentials and writes the ignored
`infra/isolated-environment/live.tfvars`. Generate that file before each
Terraform plan or apply. Keep the operator's `environment-eval.tfvars` free
of `git_sha`. [Terraform commands](../../infra/isolated-environment/README.md#plan-and-apply)

## Settings rename rollout

1. Populate the seven GitHub variables above before merging the change.
2. Merge the change, review the Terraform plan and apply the renamed runtime
   variables. Apply and release back to back so the image matches the settings.
3. Verify `deploy-eval` succeeds. If its preflight ran before the Terraform
   apply, dispatch it again on the current CI-green commit.
4. Remove the superseded GitHub variable names and run a new plan using the
   deployed SHA. Confirm an empty plan.

## Eval accounts

Create verified email/password users in the eval project with
`infra/scripts/create-test-user.py --email tester@example.com`. The script
prompts for a password, supports `--generate`, and requires `--update` to
reset an existing account. Seed the comma-separated `ALLOWED_EMAILS` value
with `infra/scripts/seed-secrets.py --env eval --allowlist`, which writes to
`eval-allowed-emails-eval`. Share account credentials out of band.
[Operator scripts](../../infra/scripts/)
