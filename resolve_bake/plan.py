"""One picture of a planned video: every shot in order with its first, middle and last frame, so that a wrong clip is found before anything is built.

The plan is a CSV file with a header: start,frames,clip,from and, if you like, effect. start and frames count video frames, clip is a path
relative to the plan, from is the first frame used of the clip.
"""
import csv
import os
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from .video import BakeError, probe

WIDE, HEAD, GAP = 400, 58, 4


@dataclass(frozen=True)
class Shot:
    start: int
    frames: int
    clip: Path
    first: int
    effect: str = ""


def read_plan(path):
    path = Path(path)
    if not path.is_file():
        raise BakeError(f"No such file: {path}")
    shots = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.DictReader(f)
        missing = {"start", "frames", "clip", "from"} - set(rows.fieldnames or [])
        if missing:
            raise BakeError(f"The plan has no column {', '.join(sorted(missing))}")
        for r in rows:
            try:
                s = Shot(int(r["start"]), int(r["frames"]), path.parent / Path(r["clip"]).expanduser(), int(r["from"]), (r.get("effect") or "").strip())
            except (TypeError, ValueError):
                raise BakeError(f"Line {rows.line_num} of the plan: start, frames and from must be whole numbers, and clip a file") from None
            if s.start < 0 or s.frames < 1 or s.first < 0:
                raise BakeError(f"Line {rows.line_num} of the plan: numbers can't be negative, and a shot needs at least one frame")
            shots.append(s)
    if not shots:
        raise BakeError("The plan has no shots")
    return shots


def questions(shots, length):
    """What is wrong or worth a second look. length: clip -> its number of frames."""
    out, ends, used = [], shots[0].start, {}
    for i, s in enumerate(shots, 1):
        if s.start != ends:
            out.append(f"shot {i} starts at {s.start}, but the one before ends at {ends}")
        ends = s.start + s.frames
        if s.first + s.frames > length[s.clip]:
            out.append(f"shot {i} is too long: {s.clip.name} has {length[s.clip]} frames, the plan needs {s.first + s.frames}")
        for j, o in used.get(s.clip, []):
            if s.first < o.first + o.frames and o.first < s.first + s.frames:
                out.append(f"shot {i} shows the same frames as shot {j}")
        used.setdefault(s.clip, []).append((i, s))
    return out


def frame(clip, n, info, size, lut=None):
    """One small 8-bit picture, BGR."""
    seek = ["-ss", f"{float((n - Fraction(1, 2)) / info.fps):.7f}"] if n else []
    look = []
    if lut:
        for c in ("\\", "'", ":", ",", "[", "]", ";"):
            if c in str(lut):
                raise BakeError("ffmpeg can't read a .cube file with quotes, commas, colons or brackets in its name")
        look = [f"lut3d=file='{lut}'"]
    vf = ",".join([f"scale={size[0]}:{size[1]}:flags=area", "format=gbrp16le", *look, "format=bgr24"])
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "2", *seek, "-i", str(clip), "-map", "0:v:0", "-frames:v", "1", "-vf", vf, "-f", "rawvideo", "-"],
                       capture_output=True)
    if len(p.stdout) != size[0] * size[1] * 3:
        raise BakeError(f"Can't read frame {n} of {clip.name}: {p.stderr.decode(errors='replace').strip()[-300:]}")
    return np.frombuffer(p.stdout, "u1").reshape(size[1], size[0], 3)


def fit(x, w, h):
    """The whole picture inside w x h, with bars if the shapes differ."""
    k = min(w / x.shape[1], h / x.shape[0])
    y = cv2.resize(x, (max(1, round(x.shape[1] * k)), max(1, round(x.shape[0] * k))), interpolation=cv2.INTER_AREA)
    out = np.zeros((h, w, 3), "u1")
    a, b = (h - y.shape[0]) // 2, (w - y.shape[1]) // 2
    out[a:a + y.shape[0], b:b + y.shape[1]] = y
    return out


def text(x, words, at, color=(235, 235, 235), scale=.46):
    while words and cv2.getTextSize(words, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)[0][0] > x.shape[1] - at[0] - 6:
        words = words[:-1]
    cv2.putText(x, words, at, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def sheet(plan, out, title="", lut=None, columns=4):
    """Writes the picture. Returns the shots and a list of things to look at."""
    out = Path(out)
    if out.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        raise BakeError("Give the picture a .jpg or .png name")
    if out.exists():
        raise BakeError(f"Already there, not replacing: {out}")
    if columns < 1:
        raise BakeError("A sheet needs at least one column")
    if lut and not Path(lut).is_file():
        raise BakeError(f"No such file: {lut}")
    shots = read_plan(plan)
    info = {c: probe(c) for c in {s.clip for s in shots}}
    problems, tiles = questions(shots, {c: i.frames for c, i in info.items()}), []
    tall = round(WIDE * max(info[s.clip].height / info[s.clip].width for s in shots) / 2) * 2
    tall = min(tall, WIDE * 4 // 3)
    for i, s in enumerate(shots, 1):
        d = info[s.clip]
        last = min(s.first + s.frames, d.frames) - 1
        head = np.full((HEAD, WIDE, 3), (0, 58, 92) if s.effect else (30, 30, 30), "u1")
        text(head, f"{i}   {s.start}-{s.start + s.frames - 1}   {float(s.frames / d.fps):.1f} s", (8, 17))
        text(head, f"{s.clip.stem} from {s.first}", (8, 34), (170, 170, 170), .4)
        text(head, s.effect or "plain", (8, 51), (190, 255, 190) if s.effect else (140, 140, 140), .42)
        if s.first >= d.frames:
            tiles.append(np.vstack([head, np.zeros((tall * 3 // 2, WIDE, 3), "u1")]))
            continue
        size = (WIDE, max(2, round(WIDE * d.height / d.width)))
        a, b, c = (frame(s.clip, n, d, size, lut) for n in (s.first, (s.first + last) // 2, last))
        light = [float(x.mean()) for x in (a, b, c)]
        for name, v in (("start", light[0]), ("end", light[2])):
            if v < .35 * light[1] and light[1] > 12:
                problems.append(f"shot {i} is nearly black at its {name}")
        half = (WIDE // 2, tall // 2)
        tiles.append(np.vstack([head, fit(b, WIDE, tall), np.hstack([fit(a, *half), fit(c, *half)])]))
    columns = min(columns, len(tiles))
    while len(tiles) % columns:
        tiles.append(np.zeros_like(tiles[0]))
    side, below = np.zeros((tiles[0].shape[0], GAP, 3), "u1"), GAP
    rows = []
    for k in range(0, len(tiles), columns):
        row = tiles[k]
        for t in tiles[k + 1:k + columns]:
            row = np.hstack([row, side, t])
        rows += [row, np.zeros((below, row.shape[1], 3), "u1")]
    page = np.vstack(rows[:-1])
    if title:
        top = np.zeros((40, page.shape[1], 3), "u1")
        text(top, title, (8, 27), (255, 255, 255), .7)
        page = np.vstack([top, page])
    part = out.with_name(f".{out.stem}.part{out.suffix}")
    if not cv2.imwrite(str(part), page, [cv2.IMWRITE_JPEG_QUALITY, 90]):
        raise BakeError(f"Could not write {out}")
    os.rename(part, out)
    return shots, problems
