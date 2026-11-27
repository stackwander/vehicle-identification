#!/usr/bin/env bash
set -euo pipefail

if ! command -v uv >/dev/null 2>&1; then
    printf '%s\n' 'Gatewatch requires uv on PATH.' >&2
    exit 1
fi

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$project_root/.cache/uv}"
cd -- "$project_root/backend"
exec uv run --locked --python 3.13 --no-python-downloads python -m gatewatch.launcher "$@"
