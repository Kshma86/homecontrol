"""Bounded shared backup locking; no workers or power actions while waiting."""
from contextlib import contextmanager, ExitStack
import fcntl
import os
from pathlib import Path
import signal
import stat
import time

DEFAULT_WAIT_SECONDS = 300
MAX_WAIT_SECONDS = 900


class LockWaitExpired(Exception):
    def __init__(self, name, budget, elapsed):
        self.name, self.budget, self.elapsed = name, budget, elapsed


class LockWaitCancelled(Exception):
    def __init__(self, signum, elapsed):
        self.signum, self.elapsed = signum, elapsed


def wait_budget(mode, *, wait=False, seconds=None):
    if seconds is None:
        seconds = os.environ.get('HC_BACKUP_LOCK_WAIT_SECONDS')
    if seconds is None:
        return DEFAULT_WAIT_SECONDS if mode == 'weekly' or wait else 0
    if type(seconds) is str and seconds.isascii() and seconds.isdecimal():
        seconds = int(seconds)
    if type(seconds) is not int or not 0 <= seconds <= MAX_WAIT_SECONDS:
        raise ValueError('Backup lock wait must be an integer from 0 to 900 seconds')
    return seconds


@contextmanager
def acquire(root, mode, budget, on_wait):
    """One monotonic deadline for both locks, in the established AI/common order.

    Signals interrupt the acquisition only. The runner retains its existing
    worker supervision once both locks have been acquired. Descriptor leases
    survive in workers through the existing pass_fds contract.
    """
    names = ('ai-backup.lock', 'homecontrol-backup.lock') if mode == 'weekly' else ('homecontrol-backup.lock',)
    started = time.monotonic()
    deadline = started + budget
    handles = []
    contended = []

    def cancel(signum, frame):
        raise LockWaitCancelled(signum, time.monotonic() - started)

    with ExitStack() as stack:
        previous = {}
        try:
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous[signum] = signal.signal(signum, cancel)
            for name in names:
                path = Path(root) / name
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o660)
                handle = stack.enter_context(os.fdopen(fd, 'a'))
                handles.append(handle)
                meta = os.fstat(fd)
                if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
                    raise ValueError('Backup lock must be a regular single-link file')
                while True:
                    if name in contended and time.monotonic() >= deadline:
                        raise LockWaitExpired(name, budget, time.monotonic() - started)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        elapsed = time.monotonic() - started
                        if name not in contended:
                            contended.append(name)
                            on_wait(name, budget, elapsed)
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise LockWaitExpired(name, budget, time.monotonic() - started)
                        time.sleep(min(0.1, remaining))
                # Never continue with a lease on an unlinked/replaced lock inode.
                if not os.path.samestat(meta, path.stat(follow_symlinks=False)):
                    raise ValueError('Backup lock inode changed during acquisition')
        finally:
            for signum, handler in previous.items():
                signal.signal(signum, handler)
        yield handles, dict(budget_seconds=budget, elapsed_seconds=round(time.monotonic() - started, 3),
                            contended_locks=contended)


@contextmanager
def claim_run(root, run_id):
    """Keep duplicate deliveries from overwriting the same live job journal."""
    directory = Path(root) / 'runs'
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / ('.' + run_id + '.lock'),
                 os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o660)
    with os.fdopen(fd, 'w') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('Backup run lock must be a regular single-link file')
        os.fchmod(fd, 0o644)  # No payload; the non-root API can probe liveness read-only.
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
