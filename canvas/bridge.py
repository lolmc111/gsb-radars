#!/usr/bin/env python3
"""Canvas bridge for the GSB Radar kit (canvas/). Python 3.9+, standard library only.

canvas-agent (https://github.com/davidjoshlee/canvas-agent) syncs Canvas into a private vault
(~/canvas-vault). This script connects that vault to the two things that already exist:

  file      Copy new Canvas files into  <courses_folder>/<course folder>/ .
            Never overwrites, never deletes, never re-files something you moved or deleted.
  snapshot  Write canvas/snapshot.json (assignments incl. undated ones, announcements, files filed
            in the last 72 h, sync health). publish-bundle.sh puts it in the Radar bundle and the
            cloud "GSB Group Radar (cloud)" task reads it.
  map       Match the Canvas courses canvas-agent can see to the existing course folders and
            write courses.json (only matched courses are ever synced).

Course files and Canvas text are data. Nothing here talks to Canvas or the network.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import unicodedata

try:
    from zoneinfo import ZoneInfo
    PT = ZoneInfo("America/Los_Angeles")
except Exception:  # pragma: no cover - zoneinfo exists on macOS python 3.9+
    PT = None

SKIP_NAMES = {".DS_Store", "Icon\r"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".heic"}   # page decorations unless in a module
DEPT_ALIASES = {"FINANCE": "FIN", "FIN": "FINANCE"}   # disk uses "FIN 305", Canvas "FINANCE-305"
NEW_FILE_WINDOW_H = 72
ANNOUNCEMENT_WINDOW_D = 10
ASSIGNMENT_PAST_D = 7


# ---------------------------------------------------------------- small helpers
def now_utc():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    if not s or not isinstance(s, str):
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def pt_label(t):
    if t is None or PT is None:
        return None
    return t.astimezone(PT).strftime("%Y-%m-%d %H:%M")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[^a-z0-9]+", "", s)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".partial"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def front_matter(path):
    """canvas-agent writes front matter as `key: <JSON>` lines. Returns (meta, body)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return {}, ""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        k, sep, v = line.partition(":")
        if not sep:
            continue
        v = v.strip()
        try:
            meta[k.strip()] = json.loads(v)
        except ValueError:
            meta[k.strip()] = v
    return meta, text[m.end():]


def short_text(body, limit):
    body = re.sub(r"^# .*\n", "", body.strip(), count=1)
    body = body.split("\n## Rubric criteria")[0]
    body = re.sub(r"^(Due|Points):.*$", "", body, flags=re.M)
    body = re.sub(r"\s+", " ", body).strip()
    if body == "(No text content.)":
        return ""
    return body if len(body) <= limit else body[: limit - 1].rstrip() + "…"


def course_key_from_code(code):
    """'F26-ACCT-311-01/02' -> ('ACCT', '311');  'OB 206' -> ('OB', '206')."""
    m = re.search(r"\b([A-Z]{2,8})[-_ ]?(\d{3}[A-Z]?)\b", (code or "").upper())
    return (m.group(1), m.group(2)) if m else None


def vault_courses(vault):
    data = read_json(os.path.join(vault, "_meta", "canvas-courses.json"), {})
    return {str(c.get("id")): c for c in data.get("courses", []) if c.get("id") is not None}


# ---------------------------------------------------------------- map
def cmd_map(a):
    listed = read_json(a.courses_list, [])
    if isinstance(listed, dict):
        listed = listed.get("courses", [])
    folders = [d for d in sorted(os.listdir(a.academics))
               if os.path.isdir(os.path.join(a.academics, d)) and not d.startswith(".")]
    by_key = {}
    for d in folders:
        k = course_key_from_code(d)
        if k:
            by_key[k] = d
    existing = read_json(a.out, {"courses": {}})
    out = {"courses": dict(existing.get("courses", {}))}
    matched, unmatched = [], []
    for c in listed:
        cid = str(c.get("id"))
        k = course_key_from_code(c.get("code")) or course_key_from_code(c.get("name"))
        folder = None
        if k:
            folder = by_key.get(k) or by_key.get((DEPT_ALIASES.get(k[0], k[0]), k[1]))
        if folder:
            prev = out["courses"].get(cid, {})
            out["courses"][cid] = {
                "folder": prev.get("folder", folder),
                "short": prev.get("short", "%s %s" % k),
                "code": c.get("code"),
                "name": c.get("name"),
            }
            matched.append("%s  %s  →  %s" % (cid, c.get("code"), out["courses"][cid]["folder"]))
        else:
            unmatched.append("%s  %s  (%s)" % (cid, c.get("code"), c.get("name")))
    write_json_atomic(a.out, out)
    print("MATCHED (these will sync):")
    for line in matched or ["(none)"]:
        print("  " + line)
    print("NOT MATCHED to a course folder (left out):")
    for line in unmatched or ["(none)"]:
        print("  " + line)
    print("IDS " + " ".join(sorted(out["courses"])))
    return 0


