---
status: approved
summary: Eval-side PR 6 - eval owns and refreshes its docs (new backend-api.md), drop the redundant EVAL_ prefix from settings and GitHub vars, deploy-owned git_sha out of committed tfvars, seed test data through create_run + tick + cell worker, import MAX_CHANGE_GOAL_CHARS and BlobStore.read_range from onolys.
date: 2026-11-29
---
# PRD: 06b Eval cleanup

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in owner-actions.md are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.
- Env rename is ONE cut (new names only, no old+new window, no fallback aliases); a brief failed revision during the cut is acceptable, redeploy fixes it.
- Merge order: this PR merges BEFORE SP05c's eval PR (shared: `pyproject.toml`, `uv.lock`, `constants.py`, backend tests). SP05c/SP05d eval PRs rebase on it, take the pin from it, and add their routes/evaluations to `backend-api.md` / `eval-site.md` (route-coverage test enforces).

## Blocked on
| Needs | From SP | What exactly (interface/file/merged state) | Can start before it? (which requirements can be built first) | Blocks at |
|---|---|---|---|---|
| `BlobStore.read_range(key, start, length)`, `onolys_engine.MAX_CHANGE_GOAL_CHARS`, 06a engine entry on onolys main | 06a (merged to onolys main) | onolys `api/.../data/blobs.py`, `onolys_engine/__init__.py` exports | Yes: R2 rename, R3 infra (`git_sha`, live-tfvars, staging wording), R4 seed-through-real-path (needs only 03), docs drafts | R5 imports + pin bump (needs the merge sha) |
| Per-combo run model: `create_run`, tick, `CellWorker`, `/v1/compare/*`, `engine_version` int field | 03 (merged to eval main) | `runs/create.py`, `scheduler/*`, run doc shape | Yes: R2, R3, R5-storage part (`read_range` swap once 06a lands) | R4 seeding rewrite |
| Final post-04 state to document: Global view, line table, `/v1/engine/changelog`, `EVALUATIONS_WITHOUT_REASONS` | 04 (merged to eval main) | routes + UI exist on main | Yes: everything except R1 docs | R1 docs (write last, from merged tree) |
| Coordination with 05c | 05c (eval PR) | 05c eval PR waits for this PR | n/a | 05c eval PR rebases onto this |

