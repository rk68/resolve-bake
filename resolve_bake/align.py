"""Finding where one picture sits in another, and whether two clips run on the same frame."""
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .video import BakeError, probe, read

ANALYSIS_H = 720


def features(gray, mask=None, n=3000):
    return cv2.SIFT_create(n).detectAndCompute(cv2.createCLAHE(3, (8, 8)).apply(gray), mask)


def similarity(a, b, rotate=True, px=1.5):
    """Best zoom (+ turn) + shift taking the points of a onto b: ((complex factor, complex shift), points used), or (None, n)."""
    if a[1] is None or b[1] is None or len(a[0]) < 8 or len(b[0]) < 8:
        return None, 0
    m = [q[0] for q in cv2.BFMatcher().knnMatch(a[1], b[1], k=2) if len(q) == 2 and q[0].distance < .7 * q[1].distance]
    if len(m) < 8:
        return None, len(m)
    P, Q = np.float64([a[0][x.queryIdx].pt for x in m]), np.float64([b[0][x.trainIdx].pt for x in m])
    _, ok = cv2.estimateAffinePartial2D(P, Q, ransacReprojThreshold=px)
    ok = ok.ravel() > 0 if ok is not None else np.zeros(len(P), bool)
    if ok.sum() < 8:
        return None, int(ok.sum())
    u, v = P[ok] @ [1, 1j], Q[ok] @ [1, 1j]
    du, dv = u - u.mean(), v - v.mean()
    s = (np.conj(du) @ dv) / (np.abs(du) ** 2).sum()
    s = s if rotate else complex(s.real)
    return (s, v.mean() - s * u.mean()), int(ok.sum())


def onto(a, b, mask=None, scale=.5):
    """2x3 matrix that lines picture a (8-bit grey) up with b; None if they don't match. mask: where in a and b to look."""
    f = [features(cv2.resize(x, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA),
                  None if m is None else cv2.resize(m, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST))
         for x, m in zip((a, b), mask or (None, None))]
    r, n = similarity(*f, px=1)
    if r is None or n < 20:
        return None
    s, d = r[0], r[1] / scale + (1 - r[0]) * (.5 / scale - .5) * (1 + 1j)
    return np.float64([[s.real, -s.imag, d.real], [s.imag, s.real, d.imag]])


@dataclass
class Placement:
    """Where a source clip sits in the timeline picture, frame by frame.

    Each row: displayed height / picture height, turn (radians), centre x and y as a fraction of the picture.
    Fractions, so one measured on a small render also fits the full-size timeline.
    """
    start: int
    rows: np.ndarray

    def matrix(self, frame, source_size, out_size):
        """2x3 matrix from source pixels to timeline pixels at a timeline frame."""
        k = frame - self.start
        if not 0 <= k < len(self.rows):
            raise BakeError(f"The placement covers timeline frames {self.start}-{self.start + len(self.rows) - 1}, not {frame}")
        (z, turn, cx, cy), (sw, sh), (w, h) = self.rows[k], source_size, out_size
        s = z * h / sh * np.exp(1j * turn)
        d = complex(cx * w - .5, cy * h - .5) - s * complex(sw / 2 - .5, sh / 2 - .5)
        return np.float64([[s.real, -s.imag, d.real], [s.imag, s.real, d.imag]])

    def to_dict(self):
        return dict(start=self.start, rows=np.round(self.rows, 7).tolist())

    @classmethod
    def load(cls, path):
        d = json.loads(Path(path).read_text())
        return cls(d["start"], np.array(d["rows"], float))

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict()))

    @classmethod
    def fill(cls, start, count, source_size, out_size):
        """The clip scaled to fill the picture and centred, which is what a timeline does before any zoom."""
        (sw, sh), (w, h) = source_size, out_size
        return cls(start, np.tile([max(1, (w / h) / (sw / sh)), 0, .5, .5], (count, 1)))


def small(path, h=ANALYSIS_H):
    i = probe(path)
    h = min(h, i.height)
    return (round(i.width * h / i.height), h)


def _rows(fits, ss, rs):
    """Fits in small pixels -> placement rows."""
    out = []
    for s, d in fits:
        c = s * complex(ss[0] / 2 - .5, ss[1] / 2 - .5) + d
        out.append([abs(s) * ss[1] / rs[1], np.angle(s), (c.real + .5) / rs[0], (c.imag + .5) / rs[1]])
    return np.array(out)


