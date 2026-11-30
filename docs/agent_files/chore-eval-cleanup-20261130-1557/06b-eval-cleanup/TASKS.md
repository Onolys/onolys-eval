---
status: in-progress
summary: 8 tasks - drop EVAL_ prefix (app, infra, CI), git_sha out of tfvars + live-tfvars.py, pin bump + onolys imports + Bucket deleted, seed tests via real create_run/tick/worker, docs refresh + backend-api.md, single-cut rollout, final gates.
date: 2026-11-30
---
# Tasks: 06b Eval cleanup
Source of truth: [PRD.md](PRD.md). Repo Onolys/onolys-eval, branch `chore/eval-cleanup` off main after 06a, 04 and 03 are merged. Code and scripts first, docs last (written from the merged tree), the live cut after. CI already runs tests on push and PR (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat (rule 16), no fallback aliases; agents do every step including `gh` variables and Terraform. Per-task tests are the ones created or impacted; the full suite runs only at ship. No owner actions apply (OA1-OA9 are all other PRDs; SP06b has none).

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Rename app settings and operator env (drop `EVAL_`) | none | done |
| 2 | Rename in Terraform, workflows, `release_target.py` | 1 | done |
| 3 | `git_sha` out of tfvars, `live-tfvars.py`, free `staging` renames | 2 | done |
| 4 | Pin bump, `MAX_CHANGE_GOAL_CHARS` import, delete `Bucket` | 06a merged | done |
| 5 | Seed test data through real `create_run` / tick / `CellWorker` | 03 merged | done |
| 6 | Docs: `backend-api.md`, user guide, datasets, isolated envs, `AGENTS.md` | 1, 2, 3, 4, 5, 04 merged | done |
| 7 | Single-cut rollout: vars, merge, Terraform, deploy | 2, 3, 4, 5, 6 | done |
| 8 | Final acceptance greps and touched-set run | 7 | todo |

## Task 1 — Rename app settings and operator env (drop `EVAL_`)
What it is / what it means: R2, Decision 1. One env, so the prefix is noise; hard rename, no old-name fallback.
What changes at a high level: Settings aliases in `config.py` become `ALLOWED_EMAILS`, `MAX_PER_PROVIDER`, `INTERNAL_RETRIES`, `CELL_TIMEOUT_S`, `ROUTER_ALLOWED_FAILS`, `ROUTER_COOLDOWN_S`. Update the `allowlist.py` docstring, `seed-secrets.py` (operator env `ALLOWED_EMAILS`) and its test, and every test that sets or reads the old names. Secret ids (`eval-allowed-emails-eval`), `VITE_EVAL_API_URL` and `__EVAL_BACKEND_ORIGIN__` stay (Decision 2, Non-Goals).
Done when: renamed `test_config.py` / `test_auth.py` cases pass, including a blank `ALLOWED_EMAILS` and `MAX_PER_PROVIDER=0` still raising (AC2); an old `EVAL_*` env var is simply ignored (one test); grep for `EVAL_` in backend code and tests leaves only the two allowed names.

## Task 2 — Rename in Terraform, workflows, `release_target.py`
What it is / what it means: R2/R3(a). Infra and CI use the same bare names; IAM and WIF trust are unchanged.
What changes at a high level: `services.tf` env names (secret ids unchanged), module `variables.tf` description, `outputs.tf`, `deploy-eval.yml` (job env, required-env check, `vars.*` to `GCP_PROJECT`, `WIF_PROVIDER`, `DEPLOYER_SA`, `HOSTING_SITE`, `VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}`), `_deploy-cloudrun.yml` header, and `scripts/ci/release_target.py` (reads bare names, messages updated) with its tests.
Done when: `release_target` tests pass with the new names and fail clearly when one is missing; `terraform validate` and the existing `isolation.tftest.hcl` pass; grep for `EVAL_` in `infra/`, `.github/` and `scripts/` returns nothing beyond the allowed names.

## Task 3 — `git_sha` out of tfvars, `live-tfvars.py`, free `staging` renames
What it is / what it means: R3(b)(c), Decisions 3-6. `git_sha` is deploy-owned and goes stale when committed; `ENV=staging` and `config/staging/` stay, documented.
What changes at a high level: Remove `git_sha` from `environment-eval.tfvars`. Add `infra/scripts/live-tfvars.py` (hand copy of 06a's, fixed to the eval project and `onolys-eval-backend-eval`; reads `GIT_SHA` via the Cloud Run API with ADC, writes git-ignored `live.tfvars`) plus its ignore entry. README plan/apply runs it first and states `llm_secrets` is a Terraform-owned id map. Free renames only: local `runtime_env` to `product_env`, `staging` wording in `routes.yaml` comments, backend `pyproject.toml` description, `__init__.py` docstring, tftest bucket to `onolys-eval-data-external`. Comment in `services.tf` explains why `ENV=staging` stays.
Done when: a fixture-JSON parse test for `live-tfvars.py` passes (including missing-service failure); tfvars has no `git_sha`; `isolation.tftest.hcl` passes; no `runtime_env` or `onolys-eval-data-staging` remains (AC3, AC4 offline part).

## Task 4 — Pin bump, `MAX_CHANGE_GOAL_CHARS` import, delete `Bucket`
What it is / what it means: R5, Decision 9. Eval stops owning a copy of an onolys constant and a pass-through storage wrapper.
What changes at a high level: Bump `onolys-engine` and `onolys-api` `rev` to the 06a merge sha or onolys main tip and run `uv lock`. Drop the constant from `constants.py`; `uploads/direct.py`, `uploads/audio.py`, `runs/models.py` import it from `onolys_engine`. Delete the `Bucket` class; `Services.datasets`, `audio_bucket`, `blobs` hold `BlobStore` directly. Keep `read_json(blobs, key)` and `write_json(blobs, key, data)` as module functions in `storage.py` (canonical encoding, content type); sorting of `list_keys` moves to its one caller. `audio.py` calls `read_range(path, 0, 16)`. Tests use `LocalBlobStore`/`GcsBlobStore`; `read_head` tests become `read_range` tests.
Done when: new `read_range` tests pass (head 16 bytes, past EOF, missing key raises `BlobNotFoundError`); upload, audio, persistence and concurrency tests pass on the swapped types; greps for `MAX_CHANGE_GOAL_CHARS =`, `google.api_core`, `.client.bucket` and `Bucket(` are empty (AC6).

## Task 5 — Seed test data through real `create_run` / tick / `CellWorker`
What it is / what it means: R4, Decision 7. Fixtures built by direct writes drift from the app's state machine and hide report-shape drift.
What changes at a high level: Rewrite the internals of `helpers/compare_seed.py:seed` and `helpers/scheduler.py:group`: `ensure_session`, then `create_run` (one doc per combo), `run_tick` until quiescent, then `CellWorker.execute` per queued cell with the real `Engine` and the engine's public `FixtureClient`, injected via `llm_factory` (and clock seams). Scenarios supply schema-valid scripted replies (built from `fixture_reply` plus overrides); error scenarios raise the matching engine LLM error from the reply callable; cancelled ones use `cancel_run` plus tick. Partial/running scenarios tick N times then stop the queue consumer; any scenario not reachable this way stays hand-written and is listed in the tests README. Regenerate non-schema-valid fixtures; never relax a schema. Normalise `elapsed_s` in `snapshots.py`. Make `repository.create_cell` private or remove it.
Done when: compare goldens, `test_load.py` and scheduler tests pass on the real-path seed with no `output_schema` double; grep for `create_group|update_run|finish_cell|claim_cell|create_cell` in `backend/tests/helpers` is empty or only the documented exception (AC5).

## Task 6 — Docs: `backend-api.md`, user guide, datasets, isolated envs, `AGENTS.md`
What it is / what it means: R1, Decision 8, written last from the merged post-02/03/04 tree and the final names from tasks 1-4.
What changes at a high level: New `docs/reference/backend-api.md` (auth/allowlist error table, settings table with new names, full route table generated from code incl. `POST /v1/runs/{id}/delete`, `/v1/compare/*`, `/v1/engine/changelog`, `/tasks/*` OIDC-only, `/healthz`). Rewrite `eval-site.md` as the user guide (per-combo runs, runs page, launch via `/v1/options` without presets, compare tabs, Global view, line table, changelog popup, cost note); remove `eval/*` paths, Legacy runs, the "production run pipeline" claim. Refresh `eval-datasets.md` (`datasets/<id>/`, converters vs `core/src/onolys_eval/*.py`) and `isolated-environments.md` (new names, `ENV`, config dir, `git_sha`, rollout section only if still true). `AGENTS.md` links all four docs plus `core-rules.md` (verify it exists from 01; add the pointer if missing).
Done when: a new test asserts every `app.routes` path appears in `backend-api.md` and passes; the AC7 grep for `eval/web|eval/backend|Legacy|production run pipeline|presets` over `docs/reference` and `docs/implementation` is empty; a relative-link check over `docs/` finds no dead links.

## Task 7 — Single-cut rollout: vars, merge, Terraform, deploy
What it is / what it means: Rollout order, Decision 1. One cut, new names only, no old+new window; a brief failed revision between apply and deploy is accepted. Agent runs every step.
What changes at a high level: `gh variable set` the new names; merge the code PR (06b merges before 05c's eval PR); Terraform plan, then apply back to back with the deploy-eval run; confirm deploy-eval is green; `gh variable delete` the old names; plan again. Run `live-tfvars.py` before each plan.
Done when: `gh variable list` shows only new names; deploy-eval green on main with a healthy revision; Terraform plan is empty after the deploy with no `GIT_SHA` diff (AC1, AC4 live part).

## Task 8 — Final acceptance greps and touched-set run
What it is / what it means: Close all PRD acceptance criteria against the merged tree.
What changes at a high level: No new behaviour; fix only what the checks expose. Run the AC1, AC3, AC5, AC6, AC7 greps and the tests touched by tasks 1-6.
Done when: every grep returns the expected result, touched tests pass, and the results are noted for dev-ship (full suite and CI run at ship only).