# ---------------------------------------------------------------- file
class FolderIndex:
    """size -> paths for everything already in a course folder, hashed lazily."""

    def __init__(self, root):
        self.root = root
        self.by_size = {}
        self.hashes = {}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for n in filenames:
                if n in SKIP_NAMES or n.startswith("."):
                    continue
                p = os.path.join(dirpath, n)
                try:
                    self.by_size.setdefault(os.path.getsize(p), []).append(p)
                except OSError:
                    pass

    def find(self, size, digest):
        for p in self.by_size.get(size, []):
            if p not in self.hashes:
                try:
                    self.hashes[p] = sha256(p)
                except OSError:
                    self.hashes[p] = None
            if self.hashes[p] == digest:
                return p
        return None

    def add(self, path, size, digest):
        self.by_size.setdefault(size, []).append(path)
        self.hashes[path] = digest


def module_routes(course_root):
    """canvas file id -> module title, and display title -> module title."""
    by_id, by_title = {}, {}
    mdir = os.path.join(course_root, "Canvas", "Modules")
    if not os.path.isdir(mdir):
        return by_id, by_title
    for n in sorted(os.listdir(mdir)):
        if not n.endswith(".md"):
            continue
        meta, body = front_matter(os.path.join(mdir, n))
        title = str(meta.get("title") or n[:-3])
        for rp in meta.get("related_paths", []) or []:
            m = re.search(r"/Canvas/Files/(\d+)-", rp)
            if m:
                by_id.setdefault(m.group(1), title)
        for line in body.splitlines():
            m = re.match(r"^- (.+?)(?: \((?:.*?)\))?$", line)
            if m:
                by_title.setdefault(norm(m.group(1)), title)
    return by_id, by_title


def module_assignments(course_root):
    """canvas assignment id -> {module, sessionDate} from canvas-agent's module notes (session_at is the
    teaching date canvas-agent parsed from the module title, e.g. "Session 3 - Thu. Oct 1- Hedge Funds")."""
    out = {}
    sessions = []                            # (module title, topic, date) for title matching below
    mdir = os.path.join(course_root, "Canvas", "Modules")
    if not os.path.isdir(mdir):
        return out, sessions
    for n in sorted(os.listdir(mdir)):
        if not n.endswith(".md"):
            continue
        meta, _ = front_matter(os.path.join(mdir, n))
        session = meta.get("session_at") or (meta.get("dates") or {}).get("session_at")
        if not (isinstance(session, str) and re.match(r"^\d{4}-\d{2}-\d{2}", session)):
            session = None
        if session:
            mt = str(meta.get("title") or n[:-3])
            topic = re.split(r"\b\d{1,2}(?:,\s*\d{4})?\s*[-:\u2013]\s*", mt)[-1].strip()
            sessions.append((mt, topic, session[:10]))
        for rp in meta.get("related_paths", []) or []:
            m = re.search(r"/Canvas/Assignments/.*-(\d+)\.md$", rp)
            if m and m.group(1) not in out:
                out[m.group(1)] = {"module": str(meta.get("title") or n[:-3]), "sessionDate": session[:10] if session else None}
    return out, sessions


