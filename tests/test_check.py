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


def test_cuts_are_found_and_whips_are_not():
    change = np.full(60, 1.5)
    change[[20, 41]] = 30
    assert check.cuts(change) == [20, 41]
    change[25:36] = 25  # a fast camera move changes every frame
    assert check.cuts(change) == [20, 41]


def test_plan_finds_late_and_missing_cuts():
    change = np.full(60, 1.)
    change[[20, 41]] = 12
    assert check.against([0, 20, 41], change) == []
    assert check.against([19, 41, 55], change) == [(19, 20), (55, None)]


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
