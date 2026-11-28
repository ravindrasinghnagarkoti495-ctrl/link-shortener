#!/usr/bin/env bash
# Deploy the Worker to Cloudflare using Docker, so Node, uv and pywrangler don't need
# to be installed locally. Asks for the API token if it isn't already set.
set -euo pipefail

cd "$(dirname "$0")/.."

if [ -z "${CLOUDFLARE_API_TOKEN:-}" ]; then
  read -r -s -p "Cloudflare API token: " CLOUDFLARE_API_TOKEN
  echo
  export CLOUDFLARE_API_TOKEN
fi

# image with Node + uv (built once, reused after that)
if ! docker image inspect pyworkers-dev >/dev/null 2>&1; then
  printf 'FROM node:22-bookworm\nCOPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/\nENV UV_LINK_MODE=copy\nWORKDIR /work\n' \
    | docker build -q -t pyworkers-dev - >/dev/null
fi

docker run --rm -it \
  -v "$PWD":/work \
  -e CLOUDFLARE_API_TOKEN \
  -e UV_PROJECT_ENVIRONMENT=/tmp/venv \
  pyworkers-dev sh -c 'uv sync -q && uv run pywrangler deploy'