def fit(clip, render, clip_start, timeline_start, count, degree=2, step=3, rotate=False, min_points=25):
    """Measure the zoom and position a clip has in a render. Returns (Placement, worst misfit in 1080-line pixels).

    degree: how curved the move may be (0 = still, 1 = even zoom, 2-4 = eased). None keeps every measurement as it is,
    which is what a stabilised clip needs.
    """
    ss, rs = small(clip), small(render)
    step = 1 if degree is None else step
    keep, fits = [], []
    pairs = zip(range(count), read(clip, clip_start, count, ss, gray=True), read(render, timeline_start, count, rs, gray=True))
    for k, a, b in pairs:
        if k % step and k != count - 1:
            continue
        r, n = similarity(features(a), features(b), rotate or degree is None)
        if r is not None and n >= min_points:
            keep.append(k)
            fits.append(r)
    if not fits or (degree is not None and len(fits) < degree + 2):
        raise BakeError(f"Only {len(fits)} frames of the clip could be found in the render: wrong frames, too blurred, or covered by another layer")
    R, K, every = _rows(fits, ss, rs), np.array(keep, float), np.arange(count)
    if degree is None:
        return Placement(timeline_start, np.stack([np.interp(every, K, R[:, j]) for j in range(4)], 1)), 0.
    u = lambda k: (k - count / 2) / max(1, count)
    C = [np.polyfit(u(K), R[:, j], degree) for j in range(4)]
    miss = np.stack([np.polyval(C[j], u(K)) - R[:, j] for j in range(4)], 1) * [540, 540, 1080 * rs[0] / rs[1], 1080]
    return Placement(timeline_start, np.stack([np.polyval(c, u(every)) for c in C], 1)), float(np.abs(miss).max())


def _edges(x):
    x = cv2.GaussianBlur(x.astype("f4"), (0, 0), 1.2)
    return np.hypot(cv2.Sobel(x, cv2.CV_32F, 1, 0), cv2.Sobel(x, cv2.CV_32F, 0, 1))


def timing(clip, render, clip_start, timeline_start, count, search=3, degree=2, h=540):
    """Is the clip (or a baked layer) on the right frame? Returns dict(offset, scores, per_frame, sure).

    offset is what to ADD to clip_start to match the render. Only what moves can tell: a subject walking, or camera shake.
    The clip is laid over the render with one smooth zoom for all frames, so shake that is a frame out shows as misalignment,
    then only the parts of the picture that change over time are compared. A static shot comes back with sure=False.
    """
    ci = probe(clip)
    lo, hi = max(-search, -clip_start), min(search, ci.frames - clip_start - count)
    ss, rs = small(clip, h), small(render, h)
    X = list(read(clip, clip_start + lo, count + hi - lo, ss, gray=True))
    Y = list(read(render, timeline_start, count, rs, gray=True))
    pick = sorted(set(np.linspace(0, count - 1, min(count, 15)).round().astype(int)))
    fy, fx = {k: features(Y[k]) for k in pick}, {}
    EY = np.stack([_edges(Y[k]) for k in pick])
    moving = cv2.GaussianBlur(EY.std(0), (0, 0), 4)
    moving = np.clip(moving / (np.percentile(moving, 95) + 1e-6), 0, 1) ** 2
    norm = lambda e: (lambda z: z / (np.sqrt((moving * z * z).sum()) + 1e-6))(e - (moving * e).sum() / moving.sum())
    NY = [norm(e) for e in EY]
    scores = {}
    for d in range(lo, hi + 1):
        rows, used = [], []
        for k in pick:
            j = k + d - lo
            fx.setdefault(j, features(X[j]))
            r, n = similarity(fx[j], fy[k], rotate=False, px=2)
            if r is not None and n >= 15:
                rows.append(_rows([r], ss, rs)[0])
                used.append(k)
        if len(used) < degree + 3:
            continue
        C = [np.polyfit(used, np.array(rows)[:, j], degree) for j in range(4)]
        P = Placement(0, np.stack([np.polyval(c, np.arange(count)) for c in C], 1))
        scores[d] = [float((moving * NY[i] * norm(_edges(cv2.warpAffine(X[k + d - lo], P.matrix(k, ss, rs), rs, borderMode=cv2.BORDER_REPLICATE)))).sum())
                     for i, k in enumerate(pick)]
    if not scores:
        raise BakeError("The clip could not be found in the render at these frames")
    D = sorted(scores)
    S = np.array([scores[d] for d in D])
    mean = S.mean(1)
    best, second = np.argsort(mean)[::-1][:2] if len(D) > 1 else (0, 0)
    votes = np.array(D)[S.argmax(0)]
    lead = float(mean[best] - mean[second]) if len(D) > 1 else 0.
    return dict(offset=int(D[best]), scores={int(d): round(float(m), 3) for d, m in zip(D, mean)},
                per_frame={int(timeline_start + k): int(v) for k, v in zip(pick, votes)},
                sure=bool(lead > .02 and (votes == D[best]).mean() >= .6))
