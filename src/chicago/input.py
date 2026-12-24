from __future__ import annotations

import contextlib
import io
import os
import queue
import sys
import threading
import time
from collections.abc import Callable
from enum import StrEnum
from types import TracebackType
from typing import Any, Protocol

try:
    import select
    import termios
    import tty

    _HAS_POSIX_TTY = True
except ImportError:  # pragma: no cover - Windows fallback
    _HAS_POSIX_TTY = False

_HAS_MSVCRT = sys.platform == "win32"


class KeyAction(StrEnum):
    """Supported interactive keyboard controls."""

    PAUSE = "p"
    RESUME = "r"
    SKIP = "s"
    QUIT = "q"


_KEY_MAP: dict[str, KeyAction] = {
    "p": KeyAction.PAUSE,
    "r": KeyAction.RESUME,
    "s": KeyAction.SKIP,
    "q": KeyAction.QUIT,
}


class InputController(Protocol):
    """Abstract interface for receiving non-blocking keyboard commands."""

    def set_on_action(self, callback: Callable[[KeyAction], None] | None) -> None:
        """Register an optional callback invoked immediately when an action arrives."""
        ...

    def __enter__(self) -> InputController: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None: ...

    def poll_action(self) -> KeyAction | None:
        """Return the next queued KeyAction immediately, or None if none is pending."""
        ...

    def wait_for_action(self, timeout: float | None = None) -> KeyAction | None:
        """Wait up to ``timeout`` seconds for a KeyAction (forever if None)."""
        ...


class TerminalInputController:
    """Non-blocking single-keypress listener for interactive terminal sessions.

    On POSIX systems, switches stdin into ``cbreak`` mode (no line buffering, no
    character echo, while keeping Ctrl+C and Rich output formatting intact) and
    reads keypresses in a lightweight daemon thread. Always restores terminal
    attributes on exit. Falls back cleanly to a no-op when stdin is not a TTY.
    """

    def __init__(self, poll_interval: float = 0.05) -> None:
        self._poll_interval = poll_interval
        self._queue: queue.Queue[KeyAction] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_action: Callable[[KeyAction], None] | None = None
        self._fd: int | None = None
        self._saved_termios: list[Any] | None = None

    def set_on_action(self, callback: Callable[[KeyAction], None] | None) -> None:
        self._on_action = callback

    def _emit_char(self, ch: str) -> None:
        action = _KEY_MAP.get(ch.lower())
        if action is None:
            return
        self._queue.put(action)
        callback = self._on_action
        if callback is not None:
            # Never allow a UI notification error to kill the input listener thread.
            with contextlib.suppress(Exception):
                callback(action)

    def _get_tty_fd(self) -> int | None:
        stdin = sys.stdin
        if stdin is None:
            return None
        try:
            fd = stdin.fileno()
        except (AttributeError, io.UnsupportedOperation, OSError, ValueError):
            return None
        try:
            if not os.isatty(fd):
                return None
        except OSError:
            return None
        return fd

    def __enter__(self) -> TerminalInputController:
        self._stop_event.clear()
        fd = self._get_tty_fd()
        if fd is None:
            return self

        if _HAS_POSIX_TTY:
            try:
                self._saved_termios = termios.tcgetattr(fd)
                tty.setcbreak(fd)
                self._fd = fd
            except termios.error:
                self._saved_termios = None
                self._fd = None
                return self

            self._thread = threading.Thread(
                target=self._posix_reader_loop,
                args=(fd,),
                name="chicago-scraper-input",
                daemon=True,
            )
            self._thread.start()
        elif _HAS_MSVCRT:  # pragma: no cover - Windows fallback
            self._thread = threading.Thread(
                target=self._windows_reader_loop,
                name="chicago-scraper-input",
                daemon=True,
            )
            self._thread.start()

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self._stop_event.set()
        try:
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=0.5)
        finally:
            self._thread = None
            if _HAS_POSIX_TTY and self._fd is not None and self._saved_termios is not None:
                with contextlib.suppress(termios.error):
                    termios.tcsetattr(self._fd, termios.TCSADRAIN, self._saved_termios)
            self._fd = None
            self._saved_termios = None

    def _posix_reader_loop(self, fd: int) -> None:
        while not self._stop_event.is_set():
            try:
                ready, _, _ = select.select([fd], [], [], self._poll_interval)
            except (OSError, ValueError):
                break
            if not ready:
                continue
            try:
                raw = os.read(fd, 1)
            except OSError:
                break
            if not raw:
                break
            ch = raw.decode("utf-8", errors="ignore")
            if ch:
                self._emit_char(ch)

    def _windows_reader_loop(self) -> None:  # pragma: no cover - Windows fallback
        if sys.platform == "win32":
            import msvcrt

            while not self._stop_event.is_set():
                if msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch:
                        self._emit_char(ch)
                else:
                    time.sleep(self._poll_interval)

    def poll_action(self) -> KeyAction | None:
        try:
            return self._queue.get_nowait()
        except queue.Empty:
            return None

    def wait_for_action(self, timeout: float | None = None) -> KeyAction | None:
        if timeout is None:
            while not self._stop_event.is_set():
                try:
                    return self._queue.get(timeout=0.1)
                except queue.Empty:
                    continue
            return None
        if timeout <= 0:
            return self.poll_action()
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
