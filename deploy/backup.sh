#!/usr/bin/env bash
set -euo pipefail
cd /srv/motor-crm
# A configured platform must never silently disappear from the backup.
args=()
if grep -Eq '^CONF_SITE_DOMAIN=[a-zA-Z0-9]' data/install.conf || [ -f data/platform/db.sqlite3 ]; then
  args+=(--platform)
fi
exec python3 app/deploy/snapshot.py daily "${args[@]}"
