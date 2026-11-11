#!/bin/bash
# GSB Radar · Canvas module. Double-click me in Finder. Sets up Canvas sync on this Mac, or repairs / renews it.
# Safe to run again.
#   1. finds Node 22+          2. downloads canvas-agent (pinned, reviewed version) to ~/canvas-agent and builds it
#   3. config in ~/.canvas-agent (your token stays there, private, never in this folder, never in any chat)
#   4. matches your Canvas courses to the folders in your courses folder and syncs only those
#   5. first sync + filing, then installs the launchd job (30 min before each Radar build + at login)
set -u
PIN="8e6882bef3ec3e229bfd84c0b6a8130ee027b18c"     # davidjoshlee/canvas-agent, reviewed 2026-10-18 (GET-only, allowlisted courses)
DIR="$(cd "$(dirname "$0")" && pwd)"
. "$DIR/../engine/lib.sh"
CANVAS_URL="$(cfg canvas_url https://canvas.stanford.edu)"
ACAD="$(cfg courses_folder "$KIT/courses")"
HOMECA="$HOME/.canvas-agent"; CFG="$HOMECA/config.json"
SRC="$HOME/canvas-agent"; CLI="$SRC/dist/cli.js"
VAULT="$HOME/canvas-vault"
L=com.gsb-radar.canvas-sync
bye(){ echo; read -n1 -p "Press any key to close."; exit "${1:-0}"; }
hr(){ echo; echo "== $* =="; }

hr "0/6 where course files go"
mkdir -p "$ACAD"
echo "Course folders: $ACAD"
if [ -z "$(ls -A "$ACAD" 2>/dev/null)" ]; then
  echo "It is empty. Create one folder per course you want synced, named with the course number"
  echo "(e.g. \"ACCT 311\", \"FINANCE 305\", \"OB 206\"), then double-click this file again."
  echo "(To use a different location, set courses_folder in me/me.yaml.)"
  open "$ACAD"; bye 1
fi
ls -1 "$ACAD" | sed 's/^/  · /'

hr "1/6 Node.js 22+"
NODE=""
cands=("$(cat "$HOMECA/node-path" 2>/dev/null)" "$(/bin/zsh -lc 'command -v node' 2>/dev/null)" \
  /opt/homebrew/bin/node /usr/local/bin/node /opt/homebrew/opt/node@22/bin/node /usr/local/opt/node@22/bin/node \
  "$HOME/.volta/bin/node" $(ls -d "$HOME"/.nvm/versions/node/v*/bin/node 2>/dev/null | sort -rV))
for c in "${cands[@]}"; do
  [ -n "$c" ] && [ -x "$c" ] || continue
  major=$("$c" -p 'process.versions.node.split(".")[0]' 2>/dev/null)
  if [ -n "$major" ] && [ "$major" -ge 22 ]; then NODE="$c"; break; fi
done
if [ -z "$NODE" ]; then
  BREW="$(/bin/zsh -lc 'command -v brew' 2>/dev/null)"
  if [ -n "$BREW" ]; then
    read -p "Node 22+ not found. Install it with Homebrew now (brew install node@22)? [Y/n] " yn
    if [ "${yn:-Y}" != "n" ] && [ "${yn:-Y}" != "N" ]; then
      "$BREW" install node@22 && NODE="$("$BREW" --prefix node@22)/bin/node"
    fi
  fi
fi
if [ -z "$NODE" ] || [ ! -x "$NODE" ]; then
  echo "Node.js 22 or newer is needed. Install it from https://nodejs.org (LTS) and double-click this file again."
  bye 1
fi
mkdir -p "$HOMECA"; chmod 700 "$HOMECA"
echo "$NODE" > "$HOMECA/node-path"
NPM="$(dirname "$NODE")/npm"; [ -x "$NPM" ] || NPM="$(/bin/zsh -lc 'command -v npm')"
export PATH="$(dirname "$NODE"):$PATH"
echo "using $NODE ($("$NODE" -v))"

hr "2/6 canvas-agent ${PIN:0:7}"
if [ "$(cat "$SRC/.pinned" 2>/dev/null)" = "$PIN" ] && [ -f "$CLI" ]; then
  echo "already installed"
else
  TMP="$(mktemp -d)"
  curl -fsSL "https://codeload.github.com/davidjoshlee/canvas-agent/tar.gz/$PIN" -o "$TMP/ca.tgz" || { echo "download failed"; bye 1; }
  tar -xzf "$TMP/ca.tgz" -C "$TMP" || { echo "unpack failed"; bye 1; }
  rm -rf "$SRC.new"; mv "$TMP"/canvas-agent-* "$SRC.new"
  ( cd "$SRC.new" && "$NPM" ci --no-audit --no-fund --loglevel=error && "$NPM" run build --silent ) || { echo "build failed (see above)"; bye 1; }
  echo "$PIN" > "$SRC.new/.pinned"
  rm -rf "$SRC.old"; [ -d "$SRC" ] && mv "$SRC" "$SRC.old"; mv "$SRC.new" "$SRC"; rm -rf "$SRC.old" "$TMP"
  echo "built $CLI"
