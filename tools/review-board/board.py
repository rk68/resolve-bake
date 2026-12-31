"""Rushes: a small dashboard for reviewing many versions of many videos, on this computer only.

    python board.py config.json
    python board.py config.json --wait      waits until you press "Send all notes", prints them and stops

It reads a folder of previews, a checklist and a progress file, and writes nothing but its own data folder:
picks.json (stars, notes, what you have seen, what can go), drops.json (planned versions you don't want) and the poster pictures. Standard library only; ffmpeg makes the posters.
"""
import datetime
import hashlib
import http.server
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "title": "Rushes",
    "port": 8790,
    "previews": "previews",
    "older": None,  # a second folder with previews, for versions you moved out of the way; they are shown all the same
    "checklist": "checklist.md",
    "progress": "progress.json",
    "songs": None,  # a JSON file, reel -> {start of a version name: song}; the page of a reel is then grouped by song
    "data": "board-data",
    # what a preview is called; needs the groups reel, version and name
    "pattern": r"r(?P<reel>\d+) (?P<version>[A-Z]\d*[a-z]?) - (?P<name>.+)\.mp4$",
    "ticks": [["posted", "Posted"]],  # check boxes in the list of favourites
    "full_quality": None,  # folder with exports called "<preview name> - full quality.mp4"
    "drive_db": None,  # Google Drive for desktop: its metadata_sqlite_db, only ever read
    "poster_command": [],  # put in front of ffmpeg, e.g. ["resolve-bake", "guard", "--"]
}
FULL = " - full quality.mp4"
CSP = ("default-src 'none'; img-src 'self' data:; media-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; "
       "script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def read_config(path):
    """Paths in the file are relative to the file."""
    path = Path(path).resolve()
    given = json.loads(path.read_text())
    unknown = set(given) - set(DEFAULTS)
    if unknown:
        raise ValueError("unknown settings: " + ", ".join(sorted(unknown)))
    c = {**DEFAULTS, **given}
    for k in ("previews", "older", "checklist", "progress", "songs", "data", "full_quality", "drive_db"):
        if c[k]:
            c[k] = path.parent / Path(c[k]).expanduser()
    return c


def write_json(path, value):
    """Whole or not at all."""
    part = path.with_name(path.name + ".new")
    with open(part, "w") as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def moment(x):
    """Seconds into the video, or None for the whole video."""
    if x is None:
        return None
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise TypeError(x)
    return round(min(max(x, 0), 36000), 3)


# ---------- picks: stars and notes ----------

class Picks:
    """One JSON file, preview name -> {star, notes, note, seen, hidden, trash, ...}. Entries are only added to, never dropped or reordered.

    notes: what was added, oldest first; "sent" is when it went out. note: the draft that is still in the text field.
    "at" and note_at: the frame a note is about, in seconds. trash: marked for deletion, which is all this does; no file is ever deleted here."""

    def __init__(self, path, ticks=()):
        self.path, self.lock = Path(path), threading.Lock()
        self.flags = {"star", "seen", "hidden", "trash", *ticks}

    def read(self):
        """A missing file means no picks yet. A damaged one raises, so that it is never replaced by an empty one."""
        try:
            text = self.path.read_text()
        except FileNotFoundError:
            return {}
        picks = json.loads(text)
        if not isinstance(picks, dict):
            raise ValueError("not a picks file")
        return picks

    def change(self, name, new, now=None):
        now = time.time() if now is None else now
        change = {k: bool(v) for k, v in new.items() if k in self.flags}
        if "note" in new:
            change["note"] = str(new["note"])[:10000]
        if "note_at" in new:
            change["note_at"] = moment(new["note_at"])
        add = None
        if new.get("add") is not None:
            add = {"id": str(new["add"]["id"])[:40], "t": now, "text": str(new["add"]["text"]).strip()[:10000], "at": moment(new["add"].get("at"))}
            if not add["text"]:
                raise KeyError("empty note")
        with self.lock:
            picks = self.read()
            entry = picks[name] = with_notes(picks.get(name, {"star": False, "note": ""}))
            entry.update(change)
            if add:
                if all(x["id"] != add["id"] for x in entry["notes"]):  # sent twice because the first answer got lost
                    entry["notes"].append(add)
                entry["note"], entry["note_at"] = "", None
            for x in [x for x in entry["notes"] if x["id"] == new.get("back") and not x.get("sent")]:  # back into the text field
                entry["notes"].remove(x)
                entry["note"] = "\n".join(t for t in (entry["note"].rstrip(), x["text"]) if t)
                entry["note_at"] = x.get("at")
            if "seen" in change:
                entry["seen_at"] = now
            if "trash" in change:
                entry["trash_at"] = now
            if add or set(change) - {"seen", "note", "note_at", "hidden", "trash"}:
                entry["time"] = now
            self.write(picks)
        return entry

    def send(self, now=None):
        """Everything that waits goes out together. Returns how many notes that were."""
        now, sent = time.time() if now is None else now, 0
        with self.lock:
            picks = self.read()
            for name in picks:
                picks[name] = with_notes(picks[name])
                for x in picks[name]["notes"]:
                    if not x.get("sent"):
                        x["sent"] = now
                        sent += 1
            if sent:
                self.write(picks)
        return sent

    def write(self, picks):
        write_json(self.path, picks)


def with_notes(entry):
    """A copy with a list of notes. From before there was one, a note counts as sent."""
    entry = dict(entry)
    if isinstance(entry.get("notes"), list):
        entry["notes"] = list(entry["notes"])
    else:
        text, t = str(entry.get("note") or "").strip(), entry.get("time") or 1
        entry["notes"], entry["note"] = [{"id": "first", "t": t, "text": text, "sent": t}] if text else [], ""
    return entry


class Drops:
    """Versions on the checklist that shall not be made: "2 B" -> {name, t}."""

    def __init__(self, path):
        self.path, self.lock = Path(path), threading.Lock()

    def read(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}

    def change(self, key, name, on, now=None):
        if not re.fullmatch(r"\d+ [A-Z]\d*[a-z]?( [A-Z]\d*[a-z]?)*", key):
            raise KeyError(key)
        with self.lock:
            drops = self.read()
            drops.pop(key, None)
            if on:
                drops[key] = {"name": str(name)[:300], "t": time.time() if now is None else now}
            write_json(self.path, drops)
        return drops


def news(picks, drops=None):
    """Key -> line to print, for every note that was sent, every star, every mark for deletion and every version that shall not be made."""
    out = {}
    for name, entry in picks.items():
        for x in with_notes(entry)["notes"]:
            if x.get("sent"):
                out[f"{name}|{x['id']}|{x['t']}"] = f"NOTE | {name} | " + (f"[at {x['at']:.2f} s] " if x.get("at") is not None else "") + x["text"]
        if entry.get("star"):
            out[f"{name}|star"] = f"STAR | {name}"
        if entry.get("trash"):
            out[f"{name}|trash|{entry.get('trash_at')}"] = f"DELETE? | {name}"
    for key, x in (drops or {}).items():
        out[f"{key}|drop|{x['t']}"] = f"DON'T MAKE | {key} | {x['name']}"
    return out


def wait_for_notes(picks, seen_file, every=5, calm=8, drops=None, calm_marks=60):
    """Returns what is new, once a note has been sent and nothing has changed for some seconds. Marks (to delete, not to make) need a longer calm, as
    they come in rows. Stars alone don't end the wait, they come along with the next notes. The first time, everything that is already there counts as known."""
    try:
        seen = set(json.loads(seen_file.read_text()))
    except FileNotFoundError:
        seen = set(news(picks.read(), drops and drops.read()))
        seen_file.write_text(json.dumps(sorted(seen)))
    last, since = None, 0
    while True:
        try:
            now = {k: v for k, v in news(picks.read(), drops and drops.read()).items() if k not in seen}
        except (OSError, ValueError):
            now = {}  # damaged or not readable for a moment: look again
        if set(now) != last:
            last, since = set(now), time.monotonic()
        quiet = time.monotonic() - since
        if any(v.startswith("NOTE") and quiet >= calm or v.startswith(("DELETE?", "DON'T MAKE")) and quiet >= calm_marks for v in now.values()):
            seen_file.write_text(json.dumps(sorted(seen | set(now))))
            return [now[k] for k in sorted(now)]
        time.sleep(every)


# ---------- checklist ----------

def read_checklist(text):
    """Sections (## ...) with lines "- STATE: text", "- [ ] text" or "- text". Indented lines belong to the one above."""
    sections, cur, group = [], None, ""
    updated = re.search(r"^Updated ([^.\n]+)", text, re.M)
    for raw in text.splitlines():
        if raw.startswith("## "):
            cur, group = {"title": raw[3:].strip(), "lines": [], "feedback": ""}, ""
            sections.append(cur)
        elif cur is None or not raw.strip():
            continue
        elif re.match(r"\*\*.+\*\*$", raw):
            group = raw.strip("* ")
        elif raw.startswith("Feedback:"):
            cur["feedback"] = raw[9:].strip()
        elif re.match(r"\s+- ", raw) and cur["lines"]:
            cur["lines"][-1]["sub"].append(raw.strip()[2:])
        elif raw.startswith("- "):
            t, state, extra = raw[2:], "", ""
            if m := re.match(r"(DONE|NOW|NEXT|TO DO|Maybe)(?:, ([^:]+))?: (.*)", t):
                state, extra, t = m[1], m[2] or "", m[3]
            elif m := re.match(r"\[( |x)\] (.*)", t):
                state, t = "DONE" if m[1] == "x" else "TO DO", m[2]
            cur["lines"].append({"state": state, "extra": extra, "text": t, "group": group, "sub": []})
    return {"updated": updated[1] if updated else "", "sections": sections}


def reel_of(section):
    m = re.match(r"Reel (\d+)", section["title"])
    return int(m[1]) if m else None


def codes(text):
    """The versions a line starts with, and the rest: 'A2b and C3 (new end)' -> ['A2b', 'C3'], 'new end'."""
    c = r"[A-Z](?:\d+[a-z]?)?"
    m = re.match(rf'({c}(?:(?:, | and | & ){c})*)(?=$|[.:,]|\s*\(|\s+")', text)
    if not m:
        return [], text.strip()
    rest = text[m.end():].strip(" .:,")
    if q := re.match(r'"([^"]+)"|\(([^()]*)\)$', rest):
        rest = (q[1] or q[2] or "").strip()
    return re.findall(c, m[1]), rest


def changes(checklist):
    """(reel, version) -> what its DONE line says about it."""
    out = {}
    for s in checklist["sections"]:
        for line in s["lines"] if reel_of(s) else []:
            if line["state"] == "DONE":
                note = re.search(r"\((.*)\)", line["text"])
                for c in codes(line["text"])[0]:
                    out[reel_of(s), c] = ([note[1]] if note else []) + line["sub"]
    return out


def song(songs, reel, version):
    """The longest start of the version name that has a song wins, "*" is the rest."""
    s = songs.get(str(reel), {})
    return s.get(max((k for k in s if k != "*" and version.startswith(k)), key=len, default="*"))


# ---------- the four columns ----------

def version_lines(videos):
    """Which previews replace each other, oldest first: A, A2, A3 and also B2, B2b, B2c.

    If work on B2 went on after B3 was there (B2b is younger than B3), B2 and B3 are two lines."""
    letters, out = {}, []
    for v in videos:
        letter, number, suffix = re.match(r"([A-Z])(\d*)([a-z]?)$", v["v"]).groups()
        letters.setdefault((v["reel"], letter), {}).setdefault(int(number or 1), []).append((suffix, v["t"], v))
    for numbers in letters.values():
        line, order = [], sorted(numbers)
        for n, following in zip(order, order[1:] + [None]):
            line += [x[2] for x in sorted(numbers[n], key=lambda x: x[:2])]
            if following is None or max(x[1] for x in numbers[n]) > min(x[1] for x in numbers[following]):
                out.append(line)
                line = []
    return out


def columns(videos, checklist, now, drops=()):
    """Ready for review = finished, newest of its line, and no star, no note, not marked as seen and not hidden. What is marked for deletion counts as gone."""
    todo, doing, making = [], [], set()
    for s in checklist["sections"]:
        reel = reel_of(s)
        for line in s["lines"]:
            if line["state"] not in ("NOW", "NEXT", "TO DO"):
                continue
            versions, rest = codes(line["text"])
            card = {"reel": reel, "v": " ".join(versions), "name": rest or (line["sub"] or [""])[0],
                    "next": line["state"] == "NEXT", "full": "\n".join([line["text"], *line["sub"]])}
            if line["state"] == "NOW":
                doing.append(card)
                making |= {(reel, v) for v in versions}
            elif f"{reel} {card['v']}" not in drops:
                todo.append(card)
    todo.sort(key=lambda c: not c["next"])
    ready, reviewed, replaced = [], [], {}
    # a file that is still on the list as NOW, or was written to seconds ago, isn't finished
    finished = [v for v in videos if (v["reel"], v["v"]) not in making and now - v["t"] > 20 and not v["pick"].get("trash")]
    for line in version_lines(finished):
        for v in line:
            p, newest = v["pick"], v is line[-1]
            note, star = bool(with_notes(p)["notes"]), bool(p.get("star"))
            if not newest:
                replaced[v["file"]] = line[-1]["v"]
            if p.get("hidden"):
                continue
            if star or newest and (note or p.get("seen")):
                reviewed.append(((p.get("time") if note or star else p.get("seen_at")) or 0, v["file"]))
            elif newest:
                ready.append((v["t"], v["file"]))
    return {"todo": todo, "progress": doing, "ready": [f for _, f in sorted(ready, reverse=True)],
            "reviewed": [f for _, f in sorted(reviewed, reverse=True)], "replaced": replaced}


# ---------- progress and the time it will be done ----------

def clock(text):
    return datetime.datetime.fromisoformat(text).timestamp()


def progress(items, now):
    """Share of the estimated minutes that is done, and when the rest will be: [from, to], or None if that would be a guess.

    None when an entry is broken, the running item took over twice its estimate, or nothing started or ended for 90 minutes."""
    done, running, waiting, ok = [], [], [], True
    total = finished = videos = videos_done = 0
    for i in items:
        try:
            est, n = float(i["est"]), int(i.get("n", 1))
        except (KeyError, TypeError, ValueError):
            ok = False
            continue
        if not 0 < est < 1e5 or n < 0:
            ok = False
            continue
        total += est
        videos += n
        try:
            start = clock(i["start"]) if i.get("start") else None
            end = clock(i["end"]) if i.get("end") else None
        except (TypeError, ValueError):
            ok = False  # counts as open work, so the bar can't look full
            continue
        if end is not None:
            finished += est
            videos_done += n
            if start is None or end < start or end > now + 90:
                ok = False
            else:
                done.append((end, start, est))
        elif start is not None:
            running.append((start, est))
            ok = ok and start <= now + 90
        else:
            waiting.append(est)
    if not total:
        return None
    share = finished / total
    out = {"share": share if ok else min(share, .99), "done": videos_done, "total": videos, "finished": ok and not running and not waiting, "eta": None}
    if not ok or out["finished"]:
        return out
    pace, last = 1, sorted(done)[-5:]
    if len(last) > 1:  # real time of the last five against their estimates; when two ran at once, that time counts once
        real = until = 0
        for start, end in sorted((s, e) for e, s, _ in last):
            real += max(0, end - max(start, until))
            until = max(until, end)
        pace = min(3, max(.4, real / 60 / sum(est for *_, est in last)))
    moved = max([e for e, *_ in done] + [s for s, _ in running], default=0)
    if now - moved > 90 * 60 or any((now - s) / 60 > max(2 * est * max(pace, 1), est + 15) for s, est in running):
        return out
    rest = sum(max(5, est * pace - (now - s) / 60) for s, est in running) + pace * sum(waiting)
    zone, half = time.localtime(now).tm_gmtoff or 0, 1800
    early = math.floor((now + rest * 60 * .9 + zone) / half) * half - zone
    late = math.ceil((now + rest * 60 * 1.15 + zone) / half) * half - zone
    out["eta"] = [early, max(late, early + half)]
    return out


# ---------- files, posters, Drive ----------

class Board:
    def __init__(self, config):
        self.c = config
        self.posters = config["data"] / "posters"
        self.posters.mkdir(parents=True, exist_ok=True)
        self.picks = Picks(config["data"] / "picks.json", [k for k, _ in config["ticks"]])
        self.drops = Drops(config["data"] / "drops.json")
        self.sums_file = config["data"] / "md5.json"
        try:
            self.sums = json.loads(self.sums_file.read_text())
        except (OSError, ValueError):
            self.sums = {}
        self.drive = {"ok": False, "at": None, "previews": {}, "full": {}}

    def files(self):
        out, found = {}, []
        for folder in (self.c["older"], self.c["previews"]):
            try:
                found += [(folder, name) for name in os.listdir(folder)] if folder else []
            except OSError:
                pass
        for folder, name in found:
            m = re.search(self.c["pattern"], name)
            if not m or name.startswith(".") or not re.fullmatch(r"[A-Z]\d*[a-z]?", m["version"]):
                continue
            try:
                s = os.stat(folder / name)
            except OSError:
                continue
            key = hashlib.sha1(f"{name}|{s.st_size}|{int(s.st_mtime)}".encode()).hexdigest()[:12]
            out[key] = {"id": key, "file": name, "folder": str(folder), "reel": int(m["reel"]), "v": m["version"], "name": m["name"], "size": s.st_size, "t": s.st_mtime}
        return out

    def full(self):
        """Preview name -> its full-quality export."""
        folder = self.c["full_quality"]
        try:
            return {f[:-len(FULL)] + ".mp4": folder / f for f in os.listdir(folder) if f.endswith(FULL) and not f.startswith(".")} if folder else {}
        except OSError:
            return {}

    def md5(self, path):
        s = os.stat(path)
        key = f"{path.name}|{s.st_size}|{int(s.st_mtime)}"
        if key not in self.sums:
            h = hashlib.md5()
            with open(path, "rb") as f:
                while block := f.read(1 << 20):
                    h.update(block)
            self.sums[key] = h.hexdigest()
            self.sums_file.write_text(json.dumps(self.sums))
        return self.sums[key]

    def check_drive(self):
        """A file counts as backed up only if Drive's own records hold the same name, size and checksum."""
        db = sqlite3.connect("file:" + urllib.parse.quote(str(self.c["drive_db"])) + "?mode=ro", uri=True, timeout=5)
        db.text_factory = bytes
        known = {}
        try:
            for title, size, proto in db.execute("select local_title, file_size, proto from items where id not like 'local-%' and trashed=0 "
                                                 "and is_tombstone=0 and file_size>0 and local_title like '%.mp4'"):
                known.setdefault((title or b"").decode("utf8", "replace"), []).append((size, bytes(proto or b"")))
        finally:
            db.close()

        def there(path):
            size = os.path.getsize(path)
            return any(z == size and self.md5(path).encode() in proto for z, proto in known.get(path.name, []))
        self.drive = {"previews": {f["file"]: there(Path(f["folder"]) / f["file"]) for f in self.files().values()},
                      "full": {name: there(path) for name, path in self.full().items()}, "ok": True, "at": time.time()}

    def make_poster(self, key, path):
        """Three moments, keep the one with the most in it, so that a dark moment never becomes the picture."""
        made = []
        for i, at in enumerate(("1", "4", "8")):
            tmp = self.posters / f"{key}.{i}.tmp.jpg"
            subprocess.run([*self.c["poster_command"], "ffmpeg", "-v", "error", "-y", "-threads", "1", "-ss", at, "-i", str(path),
                            "-frames:v", "1", "-threads", "1", "-vf", "scale=560:-2", str(tmp)], timeout=120, capture_output=True, stdin=subprocess.DEVNULL)
            if tmp.exists():
                made.append(tmp)
        made.sort(key=os.path.getsize)
        if made:
            os.replace(made.pop(), self.posters / f"{key}.jpg")
        for tmp in made:
            tmp.unlink()

    def songs(self):
        try:
            return json.loads(self.c["songs"].read_text()) if self.c["songs"] else {}
        except (OSError, ValueError):
            return {}

    def exports(self, picks, now):
        """How many favourites have their full-quality file, and how many of those are in Drive. None without such a folder, before the first
        file, and a day after the last one."""
        stars, full = [name for name, p in picks.items() if p.get("star")], self.full()
        times = []
        for name in stars:
            try:
                times.append(os.path.getmtime(full[name]))
            except (KeyError, OSError):
                pass
        drive = sum(bool(self.drive["full"].get(name)) for name in stars) if self.drive["ok"] else None
        if not times or len(times) == len(stars) and drive in (None, len(stars)) and now - max(times) > 86400:
            return None
        return {"total": len(stars), "done": len(times), "drive": drive, "now": None, "waiting": False, "eta": None}

    def background(self):
        tried = set()
        while True:
            if self.c["drive_db"]:
                try:
                    self.check_drive()
                except Exception as e:
                    self.drive["ok"] = False
                    print("Drive check failed:", e, flush=True)
            for key, f in self.files().items():
                if key not in tried and shutil.which("ffmpeg") and time.time() - f["t"] > 20 and not (self.posters / f"{key}.jpg").exists():
                    tried.add(key)
                    try:
                        self.make_poster(key, Path(f["folder"]) / f["file"])
                    except Exception as e:
                        print("no poster for", f["file"], e, flush=True)
            time.sleep(60)

    def data(self):
        now, bad = time.time(), False
        try:
            picks = self.picks.read()
        except (OSError, ValueError):
            picks, bad = {}, True
        try:
            checklist = read_checklist(self.c["checklist"].read_text())
        except OSError:
            checklist = {"updated": "", "sections": []}
        try:
            plan = progress(json.loads(self.c["progress"].read_text())["items"], now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            plan = None
        try:
            drops = self.drops.read()
        except (OSError, ValueError):
            drops, bad = {}, True
        said, full, d, songs = changes(checklist), self.full(), self.drive, self.songs()
        videos = [{**f, "full": f["file"] in full, "fulldrive": d["full"].get(f["file"], False) if d["ok"] else None,
                   "drive": d["previews"].get(f["file"]) if d["ok"] else None, "poster": (self.posters / f"{k}.jpg").exists(),
                   "pick": with_notes(picks.get(f["file"], {})), "changes": said.get((f["reel"], f["v"]), []), "song": song(songs, f["reel"], f["v"])} for k, f in self.files().items()]
        videos.sort(key=lambda v: (v["reel"], v["v"]))
        app = {"title": self.c["title"], "drive": bool(self.c["drive_db"]), "missing": "The folder with the previews can't be found.",
               "ticks": self.c["ticks"], "figures": [], "tables": []}
        return {"app": app, "videos": videos, "checklist": checklist, "board": columns(videos, checklist, now, drops),
                "drops": [{"key": k, **x} for k, x in drops.items()], "plan": plan, "exports": self.exports(picks, now), "picks_bad": bad,
                "drive_at": d["at"], "drive_ok": d["ok"], "found": os.path.isdir(self.c["previews"]), "now": now}


# ---------- the server: this computer only ----------

def handler(board, port):
    hosts = (f"127.0.0.1:{port}", f"localhost:{port}")

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def answer(self, body, kind="text/plain", code=200):
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Content-Security-Policy": CSP}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host", "") not in hosts:  # another website that points its name at this computer
                return self.answer(b"no", code=403)
            path = urllib.parse.urlparse(self.path).path
            if path == "/":
                return self.answer((HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/data":
                return self.answer(json.dumps(board.data()).encode(), "application/json")
            if m := re.fullmatch(r"/poster/([0-9a-f]{12})", path):
                try:
                    return self.answer((board.posters / f"{m[1]}.jpg").read_bytes(), "image/jpeg")
                except OSError:
                    pass
            m = re.fullmatch(r"/video/([0-9a-f]{12})", path)
            f = board.files().get(m[1]) if m else None
            return self.video(f) if f else self.answer(b"not found", code=404)

        def video(self, f):
            size = f["size"]
            first, last = 0, size - 1
            r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            r = r if r and (r[1] or r[2]) else None
            if r:
                first, last = (int(r[1]), min(int(r[2] or size - 1), size - 1)) if r[1] else (max(0, size - int(r[2])), size - 1)
            if first > last:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            self.send_response(206 if r else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(last - first + 1))
            if r:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.end_headers()
            try:
                with open(Path(f["folder"]) / f["file"], "rb") as h:
                    h.seek(first)
                    left = last - first + 1
                    while left > 0 and (block := h.read(min(left, 1 << 18))):
                        self.wfile.write(block)
                        left -= len(block)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if (self.headers.get("Host", "") not in hosts or self.headers.get("Origin", "") not in ["http://" + h for h in hosts]
                    or not 0 <= n <= 60000 or self.path not in ("/pick", "/send", "/drop")):
                self.close_connection = True
                return self.answer(b"no", code=403)
            body = self.rfile.read(n)
            try:
                if self.path == "/send":
                    done = {"sent": board.picks.send()}
                elif self.path == "/drop":
                    try:
                        new = json.loads(body)
                        key, name, on = str(new["key"]), new.get("name", ""), bool(new["on"])
                    except (ValueError, KeyError, TypeError, AttributeError):
                        return self.answer(b"bad", code=400)
                    done = {"drops": board.drops.change(key, name, on)}
                else:
                    try:
                        new = json.loads(body)
                        name = board.files()[new["id"]]["file"]
                    except (ValueError, KeyError, TypeError):
                        return self.answer(b"bad", code=400)
                    done = {"pick": board.picks.change(name, new)}
            except (KeyError, TypeError):
                return self.answer(b"bad", code=400)
            except (OSError, ValueError):
                return self.answer(b"the picks file can't be read or written", code=500)
            return self.answer(json.dumps(done).encode(), "application/json")

    return Handler


def main():
    if len(sys.argv) not in (2, 3) or sys.argv[1].startswith("-") or sys.argv[2:] not in ([], ["--wait"]):
        sys.exit("usage: python board.py config.json [--wait]")
    try:
        config = read_config(sys.argv[1])
    except (OSError, ValueError) as e:
        sys.exit(f"can't use {sys.argv[1]}: {e}")
    board = Board(config)
    if sys.argv[2:]:
        try:
            print("\n".join(wait_for_notes(board.picks, config["data"] / "notes_seen.json", drops=board.drops)))
        except KeyboardInterrupt:
            pass
        return
    http.server.ThreadingHTTPServer.request_queue_size = 64  # a page full of pictures asks for many at once
    server = http.server.ThreadingHTTPServer(("127.0.0.1", config["port"]), handler(board, config["port"]))
    threading.Thread(target=board.background, daemon=True).start()
    print(f"open http://127.0.0.1:{config['port']}  (Ctrl-C stops it)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
