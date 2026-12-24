from __future__ import annotations

import os
import select
import sys

import pytest

from chicago_scraper.input import KeyAction, TerminalInputController


def test_emit_char_maps_case_insensitive_keys_and_ignores_others() -> None:
    ctrl = TerminalInputController()
    seen: list[KeyAction] = []
    ctrl.set_on_action(seen.append)

    ctrl._emit_char("p")
    ctrl._emit_char("S")
    ctrl._emit_char("R")
    ctrl._emit_char("x")
    ctrl._emit_char("Q")

    assert seen == [KeyAction.PAUSE, KeyAction.SKIP, KeyAction.RESUME, KeyAction.QUIT]
    assert ctrl.poll_action() == KeyAction.PAUSE
    assert ctrl.poll_action() == KeyAction.SKIP
    assert ctrl.poll_action() == KeyAction.RESUME
    assert ctrl.poll_action() == KeyAction.QUIT
    assert ctrl.poll_action() is None


def test_non_tty_context_manager_and_wait_timeout() -> None:
    ctrl = TerminalInputController()
    with ctrl:
        assert ctrl.poll_action() is None
        assert ctrl.wait_for_action(timeout=0.01) is None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX PTY test")
def test_terminal_input_controller_live_pty(monkeypatch: pytest.MonkeyPatch) -> None:
    import pty
    import termios

    master_fd, slave_fd = pty.openpty()
    try:
        original_attrs = termios.tcgetattr(slave_fd)
        with os.fdopen(slave_fd, "rb", buffering=0, closefd=False) as slave_file:
            monkeypatch.setattr(sys, "stdin", slave_file)
            ctrl = TerminalInputController(poll_interval=0.01)

            with ctrl:
                active_attrs = termios.tcgetattr(slave_fd)
                # cbreak clears both ICANON (line buffering) and ECHO
                assert (active_attrs[3] & termios.ICANON) == 0
                assert (active_attrs[3] & termios.ECHO) == 0

                os.write(master_fd, b"psRq")
                received = [ctrl.wait_for_action(timeout=1.0) for _ in range(4)]
                assert received == [
                    KeyAction.PAUSE,
                    KeyAction.SKIP,
                    KeyAction.RESUME,
                    KeyAction.QUIT,
                ]

                # Nothing should have been echoed back to the PTY master
                ready, _, _ = select.select([master_fd], [], [], 0.05)
                assert ready == []

            # Terminal attributes must be restored cleanly after exit
            restored_attrs = termios.tcgetattr(slave_fd)
            assert restored_attrs == original_attrs
    finally:
        os.close(master_fd)
        os.close(slave_fd)
