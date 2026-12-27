"""How sharp each frame is, and when a clip comes into focus."""
import cv2
import numpy as np

from .align import small
from .video import read


def sharpness(gray):
    """Fine detail in an 8-bit grey picture. Only compare values of the same shot at the same size."""
    x = cv2.GaussianBlur(gray.astype("f4"), (0, 0), .8)  # ignore single-pixel noise
    return float(cv2.Laplacian(x, cv2.CV_32F, ksize=5).std())


def curve(path, start=0, count=None, region=None):
    """Sharpness per frame. region: x0, y0, x1, y1 as fractions, to judge the subject and not the whole frame."""
    w, h = size = small(path)
    x0, y0, x1, y1 = region or (0, 0, 1, 1)
    box = slice(int(y0 * h), max(int(y0 * h) + 8, int(y1 * h))), slice(int(x0 * w), max(int(x0 * w) + 8, int(x1 * w)))
    return np.array([sharpness(x[box]) for x in read(path, start, count, size, gray=True)])


def spans(values, level=.75, shortest=6, start=0):
    """Stretches that stay in focus: [(first frame, last frame)]. level is relative to the clip's sharpest frames."""
    ok = values >= level * np.percentile(values, 95)
    out, a = [], None
    for k, good in enumerate([*ok, False]):
        if good and a is None:
            a = k
        elif not good and a is not None:
            if k - a >= shortest:
                out.append((start + a, start + k - 1))
            a = None
    return out
