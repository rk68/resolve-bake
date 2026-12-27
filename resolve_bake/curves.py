"""To and from linear light. Blurs and averages only look like a lens or a shutter when done on linear light."""
import numpy as np


def _flog2_lin(x):
    return np.where(x >= .100686685370811, (10 ** ((x - .384316) / .245281) - .064829) / 5.555556, (x - .092864) / 8.799461)


def _flog2_log(y):
    return np.where(y >= .000889, .245281 * np.log10(np.maximum(5.555556 * y + .064829, 1e-6)) + .384316, 8.799461 * y + .092864)


CURVES = {  # name: (to linear, back)
    "rec709": (lambda x: np.clip(x, 0, 1) ** 2.4, lambda y: np.clip(y, 0, 1) ** (1 / 2.4)),  # graded footage on a video display
    "flog2": (_flog2_lin, _flog2_log),  # Fujifilm F-Log2, from the published data sheet
    "linear": (lambda x: x, lambda y: y),
}


def curve(name):
    to, back = CURVES[name]
    return lambda x: to(x).astype("f4"), lambda y: back(y).astype("f4")


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)
