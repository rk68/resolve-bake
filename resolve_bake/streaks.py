"""A slow-shutter look for traffic: whatever moves smears along its path while the scene and the person stay sharp."""
from collections import deque

import cv2
import numpy as np

from .align import onto
from .curves import curve, ease
from .video import Writer, note, probe, read


def frame(X, G, P, i, to, reach_px, sensitivity=.012, region=None):
    """X: linear RGB neighbours, G: 8-bit grey, P: person outlines or None. Returns (picture, alpha) for X[i]."""
    base, (h, w) = X[i], X[i].shape[:2]
    grow = lambda m, r: np.clip(cv2.dilate(m, np.ones((2 * r + 1, 2 * r + 1))) * 1.5, 0, 1)
    r = max(2, round(w / 220))
    total, weight = np.zeros_like(base), np.zeros((h, w), "f4")
    for j in range(len(X)):
        M = np.float64([[1, 0, 0], [0, 1, 0]])
        if j != i:
            mask = None if P[j] is None else tuple(((grow(P[q], r) < .1) * 255).astype("u1") for q in (j, i))
            M = onto(G[j], G[i], mask)
            if M is None:
                continue
        warp = lambda x: cv2.warpAffine(x, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        k = np.full((h, w), 1.0001, "f4") - (0 if P[j] is None else grow(warp(P[j]), r))   # never smear the person into the traffic
        total += warp(X[j]) * k[..., None]
        weight += k
    streak, plain = to(total / weight[..., None]), to(base)
    s = w / 720
    moved = np.abs(cv2.GaussianBlur(streak, (0, 0), s) - cv2.GaussianBlur(plain, (0, 0), s)).max(2)
    ring = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach_px, reach_px))
    a = cv2.GaussianBlur(cv2.dilate(ease((moved - sensitivity) / (2 * sensitivity)).astype("f4"), ring), (0, 0), reach_px / 4)
    if P[i] is not None:
        a = a * cv2.GaussianBlur(1 - grow(P[i], r), (0, 0), max(1, w / 576))
    if region:
        x0, y0, x1, y1 = np.array(region) * [w, h, w, h]
        soft = .04 * h
        yy, xx = np.mgrid[0:h, 0:w]
        inside = np.minimum.reduce([xx - x0 if x0 > 0 else np.full((h, w), soft), x1 - xx if x1 < w else np.full((h, w), soft),
                                    yy - y0 if y0 > 0 else np.full((h, w), soft), y1 - yy if y1 < h else np.full((h, w), soft)])
        a = a * np.clip(inside / soft, 0, 1).astype("f4")
    return streak, a


def bake(clip, out, start, count, reach=4, log="rec709", outlines=None, region=None, sensitivity=.012, size=None, placement=None, timeline_start=None):
    """reach: frames before and after that go into each picture. outlines: {clip frame: mask 0-1}. region: x0, y0, x1, y1 fractions.

    Without a placement the layer has the clip's own framing. With one it is made in timeline framing at `size`.
    """
    i = probe(clip)
    size = size or (i.width, i.height)
    lin, to = curve(log)
    a, b = max(0, start - reach), min(i.frames, start + count + reach)
    held, first, source = deque(), a, read(clip, a, b - a)
    work = (i.width, i.height)
    with Writer(out, size, i.fps, alpha=True) as w:
        for n in range(start, start + count):
            while first + len(held) < min(b, n + reach + 1):
                k = first + len(held)
                x = next(source)
                m = (outlines or {}).get(k)
                held.append((lin(x.astype("f4") / 65535), np.clip(x.mean(2) / 257 * 1.4, 0, 255).astype("u1"), None if m is None else cv2.resize(m, work)))
            while first < n - reach:
                held.popleft()
                first += 1
            X, G, P = zip(*held)
            y, alpha = frame(X, G, P, n - first, to, max(3, round(work[0] / 70)) | 1, sensitivity, region)
            if placement or size != work:
                from .align import Placement
                p = placement or Placement.fill(0, i.frames, work, size)
                M = p.matrix(timeline_start + n - start if placement else n, work, size)
                y = cv2.warpAffine(y, M, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
                alpha = cv2.warpAffine(alpha, M, size, flags=cv2.INTER_LINEAR)
            w.write(y, alpha)
    note(out, "streaks", clip, start, timeline_start, count, placement)
