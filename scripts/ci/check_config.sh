#!/usr/bin/env bash
# Guard: config/models.yaml and config/staging/{routes,stt_providers}.yaml must exist and be non-empty.
#   check_config.sh                  # check the source tree (ROOT, default: repo root)
#   check_config.sh --image <ref>    # also check inside a built image (/app/config/...)
# Image mode runs `docker run --rm --entrypoint test <ref> -s /app/config/<file>`.
set -uo pipefail
ROOT="${ROOT:-$(cd "$(dirname "$0")/../.." && pwd)}"
image=""
if [[ "${1:-}" == "--image" ]]; then image="${2:?--image needs an image reference}"; fi
rc=0
# models.yaml sits next to the env dir (<ROUTES_FILE dir>/../models.yaml); LLM_PROVIDER/LLM_MODEL need it.
files=(config/models.yaml config/staging/routes.yaml config/staging/stt_providers.yaml)
for rel in "${files[@]}"; do
  if [[ ! -s "$ROOT/$rel" ]]; then echo "MISSING or empty in repo: $rel" >&2; rc=1; fi
  if [[ -n "$image" ]] && ! docker run --rm --entrypoint test "$image" -s "/app/$rel"; then
    echo "MISSING or empty in image $image: /app/$rel" >&2; rc=1
  fi
done
[[ $rc -eq 0 ]] && echo "config guard: ok"
exit $rc
