from __future__ import annotations

import io

from rich.console import Console

from chicago_scraper.tui import Dashboard
from chicago_scraper.types import SequenceStatus
from tests.conftest import FakeClock, make_test_console


def _render_text(dashboard: Dashboard) -> str:
    console = make_test_console()
    console.print(dashboard)
    return console.export_text()


def test_dashboard_renders_progress_totals_and_running_controls() -> None:
    clock = FakeClock(0.0)
    dash = Dashboard(console=make_test_console(), monotonic_fn=clock, bell_on_intervention=False)
    t1 = dash.add_sequence("Listings", total=None)
    dash.add_sequence("Details", total=None)

    dash.start_sequence(t1, total=5)
    dash.record_success(t1)
    dash.record_success(t1)
    dash.record_failure(t1)
    dash.set_running("Scraping target #3...")
    clock.advance(65.0)

    out = _render_text(dash)
    assert "RUNNING" in out
    assert "Items Recorded: 2" in out
    assert "Failures: 1" in out
    assert "01:05" in out
    assert "Listings" in out
    assert "3/5" in out
    assert "Details" in out
    assert "0/?" in out
    assert "[P] Pause" in out
    assert "[Q] Quit" in out
    assert "[R] Resume" not in out


def test_dashboard_renders_human_intervention_message_and_detail() -> None:
    dash = Dashboard(console=make_test_console(), bell_on_intervention=False)
    dash.add_sequence("Listings", total=3)
    dash.set_intervention("CAPTCHA detected!", detail="Solve the image grid and press R.")

    out = _render_text(dash)
    assert "ACTION REQUIRED" in out
    assert "CAPTCHA detected!" in out
    assert "Solve the image grid and press R." in out
    assert "[R] Resume" in out
    assert "[S] Skip Target" in out
    assert "[Q] Quit" in out
    assert "[P] Pause" not in out


def test_dashboard_renders_paused_and_aborted_states() -> None:
    dash = Dashboard(console=make_test_console(), bell_on_intervention=False)
    t1 = dash.add_sequence("Listings", total=3)
    dash.start_sequence(t1, total=3)

    dash.set_paused(allow_skip=False)
    paused_out = _render_text(dash)
    assert "PAUSED" in paused_out
    assert "[R] Resume" in paused_out
    assert "[S] Skip Target" not in paused_out
    assert "[Q] Quit" in paused_out

    dash.set_paused(allow_skip=True)
    paused_skip_out = _render_text(dash)
    assert "[S] Skip Target" in paused_skip_out

    dash.finish_sequence(t1, SequenceStatus.ABORTED)
    dash.set_aborted("Fatal site error")
    aborted_out = _render_text(dash)
    assert "ABORTED" in aborted_out
    assert "Fatal site error" in aborted_out


def test_dashboard_escapes_brackets_in_sequence_description() -> None:
    dash = Dashboard(console=make_test_console(), bell_on_intervention=False)
    t1 = dash.add_sequence("Listings [2026] [red]", total=2)
    dash.start_sequence(t1, total=2)

    out = _render_text(dash)
    assert "Listings [2026] [red]" in out


def test_dashboard_rolling_event_log_and_atomic_pending_notice() -> None:
    clock = FakeClock(0.0)
    dash = Dashboard(
        console=make_test_console(),
        monotonic_fn=clock,
        bell_on_intervention=False,
        max_log_entries=2,
    )
    dash.add_log("event one", style="yellow")
    clock.advance(5.0)
    dash.add_log("event two", style="red")
    clock.advance(5.0)
    dash.add_log("event three", style="green")

    dash.request_pending_notice("Pause requested...")
    out_running = _render_text(dash)
    assert "Recent Events" in out_running
    assert "event one" not in out_running  # bounded to max_log_entries=2
    assert "event two" in out_running
    assert "event three" in out_running
    assert "Pause requested..." in out_running

    # request_pending_notice is ignored while paused or done
    dash.set_paused()
    dash.request_pending_notice("Should not appear")
    assert "Should not appear" not in _render_text(dash)


def test_dashboard_emits_bel_on_intervention_for_terminal() -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=True)
    dash = Dashboard(console=console, bell_on_intervention=True)
    dash.set_intervention("CAPTCHA detected!", detail="Please solve it.")
    assert "\x07" in buf.getvalue()

    # No BEL when disabled or when not writing to a terminal
    buf_muted = io.StringIO()
    console_muted = Console(file=buf_muted, force_terminal=True)
    dash_muted = Dashboard(console=console_muted, bell_on_intervention=False)
    dash_muted.set_intervention("CAPTCHA detected!")
    assert "\x07" not in buf_muted.getvalue()

    buf_non_tty = io.StringIO()
    console_non_tty = Console(file=buf_non_tty, force_terminal=False)
    dash_non_tty = Dashboard(console=console_non_tty, bell_on_intervention=True)
    dash_non_tty.set_intervention("CAPTCHA detected!")
    assert "\x07" not in buf_non_tty.getvalue()
