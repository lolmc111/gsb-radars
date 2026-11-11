#!/bin/bash
# GSB Radar · Canvas module. Canvas → course folders + the Radar bundle. Read-only toward Canvas
# (canvas-agent only sends GET requests and never submits anything). Installed by canvas/install-canvas.command,
# run by launchd (com.gsb-radar.canvas-sync) 30 minutes before each scheduled Radar build and at login;
# throttled to once per 2 h unless --force. See canvas/README.md.
#   1. canvas-agent sync        → ~/canvas-vault (private mirror of the courses you chose)
#   2. bridge.py file           → new Canvas files copied into <courses_folder>/<course>/
#   3. bridge.py snapshot       → canvas/snapshot.json (assignments, announcements, sync health)
#   4. if the snapshot changed  → engine/export.sh --force (bundle → Google Drive → Radar rebuild)
# Flags: --force (skip throttle)  --no-poke (do not run export.sh)
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"            # <kit>/canvas
. "$DIR/../engine/lib.sh"                        # KIT, ENGINE, cfg, notify
ACAD="$(cfg courses_folder "$KIT/courses")"      # where course files are filed (me/me.yaml: courses_folder)
HOMECA="$HOME/.canvas-agent"                     # config.json + private .env (token) + node-path; never in the kit
CFG="$HOMECA/config.json"
CLI="$HOME/canvas-agent/dist/cli.js"             # pinned checkout built by install-canvas.command
VAULT="$HOME/canvas-vault"
STATE="$DIR/state"
LOG="$DIR/_sync.log"
STAMP="$STATE/_last_run"
NODE="$(cat "$HOMECA/node-path" 2>/dev/null)"
FORCE=0; POKE=1
for a in "$@"; do case "$a" in --force) FORCE=1;; --no-poke) POKE=0;; esac; done
say(){ echo "$(date -u +%FT%TZ) $*" >> "$LOG"; }
mkdir -p "$STATE" "$ACAD"
[ -f "$LOG" ] && [ "$(wc -l < "$LOG")" -gt 2000 ] && tail -n 1000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"

if [ "$FORCE" = 0 ] && [ -f "$STAMP" ] && [ -n "$(find "$STAMP" -mmin -120 2>/dev/null)" ]; then exit 0; fi
touch "$STAMP"
say "start"
if [ ! -x "$NODE" ] || [ ! -f "$CLI" ] || [ ! -f "$CFG" ]; then
  say "NOT INSTALLED (node=$NODE cli=$CLI cfg=$CFG) — double-click canvas/install-canvas.command"
  notify "Canvas sync is not set up. Double-click canvas/install-canvas.command in your gsb-radar folder."
  exit 1
fi
CA(){ "$NODE" "$CLI" "$@" --config "$CFG"; }

# 1. sync (canvas-agent reads the token from the private .env next to config.json)
STATUS=ok
# Right after wake the network is often not up yet. Wait up to 5 min for Canvas, retry a transport failure twice.
CURL_URL="$(/usr/bin/python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["canvas"]["baseUrl"])' "$CFG" 2>/dev/null)"
for i in $(seq 1 10); do
  /usr/bin/curl -s -o /dev/null -m 10 "${CURL_URL:-https://canvas.stanford.edu}" && break
  [ "$i" = 1 ] && say "network not ready; waiting for Canvas"
  sleep 30
done
for try in 1 2 3; do
  CA sync --json > "$STATE/last-sync.json" 2> "$STATE/last-sync.err"
  RC=$?
  [ "$RC" = 0 ] && break
  grep -qiE 'before receiving a response|ENOTFOUND|ECONNRESET|ETIMEDOUT|EAI_AGAIN|fetch failed' "$STATE/last-sync.err" || break
  say "sync transport failure (try $try); retrying in 60s"
  sleep 60
done
if [ "$RC" != 0 ]; then
  if grep -qiE '401|unauthori|expired|renew' "$STATE/last-sync.err" "$STATE/last-sync.json" 2>/dev/null; then
    STATUS=auth-failed
    notify "Canvas token was rejected or expired. Make a new one and double-click canvas/install-canvas.command."
  elif grep -q '"partial-failure"' "$STATE/last-sync.json" 2>/dev/null; then
    STATUS=partial
  else
    STATUS=failed
    notify "Canvas sync failed. See canvas/_sync.log."
  fi
  say "sync rc=$RC status=$STATUS: $(head -c 400 "$STATE/last-sync.err" | tr '\n' ' ')"
else
  say "sync ok: $(/usr/bin/python3 -c 'import json,sys;d=json.load(open(sys.argv[1]));print(d.get("courses"),"courses,",len(d.get("written",[])),"files written,",len(d.get("notices",[])),"notices")' "$STATE/last-sync.json" 2>&1)"
fi
CA auth status --json > "$STATE/auth-status.json" 2>/dev/null || true

# 2 + 3. course folders, then the Radar snapshot (both still run after a partial/failed sync: they use what is
# already in the vault, and the snapshot carries the failure so the Radar can say so)
/usr/bin/python3 "$DIR/bridge.py" file --vault "$VAULT" --courses "$DIR/courses.json" --state "$STATE" \
  --academics "$ACAD" >> "$LOG" 2>&1 || say "bridge file FAILED"
OUTP=$(/usr/bin/python3 "$DIR/bridge.py" snapshot --vault "$VAULT" --courses "$DIR/courses.json" --state "$STATE" \
  --sync-report "$STATE/last-sync.json" --auth-status "$STATE/auth-status.json" --token-expires "$DIR/token-expires.txt" --status "$STATUS" \
  --out "$DIR/snapshot.json" 2>> "$LOG")
echo "$OUTP" | grep -v '^FINGERPRINT' >> "$LOG"
FP=$(echo "$OUTP" | sed -n 's/^FINGERPRINT //p')
PREV=$(cat "$STATE/_fingerprint" 2>/dev/null)

# 4. only re-publish the Radar bundle when something a reader would see changed
if [ -n "$FP" ] && [ "$FP" != "$PREV" ]; then
  echo "$FP" > "$STATE/_fingerprint"
  if [ "$POKE" = 1 ]; then
    say "snapshot changed → export.sh --force (bundle + Radar rebuild)"
    /bin/bash "$ENGINE/export.sh" --force >> "$LOG" 2>&1 || say "export.sh returned non-zero"
  else
    say "snapshot changed (no poke requested)"
  fi
else
  say "snapshot unchanged"
fi
say "done status=$STATUS"
exit 0
