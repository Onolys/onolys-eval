# onolys-eval

Evaluation site for the MITI engine: `core/` (CLI + metrics), `backend/` (FastAPI, Cloud Run), `web/` (React SPA), `datasets/`, `fixtures/`. Scope = MITI eval site only; the product lives in `Onolys/onolys`.

- Pinned to `Onolys/onolys` main at a commit SHA (`rev` of `onolys-api`/`onolys-engine` in `pyproject.toml`; bump both, then `uv lock`; engine packages, shared config copies in `config/`, synced by hand).
- Read `docs/rules/coding-rules.md` before writing code; `docs/rules/design-rules.md` before touching `web/`.
- Read the [core rules](docs/rules/core-rules.md) before changing engine pins, protocol, or dataset items.
- References: [eval site](docs/reference/eval-site.md), [backend API](docs/reference/backend-api.md), [datasets](docs/reference/eval-datasets.md), and [isolated environment](docs/implementation/isolated-environments.md).
- Agent working files go under `docs/agent_files/<branch-slug>-<timestamp>/` (`_next-context_.md` is git-ignored).
- Firestore rules are deny-all (Admin SDK only); `firebase.json` is self-contained (Hosting target `eval`, Firestore `(default)` database, Auth emulator 9099).
