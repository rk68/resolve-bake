"""Frame-exact reading and writing through ffmpeg.

Frames are counted from 0 everywhere. Pictures are RGB: uint16 (0-65535) unless 8-bit grey is asked for.
"""
import json
import os
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np


# ffmpeg takes a file's colour tags from the frames, so with raw or untagged input the output flags alone leave them empty
TAG = "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"


class BakeError(RuntimeError):
    """Something the user can act on."""


@dataclass(frozen=True)
class Info:
    width: int
    height: int
    fps: Fraction
    frames: int
    has_audio: bool
    color: tuple


def run(args):
    p = subprocess.run(args, capture_output=True)
    if p.returncode:
        raise BakeError(f"{args[0]} failed: {p.stderr.decode(errors='replace').strip()[-600:]}")
    return p


def probe(path):
    path = Path(path)
    if not path.is_file():
        raise BakeError(f"No such file: {path}")
    d = json.loads(run(["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", str(path)]).stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if v is None:
        raise BakeError(f"No video in {path}")
    w, h = v["width"], v["height"]
    turn = next((int(s["rotation"]) for s in v.get("side_data_list", []) if "rotation" in s), 0)
    if turn % 180:  # ffmpeg turns phone clips upright while decoding
        w, h = h, w
    fps = Fraction(v["r_frame_rate"])
    n = int(v.get("nb_frames") or round(float(v.get("duration") or d["format"]["duration"]) * fps))
    return Info(w, h, fps, n, any(s["codec_type"] == "audio" for s in d["streams"]),
                tuple(v.get(k, "unknown") for k in ("color_primaries", "color_transfer", "color_space")))


def read(path, start=0, count=None, size=None, gray=False):
    """Yield exactly frames start, start+1, ... of a clip.

    Two details matter. Seeking to half a frame early lands on the wanted frame whatever the rounding.
    And without "-fps_mode passthrough" ffmpeg fills that half-frame gap by repeating the first frame, so
    everything after it is one frame late: invisible on a static shot, wrong on a moving one.
    """
    i = probe(path)
    count = i.frames - start if count is None else count
    if start < 0 or count < 1 or start + count > i.frames:
        raise BakeError(f"{Path(path).name} has frames 0-{i.frames - 1}; asked for {start}-{start + count - 1}")
    w, h = size or (i.width, i.height)
    fmt, dtype, shape = ("gray", "u1", (h, w)) if gray else ("rgb48le", "<u2", (h, w, 3))
    flags = "area" if h < i.height else "accurate_rnd+full_chroma_int+bicubic"
    seek = ["-ss", f"{float((start - Fraction(1, 2)) / i.fps):.7f}"] if start else []
    matrix = ":in_color_matrix=bt709" if i.color[2] in ("unknown", "bt709") else ""
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", *seek, "-i", str(path), "-map", "0:v:0", "-frames:v", str(count),
                          "-fps_mode", "passthrough", "-vf", f"scale={w}:{h}:flags={flags}{matrix}", "-pix_fmt", fmt, "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, bufsize=1 << 24)
    n = int(np.prod(shape)) * np.dtype(dtype).itemsize
    try:
        for k in range(count):
            b = p.stdout.read(n)
            if len(b) != n:
                raise BakeError(f"{Path(path).name} ended early, at frame {start + k}")
            yield np.frombuffer(b, dtype).reshape(shape)
    finally:
        p.stdout.close()
        p.terminate()
        p.wait()


class Writer:
    """ProRes 422 HQ, or 4444 with a 16-bit alpha channel. Never replaces a file."""

    def __init__(self, path, size, fps, alpha=False):
        self.path, self.alpha, (self.w, self.h) = Path(path), alpha, size
        if self.path.suffix.lower() != ".mov":
            raise BakeError("Layers are ProRes: give the output a .mov name")
        if self.path.exists():
            raise BakeError(f"Already there, not replacing: {self.path}")
        self.tmp = self.path.with_name(f".{self.path.stem}.part.mov")
        kind = ["-profile:v", "4", "-alpha_bits", "16", "-pix_fmt", "yuva444p10le"] if alpha else ["-profile:v", "3", "-pix_fmt", "yuv422p10le"]
        self.p = subprocess.Popen(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba64le" if alpha else "rgb48le", "-s", f"{self.w}x{self.h}",
             "-r", str(fps), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_inp+bicubic,"
             f"format={kind[-1]},{TAG}",
             "-c:v", "prores_ks", *kind, "-vendor", "apl0", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
             "-color_trc", "bt709", str(self.tmp)], stdin=subprocess.PIPE)
        self.frames = 0

    def write(self, rgb, alpha=None):
        """rgb: uint16, or float 0-1. alpha: float 0-1."""
        x = rgb if rgb.dtype == np.uint16 else (np.clip(rgb, 0, 1) * 65535 + .5).astype("<u2")
        if x.shape != (self.h, self.w, 3):
            raise BakeError(f"Frame is {x.shape}, layer is {self.w}x{self.h}")
        if self.alpha:
            x = np.dstack([x, (np.clip(alpha, 0, 1) * 65535 + .5).astype("<u2")])
        self.p.stdin.write(x.tobytes())
        self.frames += 1

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        self.p.stdin.close()
        ok = self.p.wait() == 0 and kind is None
        if ok:
            os.rename(self.tmp, self.path)
        else:
            self.tmp.unlink(missing_ok=True)
            if kind is None:
                raise BakeError(f"ffmpeg could not write {self.path}")


def note(layer, tool, source, source_start, timeline_start, frames, placement=None, **extra):
    """Save next to a layer what it was matched to, so `stale` can tell later whether it still fits."""
    d = dict(tool=tool, layer=Path(layer).name, source=str(Path(source).resolve()), source_start=source_start,
             timeline_start=timeline_start, frames=frames, placement=placement.to_dict() if placement else None, **extra)
    Path(f"{layer}.bake.json").write_text(json.dumps(d, indent=1))
