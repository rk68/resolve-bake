"""Run one heavy command at a time and stop it before it can freeze the computer (macOS).

Video tools can fill the memory within seconds, and macOS then swaps until nothing responds. This waits for its turn and for a
calm machine, runs the command at low priority, and stops that command (never anything else) when memory gets tight.
"""
import fcntl
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .video import BakeError

STOPPED = 75  # exit code: make the job smaller, running it again won't help


@dataclass(frozen=True)
class Limits:
    job_mb: float = 3000       # all processes of the job together
    swap_mb: float = 3000      # stop above this
    free: float = 20           # stop below this, percent
    start_swap_mb: float = 1500
    start_free: float = 35     # don't start below this, percent
    start_load: float = 8


def _out(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def state():
    """(free memory in percent, swap in MB). What can't be read counts as bad, so a job never runs unwatched."""
    f, s = re.search(r"percentage: (\d+)%", _out("memory_pressure", "-Q")), re.search(r"used = ([\d.]+)M", _out("sysctl", "-n", "vm.swapusage"))
    return float(f[1]) if f else 0., float(s[1]) if s else float("inf")


def used(group):
    """Memory of a process group in MB."""
    rows = (r.split() for r in _out("ps", "-axo", "pgid=,rss=").splitlines())
    return sum(int(r[1]) for r in rows if r[0] == str(group)) / 1024


def problem(job_mb, free, swap_mb, lim):
    if job_mb > lim.job_mb:
        return f"the job uses {job_mb:.0f} MB, the limit is {lim.job_mb:.0f}"
    if free < lim.free:
        return f"only {free:.0f}% of the memory is free"
    if swap_mb > lim.swap_mb:
        return f"swap has reached {swap_mb:.0f} MB"


def _stop(p):
    for s in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, s)
        except (ProcessLookupError, PermissionError):
            pass  # already gone
        try:
            p.wait(4)
        except subprocess.TimeoutExpired:
            pass


def _until(ready, patience, message, every):
    end = time.monotonic() + patience
    while not ready():
        if time.monotonic() > end:
            raise BakeError(message())
        time.sleep(every)


def run(command, lim=Limits(), patience=900, slot=None, log=None, threads=2, every=1.5):
    """Returns the command's own exit code, or 75 if it was stopped. slot: file that all guarded jobs share."""
    if sys.platform != "darwin":
        raise BakeError("guard reads memory the macOS way and only works there")
    lock = open(slot or Path(tempfile.gettempdir()) / "resolve-bake.guard", "a")

    def turn():
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False

    def calm():
        f, s = state()
        return f >= lim.start_free and s <= lim.start_swap_mb and os.getloadavg()[0] <= lim.start_load

    def interrupted(*_):
        raise KeyboardInterrupt

    p, top, why, old = None, 0., None, signal.signal(signal.SIGTERM, interrupted)
    try:
        _until(turn, patience, lambda: "Another guarded job is still running", every)
        _until(calm, patience, lambda: "The computer isn't calm enough to start: {:.0f}% free, {:.0f} MB swap, load {:.0f}".format(*state(), os.getloadavg()[0]), every)
        n = str(threads)
        env = dict(os.environ, OMP_NUM_THREADS=n, OPENBLAS_NUM_THREADS=n, VECLIB_MAXIMUM_THREADS=n, OPENCV_FOR_THREADS_NUM=n)
        try:
            # the job inherits the lock: if this process is killed, the next job still waits for this one
            p = subprocess.Popen(["nice", "-n", "15", *command], start_new_session=True, env=env, pass_fds=[lock.fileno()])
        except OSError as e:
            raise BakeError(f"Could not start the job: {e}") from e
        while p.poll() is None:
            time.sleep(every)
            mb, (f, s) = used(p.pid), state()
            top = max(top, mb)
            if p.poll() is None and (why := problem(mb, f, s, lim)):
                break
    except KeyboardInterrupt:
        why = "interrupted"
    finally:
        if p and p.poll() is None:
            _stop(p)
        lock.close()
        signal.signal(signal.SIGTERM, old)
    if log and p:
        with open(log, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  peak {top:.0f} MB  {'stopped: ' + why if why else f'exit {p.returncode}'}  {' '.join(command)[:160]}\n")
            f.flush()
            os.fsync(f.fileno())  # so the last line survives a crash
    if why:
        print(f"stopped: {why}", file=sys.stderr)
        return STOPPED
    print(f"peak memory {top:.0f} MB", file=sys.stderr)
    return p.returncode
