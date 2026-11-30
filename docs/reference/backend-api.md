# Evaluation backend API

The API base is the Cloud Run URL of `onolys-eval-backend-eval`. The release
workflow passes it to the web build as `VITE_EVAL_API_URL`. Cloud Tasks and Cloud
Scheduler call the private `onolys-worker-eval` service. [Deployment reference](../implementation/isolated-environments.md)

## Authentication

Every `/v1/*` request and `/healthz` require
`Authorization: Bearer <Firebase ID token>` from the configured `AUTH_PROJECT`
(`onolys-eval` in the deployed environment). The token must have a verified
email that matches `ALLOWED_EMAILS` after trimming and lowercasing. Browser CORS
preflights are handled before authentication for origins listed in
`CORS_ORIGINS`.

Every `/tasks/*` request requires a Google OIDC bearer token for `TASKS_SA` with
audience `TASKS_OIDC_AUDIENCE`. The private worker also requires Cloud Run
Invoker permission. Cloud Tasks headers are request metadata.

The middleware returns `{"error":{"code":"…","message":"…"}}`. HTTP 401
responses include `WWW-Authenticate: Bearer`.

| Condition | HTTP status | Error code | Message |
|---|---|---|---|
| Missing bearer token or invalid Firebase or task token, including incorrect project, task identity or audience | 401 | `unauthenticated` | Authentication required. |
| Firebase email missing or unverified | 403 | `email_unverified` | Not allowed. |
| Verified Firebase email outside the allowlist | 403 | `not_allowlisted` | Not allowed. |
| Upstream signing certificates unavailable | 503 | `upstream_unavailable` | Service temporarily unavailable. |

## Service settings

| Environment variable | Required or default | Purpose |
|---|---|---|
| `AUTH_PROJECT` | Required | Firebase project for user token verification |
| `ALLOWED_EMAILS` | Required, at least one email | Comma-separated verified emails allowed to use eval |
| `CORS_ORIGINS` | Empty | Comma-separated exact origins allowed to call the API from a browser |
| `ENV` | Required | Runtime mode. `local` and `test` use local blobs and in-process queues |
| `GCP_PROJECT`, `REGION` | Required | Cloud project and region |
| `DATASETS_BUCKET` | Required | Dataset manifests, transcripts and gold |
| `AUDIO_BUCKET` | Required in Cloud Run | Uploaded recordings and eval artifacts |
| `UID_HMAC_KEY` | Required | Key for hashing user identifiers |
| `TASKS_QUEUE`, `TASKS_SA` | Required | Cloud Tasks queue and OIDC invoker identity |
| `SERVICE_URL`, `WORKER_URL` | Required | Public backend and private worker base URLs |
| `TASKS_OIDC_AUDIENCE` | Required | Expected task token audience, set to `WORKER_URL` in Cloud Run |
| `DEFAULT_PRESET`, `ROUTES_FILE` | Required | Configured route profile and YAML file used to derive launch defaults and resolve run routes |
| `PROD_ENGINE` | `miti` | Evaluation used for the default launch selection |
| `GIT_SHA` | `dev` | Eval release commit recorded as `eval_git_sha` when a run launches |
| `MAX_PER_PROVIDER` | `2` | Maximum in-flight evaluation cells per provider |
| `INTERNAL_RETRIES` | `1` | Retry allowance in the cell's LLM router |
| `CELL_TIMEOUT_S` | `840` seconds | Evaluation cell deadline |
| `ROUTER_ALLOWED_FAILS` | `5` | LLM router failure threshold for cooldown |
| `ROUTER_COOLDOWN_S` | `30` seconds | LLM router cooldown duration |
| `BLOB_SIGNER_EMAIL` | Empty | Service account used to sign storage uploads |
| `FAKE_BLOB_DIR`, `FAKE_BLOB_BASE_URL` | Empty | Local blob storage directory and base URL for local signed upload targets |

## Routes

