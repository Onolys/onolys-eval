# Core rules

Apply to every change in this repo. Copy of `Onolys/onolys` `docs/rules/core-rules.md`, synced by hand. In rule 1, "engine" = `Onolys/onolys` (the engine's `CHANGELOG.md` and version live there). Read before changing engine code, protocol, or dataset items. Numbers are stable; PRDs and reviews cite "rule N".

Enforcement: no CI check. The reviewer reads these rules against the diff.

1. **Engine or protocol change bumps the engine version and the changelog, in the same PR.**
   - Do: for any change to engine code or protocol (MITI rules, prompts), bump the `pyproject` minor, add a new `## engine-vN` heading in `engine/src/onolys_engine/CHANGELOG.md`, and add an `[Engine]` or `[Protocol]` line. Every engine version bump also relocks the root `uv.lock` (the `onolys-engine` workspace member version) in that PR, and every eval pin bump (`rev` of `onolys-engine`/`onolys-api` in this repo's `pyproject.toml`) relocks this repo's `uv.lock`.
   - Why: the engine version is how a run or report is traced to the behavior that produced it. A change without a bump makes results from different behavior look identical, and a stale lock makes the installed version disagree with the declared one.

2. **Changing a dataset item's human labels or transcript gives that item a new id.**
   - Do: assign a new id to the item whenever its human labels or transcript change.
   - Why: scores and comparisons are keyed by item id. Reusing an id after the gold data changed silently mixes results measured against different ground truth.
