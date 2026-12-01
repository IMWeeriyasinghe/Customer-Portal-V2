"""
A small per-person limit for Help search and Portal Assistant questions.

This is NOT a distributed rate limiter. Each API process keeps its own
counts, so with N workers or instances one person can send up to N times the
limit, and a restart clears the counts. It only stops one signed-in person
keeping a single process busy. Nothing about the question is kept.
"""
import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from threading import Lock

from fastapi import Depends, HTTPException, status

from app.api.deps import get_current_user
from app.models.user import User

MAX_REQUESTS = 60
WINDOW_SECONDS = 60.0
MAX_PEOPLE = 2000


class RequestWindow:
    """Sliding window with a fixed memory limit: the least recently seen person is forgotten first."""

    def __init__(
        self,
        *,
        limit: int = MAX_REQUESTS,
        window: float = WINDOW_SECONDS,
        people: int = MAX_PEOPLE,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit, self._window, self._people, self._clock = limit, window, people, clock
        self._seen: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = Lock()

    def retry_after(self, person: str) -> int:
        """0 when the request is allowed, otherwise the whole seconds to wait."""
        now = self._clock()
        with self._lock:
            times = self._seen.setdefault(person, deque())
            self._seen.move_to_end(person)
            while times and now - times[0] >= self._window:
                times.popleft()
            if len(times) >= self._limit:
                return max(1, math.ceil(self._window - (now - times[0])))
            times.append(now)
            while len(self._seen) > self._people:
                self._seen.popitem(last=False)
            return 0


_WINDOW = RequestWindow()


def limit_help_questions(user: User = Depends(get_current_user)) -> None:
    """Counts the real signed-in person, so View-As cannot be used to get another allowance."""
    wait = _WINDOW.retry_after(str(user.id))
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many questions. Please wait a moment, then try again.",
            headers={"Retry-After": str(wait)},
        )
