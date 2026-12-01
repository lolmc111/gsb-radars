# Known issues and limits — kit 1.2.0 (2026-12-01)

Add to this file as pilots surface things. Newest first.

## 1.2.0 (2026-12-01)
- Changed: the cloud task now runs **every hour at :05 from 6:05 to 23:05** (was 7:05 / 13:05 / 19:05). Runs that find the same bundle as last time stop in step 0 within seconds, so the extra runs cost little. Page lag after opening the Mac: usually under an hour.
- **Upgrading from 1.1.x:** run `update.command`, then ask Claude "update my radar task": it sets `run_times` in `me/me.yaml` to the hourly default, it changes the scheduled task's schedule to `5 6-23 * * *` in your timezone and pastes the regenerated `me/task-prompt.md`. If you'd rather click: open the task in the Claude app, set the schedule to hourly 6:05–23:05, and paste the new prompt.
- Instant refresh (`module_poke`) is **not available**: since late November 2026, a headless `claude -p` session refuses to fire a cloud scheduled task ("running a cloud scheduled task needs your approval"), and `--allowedTools` does not lift it. `poke-digest.sh` stays in the kit but is off by default, logs `POKE FAILED` without a notification, and `doctor.command` no longer treats that as a failure. Set `module_poke: false` if you had it on.

## 1.1.0 (2026-11-11)
- Fixed: Google Drive for desktop could silently move an overwritten bundle to "Lost and Found" (the Mac log still said BUNDLE OK, the page stopped updating). The bundle is now written as a new file and the old one deleted first.
- New: Canvas API module (`canvas/`). Optional; the calendar-feed path still works and the two can be combined.
- New: the cloud prompt starts with a SHELL RULE (file content is written with the Write/Edit tools, never through Bash). Without it a run could stall on an approval prompt nobody is there to answer.
- Canvas module limits: token expires after at most 90 days (the page warns 10 days before); needs Node 22+; files over 50 MB are skipped; only courses with a folder are synced. Tested on one Mac.

## Not yet verified on a second Mac
- The whole kit was derived from one working installation. `setup.command` has not yet been run end-to-end on a fresh Mac; the first pilot install is the test. Expect small snags around Homebrew's first install (password prompt, PATH) and the Full Disk Access dialog.
- `wacrawl` CLI flags used by the export (`--db`, `--sync never`, `--json`, `messages --chat --after --asc --limit`, `chats --limit`) match the version the original install used. If a newer wacrawl renames one, `export.sh` logs it in `raw/<date>/_export.log` and `doctor.command` shows SYNC FAILED.

## Progress page (setup)
- `setup.command` serves a progress page on 127.0.0.1:47821 with python3's http.server. If that port is busy or python3 is missing the page simply does not open; setup continues in the Terminal unaffected.

## By design
- **Mac must be awake.** Nothing runs while it sleeps; the export reaches back to the last delivered run (up to 7 days) so nothing is lost, but the page is only as fresh as the last wake.
- **One Google account across Drive for desktop, the Claude Google Drive connector, and (if used) the Canvas calendar subscription and Gmail label.** Mixing accounts is the #1 way to get "bundle not found".
- **No DMs, no media.** Images and documents are resized/copied locally into `raw/<date>/media/` for your own use but never leave the Mac.
- **The cloud task's learned rules don't write back to the Mac.** They live in each edition's `meta.notes`; your Claude copies the ones you keep into `me/prefs.md` on request.
- **Suggestions typed on the page** are only read by the next cloud build; they don't edit `me/prefs.md` by themselves.
- **Checkmarks need the claude.ai page.** A downloaded copy of the HTML shows the content but can't save check-offs or votes.
- **Google Workspace forwarding quirk.** `deliveredto:you@stanford.edu` often does *not* match forwarded Stanford mail; a Gmail filter on the label is the reliable path, and the fallback search in the task prompt uses `to:` — which can miss mail sent via lists. If email items look thin, ask Claude to check the filter.

## Cloud-side
- First run creates the artifact; if the account's Claude lacks the `db`/`user` capabilities for artifacts, the page still publishes but check-offs won't persist (the page shows a yellow note).
- The scheduled task runs on the user's own Claude usage. Hourly checks are cheap (most stop in step 0), but each real rebuild is a full run; a light plan will notice several a day. Narrow the hours (e.g. `5 8-22 * * *`) if needed.

## Harmless noise
- `wacrawl sync` prints a warning about an existing default archive on some machines; the kit uses its own throwaway archive at `~/.wacrawl/gsb-radar.db` and never touches `~/.wacrawl/wacrawl.db`.
- `doctor.command`'s "online-only placeholder" check is a heuristic; if the bundle is small and fresh, ignore it.
