"""No footage needed. Run alone with: pytest --noconftest tests/test_review_board.py"""
import datetime
import http.client
import importlib.util
import json
import re
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "review-board"
spec = importlib.util.spec_from_file_location("review_board", TOOL / "board.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)

EXAMPLE = (TOOL / "example" / "checklist.md").read_text()
EMPTY = {"updated": "", "sections": []}


def video(reel, v, t, **pick):
    return {"file": f"r{reel} {v}.mp4", "reel": reel, "v": v, "t": t, "pick": pick}


def ready(videos, checklist=EMPTY, now=10_000):
    return [f[:-4] for f in rb.columns(videos, checklist, now)["ready"]]


# ---------- checklist ----------

def test_example_checklist():
    c = rb.read_checklist(EXAMPLE)
    assert c["updated"] == "3 May, 14:20"
    one, two, end = c["sections"]
    assert one["feedback"] == "calmer start, keep the boats"
    assert [x["state"] for x in one["lines"]] == ["DONE", "DONE", "NOW", "TO DO"]
    assert one["lines"][1]["sub"] == ["opens on the water", "boats two seconds longer"]
    assert [x["group"] for x in two["lines"]] == ["Warm", "Warm", "Cold"]
    assert [x["state"] for x in end["lines"]] == ["DONE", "TO DO"]
    assert rb.changes(c)[1, "A2"] == ["calmer start", "opens on the water", "boats two seconds longer"]


@pytest.mark.parametrize("text, versions, rest", [
    ("A", ["A"], ""),
    ("A2, C2 (new end)", ["A2", "C2"], "new end"),
    ("A2b and C3 (new end)", ["A2b", "C3"], "new end"),
    ('D "Lanterns" (warm)', ["D"], "Lanterns"),
    ("F. Only close shots, same song", ["F"], "Only close shots, same song"),
    ("A quick fix", [], "A quick fix"),
    ("Another one", [], "Another one"),
])
def test_versions_at_the_start_of_a_line(text, versions, rest):
    assert rb.codes(text) == (versions, rest)


def test_columns_from_the_example():
    b = rb.columns([], rb.read_checklist(EXAMPLE), 0)
    assert [(c["reel"], c["v"]) for c in b["progress"]] == [(1, "A3")]
    assert [(c["reel"], c["v"], c["next"]) for c in b["todo"]] == [(2, "A2", True), (1, "B", False), (2, "B", False), (None, "", False)]


# ---------- ready for review ----------

def test_only_the_newest_of_a_line_is_ready_and_new_ones_come_first():
    v = [video(1, "A", 1), video(1, "A2", 5), video(1, "B", 2), video(2, "C", 3), video(2, "C2", 4), video(2, "C3b", 9)]
    assert ready(v) == ["r2 C3b", "r1 A2", "r1 B"]
    assert rb.columns(v, EMPTY, 10_000)["replaced"] == {"r1 A.mp4": "A2", "r2 C.mp4": "C3b", "r2 C2.mp4": "C3b"}


def test_two_lines_when_both_were_worked_on():
    v = [video(3, "B", 1), video(3, "B2", 2), video(3, "B3", 3), video(3, "B2b", 4), video(3, "B3b", 5), video(3, "B2c", 6), video(3, "B3c", 7)]
    assert ready(v) == ["r3 B3c", "r3 B2c"]


def test_star_note_or_seen_take_it_out_of_ready():
    v = [video(1, "A", 1, star=True, time=5), video(1, "B", 2, note="shorter", time=9), video(1, "C", 3, seen=True, seen_at=7, note=""),
         video(1, "D", 4, note="  \n", star=False), video(1, "E", 5, seen=False)]
    b = rb.columns(v, EMPTY, 10_000)
    assert b["ready"] == ["r1 E.mp4", "r1 D.mp4"]
    assert b["reviewed"] == ["r1 B.mp4", "r1 C.mp4", "r1 A.mp4"]


def test_a_new_version_is_ready_although_the_old_one_was_reviewed():
    v = [video(1, "A", 1, note="slower"), video(1, "A2", 2), video(1, "B", 1, star=True), video(1, "B2", 2)]
    b = rb.columns(v, EMPTY, 10_000)
    assert sorted(b["ready"]) == ["r1 A2.mp4", "r1 B2.mp4"]
    assert b["reviewed"] == ["r1 B.mp4"]  # a favourite stays in sight, an answered note doesn't


def test_unfinished_files_are_not_ready_and_replace_nothing():
    v = [video(1, "A2", 1), video(1, "A3", 2)]
    assert ready(v, rb.read_checklist(EXAMPLE)) == ["r1 A2"]  # A3 is NOW in the checklist
    assert ready([video(3, "A", 1), video(3, "A2", 9_995)]) == ["r3 A"]  # written to five seconds ago


# ---------- picks ----------

def test_picks_keep_every_note_and_the_order(tmp_path):
    f = tmp_path / "picks.json"
    old = {"z.mp4": {"star": False, "note": "längere Notiz, “quoted”\n", "time": 1.5}, "a.mp4": {"star": True, "note": "", "time": 2, "from_a_later_version": 3}}
    f.write_text(json.dumps(old))
    p = rb.Picks(f, ["posted"])
    p.change("new.mp4", {"note": "hello"}, now=10)
    p.change("a.mp4", {"seen": True, "id": "x", "nonsense": 1}, now=11)
    got = json.loads(f.read_text())
    assert list(got) == ["z.mp4", "a.mp4", "new.mp4"]
    assert got["z.mp4"] == old["z.mp4"]
    assert got["a.mp4"] == {**old["a.mp4"], "notes": [], "seen": True, "seen_at": 11}  # "seen" alone doesn't touch the time of the note
    assert got["new.mp4"] == {"star": False, "note": "hello", "notes": []}  # a draft, so it has no time yet
    assert [x.name for x in tmp_path.iterdir()] == ["picks.json"]


@pytest.mark.parametrize("damaged", ['{"a.mp4": {"note": "ha', "[]", ""])
def test_a_damaged_picks_file_is_never_replaced(tmp_path, damaged):
    f = tmp_path / "picks.json"
    f.write_text(damaged)
    with pytest.raises(ValueError):
        rb.Picks(f).change("a.mp4", {"star": True})
    assert f.read_text() == damaged


def test_many_changes_at_once(tmp_path):
    p = rb.Picks(tmp_path / "picks.json")
    jobs = [threading.Thread(target=p.change, args=(f"{i}.mp4", {"note": str(i)})) for i in range(40)]
    [j.start() for j in jobs]
    [j.join() for j in jobs]
    assert {k: v["note"] for k, v in p.read().items()} == {f"{i}.mp4": str(i) for i in range(40)}


def test_notes_wait_until_all_are_sent(tmp_path):
    f = tmp_path / "picks.json"
    f.write_text(json.dumps({"old.mp4": {"star": False, "note": "from before", "time": 3}}))
    p = rb.Picks(f)
    p.change("a.mp4", {"note": "slo"}, now=5)  # still typing
    p.change("a.mp4", {"add": {"id": "n1", "text": " slower start "}}, now=6)
    p.change("a.mp4", {"add": {"id": "n1", "text": " slower start "}}, now=7)  # the answer got lost, so the page asks again
    p.change("b.mp4", {"add": {"id": "n2", "text": "other song"}, "star": True}, now=8)
    assert p.read()["a.mp4"]["notes"] == [{"id": "n1", "t": 6, "text": "slower start", "at": None}]
    assert p.read()["a.mp4"]["note"] == ""
    p.change("b.mp4", {"note": "and shorter"}, now=9)
    assert p.change("b.mp4", {"back": "n2"}, now=9)["note"] == "and shorter\nother song"  # taken back to change it, nothing typed is lost
    assert [x.split(" | ")[0] for x in rb.news(p.read()).values()] == ["NOTE", "STAR"]  # only the old note is out
    assert p.send(now=10) == 1
    assert p.change("a.mp4", {"back": "n1"}, now=11)["notes"][0]["sent"] == 10  # too late to take it back
    assert p.send(now=12) == 0
    assert p.read()["old.mp4"]["notes"] == [{"id": "first", "t": 3, "text": "from before", "sent": 3}]


def test_a_note_can_be_about_one_frame(tmp_path):
    p = rb.Picks(tmp_path / "picks.json")
    assert p.change("a.mp4", {"note": "dar", "note_at": 2.50049})["note_at"] == 2.5
    e = p.change("a.mp4", {"add": {"id": "n1", "text": "darker", "at": 2.5}})
    assert (e["notes"][0]["at"], e["note"], e["note_at"]) == (2.5, "", None)
    e = p.change("a.mp4", {"back": "n1"})
    assert (e["notes"], e["note"], e["note_at"]) == ([], "darker", 2.5)  # the frame comes back with the text
    p.change("a.mp4", {"add": {"id": "n2", "text": "darker", "at": 2.5}})
    p.send()
    assert list(rb.news(p.read()).values()) == ["NOTE | a.mp4 | [at 2.50 s] darker"]
    for wrong in ("x", float("nan"), True, [1]):
        with pytest.raises(TypeError):
            p.change("a.mp4", {"note_at": wrong})


def test_a_mark_for_deletion_is_only_a_mark(tmp_path):
    p = rb.Picks(tmp_path / "picks.json")
    p.change("r1 A2.mp4", {"trash": True}, now=5)
    assert rb.news(p.read()) == {"r1 A2.mp4|trash|5": "DELETE? | r1 A2.mp4"}
    assert "time" not in p.read()["r1 A2.mp4"]  # not a review
    assert ready([video(1, "A", 1), video(1, "A2", 2, trash=True)]) == ["r1 A"]  # as if the file were gone
    p.change("r1 A2.mp4", {"trash": False}, now=6)
    assert rb.news(p.read()) == {}


def test_versions_that_shall_not_be_made(tmp_path):
    d = rb.Drops(tmp_path / "drops.json")
    assert d.read() == {}
    d.change("2 B", "Cold", True, now=5)
    assert d.read() == {"2 B": {"name": "Cold", "t": 5}}
    todo = rb.columns([], rb.read_checklist(EXAMPLE), 0, d.read())["todo"]
    assert [(c["reel"], c["v"]) for c in todo] == [(2, "A2"), (1, "B"), (None, "")]
    assert rb.news({}, d.read()) == {"2 B|drop|5": "DON'T MAKE | 2 B | Cold"}
    assert d.change("2 B", "", False) == {}
    with pytest.raises(KeyError):
        d.change("../x", "", True)


def test_the_longest_match_names_the_song():
    s = {"1": {"*": "Rain", "A": "Sun", "A2": "Snow"}}
    assert [rb.song(s, 1, v) for v in ("A", "A2b", "B")] == ["Sun", "Snow", "Rain"]
    assert rb.song(s, 2, "A") is None


def test_marks_end_the_wait_after_a_longer_calm(tmp_path):
    p, d, got = rb.Picks(tmp_path / "picks.json"), rb.Drops(tmp_path / "drops.json"), []
    (tmp_path / "seen.json").write_text("[]")
    t = threading.Thread(target=lambda: got.append(rb.wait_for_notes(p, tmp_path / "seen.json", .02, .05, d, .4)), daemon=True)
    t.start()
    p.change("a.mp4", {"trash": True})
    d.change("2 B", "Cold", True)
    t.join(.2)
    assert t.is_alive()
    t.join(5)
    assert got == [["DON'T MAKE | 2 B | Cold", "DELETE? | a.mp4"]]


def test_a_note_takes_it_out_of_ready_but_a_draft_does_not():
    assert ready([video(1, "A", 1, note="", notes=[{"id": "x", "t": 1, "text": "darker"}])]) == []
    assert ready([video(1, "A", 1, note="dar", notes=[])]) == ["r1 A"]


def test_waiting_ends_with_a_sent_note_and_brings_the_stars_along(tmp_path):
    p, got = rb.Picks(tmp_path / "picks.json"), []
    p.change("old.mp4", {"add": {"id": "n0", "text": "known"}})
    p.send()

    def wait():
        t = threading.Thread(target=lambda: got.append(rb.wait_for_notes(p, tmp_path / "seen.json", every=.02, calm=.1)), daemon=True)
        t.start()
        t.join(.4)
        return t
    t = wait()
    p.change("a.mp4", {"star": True})
    p.change("b.mp4", {"add": {"id": "n1", "text": "darker"}})
    t.join(.4)
    assert t.is_alive()  # a star and a note that isn't sent yet
    p.send()
    t.join(5)
    assert got == [["STAR | a.mp4", "NOTE | b.mp4 | darker"]]
    assert wait().is_alive()  # nothing twice


def test_a_hidden_version_leaves_the_lists_and_brings_no_older_one_back():
    v = [video(1, "A", 1), video(1, "A2", 2, hidden=True), video(1, "B", 3)]
    b = rb.columns(v, EMPTY, 10_000)
    assert (b["ready"], b["reviewed"], b["replaced"]) == (["r1 B.mp4"], [], {"r1 A.mp4": "A2"})


def test_versions_in_the_older_folder_are_shown(tmp_path):
    for folder, name in (("previews", "r1 A2 - Harbour.mp4"), ("old", "r1 A - Harbour.mp4")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / name).write_bytes(b"x")
    (tmp_path / "config.json").write_text('{"older": "old"}')
    board = rb.Board(rb.read_config(tmp_path / "config.json"))
    assert {f["v"]: Path(f["folder"]).name for f in board.files().values()} == {"A": "old", "A2": "previews"}


def test_exports_count_the_favourites(tmp_path):
    (tmp_path / "full").mkdir()
    (tmp_path / "config.json").write_text('{"full_quality": "full"}')
    board, picks = rb.Board(rb.read_config(tmp_path / "config.json")), {"a.mp4": {"star": True}, "b.mp4": {"star": True}, "c.mp4": {}}
    assert board.exports(picks, 0) is None
    for name in "ac":
        (tmp_path / "full" / f"{name} - full quality.mp4").write_bytes(b"x")
    made = (tmp_path / "full" / "a - full quality.mp4").stat().st_mtime
    e = board.exports(picks, made + 9e5)
    assert (e["done"], e["total"], e["drive"]) == (1, 2, None)
    board.drive = {**board.drive, "ok": True, "full": {"a.mp4": True}}
    assert board.exports(picks, made)["drive"] == 1
    (tmp_path / "full" / "b - full quality.mp4").write_bytes(b"x")
    assert board.exports(picks, made + 9e5)["drive"] == 1  # still one to upload
    board.drive["full"]["b.mp4"] = True
    assert board.exports(picks, made)["done"] == 2 and board.exports(picks, made + 9e5) is None


# ---------- progress ----------

T0 = datetime.datetime(2030, 5, 3, 12, 0)


def at(minutes):
    return (T0 + datetime.timedelta(minutes=minutes)).isoformat(timespec="minutes")


def now(minutes):
    return (T0 + datetime.timedelta(minutes=minutes)).timestamp()


def item(est, start=None, end=None, n=1):
    return {"id": "x", "n": n, "est": est, **({"start": at(start)} if start is not None else {}), **({"end": at(end)} if end is not None else {})}


def in_hours(p, t):
    return [(x - now(t)) / 3600 for x in p["eta"]]


def test_example_progress():
    items = json.loads((TOOL / "example" / "progress.json").read_text())["items"]
    p = rb.progress(items, now(140))
    assert (p["done"], p["total"]) == (3, 7)
    assert p["share"] == pytest.approx(115 / 265)
    # 115 estimated minutes took 115: 20 left of the running one plus 120 open = 140 minutes, so 16:26 to 17:01
    assert p["eta"] == [now(4 * 60), now(5 * 60 + 30)]


def test_share_counts_minutes_not_entries():
    assert rb.progress([item(90, 0, 80), item(5), item(5)], now(81))["share"] == .9


def test_eta_follows_the_real_pace():
    left = [item(60) for _ in range(10)]
    even = rb.progress([item(30, 0, 30), item(30, 30, 60), *left], now(60))
    slow = rb.progress([item(30, 0, 60), item(30, 60, 120), *left], now(120))
    assert in_hours(even, 60) == [9, 11.5]
    assert in_hours(slow, 120) == [18, 23]
    # only the last five count
    early = [item(10, i * 60, i * 60 + 60) for i in range(3)]
    late = [item(30, 180 + i * 30, 210 + i * 30) for i in range(5)]
    assert in_hours(rb.progress([*early, *late, *left], now(330)), 330) == [9, 11.5]


def test_two_jobs_at_once_count_once():
    p = rb.progress([item(30, 0, 30), item(30, 0, 30), item(120), item(120)], now(30))
    assert in_hours(p, 30) == [1.5, 2.5]  # twice as fast as estimated


def test_a_range_is_never_empty_and_the_running_item_never_reaches_zero():
    p = rb.progress([item(30, 0, 30), item(30, 30, 60), item(20, 60)], now(82))
    assert p["eta"] == [now(60), now(90)]


@pytest.mark.parametrize("items, t", [
    ([item(30, 0, 30), item(30, 30), item(30)], 95),  # over twice its estimate
    ([item(30, 0, 30), item(30)], 125),  # nothing moved for 95 minutes
    ([item(200, 0), item(30)], 95),
    ([item(30), item(30)], 0),  # not started
    ([item(30, 0, 30), {"id": "x", "n": 1}, item(30)], 31),  # no estimate
    ([item(30, 0, 30), {**item(30), "start": "soon"}], 31),
    ([item(30, 0, 30), {"id": "x", "n": 1}], 31),
    ([item(30, 30, 10), item(30)], 31),  # ends before it starts
    ([item(30, 0, 30), item(30, 300)], 31),  # starts in the future
])
def test_no_eta_instead_of_a_wrong_one(items, t):
    p = rb.progress(items, now(t))
    assert p["eta"] is None and 0 <= p["share"] < 1 and not p["finished"]


def test_finished_empty_and_new_wishes():
    done = [item(30, 0, 30), item(10, 30, 40, n=0)]
    p = rb.progress(done, now(500))
    assert (p["finished"], p["share"], p["done"], p["total"], p["eta"]) == (True, 1, 1, 1, None)
    assert rb.progress([*done, item(40)], now(50))["share"] == .5  # the bar may go back
    assert rb.progress([], 0) is None


# ---------- server ----------

@pytest.fixture
def server(tmp_path):
    (tmp_path / "previews").mkdir()
    (tmp_path / "previews" / "r1 A - Harbour.mp4").write_bytes(bytes(range(200)))
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / "config.json").write_text("{}")
    board = rb.Board(rb.read_config(tmp_path / "config.json"))
    s = ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = s.server_address[1]
    s.RequestHandlerClass = rb.handler(board, port)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def ask(method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request(method, path, body, {"Origin": f"http://127.0.0.1:{port}", **headers})
        r = c.getresponse()
        return r.status, r.read()
    yield ask, tmp_path
    s.shutdown()
    s.server_close()


def test_server_saves_a_note_and_sends_part_of_a_video(server):
    ask, folder = server
    d = json.loads(ask("GET", "/data")[1])
    v = d["videos"][0]
    assert (v["reel"], v["v"], v["name"], d["plan"], d["picks_bad"]) == (1, "A", "Harbour", None, False)
    assert ask("POST", "/pick", json.dumps({"id": v["id"], "note": "nice"}))[0] == 200
    assert json.loads((folder / "board-data" / "picks.json").read_text())[v["file"]]["note"] == "nice"
    assert ask("GET", "/video/" + v["id"], Range="bytes=10-12") == (206, bytes([10, 11, 12]))
    assert ask("GET", "/video/" + v["id"], Range="bytes=500-")[0] == 416
    assert json.loads(ask("POST", "/pick", json.dumps({"id": v["id"], "add": {"id": "n", "text": "slower"}}))[1])["pick"]["notes"][0]["text"] == "slower"
    assert ask("POST", "/pick", json.dumps({"id": v["id"], "add": {"id": "n", "text": " "}}))[0] == 400
    assert ask("POST", "/pick", json.dumps({"id": v["id"], "add": "x"}))[0] == 400
    assert ask("POST", "/pick", json.dumps({"id": v["id"], "note_at": "x"}))[0] == 400
    assert json.loads(ask("POST", "/send", "{}")[1]) == {"sent": 1}
    assert ask("POST", "/drop", json.dumps({"key": "2 B", "name": "Cold", "on": True}))[0] == 200
    assert json.loads(ask("GET", "/data")[1])["drops"][0]["key"] == "2 B"
    for body in ("[]", "{}", json.dumps({"key": "..", "on": True})):
        assert ask("POST", "/drop", body)[0] == 400
    assert ask("POST", "/pick", json.dumps({"id": v["id"], "trash": True}))[0] == 200
    assert (folder / "previews" / v["file"]).exists()
    (folder / "board-data" / "picks.json").write_text("{broken")
    assert ask("POST", "/send", "{}")[0] == 500
    assert ask("POST", "/pick", json.dumps({"id": v["id"], "star": True}))[0] == 500
    assert json.loads(ask("GET", "/data")[1])["picks_bad"] is True


def test_server_refuses_strangers_and_other_files(server):
    ask, _ = server
    assert ask("GET", "/data", Host="evil.example")[0] == 403
    assert ask("POST", "/pick", "{}", Origin="http://evil.example")[0] == 403
    assert ask("POST", "/send", "{}", Origin="http://evil.example")[0] == 403
    assert ask("POST", "/drop", "{}", Origin="http://evil.example")[0] == 403
    assert ask("POST", "/pick", "[]")[0] == 400
    for path in ("/../secret.txt", "/video/../../secret.txt", "/poster/..%2f..%2fsecret.txt", "/config.json"):
        assert ask("GET", path)[0] == 404


def test_the_page_asks_nothing_from_the_internet():
    page = (TOOL / "page.html").read_text()
    assert set(re.findall(r"https?://[^\"'\s)]+", page)) <= {"http://www.w3.org/2000/svg"}  # the name of the SVG format, never fetched
    assert "@import" not in page and "src=\"//" not in page
