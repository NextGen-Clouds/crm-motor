#!/usr/bin/env bash
# Exercise the bundle guard and backup gate against disposable local repositories only.
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Extract only the guard logic. No installer, server path or privileged command runs.
sed -n '/^g bundle verify /,/^OLD=$(g rev-parse HEAD)/p' update-from-file.sh > "$tmp/guard"
sed -n '/^args=()/,/^fi$/p' autoupdate.sh > "$tmp/check"
grep -q 'g update-ref' "$tmp/guard"
grep -q 'snapshot.py' "$tmp/check"
cd "$tmp"
BRANCH=sample
git init -q -b "$BRANCH" source
for n in 1 2; do
  git -C source -c user.email=test@example.invalid -c user.name=test commit -q --allow-empty -m "$n"
  git -C source bundle create "$PWD/$n.bundle" "$BRANCH"
done
git clone -q -b "$BRANCH" 1.bundle target
g() { git -C target "$@"; }
fail() { exit 1; }
COPY="$PWD/2.bundle"
. ./guard
[ "$(g rev-parse origin/sample)" = "$(git -C source rev-parse HEAD)" ]
COPY="$PWD/1.bundle"
if ( . ./guard ); then echo "stale bundle accepted" >&2; exit 1; fi
[ "$(g rev-parse origin/sample)" = "$(git -C source rev-parse HEAD)" ]
# A failing snapshot must exit before the installer, even without errexit.
LOG="$PWD/result"
log() { echo "$*" >> "$LOG"; }
g() { echo snapshot; }
runuser() { cat >/dev/null; return 1; }
if ( set +e; . ./check; touch installed ); then exit 1; fi
[ ! -e installed ]
echo "PASS bundle forward/rewind and failed-backup gate"
