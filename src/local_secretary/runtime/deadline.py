from __future__ import annotations

import signal
from collections.abc import Iterator
from contextlib import contextmanager


@contextmanager
def process_deadline(seconds: float) -> Iterator[None]:
    """Interrupt a macOS main-thread job after its configured wall-clock budget."""
    if seconds <= 0:
        raise ValueError("deadline seconds must be positive")

    previous_handler = signal.getsignal(signal.SIGALRM)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, 0)

    def handle_timeout(signum: int, frame: object) -> None:
        del signum, frame
        raise TimeoutError(f"daily run exceeded {seconds:g} seconds")

    signal.signal(signal.SIGALRM, handle_timeout)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        if previous_timer[0] > 0:
            signal.setitimer(signal.ITIMER_REAL, *previous_timer)
