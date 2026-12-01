"""Temporary workaround: ignore EPERM when signalling a child process.

arr-media-guard ends its ffmpeg children with Popen.kill()/os.killpg(). Python
only forgives ProcessLookupError when the child is already gone, so a kernel
that answers EPERM instead aborts the whole check with "PermissionError:
[Errno 13] Permission denied". The checks are idempotent, so giving up on the
signal is enough: the child is either gone or about to be reaped.

Delete this file, its COPY line, and the PYTHONPATH line once upstream
samwiseg0/arr-media-guard forgives PermissionError itself.
"""
import os

_kill = os.kill


def swallow_eperm(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except PermissionError:
            return None

    return wrapper


def _kill_ignoring_eperm(pid, sig):
    if sig == 0:  # an existence check, so report what the kernel says
        return _kill(pid, sig)
    try:
        return _kill(pid, sig)
    except PermissionError:
        return None


os.kill = _kill_ignoring_eperm
os.killpg = swallow_eperm(os.killpg)
