"""Who is in the picture, where their outline is and where their head goes. macOS only (Apple Vision, on this machine)."""
import hashlib
import json
import os
import shutil
from pathlib import Path

import cv2
import numpy as np

from .video import BakeError, probe, read, run

SOURCE = Path(__file__).with_name("vision.swift")


def tool():
    """Compile the Swift helper once and keep it in the user's cache."""
    if not shutil.which("swiftc"):
        raise BakeError("This needs macOS with Apple's command line tools (xcode-select --install)")
    cache = Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")).expanduser() / "resolve-bake"
    exe = cache / f"vision-{hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:12]}"
    if not exe.exists():
        cache.mkdir(parents=True, exist_ok=True)
        tmp = exe.with_suffix(f".{os.getpid()}")
        run(["swiftc", "-O", str(SOURCE), "-o", str(tmp)])
        os.rename(tmp, exe)
    return str(exe)


def _boxes(text):
    return {int(Path(n).stem): None if v == ["-"] else [float(x) for x in v] for n, *v in (s.split() for s in text.splitlines())}


def find(clip, folder, start, count, number_from=None, placement=None, size=None, head=None, height=1080):
    """Write <frame>.png outlines and head.json into a new folder.

    Frames are numbered from number_from (default: the clip's own numbers). With a placement they are timeline frames, in timeline framing.
    head: x, y, w, h of the head in the first frame, as fractions, for when no face is found (turned away, dark, sunglasses).
    """
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise BakeError(f"{folder} isn't empty")
    exe, pictures = tool(), folder / ".pictures"
    pictures.mkdir(parents=True)
    i = probe(clip)
    W, H = size or (i.width, i.height)
    h = min(height, H)
    w = round(W * h / H)
    first = start if number_from is None else number_from
    names = []
    try:
        for k, x in enumerate(read(clip, start, count)):
            x = x if placement is None else cv2.warpAffine(x, placement.matrix(first + k, (i.width, i.height), (W, H)), (W, H), flags=cv2.INTER_LINEAR)
            x = cv2.resize(x, (w, h), interpolation=cv2.INTER_AREA).astype("f4")
            if k == 0:
                lo, hi = np.percentile(x, 1), np.percentile(x, 99.5)   # log footage looks grey; the detectors want normal contrast
            names.append(str(pictures / f"{first + k:06d}.png"))
            cv2.imwrite(names[-1], (np.clip((x - lo) / max(1, hi - lo), 0, 1) * 255).astype("u1")[..., ::-1])
        run([exe, "outline", str(folder), *names])
        if head is None:
            faces = {n: b for n, b in _boxes(run([exe, "faces", *names]).stdout.decode()).items() if b}
            if faces:
                at = max(faces, key=lambda n: faces[n][4] * faces[n][2] * faces[n][3])
                head = faces[at][:4]
        else:
            at = first
        track = {}
        if head is not None:
            k, box = at - first, [f"{v:.5f}" for v in head]
            for part in (names[k:], names[k::-1]):
                track |= _boxes(run([exe, "track", *box, *part]).stdout.decode())
    finally:
        shutil.rmtree(pictures, ignore_errors=True)
    (folder / "head.json").write_text(json.dumps({str(n): track[n] for n in sorted(track)}))
    return track


def outlines(folder):
    m = {int(p.stem): p for p in Path(folder).glob("*.png")}
    if not m:
        raise BakeError(f"No outlines in {folder}; run `resolve-bake person` first")
    return _Lazy(m)


class _Lazy(dict):
    """Masks as float 0-1, read when needed."""

    def get(self, k, default=None):
        return cv2.imread(str(self[k]), cv2.IMREAD_GRAYSCALE).astype("f4") / 255 if k in self else default


def heads(folder):
    d = json.loads((Path(folder) / "head.json").read_text())
    if not d:
        raise BakeError("No face was found. Run `person` again with --head x,y,w,h for the first frame")
    return {int(k): v for k, v in d.items()}