Repo/branch: Onolys/onolys-eval (`chore/eval-cleanup`, off main after SP04 and 06a merged) · Depends on: 06a (onolys main carries `BlobStore.read_range`, `onolys_engine.MAX_CHANGE_GOAL_CHARS`, 06a's engine entry), 04 (pin convention, docs describe SP03/04 state), 03 (per-combo run model) · Owns: `docs/**` (eval), `AGENTS.md`, `backend/src/onolys_eval_backend/{config.py,allowlist.py,constants.py,storage.py,uploads/{audio,direct}.py,runs/models.py}`, `backend/tests/**` (seeding helpers, renames), `.github/workflows/{deploy-eval,_deploy-cloudrun}.yml`, `scripts/ci/release_target.py`, `infra/**`, `pyproject.toml`+`uv.lock` pin. Not owned: onolys repo (06a), run model/compare/report content (SP02-04), `docs/rules/core-rules.md` (SP01 copies it into eval; only verified here).

## TL;DR
Five leftovers. (1) Eval docs become current and eval-owned, incl. a new `backend-api.md`. (2) `EVAL_*` prefix dropped (settings and GitHub vars; one env, prefix is noise). (3) Eval infra keeps its IAM model, `git_sha` leaves committed tfvars (auto-filled from live), `staging` remnants renamed where free, kept where the product forces it. (4) Compare/scheduler test data is seeded through `create_run` -> `run_tick` -> `CellWorker.execute`, not hand-built group docs. (5) Own `MAX_CHANGE_GOAL_CHARS` and the eval `Bucket` wrapper (incl. `read_head` GCS reach-in) deleted; use onolys exports (`BlobStore` directly).

## Problem
| # | Gap | Evidence |
|---|---|---|
| 1 | `eval-site.md` stale: `eval/web`, `eval/backend`, "production run pipeline", `/v1/options` presets, "Legacy runs", engine+selection run body, rerun "with engines, selection"; API table lacks delete and (post-SP03/04) compare/changelog routes | [verified: `docs/reference/eval-site.md` lines on Legacy runs, API table; real routes `grep @router` -> `read_runs.py`, `eval_delete.py:66 POST /v1/runs/{id}/delete`, `runs/routes.py`] |
| 1b | `eval-datasets.md:3` says `eval/datasets/<id>/`; `isolated-environments.md:19` documents `ENV=staging`/`config/staging/` and `EVAL_MAX_PER_PROVIDER`; no `backend-api.md` (onolys copy is 26 lines, auth only) | [verified: files; `AGENTS.md:7` links only 3 docs] |
| 2 | `EVAL_*` everywhere in an eval-only repo | [verified: `grep EVAL_` -> `config.py:25,45-54`, `allowlist.py:4`, `deploy-eval.yml:20-21,72-78,83-84,116,169-171,189-190,223-225,238-239,259-260`, `release_target.py:15-33`, `services.tf:30,76,182`, `seed-secrets.py:8,68-72,117`, `outputs.tf:74`, tests, docs] |
| 3 | `git_sha` hand-pinned in committed tfvars (stale-prone) | [verified: `infra/isolated-environment/environment-eval.tfvars:13-14`; `services.tf:2-5`] |
| 3b | `runtime_env = "staging"`, dir `config/staging/`, Dockerfile `ENV=staging`, `staging` in comments/docstrings, test bucket `onolys-eval-data-staging` | [verified: `services.tf:7-8`, `backend/Dockerfile:30`, `__init__.py:1`, `pyproject.toml` description, `isolation.tftest.hcl:47-50`] |
| 4 | Test data built by hand: `repository.create_group` + `update_run` with computed counters, `create_cell`/`claim_cell`/`finish_cell` loop, `pack` of reports | [verified: `helpers/compare_seed.py:145-205`, `helpers/scheduler.py:group()`]; review flagged "seeding via admit_cell" [verified: `docs/agent_files/feat-eval-phase-4-.../review-2026-11-29-1900.md:25`] |
| 5 | `MAX_CHANGE_GOAL_CHARS = 4000` own copy; `Bucket.read_head` reaches `GcsBlobStore.client.bucket().blob()` | [verified: `constants.py:40` (users `uploads/direct.py:21,80`, `uploads/audio.py:14,54`, `runs/models.py:8,60`); `storage.py:33-41`, caller `uploads/audio.py:131`, tests `test_persistence.py:106-110`, `test_upload_concurrency.py:161-167`] |

## Goals / Non-Goals
**Goals:** items 1-5 closed with no behaviour change except renamed env names. **Non-Goals:** IAM model change (WIF trust stays repo + `refs/heads/main`, same call as 06a decision 3); renaming secret ids (`eval-allowed-emails-eval`, destroy/create); `VITE_EVAL_API_URL` / `__EVAL_BACKEND_ORIGIN__` (they name "the eval API", not a prefix); new infra design; core-rules copy (SP01).

## Requirements
**R1 Docs (write last, from code on the merged tree).** Rewrite `docs/reference/eval-site.md` as the site/user guide for the post-SP02/03/04 state: per-combo runs, runs page (select <=4, Open/Re-run/Cancel/Delete, duplicate guard), launch (engines x models/tiers/efforts, `/v1/options` = engines/models/tiers/efforts + defaults, no presets), compare tabs from report YAML, Global view, line table, changelog popup, cost note; delete Legacy runs paragraph, "production run pipeline" claim (cells run through `CellWorker` with the pinned engine), `eval/*` paths, run-body example (engines+selection kept only if SP03 kept them). Move the HTTP table out to **new `docs/reference/backend-api.md`**: auth/allowlist error table (from the onolys copy in git history), settings table (R2 names), full route table generated from code at writing time (incl. `POST /v1/runs/{id}/delete`, `/v1/compare/*`, `/v1/engine/changelog`, `/tasks/*` OIDC-only, `/healthz`). Refresh `eval-datasets.md` (`datasets/<id>/` path, converters list vs `core/src/onolys_eval/*.py`) and `isolated-environments.md` (R2/R3 names, `ENV`, config dir, `git_sha`, rollout section kept only if still true). `AGENTS.md` lists all four + `core-rules.md` (verify present from SP01; add pointer if missing).
**R2 Rename.** Target = drop `EVAL_`:
| Old | New |
|---|---|
| `EVAL_ALLOWED_EMAILS`, `EVAL_MAX_PER_PROVIDER`, `EVAL_INTERNAL_RETRIES`, `EVAL_CELL_TIMEOUT_S`, `EVAL_ROUTER_ALLOWED_FAILS`, `EVAL_ROUTER_COOLDOWN_S` (app env; last four missing from the brainstorm list but same rule) | `ALLOWED_EMAILS`, `MAX_PER_PROVIDER`, `INTERNAL_RETRIES`, `CELL_TIMEOUT_S`, `ROUTER_ALLOWED_FAILS`, `ROUTER_COOLDOWN_S` |
| GitHub vars `EVAL_GCP_PROJECT`, `EVAL_WIF_PROVIDER`, `EVAL_DEPLOYER_SA`, `EVAL_HOSTING_SITE`, `EVAL_VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}` | `GCP_PROJECT`, `WIF_PROVIDER`, `DEPLOYER_SA`, `HOSTING_SITE`, `VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}` (same name the web build already uses) |
| operator env for `seed-secrets.py` | `ALLOWED_EMAILS` |
Edit `config.py` aliases, `allowlist.py` docstring, `services.tf` env names (secret ids unchanged), module `variables.tf` description, `outputs.tf:74`, `seed-secrets.py` + test, `deploy-eval.yml` (job env, required-env check at `:116`, `vars.*`), `_deploy-cloudrun.yml` header, `release_target.py` (reads bare names; messages), all tests/docs. Hard rename, no fallback aliases in code (rule 16).
**R3 Infra.** (a) WIF: no change to provider/IAM; var names per R2 (06a's `<ENV>_*` exists to tell prod from staging in one repo; eval has one env). (b) `git_sha`: owner = deploy-eval (unchanged). Remove `git_sha` from `environment-eval.tfvars`; add `infra/scripts/live-tfvars.py` (hand copy of 06a's script, project/services fixed to eval: reads `GIT_SHA` of `onolys-eval-backend-eval` via Cloud Run API + ADC, writes git-ignored `infra/isolated-environment/live.tfvars`) with a fixture-JSON parse test; README plan/apply command runs it first. `llm_secrets` is a Secret Manager id map (Terraform-owned config, not CI-set) -> nothing to change; stated in README. (c) `staging`: Cloud Run `ENV=staging` stays - `onolys_api` accepts only local/test/staging/prod and treats `staging` as the deployed non-prod mode [verified: `api/.../config.py` `ENVS`, `:165,174`]; comment in `services.tf` and `isolated-environments.md` says so. Free renames only: local var `runtime_env` -> `product_env`, `staging` wording in `routes.yaml` comments, `backend/pyproject.toml` description, `__init__.py` docstring, tftest bucket string -> `onolys-eval-data-external`. The `config/staging/` directory is NOT renamed (cosmetic only; see Decision 4).
**R4 Seed via real path.** Replace `helpers/compare_seed.py:seed` and `helpers/scheduler.py:group` internals: `ensure_session` as today (it is the application's import path), then `runs.create.create_run` (one run doc per combo, SP03 shape) -> `run_tick` until quiescent -> `CellWorker.execute` per queued cell running the REAL `Engine` (rule 9: one implementation, stub at the lowest layer) with the engine's own LLM fixture client injected through `CellWorker(llm_factory=...)` as existing tests already do (`onolys_engine.FixtureClient(replies=...)` / `fixture_client(evaluation, hint)`, public exports; see `tests/scheduler/test_native_scheduler.py`, `tests/test_cell_worker.py`). The scenario supplies per-request scripted replies that are schema-valid for the evaluation's real `output_schema` (built from `fixture_reply(req, evaluation, hint)` plus scenario overrides), and recorded error scenarios raise the matching engine LLM error from the reply callable. No scripted engine double and no subset schema. Retries via the real retry path; cancelled scenarios via `cancel_run` + tick (pre-admission cancelled cells then have no doc, matching the fixtures' own comment). Delete direct `create_group`/`update_run`/`create_cell`/`claim_cell`/`finish_cell`/`pack` use and hand-computed counters; `repository.create_cell` (test-only per review) becomes private or is removed. Dataset blobs still written with `services.datasets.write_json` (that is the dataset store's input, not eval state). Clock: pass `CellWorker(clock=...)` and the recovery clock seam; `elapsed_s` uses `monotonic()` so snapshots must not include it (normalise in `snapshots.py`).
**R5 Imports.** Bump pin (both deps, `uv lock`) to the 06a merge commit or later (carries 06a's engine entry and `read_range`). `constants.py` drops `MAX_CHANGE_GOAL_CHARS`; importers use `from onolys_engine import MAX_CHANGE_GOAL_CHARS`. The eval `Bucket` wrapper is deleted (rule 17; rule 8 is a Flag that permits wrappers only as thin parameter-fillers over a generic base, not pure pass-through, and `read_range`/`delete`/`size`/`write_bytes` would be exactly that). `Services.datasets`/`audio_bucket`/`blobs` hold `onolys_api.data.blobs.BlobStore` directly; callers use its methods (`get_bytes`, `put_bytes`, `list_keys`, `delete`, `size`, `signed_upload`, `read_range(key, start, length)`; `audio.py:131` calls `read_range(path, 0, 16)`). The two pieces with real logic stay as two module-level functions in `storage.py`, `read_json(blobs, key)` and `write_json(blobs, key, data)` (canonical `ensure_ascii=False, allow_nan=False` encoding, content type), not a class; `list` sorting is done at the one caller that needs it. `storage.py` imports no `GcsBlobStore`/`google.api_core`; tests use `LocalBlobStore`/`GcsBlobStore` directly (no `Bucket(...)`); the `read_head` tests become `read_range` tests.

## Architecture
```
test seed:  scenario.json -> ensure_session -> create_run (N run docs) -> run_tick -> queue -> CellWorker.execute(real Engine + FixtureClient) -> Firestore
infra:      deploy-eval sets GIT_SHA -> live-tfvars.py (ADC, Cloud Run API) -> live.tfvars (ignored) -> terraform plan
imports:    onolys_engine.MAX_CHANGE_GOAL_CHARS ; onolys_api.data.blobs.BlobStore.read_range(key, start, length)
```

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Prefix | Drop `EVAL_` for app settings and GitHub vars | Keep for GitHub vars; adopt 06a `<ENV>_` | Single-env, eval-only repo; bare names match the web build's `VITE_*` and `GCP_REGION` already unprefixed |
| 2 | Secret ids | Keep `eval-allowed-emails-*` | Rename | Rename = destroy/create of a seeded secret; id is not a prefix problem |
| 3 | `ENV` value | Keep `staging` | New env value | Needs product `ENVS` change (not in 06a); document why |
| 4 | Config dir | Keep `config/staging/` | `config/eval/` | Pure cosmetics; `ENV=staging` stays anyway (Decision 3), so the name still matches the product's env value |
| 5 | git_sha | Deploy-owned, auto-filled live.tfvars | `ignore_changes`; keep committed value | Same reasoning as 06a decision 4; committed value goes stale on every deploy |
| 6 | live-tfvars sharing | Hand copy | Import from onolys / shared package | Cross-repo script, ~40 lines; same "hand-synced" convention as `config/models.yaml` |
| 7 | Seeding | Real create_run/tick/worker, real `Engine`, engine `FixtureClient` (lowest-layer LLM stub) with schema-valid scripted replies | Keep direct writes, relabel; scripted engine double with a subset `output_schema()` | Rule 9: one implementation, stub at the lowest layer; direct writes drift from the app's state machine; a subset schema double would hide report-shape drift |
| 9 | `Bucket` wrapper | Deleted; `BlobStore` used directly; two JSON helper functions | Keep thin `Bucket` with `read_range` | Rule 17 (Block); rule 8 (Flag) does not cover pure pass-through |
| 8 | Docs split | `eval-site.md` = user guide, `backend-api.md` = auth + settings + routes | One file | HTTP/env reference changes with code; user guide with UI |

## Manual steps (owner-only)
None required (see owner-actions.md; nothing assigned to SP06b). Agent runs `gh variable set/delete` and the Terraform plan/apply.

## Rollout order (agent, single cut)
1. `gh variable set` the 7 new names. 2. Merge the code PR (new names only; Terraform `services.tf` sets the new env names). 3. Terraform plan then apply (new names), then let deploy-eval deploy the new image and go green; a revision that fails startup between apply and deploy is acceptable, redeploy. 4. `gh variable delete` the 7 old names. 5. Terraform plan empty.

## Risks / Open Questions
- [RESOLVED: real `Engine` + `FixtureClient` with schema-valid scripted replies; regenerate any scenario fixture that is not schema-valid instead of relaxing a schema] Seeding fidelity (fixture reports were minimal subsets).
- [RESOLVED: default — drive tick N times then stop the queue consumer; a scenario unreachable through the real path stays hand-written and is listed in the README] Tick count for `partial`/`running` scenarios.
- [RESOLVED: default — 06a merge sha or onolys main tip at coding time (extra engine entries are harmless)] Pin target.
- [RESOLVED: SP01] core-rules.md copy; this SP only verifies.
- [RESOLVED: no change] `llm_secrets` ownership (secret-id map, not a CI value).
- [RESOLVED: default — no rename of `config/staging/` (see Decision 4)] Rename `config/staging/` -> `config/eval/`.
- Risk: window between Terraform apply and image deploy where the live revision cannot start. Accepted (no users); mitigation: run apply and deploy back to back, plan gate before apply.
- Risk: docs drift again. Mitigation: one test asserts every `app.routes` path appears in `backend-api.md`.

## Acceptance Criteria
1. `grep -rn "EVAL_" . --exclude-dir=agent_files --exclude-dir=node_modules` returns only `VITE_EVAL_API_URL`, `__EVAL_BACKEND_ORIGIN__`; `gh variable list` shows only the new names; deploy-eval green on main; Terraform plans empty after the cut.
2. `ALLOWED_EMAILS=" "` and `MAX_PER_PROVIDER=0` still raise in `test_config.py`/`test_auth.py` (renamed tests pass).
3. `staging` remains only in `ENV=staging` (documented why) and the `config/staging/` path; no `runtime_env`, no `onolys-eval-data-staging`.
4. `infra/scripts/live-tfvars.py` test passes; `environment-eval.tfvars` has no `git_sha`; `terraform plan` after a deploy shows no `GIT_SHA` diff.
5. `grep -rn "create_group\|update_run\|finish_cell\|claim_cell\|create_cell" backend/tests/helpers` is empty (or lists only the documented exception); compare goldens and `test_load.py` pass on the real-path seed.
6. `from onolys_engine import MAX_CHANGE_GOAL_CHARS` is the only definition (`grep -rn "MAX_CHANGE_GOAL_CHARS =" backend core` empty); `grep -rn "google.api_core\|\.client\.bucket" backend/src` empty; no `Bucket` class (`grep -rn "Bucket(" backend` empty); `BlobStore.read_range` use covered: head 16 bytes, past EOF, missing key -> `BlobNotFoundError`; seeding runs the real `Engine` with `FixtureClient` (no `output_schema` double).
7. Docs: `grep -n "eval/web\|eval/backend\|Legacy\|production run pipeline\|presets" docs/reference docs/implementation` empty; `backend-api.md` exists; route-coverage test passes; `AGENTS.md` links all four docs and `core-rules.md`; no dead relative links in `docs/`.