fi
CA(){ "$NODE" "$CLI" "$@" --config "$CFG"; }

hr "3/6 config + Canvas token"
if [ ! -f "$CFG" ]; then
  CA setup --canvas-url "$CANVAS_URL" --vault "$VAULT" >/dev/null || { echo "setup failed"; bye 1; }
  echo "created $CFG (vault: $VAULT)"
fi
chmod 600 "$HOMECA/.env" 2>/dev/null
NEED=1
if CA auth verify --json >/dev/null 2>&1; then
  echo "Your saved Canvas token works."
  read -p "Replace it with a new one anyway? [y/N] " yn
  [ "$yn" = "y" ] || [ "$yn" = "Y" ] || NEED=0
fi
while [ "$NEED" = 1 ]; do
  echo
  echo "Opening Canvas settings. Click \"+ New access token\" (Purpose: canvas-agent),"
  echo "pick an expiry (Stanford allows at most 90 days), Generate, then copy the token."
  open "$CANVAS_URL/profile/settings"
  read -r -s -p "Paste the token here (it will not show) and press Enter: " TOK; echo
  [ -n "$TOK" ] || { echo "nothing pasted"; continue; }
  DEF=$(date -v+90d +%Y-%m-%d)
  read -r -p "Expiry date shown on Canvas for this token (YYYY-MM-DD) [$DEF]: " EXP
  [ -n "$EXP" ] || EXP="$DEF"
  REPL=""; grep -qE '^CANVAS_API_TOKEN=.+' "$HOMECA/.env" 2>/dev/null && REPL="--replace"
  if CANVAS_API_TOKEN="$TOK" "$NODE" "$CLI" auth login --expires-at "${EXP}T23:59:00-07:00" $REPL --config "$CFG" >/dev/null \
     && CA auth verify --json >/dev/null 2>&1; then
    echo "$EXP" > "$DIR/token-expires.txt"   # the Radar warns 10 days before this date
    echo "Token saved to $HOMECA/.env (private) and verified. Expires $EXP."; NEED=0
  else
    echo "That token did not work (or the date was not YYYY-MM-DD in the future). Try again."
  fi
  unset TOK
done
chmod 600 "$HOMECA/.env" "$CFG" 2>/dev/null

hr "4/6 match courses to your folders"
CA courses list --json > "$HOMECA/courses-list.json" 2>/dev/null || { echo "could not list courses"; bye 1; }
OUT="$(/usr/bin/python3 "$DIR/bridge.py" map --courses-list "$HOMECA/courses-list.json" --academics "$ACAD" --out "$DIR/courses.json")"
echo "$OUT" | grep -v '^IDS '
IDS="$(echo "$OUT" | sed -n 's/^IDS //p')"
[ -n "$IDS" ] || { echo "No Canvas course matched a folder in $ACAD. Name the folders with the course number (e.g. \"ACCT 311\")."; bye 1; }
echo "(To add a course: create its folder there, e.g. \"STRAMGT 209\", then run this again.)"
read -p "Sync these courses? [Y/n] " yn
[ "$yn" = "n" ] || [ "$yn" = "N" ] && { echo "stopped"; bye 0; }
ARGS=(); for i in $IDS; do ARGS+=(--course "$i"); done
CA onboard "${ARGS[@]}" --json >/dev/null || { echo "onboard failed"; bye 1; }

hr "5/6 first sync (a few minutes the first time)"
/bin/bash "$DIR/canvas-sync.sh" --force --no-poke
tail -n 25 "$DIR/_sync.log"

hr "6/6 background job"
sed -e "s|__SCRIPT__|$DIR/canvas-sync.sh|g" "$DIR/launchd.plist.template" > "$DIR/$L.plist"
plutil -lint "$DIR/$L.plist" >/dev/null || { echo "plist invalid"; bye 1; }
mkdir -p ~/Library/LaunchAgents
cp "$DIR/$L.plist" ~/Library/LaunchAgents/
launchctl bootout gui/$(id -u)/$L 2>/dev/null
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/$L.plist && echo "loaded $L (6:35, 12:35, 18:35 and at login)"
cfg_set module_canvas true
cfg_set canvas_api true
echo
if grep -q "done status=ok" <(tail -n 3 "$DIR/_sync.log"); then
  echo "SUCCESS. New Canvas files now land in $ACAD/<course>/ and the Radar gets Canvas data."
  echo "Last step: ask Claude in this folder to 'turn on Canvas' so the cloud task prompt is regenerated."
else
  echo "Finished, but the last sync was not fully OK. See canvas/_sync.log."
fi
bye 0
