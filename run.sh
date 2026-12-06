#!/usr/bin/env sh
# One command, no Docker needed:  ./run.sh
# Creates a venv, installs pinned deps, runs the full test suite, then the end-to-end demo on data/sample_bonds.json.
#   ./run.sh --no-tests   skip the tests      ./run.sh serve   start the HTTP API on :8000 afterwards
set -eu
python3 -m venv .venv
. .venv/bin/activate
pip install --quiet -r requirements-dev.txt
[ "${1:-}" = "--no-tests" ] || python -m pytest -q
python -m src.cli demo
[ "${1:-}" != "serve" ] || exec python -m src.cli serve
