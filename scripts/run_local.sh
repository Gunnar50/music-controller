#!/bin/bash
#
# Run the app locally with the Flask development server.

# Set some failure conditions
set -o errexit   # Fail on any error
set -o pipefail  # Trace ERR through pipes
set -o errtrace  # Trace ERR through sub-shell commands

cd "$(dirname "$0")/../src"

export FLASK_SETTINGS_FILENAME="${FLASK_SETTINGS_FILENAME:-settings_dev.py}"

exec ../scripts/uv_run.sh flask --app main:app run \
  --debug \
  --host "${HOST:-127.0.0.1}" \
  --port "${PORT:-5000}" $@
