"""Cuts, beat, black and repeated frames, and sound of a finished video. Also good for measuring a video you want to learn from."""
import numpy as np

from .compare import _spans
from .video import BakeError, probe, read, run

RATE = 24000


def sound(path, rate=RATE):
    """Mono, -1 to 1."""
    b = run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"]).stdout
    return np.frombuffer(b, "<f4")


def steps(path):
    """Per frame: how much the picture differs from the one before (without plain brightness changes), its brightest point, and whether it is a repeat."""
    i, last = probe(path), None
    change, top, same = [], [], []
    for x in read(path, size=(240, max(2, round(240 * i.height / i.width))), gray=True):
        x = x.astype("f4")
        d = np.zeros(1) if last is None else x - last
        change.append(float(np.abs(d - d.mean()).mean()))
        same.append(last is not None and float(np.abs(d).mean()) < .02)
        top.append(float(x.max()))
        last = x
    return np.array(change), np.array(top), np.array(same)


def cuts(change, least=8., near=8):
    """Frames where a new shot starts: the picture changes far more than in the frames around it."""
    out = []
    for k in range(1, len(change)):
        around = change[max(1, k - near):k + near + 1]
        if change[k] > least and change[k] > 2.2 * np.median(around) and change[k] == change[max(1, k - 2):k + 3].max():
            out.append(k)
    return out


def against(plan, change, near=3):
    """Planned cuts that are not there: [(planned frame, frame of the strongest change nearby, or None)]. Finds weaker cuts than `cuts`."""
    stands_out = lambda k: change[k] >= 2 * max(np.median(change[max(1, k - 8):k + 9]), .5)
    out = []
    for c in plan:
        if c == 0:
            continue  # the video starts there
        a = max(1, c - near)
        part = change[a:c + near + 1]
        k = a + int(part.argmax()) if len(part) else None
        if k is None or not stands_out(k):
            out.append((c, None))
        elif k != c:
            out.append((c, k))
    return out


def hits(x, rate=RATE, level=.42):
    """Moments when the sound suddenly gets fuller (drums, notes), in seconds, good to about 0.02 s."""
    hop, n = rate // 100, 1024
    w, last, rise = np.hanning(n).astype("f4"), None, []
    for a in range(0, len(x) - n, hop):
        s = np.log1p(50 * np.abs(np.fft.rfft(x[a:a + n] * w)))
        rise.append(0. if last is None else float(np.maximum(s - last, 0).sum()))
        last = s
    r = np.array(rise)
    if len(r) < 20 or r.max() <= 0:
        return []
    r = r - np.convolve(r, np.ones(50) / 50, "same")
    return [round(k * hop / rate + n / 2 / rate, 3) for k in range(1, len(r)) if r[k] > level * r.max() and r[k] == r[max(0, k - 9):k + 10].max()]


def offset(x, song, rate):
    """(seconds the sound runs late against the song, how alike they are from 0 to 1)."""
    m = min(len(x), len(song))
    if m < rate:
        raise BakeError("Less than a second of sound to compare")
    a, b = x[:m].astype("f8"), song[:m].astype("f8")
    size = 2 * m
    c = np.fft.irfft(np.fft.rfft(a, size) * np.conj(np.fft.rfft(b, size)), size)
    k = int(np.argmax(c))
    k = k - size if k > m else k
    u, v = (a[k:], b[:m - k]) if k >= 0 else (a[:m + k], b[-k:])
    alike = float((u * v).sum() / max(np.sqrt((u ** 2).sum() * (v ** 2).sum()), 1e-9)) if len(u) else 0.
    return k / rate, alike


def check(path, plan=None, song=None, song_start=0.):
    """plan: frames where a new shot should start. song: the music file; song_start: the second of it that the video begins with."""
    i = probe(path)
    change, top, same = steps(path)
    found = cuts(change)
    dark = top < 24
    r = dict(frames=len(change), fps=round(float(i.fps), 3), cuts=found, black=_spans(dark), repeated=_spans(same & ~dark), problems=[])
    if r["repeated"]:
        r["problems"].append("repeated frames")
    if plan is not None:
        r["off_plan"] = against(plan, change)
        if r["off_plan"]:
            r["problems"].append("cuts that are not on the planned frame")
    if i.has_audio:
        x = sound(path)
        r["hits"] = h = hits(x)
        r["cut_to_hit"] = [round(min((k / float(i.fps) - t for t in h), key=abs), 3) for k in (found if plan is None else plan)] if h else []
        if abs(len(x) / RATE - len(change) / float(i.fps)) > .1:
            r["problems"].append(f"{len(x) / RATE:.2f} s of sound for {len(change) / float(i.fps):.2f} s of picture")
        if song:
            late, alike = offset(x[::3], sound(song)[round(song_start * RATE):][::3], RATE / 3)
            r["sound_late_ms"], r["song_match"] = round(late * 1000, 1), round(alike, 3)
            if alike < .5:
                r["problems"].append("can't line up the sound with the song: another recording, or a lot mixed over it")
            elif abs(late) > .5 / float(i.fps):
                r["problems"].append("the sound is more than half a frame out")
    elif song:
        r["problems"].append("there is no sound")
    return r