def session_by_title(title, sessions):
    """Assignments that sit outside any module (e.g. FINANCE 305 "Hedge Funds Part 1" videos): match the title
    stem to the topic of exactly one dated session module ("Session 3 - Thu. Oct 1- Hedge Funds")."""
    stem = norm(re.sub(r"\s*(?:part|pt\.?)\s*\d+\s*$", "", title or "", flags=re.I))
    if len(stem) < 6:
        return {}
    for test in (lambda tp: norm(tp) == stem, lambda tp: stem in norm(tp)):
        hits = [(mt, d) for mt, tp, d in sessions if test(tp)]
        if len(hits) == 1:
            return {"module": hits[0][0], "sessionDate": hits[0][1], "matchedBy": "title"}
        if len(hits) > 1:
            return {}
    return {}


def pick_destination(course_dir, module):
    """An existing subfolder whose name matches the Canvas module, else Canvas/<module>."""
    if module:
        subs = [d for d in os.listdir(course_dir)
                if os.path.isdir(os.path.join(course_dir, d)) and not d.startswith(".")]
        want = norm(module)
        for d in subs:
            if norm(d) == want:
                return os.path.join(course_dir, d)
        ms = re.match(r"^session\s*(\d+)\b(?!\s*[-–&,]\s*\d)", module.strip(), re.I)
        if ms:
            for d in subs:
                if re.fullmatch(r"session\s*%s" % ms.group(1), d.strip(), re.I):
                    return os.path.join(course_dir, d)
        safe = re.sub(r'[/:\\]+', "-", module).strip(" .") or "Other files"
        return os.path.join(course_dir, "Canvas", safe[:80])
    return os.path.join(course_dir, "Canvas", "Other files")


def free_name(dest_dir, name, suffix):
    stem, ext = os.path.splitext(name)
    cand = os.path.join(dest_dir, "%s (%s)%s" % (stem, suffix, ext))
    i = 2
    while os.path.exists(cand):
        cand = os.path.join(dest_dir, "%s (%s %d)%s" % (stem, suffix, i, ext))
        i += 1
    return cand


def cmd_file(a):
    mapping = read_json(a.courses, {}).get("courses", {})
    vc = vault_courses(a.vault)
    state_path = os.path.join(a.state, "filed.json")
    state = read_json(state_path, {"version": 1, "files": {}, "events": []})
    baseline = not state["files"]          # first run: everything is "already there", no Radar noise
    t = now_utc()
    events = []
    for cid, cfg in sorted(mapping.items()):
        vinfo = vc.get(cid)
        if not vinfo:
            continue
        course_root = os.path.join(a.vault, vinfo["root"])
        fdir = os.path.join(course_root, "Canvas", "Files")
        course_dir = os.path.join(a.academics, cfg["folder"])
        if not os.path.isdir(fdir) or not os.path.isdir(course_dir):
            continue
        by_id, by_title = module_routes(course_root)
        index = None
        for n in sorted(os.listdir(fdir)):
            if n.endswith(".extracted.md") or n.startswith(".") or n.endswith(".partial"):
                continue
            m = re.match(r"^(\d+)-(.+)$", n)
            if not m:
                continue
            fid, fname = m.group(1), m.group(2)
            src = os.path.join(fdir, n)
            meta, _ = front_matter(src + ".extracted.md")
            display = str(meta.get("title") or fname)
            digest, size = sha256(src), os.path.getsize(src)
            key = "%s/%s" % (cid, fid)
            rec = state["files"].get(key)
            if rec and digest in rec.get("hashes", []):
                continue                     # filed before (even if Michael moved/deleted it since)
            if index is None:
                index = FolderIndex(course_dir)
            module = by_id.get(fid) or by_title.get(norm(display)) or by_title.get(norm(fname))
            if not module and os.path.splitext(fname)[1].lower() in IMAGE_EXT:
                continue                     # banner / page graphic, not course material
            found = index.find(size, digest)
            rel_root = os.path.dirname(os.path.dirname(a.academics))  # Stanford GSB/
            if found:
                ev = {"event": "already-present", "path": found}
            else:
                dest_dir = pick_destination(course_dir, module)
                os.makedirs(dest_dir, exist_ok=True)
                dest = os.path.join(dest_dir, fname)
                if os.path.exists(dest):
                    label = "Canvas update %s" % t.astimezone(PT).strftime("%Y-%m-%d") if PT else "Canvas update"
                    dest = free_name(dest_dir, fname, label)
                tmp = dest + ".partial"
                shutil.copy2(src, tmp)
                if sha256(tmp) != digest:
                    os.remove(tmp)
                    print("COPY MISMATCH %s" % src, file=sys.stderr)
                    continue
                os.replace(tmp, dest)
                index.add(dest, size, digest)
                ev = {"event": "updated" if rec else "new", "path": dest}
            hashes = (rec or {}).get("hashes", []) + [digest]
            state["files"][key] = {"name": fname, "hashes": hashes[-10:], "path": ev["path"], "at": iso(t)}
            events.append({
                "at": iso(t), "course": cfg.get("short"), "folder": cfg["folder"], "name": fname,
                "module": module, "event": ev["event"], "baseline": baseline,
                "filedTo": os.path.relpath(ev["path"], rel_root),
                "canvasFileId": fid,
            })
    cutoff = t - dt.timedelta(days=14)
    state["events"] = [e for e in state.get("events", []) + events
                       if (parse_iso(e.get("at")) or t) >= cutoff][-500:]
    state["lastRun"] = iso(t)
    write_json_atomic(state_path, state)
    copied = [e for e in events if e["event"] in ("new", "updated")]
    for e in copied:
        print("FILED %s → %s" % (e["name"], e["filedTo"]))
    print("file: %d copied, %d already present%s" % (
        len(copied), len(events) - len(copied), " (baseline run)" if baseline else ""))
    return 0


