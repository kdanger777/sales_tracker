#!/bin/sh
# Hosts usually mount permanent storage owned by root. Hand it to appuser, then drop root.
set -e
if [ "$(id -u)" = "0" ]; then
    chown -R appuser:appuser /app/data
    exec setpriv --reuid=appuser --regid=appuser --init-groups "$@"
fi
exec "$@"
