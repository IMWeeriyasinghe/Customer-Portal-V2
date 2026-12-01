"""The small per-process limit on Help questions."""
from app.help_centre.throttle import RequestWindow


class _Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_the_limit_is_per_person_and_recovers():
    clock = _Clock()
    window = RequestWindow(limit=2, window=60, clock=clock)
    assert [window.retry_after("a"), window.retry_after("a")] == [0, 0]
    assert window.retry_after("a") == 60
    assert window.retry_after("b") == 0
    clock.now = 59.5
    assert window.retry_after("a") == 1
    clock.now = 60
    assert window.retry_after("a") == 0


def test_refused_requests_do_not_extend_the_wait():
    clock = _Clock()
    window = RequestWindow(limit=1, window=10, clock=clock)
    window.retry_after("a")
    for clock.now in (1, 5, 9):
        assert window.retry_after("a") > 0
    clock.now = 10
    assert window.retry_after("a") == 0


def test_memory_is_bounded():
    window = RequestWindow(limit=1, people=3)
    for person in "abcde":
        window.retry_after(person)
    assert list(window._seen) == ["c", "d", "e"]