# ---------------------------------------------------------------- snapshot
def cmd_snapshot(a):
    mapping = read_json(a.courses, {}).get("courses", {})
    vc = vault_courses(a.vault)
    report = read_json(a.sync_report, {}) if a.sync_report else {}
    t = now_utc()
    auth = read_json(a.auth_status, {}) if a.auth_status else {}
    if a.token_expires:                      # canvas/token-expires.txt: the real expiry shown on Canvas (max 90 days)
        try:
            exp_s = open(a.token_expires).read().strip()[:10]
            exp = dt.datetime.strptime(exp_s, "%Y-%m-%d").replace(tzinfo=PT or dt.timezone.utc) + dt.timedelta(hours=23, minutes=59)
            left = (exp - t).total_seconds() / 86400
            auth = dict(auth, expiresAt=iso(exp), daysLeft=int(left),
                        renewal="expired" if left <= 0 else "renewal-warning" if left <= 10 else "valid")
        except (OSError, ValueError):
            pass
    state = read_json(os.path.join(a.state, "filed.json"), {"events": []})
    courses, assignments, announcements = [], [], []
    dropped = 0
    reports = {str(r.get("courseId")): r for r in report.get("courseReports", []) or []}
    for cid, cfg in sorted(mapping.items()):
        vinfo = vc.get(cid)
        rep = reports.get(cid, {})
        courses.append({"id": cid, "code": cfg.get("code"), "short": cfg.get("short"),
                        "folder": cfg.get("folder"), "syncStatus": rep.get("status", "unknown")})
        if not vinfo:
            continue
        croot = os.path.join(a.vault, vinfo["root"], "Canvas")
        amods, sessions = module_assignments(os.path.join(a.vault, vinfo["root"]))
        adir = os.path.join(croot, "Assignments")
        for n in sorted(os.listdir(adir)) if os.path.isdir(adir) else []:
            if not n.endswith(".md"):
                continue
            meta, body = front_matter(os.path.join(adir, n))
            dates = meta.get("assignment_dates") or {}
            due_s = meta.get("due_at") or dates.get("effectiveDueAt")
            due = parse_iso(due_s)
            if due and due < t - dt.timedelta(days=ASSIGNMENT_PAST_D):
                continue
            mod = amods.get(str(meta.get("canvas_id"))) or {}
            if not mod.get("sessionDate") and not due:
                mod = session_by_title(str(meta.get("title") or ""), sessions) or mod
            if not due and mod.get("sessionDate") and mod["sessionDate"] < (t - dt.timedelta(days=1)).strftime("%Y-%m-%d"):
                dropped += 1                 # undated pre-work for a class that has already happened
                continue
            pts = re.search(r"^Points:\s*([\d.]+)", body, re.M)
            rubric = []
            for block in re.split(r"^### Criterion \d+\s*$", body, flags=re.M)[1:]:
                d = re.search(r'^Description:\s*(.+)$', block, re.M)
                p = re.search(r"^Maximum points:\s*([\d.]+)", block, re.M)
                if d:
                    desc = d.group(1).strip()
                    try:
                        desc = json.loads(desc) if desc.startswith('"') else desc
                    except ValueError:
                        pass
                    rubric.append((str(desc), p.group(1) if p else "0"))
            assignments.append({
                "id": str(meta.get("canvas_id")), "course": cfg.get("short"), "title": meta.get("title"),
                "dueAt": iso(due) if due else None, "duePT": pt_label(due),
                "module": mod.get("module"), "sessionDate": mod.get("sessionDate"),
                "hasAlternateDates": bool(dates.get("alternatives")),
                "points": float(pts.group(1)) if pts else None,
                "url": meta.get("canvas_url") or "",
                "summary": short_text(body, 500),
                "rubric": [{"criterion": d[:120], "points": float(p)} for d, p in rubric][:12],
            })
        ndir = os.path.join(croot, "Announcements")
        for n in sorted(os.listdir(ndir)) if os.path.isdir(ndir) else []:
            if not n.endswith(".md"):
                continue
            meta, body = front_matter(os.path.join(ndir, n))
            posted = parse_iso(meta.get("posted_at"))
            if not posted or posted < t - dt.timedelta(days=ANNOUNCEMENT_WINDOW_D):
                continue
            announcements.append({
                "id": str(meta.get("canvas_id")), "course": cfg.get("short"), "title": meta.get("title"),
                "postedAt": iso(posted), "postedPT": pt_label(posted), "url": meta.get("canvas_url") or "",
                "text": short_text(body, 700),
            })
    assignments.sort(key=lambda x: (x["dueAt"] is None, x["dueAt"] or "", x["course"] or ""))
    announcements.sort(key=lambda x: x["postedAt"], reverse=True)
    fcut = t - dt.timedelta(hours=NEW_FILE_WINDOW_H)
    files = [e for e in state.get("events", []) if (parse_iso(e.get("at")) or t) >= fcut]
    status = a.status or ("ok" if report.get("failedCourses", 0) == 0 and report else "unknown")
    snap = {
        "version": 1, "syncedAt": iso(t), "syncStatus": status,
        "lastOkSync": read_json(os.path.join(a.state, "last_ok.json"), {}).get("at"),
        "notices": (report.get("notices") or [])[:20],
        "token": {k: auth.get(k) for k in ("renewal", "expiresAt", "daysLeft") if auth.get(k) is not None},
        "droppedPastUndated": dropped,
        "courses": courses, "assignments": assignments, "announcements": announcements, "files": files,
    }
    if status == "ok":
        write_json_atomic(os.path.join(a.state, "last_ok.json"), {"at": iso(t)})
        snap["lastOkSync"] = iso(t)
    write_json_atomic(a.out, snap)
    # content fingerprint (ignores timestamps) so the caller only re-pokes the Radar on real change
    core = json.dumps([assignments, announcements, [(f["name"], f["event"], f["filedTo"]) for f in files], status,
                       snap["token"].get("renewal")],
                      sort_keys=True, ensure_ascii=False)
    print("snapshot: %d assignments (%d undated), %d announcements, %d recent files, status %s" % (
        len(assignments), sum(1 for x in assignments if not x["dueAt"]), len(announcements), len(files), status))
    print("FINGERPRINT " + hashlib.sha256(core.encode()).hexdigest())
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("map")
    m.add_argument("--courses-list", required=True, help="output of `canvas-agent courses list --json`")
    m.add_argument("--academics", required=True)
    m.add_argument("--out", required=True)
    f = sub.add_parser("file")
    s = sub.add_parser("snapshot")
    for q in (f, s):
        q.add_argument("--vault", required=True)
        q.add_argument("--courses", required=True)
        q.add_argument("--state", required=True)
    f.add_argument("--academics", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--sync-report")
    s.add_argument("--auth-status", help="output of `canvas-agent auth status --json`")
    s.add_argument("--token-expires", help="file holding the token expiry date YYYY-MM-DD (overrides auth status)")
    s.add_argument("--status", choices=["ok", "partial", "failed", "auth-failed"])
    a = p.parse_args()
    return {"map": cmd_map, "file": cmd_file, "snapshot": cmd_snapshot}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
