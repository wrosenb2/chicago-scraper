from __future__ import annotations

from collections import deque
from collections.abc import Callable
from types import TracebackType
from typing import Any

from rich.console import Console

from chicago_scraper.input import KeyAction


class FakePage:
    """Minimal Playwright Page stub for deterministic unit testing."""

    def __init__(self) -> None:
        self.url: str = "about:blank"
        self.goto_calls: list[tuple[str, dict[str, Any]]] = []
        self.reload_calls: list[dict[str, Any]] = []
        self.closed: bool = False

    def goto(self, url: str, **kwargs: Any) -> None:
        self.url = url
        self.goto_calls.append((url, kwargs))

    def reload(self, **kwargs: Any) -> None:
        self.reload_calls.append(kwargs)


class FakeClock:
    """Controllable monotonic clock for fast backoff & timing tests."""

    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeInputController:
    """Deterministic InputController driven by queued actions and optional wait hooks."""

    def __init__(
        self,
        clock: FakeClock | None = None,
        *,
        initial_actions: list[KeyAction] | None = None,
        on_wait: Callable[[FakeInputController, float | None], KeyAction | None] | None = None,
    ) -> None:
        self.clock = clock or FakeClock()
        self._queue: deque[KeyAction] = deque(initial_actions or [])
        self._on_wait = on_wait
        self._on_action: Callable[[KeyAction], None] | None = None
        self.entered = False
        self.exited = False
        self.wait_calls: list[float | None] = []

    def push(self, action: KeyAction) -> None:
        self._queue.append(action)
        if self._on_action is not None:
            self._on_action(action)

    def set_on_action(self, callback: Callable[[KeyAction], None] | None) -> None:
        self._on_action = callback

    def __enter__(self) -> FakeInputController:
        self.entered = True
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.exited = True

    def poll_action(self) -> KeyAction | None:
        if self._queue:
            return self._queue.popleft()
        return None

    def wait_for_action(self, timeout: float | None = None) -> KeyAction | None:
        self.wait_calls.append(timeout)
        if self._queue:
            return self._queue.popleft()
        if self._on_wait is not None:
            result = self._on_wait(self, timeout)
            if result is not None:
                return result
        if timeout is not None:
            self.clock.advance(timeout)
            return None
        raise RuntimeError(
            "FakeInputController.wait_for_action(timeout=None) called with no queued action"
        )


def make_test_console() -> Console:
    return Console(record=True, width=100, force_terminal=False)
