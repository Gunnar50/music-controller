#!/bin/bash
#
# Run the server for a service.

# Set some failure conditions
set -o errexit   # Fail on any error
set -o pipefail  # Trace ERR through pipes
set -o errtrace  # Trace ERR through sub-shell commands

dev_appserver.py \
    app_dev.yaml \
    --enable_console \
    --port=5000 \
    --support_datastore_emulator=False $@
