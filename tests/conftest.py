"""Synthetic footage: a textured "city" with lights, camera shake, a moving car and a frame number painted as a barcode."""
import subprocess

import cv2
import numpy as np
import pytest

from resolve_bake.video import TAG

W, H, FPS = 640, 480, 24
rng = np.random.default_rng(7)


def scene():
    """Bigger than the frame, so the camera can move over it."""
    x = np.full((H + 160, W + 160, 3), 40, "f4")
    for _ in range(260):
        a, b = rng.integers(0, [W + 130, H + 130])
        w, h = rng.integers(8, 70, 2)
        cv2.rectangle(x, (int(a), int(b)), (int(a + w), int(b + h)), [float(v) for v in rng.integers(20, 170, 3)], -1)
    for _ in range(25):
        cv2.circle(x, [int(v) for v in rng.integers(0, [W + 150, H + 150])], 4, (250., 245., 235.), -1)
    return x


SCENE = scene()
SHAKE = np.cumsum(rng.normal(0, 1.3, (120, 2)), 0)
SHAKE -= SHAKE.mean(0)


def shot(n, shake=True, car=True, noise=0., code=True):
    """Frame n, float RGB 0-255."""
    dx, dy = SHAKE[n] if shake else (0, 0)
    x = cv2.warpAffine(SCENE, np.float64([[1, 0, -80 + dx], [0, 1, -80 + dy]]), (W, H), flags=cv2.INTER_CUBIC)
    if car:
        a = 40 + 9 * n
        cv2.rectangle(x, (a, 380), (a + 60, 410), (220, 40, 40), -1)
        cv2.rectangle(x, (a + 50, 386), (a + 60, 394), (255, 250, 200), -1)
    if code:  # frame number in the top left corner: 8 bits, 8 px blocks
        for b in range(8):
            x[:12, b * 12:b * 12 + 12] = 235 if n >> b & 1 else 16
    if noise:
        x = x + np.random.default_rng(n).normal(0, noise, x.shape)
    return np.clip(x, 0, 255).astype("f4")


def number(x):
    x = x if x.ndim == 2 else x.mean(2)
    x = x / (257 if x.max() > 255 else 1)
    return sum(int(x[3:9, b * 12 + 3:b * 12 + 9].mean() > 125) << b for b in range(8))


def save(path, frames, codec=("-c:v", "libx264", "-crf", "12", "-bf", "3", "-pix_fmt", "yuv420p"), audio=False):
    frames = [np.clip(f, 0, 255).astype("u1") for f in frames]
    h, w = frames[0].shape[:2]
    sound = ["-f", "lavfi", "-t", str(len(frames) / FPS), "-i", "sine=440"] if audio else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", *sound,
                    "-vf", f"scale=out_color_matrix=bt709:out_range=tv,{TAG}", *codec, str(path)], input=b"".join(f.tobytes() for f in frames), check=True)
    return path


PRORES = ("-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le")


def zoomed(x, z, cx=.5, cy=.5):
    M = np.float64([[z, 0, cx * W - .5 - z * (W / 2 - .5)], [0, z, cy * H - .5 - z * (H / 2 - .5)]])
    return cv2.warpAffine(x, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


@pytest.fixture(scope="session")
def clip(tmp_path_factory):
    """60 frames, long-GOP H.264 with B-frames, like a camera or phone file."""
    return save(tmp_path_factory.mktemp("m") / "clip.mp4", [shot(n) for n in range(60)])


@pytest.fixture(scope="session")
def timeline(tmp_path_factory):
    """A "render": 10 frames of black, then clip frames 12-51 with a slow zoom from 1.25 to 1.05."""
    f = [np.zeros((H, W, 3), "f4")] * 10 + [zoomed(shot(12 + k), 1.25 - .2 * k / 39, .52, .49) for k in range(40)]
    return save(tmp_path_factory.mktemp("m") / "timeline.mp4", f)
