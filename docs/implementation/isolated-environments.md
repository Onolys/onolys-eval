# Isolated eval project

Eval runs in `onolys-eval` (project number `976672392004`), with state at
`gs://onolys-eval-tfstate/environment`. The Terraform root is
`infra/isolated-environment/`; use its eval backend and explicit eval variables.
This repository's Terraform manages only the eval environment; product staging and
production infrastructure lives in `Onolys/onolys`. The root accepts only project
`onolys-eval`, and `github_repository` defaults to `Onolys/onolys-eval` so the
deployer WIF trusts this repository. Operator tfvars must not set `environment`
(the variable no longer exists).

`deploy-eval` builds `backend/Dockerfile` once. Both `onolys-worker-eval` and
`onolys-eval-backend-eval` receive that exact image digest and `GIT_SHA`. The backend
is public with Firebase sign-in and the email allowlist; the worker accepts only
its Cloud Tasks invoker through Cloud Run IAM. Every task targets the worker:
`/tasks/cell`, `/tasks/tick`, `/tasks/delete`, `/tasks/transcribe` and `/tasks/sweep`.
Cloud Scheduler retains `/tasks/sweep` for bounded stale-work reconciliation.

Both services share `ENV=staging` (the product's `ENV` allow-list is local/test/staging/prod, so eval's runtime uses `staging`; its config directory is `config/staging/`), `GCP_PROJECT`, `REGION`, `AUTH_PROJECT`,
`AUDIO_BUCKET`, `DATASETS_BUCKET`, `TASKS_QUEUE`, `TASKS_SA`, `WORKER_URL`,
`SERVICE_URL` (the public backend), `TASKS_OIDC_AUDIENCE=WORKER_URL`,
`DEFAULT_PRESET`, `ROUTES_FILE`, `CORS_ORIGINS`, `MAX_PER_PROVIDER` and
`GIT_SHA`. Both mount `ALLOWED_EMAILS` and `UID_HMAC_KEY`; only the worker
mounts provider credentials. Eval uses the SDK's default database. Model selections are immutable cell
snapshots, rather than worker-only environment overrides.

The deploy workflow owns `GIT_SHA`. Before planning or applying, read the deployed
backend SHA into the ignored `live.tfvars` file with `infra/scripts/live-tfvars.py`.
See [the Terraform commands](../../infra/isolated-environment/README.md#plan-and-apply).

The owned dataset bucket grants both runtime identities read access. An external
`datasets_source_bucket` remains outside this state: its owner must grant both
identities access. No bucket contents or users are copied. Eval signs in through
its own Firebase project, with verified operator-created users; the public site
is `onolys-eval-app.web.app` and its custom domain is `eval.onolys.com`.

## Reviewed rollout order

1. Product PR #88 is merged; eval pins `onolys-api`/`onolys-engine` to its merge
   commit on product main (`pyproject.toml`). Merge eval only after its CI passes.
2. Inspect live eval state and a plan using the eval backend and verified operator
   variables. Review the `(default)` database replacement, default-database IAM,
   shared runtime settings and new worker grants. Keep deletion protection enabled.
   Any existing default database must be inspected and imported into the intended
   Terraform address before applying; never attempt to recreate one blindly.
3. After a separately reviewed apply, verify default-database access and the private
   worker IAM. Dispatch `deploy-eval`; its preflight refuses release until `(default)`
   exists and both services have the matching runtime contract. Rules and indexes
   deploy with `firebase deploy --only firestore --project onolys-eval` from this repo.
4. Confirm both revisions use the same digest/SHA, sign-in works, and one small run
   for each evaluation completes. The release itself does not delete any database.
5. Separately review deletion of the old named `eval` database and all its records.
   The current database resource uses deletion protection and `deletion_policy=ABANDON`:
   replacing its Terraform address leaves the old database live and untracked; it
   does **not** delete it. After the healthy default deployment, identify the exact
   old database, disable protection on that database alone, delete it explicitly,
   and verify only `(default)` remains. Do not export, copy or map old runs. Preserve
   protection on `(default)` and re-plan to confirm the final state is clean.

The distinction between abandonment and deletion is documented by the
[Google Terraform provider](https://registry.terraform.io/providers/hashicorp/google/6.50.0/docs/resources/firestore_database).
No apply, release, live acceptance run or data deletion was performed by this source change.
