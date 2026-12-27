"""Before/after check of two renders: what changed, and did anything get worse."""
import cv2
import numpy as np

from .align import features, similarity
from .focus import sharpness
from .video import BakeError, probe, read


def _noise(gray):
    """Noise in the flattest part of the picture (0-255 scale)."""
    x = gray.astype("f4")
    d = x - cv2.GaussianBlur(x, (0, 0), 3)
    h, w = (s // 32 * 32 for s in x.shape)
    cells = d[:h, :w].reshape(h // 32, 32, w // 32, 32).std((1, 3))
    return float(np.percentile(cells, 10))


def measure(path, start=0, count=None, height=540, motion=True):
    i = probe(path)
    h = min(height, i.height)
    out = dict(level=[], dark=[], sharp=[], noise=[], move=[])
    last = None
    for x in read(path, start, count, (round(i.width * h / i.height), h), gray=True):
        out["level"].append(float(x.mean()))
        out["dark"].append(float(np.percentile(x, 5)))
        out["sharp"].append(sharpness(x))
        out["noise"].append(_noise(x))
        if motion:
            f = features(x, n=1500)
            r = similarity(last, f, px=1)[0] if last else None
            c = complex(x.shape[1] / 2, x.shape[0] / 2)
            out["move"].append([np.nan] * 2 if r is None else [((r[0] - 1) * c + r[1]).real, ((r[0] - 1) * c + r[1]).imag])
            last = f
    return {k: np.array(v) for k, v in out.items()}


def wobble(move):
    """Frame-to-frame unevenness of the camera move, in pixels; cuts and unreadable frames are skipped."""
    m = np.asarray(move, float)
    if len(m) < 3:
        return np.zeros(len(m))
    j = np.hypot(*np.diff(m, axis=0).T)
    return np.r_[0, np.where(np.isfinite(j) & (np.abs(m[1:]).max(1) < 25), j, 0)]


def compare(before, after, motion=True):
    a, b = probe(before), probe(after)
    A, B = measure(before, motion=motion), measure(after, motion=motion)
    n = min(len(A["level"]), len(B["level"]))
    size = (320, round(320 * a.height / a.width))
    diff = np.array([np.abs(x.astype("f4") - y).mean() for x, y in zip(read(before, 0, n, size, gray=True), read(after, 0, n, size, gray=True))])
    ja, jb = (np.abs(np.diff(m["level"][:n], prepend=m["level"][0])) for m in (A, B))
    r = dict(frames=[a.frames, b.frames], size=[[a.width, a.height], [b.width, b.height]],
             changed=_spans(diff > 1), new_jumps=[(int(k), round(float(jb[k]), 1)) for k in np.flatnonzero(jb > ja + 4)],
             softer=_spans(B["sharp"][:n] < .7 * A["sharp"][:n]), noisier=_spans((B["noise"][:n] > 1.4 * A["noise"][:n]) & (B["noise"][:n] > 1)),
             raised_blacks=_spans(B["dark"][:n] > A["dark"][:n] + 4))
    if motion:
        wa, wb = wobble(A["move"][:n]), wobble(B["move"][:n])
        r["shakier"] = _spans((wb > 1) & (wb > 2 * wa + .3))
    return r


def _spans(flags):
    out, a = [], None
    for k, f in enumerate([*flags, False]):
        if f and a is None:
            a = k
        elif not f and a is not None:
            out.append((a, k - 1))
            a = None
    return out


def sheet(before, after, frames, path, width=640):
    """Side by side pictures of the given frames."""
    from pathlib import Path
    if Path(path).exists():
        raise BakeError(f"Already there, not replacing: {path}")
    i = probe(before)
    size, rows = (width, round(width * i.height / i.width)), []
    for n in frames:
        row = [(next(read(p, n, 1, size)) / 257).astype("u1")[..., ::-1].copy() for p in (before, after)]
        for x, s in zip(row, (f"before {n}", f"after {n}")):
            cv2.putText(x, s, (12, 32), 0, .9, (0, 0, 0), 5)
            cv2.putText(x, s, (12, 32), 0, .9, (255, 255, 255), 2)
        rows.append(np.hstack(row))
    cv2.imwrite(str(path), np.vstack(rows))