The comparison routes take a `runs` query parameter with up to four
comma-separated run IDs from the same session set. The signed storage PUT
used for audio takes the URL and headers returned by the upload-start route.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/healthz` | Return service status to an authenticated user |
| `GET` | `/v1/me` | Confirm Firebase and allowlist access |
| `GET` | `/v1/options` | List evaluations (`miti`, `oneshot-single`, `oneshot-split`, `miti-parts`, `miti-jev`), models with their tiers and efforts, and defaults for dataset and upload modes |
| `GET` | `/v1/datasets` | List datasets and original-source metadata |
| `GET` | `/v1/datasets/{dataset_id}` | List sessions, gold availability and coded spans for a dataset |
| `POST` | `/v1/uploads` | Prepare a multipart upload with a transcript or supported small audio file, optional gold and session settings |
| `POST` | `/v1/uploads/audio` | Start browser audio upload and return a signed storage target |
| `POST` | `/v1/uploads/{upload_id}/complete` | Verify the stored recording and queue transcription |
| `GET` | `/v1/uploads/{upload_id}` | Read upload status and available speaker samples |
| `POST` | `/v1/uploads/{upload_id}/speakers` | Confirm the clinician speaker and prepare the transcript |
| `POST` | `/v1/runs` | Launch one run per engine and valid model/tier/effort combination. Returns `launch_id` and `runs`. Matching runs yield 409 `duplicate_runs` unless `allow_duplicates` is set |
| `GET` | `/v1/runs` | List run history with cursor pagination |
| `GET` | `/v1/runs/{run_id}` | Read progress, units, configuration, versions and usage for one run |
| `GET` | `/v1/runs/{run_id}/units/{unit_id}/output` | Read the stored output JSON for a completed unit |
| `POST` | `/v1/runs/{run_id}/cancel` | Request cancellation of work that has yet to start |
| `POST` | `/v1/runs/{run_id}/rerun` | Create one run using the saved input and route configuration |
| `POST` | `/v1/runs/{run_id}/delete` | Accept asynchronous deletion of a finished run with `confirm_run_id` in the body. Returns 202 |
| `GET` | `/v1/compare/reports` | List YAML-defined report tabs and MITI codes for the selected evaluations, including `miti-parts` and `miti-jev` |
| `GET` | `/v1/compare/reports/{tab_id}` | Render one report tab with metrics and coverage. `miti-parts` and `miti-jev` support line and slot agreement when aligned human labels are available |
| `GET` | `/v1/compare/reasoning` | Page through rationale snippets, evidence and eligible human notes |
| `GET` | `/v1/compare/line-matches` | Return aligned line counts by session |
| `GET` | `/v1/compare/line-table` | Return MITI line agreement and aligned counts per session and run |
| `GET` | `/v1/compare/lines` | Return line evidence and agreement lanes for one or all sessions |
| `GET` | `/v1/compare/globals` | Return saved global ratings, reasons and evidence, filterable by session and global |
| `GET` | `/v1/compare/turn` | Return human codes and saved engine output for a specific session and turn |
| `GET` | `/v1/engine/changelog` | Return installed engine release notes after the exclusive `after` version through the inclusive `upto` version |
| `POST` | `/tasks/cell` | Execute an admitted evaluation cell on the worker |
| `POST` | `/tasks/tick` | Reconcile a run and admit eligible cells |
| `POST` | `/tasks/sweep` | Reconcile stale work on a bounded scheduler pass |
| `POST` | `/tasks/delete` | Clean up artifacts and records for a run marked for deletion |
| `POST` | `/tasks/transcribe` | Transcribe a saved recording so the user can confirm speakers |

## Evaluation and model kinds

`GET /v1/options` includes `engines[].model_kind` and `models[].kind`. Both
fields are required strings with the values `chat` or `classifier`.
`miti-jev` requires `classifier`, which matches the `typesafe` model and its
`jev-1.14.0` tier with effort `none`. The other evaluations require `chat`.

Both launch and rerun return HTTP 422 when an evaluation and model have
different kinds. The response's `error` object has code `model_kind_mismatch`,
a `message`, and the incompatible `engine` and `model` IDs. A launch with
any incompatible pair is rejected in full.

Launches save the selected model kind with the resolved route. Reruns check the
saved kind against the current evaluation, so they can reuse that route after
the model is removed from the catalog. A saved run without model-kind metadata
returns HTTP 422 when rerun.

The unit output route returns the saved `miti-jev` report. Its `classifier`
block contains labels and probabilities for each classified part and global.
