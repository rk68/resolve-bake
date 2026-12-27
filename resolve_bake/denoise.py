"""Noise reduction by averaging lined-up neighbour frames, which keeps detail that a blur would lose."""
from collections import deque

import cv2
import numpy as np

from .align import onto
from .video import Writer, note, probe, read


def _gray(x):
    return np.clip(x.mean(2) * 1.6 - 20, 0, 255).astype("u1")  # stretched: log footage is flat and features need contrast


def clean(frames, i, strength=1., smooth_flat=True, keep_grain=.14, _g=None):
    """frames: float RGB 0-255, neighbours in time. Returns frames[i] cleaned.

    A neighbour only counts where it shows the same thing, so moving people don't leave ghosts (and stay noisy).
    keep_grain leaves a little of the original noise in: a perfectly clean sky shows bands once it is compressed.
    """
    c = frames[i]
    g = _g or [_gray(f) for f in frames]
    total, weight, soft = c.copy(), np.ones(c.shape[:2], "f4"), cv2.GaussianBlur(c, (0, 0), 2.2)
    for j, f in enumerate(frames):
        if j == i or (M := onto(g[j], g[i])) is None:
            continue
        f = cv2.warpAffine(f, M, c.shape[1::-1], flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        k = np.exp(-(np.abs(cv2.GaussianBlur(f, (0, 0), 2.2) - soft).max(2) / (3 * strength)) ** 2)
        total += f * k[..., None]
        weight += k
    out = total / weight[..., None]
    if smooth_flat:
        s = cv2.GaussianBlur(out, (0, 0), 1.5).mean(2)
        e = np.hypot(cv2.Sobel(s, cv2.CV_32F, 1, 0), cv2.Sobel(s, cv2.CV_32F, 0, 1))
        e = cv2.GaussianBlur(cv2.dilate(e, np.ones((9, 9))), (0, 0), 6)
        flat = np.clip(1 - (e - 3.5 * strength) / (4.5 * strength), 0, 1)
        out += (cv2.bilateralFilter(cv2.GaussianBlur(out, (0, 0), 1.), 0, 4.5 * strength, 5) - out) * flat[..., None]
    return out + keep_grain * (c - out)


def bake(clip, out, start=0, count=None, reach=3, strength=1., size=None, timeline_start=None, placement=None):
    i = probe(clip)
    count = i.frames - start if count is None else count
    a, b = max(0, start - reach), min(i.frames, start + count + reach)
    held, first = deque(), a
    source = read(clip, a, b - a, size)
    with Writer(out, size or (i.width, i.height), i.fps) as w:
        for n in range(start, start + count):
            while first + len(held) < min(b, n + reach + 1):
                x = next(source).astype("f4") / 257
                held.append((x, _gray(x)))
            while first < n - reach:
                held.popleft()
                first += 1
            F, G = zip(*held)
            w.write((np.clip(clean(F, n - first, strength, _g=list(G)), 0, 255) * 257).astype("<u2"))
    note(out, "denoise", clip, start, timeline_start, count, placement)
