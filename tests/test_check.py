"""The first half needs no footage: pytest --noconftest tests/test_check.py -k "not video" """
import numpy as np
import pytest

from resolve_bake import check, rewind, still
from resolve_bake.video import BakeError, read


def test_order_goes_back_and_forth_at_normal_speed():
    assert rewind.order(14, 6) == [0, 1, 2, 3, 4, 5, 6, 5, 4, 3, 2, 1, 0, 1]
    o = rewind.order(30, turns=[10, 14, 20, 24])
    assert o[9:15] == [9, 8, 7, 6, 5, 6] and set(np.abs(np.diff(o))) == {1}
    assert o[19:] == [11, 10, 9, 8, 7, 8, 9, 10, 11, 12, 13]
    with pytest.raises(BakeError):
        rewind.order(10, turns=[12])


def city(seed, w=400, h=180):
    """A dark night picture, wider than the frame, with lights of different sizes."""
    r = np.random.default_rng(seed)
    x = np.full((h, w), 6, "u1")
    for _ in range(70):
        a, b = r.integers(0, [w - 10, h - 10])
        x[b:b + r.integers(3, 24), a:a + r.integers(3, 24)] = r.integers(30, 120)
    return x


def look(frames):
    """What `steps` measures, without a video file."""
    f = [x.astype("f4") for x in frames]
    change = [0.] + [float(np.abs((d := y - x) - d.mean()).mean()) for x, y in zip(f, f[1:])]
    return np.array(change), [check.thumb(x) for x in frames]


pan = lambda x, speed, n: [x[:, 10 + speed * k:250 + speed * k] for k in range(n)]


def test_cuts_are_found_in_the_dark_and_next_to_fast_pans():
    a, b, c = city(1), city(2), city(3)
    frames = pan(a, 0, 20) + pan(b, 7, 12) + pan(c, 0, 20)
    assert check.cuts(*look(frames)) == [20, 32]
    dim = [(x * .25).astype("u1") for x in frames]
    assert check.cuts(*look(dim)) == [20, 32]


def test_flashes_jolts_and_pans_are_not_cuts():
    a = city(1)
    flash = [np.clip(a[:, :240] * 1. + v, 0, 255).astype("u1") for v in [0] * 10 + [250, 160, 70] + [0] * 10]
    assert check.cuts(*look(flash)) == []
    assert check.cuts(*look(pan(a, 0, 10) + pan(a[:, 14:], 0, 10))) == []  # the camera is knocked once
    assert check.cuts(*look(pan(a, 0, 8) + pan(a, 12, 12) + pan(a[:, 132:], 0, 8))) == []


def test_plan_finds_late_and_missing_cuts():
    change, thumbs = look(pan(city(1), 0, 20) + pan(city(2), 0, 21) + pan(city(3), 0, 19))
    found = check.cuts(change, thumbs)
    assert found == [20, 41]
    assert check.against([0, 20, 41], change, found) == []
    assert check.against([19, 41, 55], change, found) == [(19, 20), (55, None)]
    assert check.against([20], change, []) == []  # too alike to be found alone, but there


def test_still_only_treats_a_real_loop_as_a_loop():
    a = city(4)
    assert still.alive(pan(a, 0, 40)) == 0
    assert still.alive([a[:, 10 + k:250 + k] for k in rewind.order(48, 6)]) > 20  # the same picture after exactly 12 frames
    sway = [a[:, 60 + s:300 + s] for s in np.round(5 * np.sin(np.arange(60) * 2 * np.pi / 26)).astype(int)]
    lit = np.maximum.reduce([still.cv2.GaussianBlur(x, (0, 0), 1.2) for x in sway]) > 20
    soft = [still.cv2.GaussianBlur(x, (0, 0), 1.2).astype(int) for x in sway]
    plain = np.mean([(np.abs(soft[k] - soft[k - 12]) > 8)[lit].mean() for k in range(12, 60)]) * 100
    assert abs(still.alive(sway) - plain) < .1  # an ordinary shot is judged over half a second and nothing else


def clicks(times, seconds=6, rate=check.RATE):
    x = np.random.default_rng(1).normal(0, .001, int(seconds * rate)).astype("f4")
    for t in times:
        a = int(t * rate)
        n = np.arange(int(.12 * rate))
        x[a:a + len(n)] += (np.sin(n * .05) * np.exp(-n / (.03 * rate)))[:len(x) - a]
    return x


def test_hits_are_found_on_time():
    times = [.5, 1.1, 1.75, 2.6, 3.2, 4.4, 5.3]
    h = check.hits(clicks(times))
    assert len(h) == len(times) and np.abs(np.array(h) - times).max() < .03
    assert check.hits(np.zeros(48000, "f4")) == []


@pytest.mark.parametrize("late", [0, .1, -.04])
def test_offset_says_how_late_the_sound_is(late):
    song = clicks([.5, 1.1, 1.75, 2.6, 3.2, 4.4, 5.3])
    n = round(abs(late) * check.RATE)
    x = np.r_[np.zeros(n, "f4"), song] if late >= 0 else song[n:]
    k, alike = check.offset(x, song, check.RATE)
    assert abs(k - late) < .001 and alike > .95
    other = np.random.default_rng(2).normal(0, .1, len(song)).astype("f4")
    assert check.offset(other, song, check.RATE)[1] < .3


def test_video_still_tells_a_photo_from_a_moving_shot(tmp_path):
    from conftest import save, shot
    photo = [shot(0, car=False, shake=False, code=False, noise=1)] * 40
    moving = [shot(n) for n in range(40)]
    f = save(tmp_path / "v.mp4", photo + moving)
    assert [v for *_, v in still.shots(f, [40])] == ["looks like a photo", "moves"]
    loop = save(tmp_path / "loop.mp4", [shot(k) for k in rewind.order(48, 6)])  # repeats after exactly half a second
    assert still.shots(loop, [])[0][3] == "moves"
    assert still.shots(save(tmp_path / "s.mp4", moving[:8]), [])[0][2] is None


def test_video_check_finds_cuts_black_and_repeats(tmp_path):
    from conftest import H, W, save, shot
    other = [np.clip(255 - shot(n), 0, 255) for n in range(60, 90)]
    frames = [shot(n) for n in range(30)] + other + [np.zeros((H, W, 3), "f4")] * 6
    good = check.check(save(tmp_path / "a.mp4", frames, audio=True), [30])
    assert good["off_plan"] == [] and 30 in good["cuts"] and good["black"] == [(60, 65)] and not good["problems"]
    stuck = frames[:10] + [frames[9]] * 4 + frames[14:]
    codec = ("-c:v", "ffv1", "-pix_fmt", "yuv420p")
    bad = check.check(save(tmp_path / "b.mkv", stuck, codec), [28])
    assert bad["off_plan"] == [(28, 30)] and bad["repeated"] == [(10, 13)] and len(bad["problems"]) == 2


def test_video_rewind_shows_the_right_frames(clip, tmp_path):
    from conftest import number
    rewind.bake(clip, tmp_path / "r.mov", 10, 20, 6)
    assert [number(x) for x in read(tmp_path / "r.mov")] == [10 + k for k in rewind.order(20, 6)]
    with pytest.raises(BakeError, match="needs frames"):
        rewind.bake(clip, tmp_path / "x.mov", 50, 30, turns=[29])
    rewind.bake(clip, tmp_path / "z.mov", 10, 12, 6, zoom_out=.01, size=(320, 240))
    assert not (tmp_path / "x.mov").exists()
