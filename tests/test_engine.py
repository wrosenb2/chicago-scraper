from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from chicago_scraper import (
    CallbackPageScraper,
    ChicagoTriple,
    RecoverableTargetError,
    RequireHumanIntervention,
    SequenceStatus,
    SkippedTarget,
    SkipTarget,
    UnrecoverableTargetError,
    UrlListTargetSequence,
    chicago_scrape,
)
from chicago_scraper.engine import _ScrapeRunner
from chicago_scraper.input import KeyAction
from tests.conftest import FakeClock, FakeInputController, FakePage, make_test_console


class ScriptedSequence:
    """Configurable TargetSequence test double."""

    def __init__(
        self,
        urls: list[str],
        desc: str = "Seq",
        *,
        delay: float | Callable[[], float] = 0.0,
        on_advance: Callable[[FakePage, int, int], None] | None = None,
        on_reload: Callable[[FakePage, int, int], None] | None = None,
        on_check: Callable[[FakePage, int], None] | None = None,
        estimate_fn: Callable[[FakePage, int], int | None] | None = None,
    ) -> None:
        self.urls = urls
        self._desc = desc
        self._delay = delay
        self._on_advance = on_advance
        self._on_reload = on_reload
        self._on_check = on_check
        self._estimate_fn = estimate_fn

        self.advance_calls: list[int] = []
        self.reload_calls: list[int] = []
        self.check_calls: int = 0
        self.delay_calls: int = 0

    def description(self) -> str:
        return self._desc

    def advance(self, page: Any, current_index: int = -1) -> None:
        self.advance_calls.append(current_index)
        call_num = len(self.advance_calls)
        if self._on_advance is not None:
            self._on_advance(page, current_index, call_num)
        next_index = current_index + 1
        if next_index >= len(self.urls):
            raise StopIteration
        page.goto(self.urls[next_index])

    def reload(self, page: Any, current_index: int = 0) -> None:
        self.reload_calls.append(current_index)
        call_num = len(self.reload_calls)
        if self._on_reload is not None:
            self._on_reload(page, current_index, call_num)
        page.reload()

    def check(self, page: Any) -> None:
        self.check_calls += 1
        if self._on_check is not None:
            self._on_check(page, self.check_calls)

    def estimate_remaining(self, page: Any, current_index: int = -1) -> int | None:
        if self._estimate_fn is not None:
            return self._estimate_fn(page, current_index)
        return max(0, len(self.urls) - (current_index + 1))

    def delay_seconds(self) -> float:
        self.delay_calls += 1
        if callable(self._delay):
            return self._delay()
        return self._delay


def run_engine(
    page: FakePage,
    *triples: ChicagoTriple,
    sequence_delay: float = 0.0,
    input_controller: FakeInputController | None = None,
    clock: FakeClock | None = None,
):
    clk = clock or FakeClock()
    ctrl = input_controller or FakeInputController(clock=clk)
    console = make_test_console()
    runner = _ScrapeRunner(
        page,  # type: ignore[arg-type]
        triples,
        sequence_delay=sequence_delay,
        console=console,
        input_controller=ctrl,
        monotonic_fn=clk,
        bell_on_intervention=False,
        refresh_per_second=4.0,
    )
    return runner.run(), console, ctrl, clk


def test_validation_rejects_non_triple() -> None:
    page = FakePage()
    with pytest.raises(TypeError, match="ChicagoTriple"):
        chicago_scrape(page, "not a triple")  # type: ignore[arg-type]


def test_validation_rejects_negative_backoff() -> None:
    page = FakePage()
    seq = UrlListTargetSequence(["https://a.test"])
    scraper = CallbackPageScraper(lambda p: None)
    with pytest.raises(ValueError, match="non-negative"):
        chicago_scrape(page, ChicagoTriple(seq, scraper, backoff=[1.0, -2.0]))  # type: ignore[arg-type]


def test_empty_args_returns_empty_summary() -> None:
    page = FakePage()
    summary, _, ctrl, _ = run_engine(page)
    assert summary.total_items == 0
    assert summary.total_failures == 0
    assert summary.stopped_by_user is False
    assert summary.sequences == []
    assert ctrl.entered and ctrl.exited


def test_multi_sequence_happy_path_and_indeterminate_estimate() -> None:
    page = FakePage()
    scraped: list[str] = []

    seq1 = ScriptedSequence(["https://a.test/1", "https://a.test/2"], desc="First")
    seq2 = ScriptedSequence(
        ["https://b.test/1"],
        desc="Second",
        estimate_fn=lambda p, idx: None,  # indeterminate progress bar
    )

    summary, console, _, _ = run_engine(
        page,
        ChicagoTriple(seq1, CallbackPageScraper(lambda p: scraped.append(p.url))),
        ChicagoTriple(seq2, CallbackPageScraper(lambda p: scraped.append(p.url))),
    )

    assert scraped == ["https://a.test/1", "https://a.test/2", "https://b.test/1"]
    assert summary.total_items == 3
    assert summary.total_failures == 0
    assert summary.stopped_by_user is False
    assert [s.status for s in summary.sequences] == [
        SequenceStatus.COMPLETED,
        SequenceStatus.COMPLETED,
    ]
    assert [s.items_recorded for s in summary.sequences] == [2, 1]
    rendered = console.export_text()
    assert "First" in rendered
    assert "Second" in rendered


def test_recoverable_error_during_advance_retries_advance_not_reload() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    advance_attempts_for_0 = 0

    def on_advance(p: FakePage, current_index: int, call_num: int) -> None:
        nonlocal advance_attempts_for_0
        if current_index == -1:
            advance_attempts_for_0 += 1
            if advance_attempts_for_0 <= 2:
                raise RecoverableTargetError("temporary nav timeout")

    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1"],
        on_advance=on_advance,
    )
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(
            seq,
            CallbackPageScraper(lambda p: scraped.append(p.url)),
            backoff=[2.0, 3.0, 5.0],
        ),
        clock=clock,
    )

    assert scraped == ["https://a.test/0", "https://a.test/1"]
    assert seq.reload_calls == []  # advance failures MUST retry advance, not reload
    assert seq.advance_calls == [-1, -1, -1, 0, 1]
    assert summary.total_items == 2
    assert summary.total_failures == 0
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 5.0  # 2.0s + 3.0s


def test_recoverable_error_during_advance_exhausts_backoff_and_skips() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []

    def on_advance(p: FakePage, current_index: int, call_num: int) -> None:
        if current_index == -1:
            raise RecoverableTargetError("always fails for target 0")

    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1"],
        on_advance=on_advance,
    )
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(
            seq,
            CallbackPageScraper(lambda p: scraped.append(p.url)),
            backoff=[1.0, 2.0],
        ),
        clock=clock,
    )

    assert scraped == ["https://a.test/1"]
    assert seq.reload_calls == []
    # Initial attempt + 2 retries at current_index=-1, then index 0, then 1 (StopIteration)
    assert seq.advance_calls == [-1, -1, -1, 0, 1]
    assert summary.total_items == 1
    assert summary.total_failures == 1
    assert summary.sequences[0].failures == 1
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 3.0


def test_recoverable_error_during_check_and_scrape_retries_via_reload() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    check_fail_once = True
    scrape_fail_once = True

    def on_check(p: FakePage, call_num: int) -> None:
        nonlocal check_fail_once
        if p.url == "https://a.test/0" and check_fail_once:
            check_fail_once = False
            raise RecoverableTargetError("stale DOM")

    def do_scrape(p: Any) -> None:
        nonlocal scrape_fail_once
        if p.url == "https://a.test/0" and scrape_fail_once:
            scrape_fail_once = False
            raise RecoverableTargetError("missing widget")
        scraped.append(p.url)

    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"], on_check=on_check)
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(do_scrape), backoff=[1.5, 2.5, 5.0]),
        clock=clock,
    )

    assert scraped == ["https://a.test/0", "https://a.test/1"]
    assert seq.reload_calls == [0, 0]
    assert summary.total_items == 2
    assert summary.total_failures == 0
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 4.0  # 1.5 + 2.5


def test_recoverable_error_exhausted_during_scrape_becomes_skip() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []

    def do_scrape(p: Any) -> None:
        if p.url == "https://a.test/0":
            raise RecoverableTargetError("flaky forever")
        scraped.append(p.url)

    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"])
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(do_scrape), backoff=[0.5, 1.0]),
        clock=clock,
    )

    assert scraped == ["https://a.test/1"]
    assert seq.reload_calls == [0, 0]
    assert summary.total_items == 1
    assert summary.total_failures == 1
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 1.5


def test_empty_backoff_skips_immediately_on_recoverable_error() -> None:
    page = FakePage()
    seq = ScriptedSequence(
        ["https://a.test/0"],
        on_check=lambda p, n: (_ for _ in ()).throw(RecoverableTargetError("boom")),
    )
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None), backoff=[]),
    )
    assert seq.reload_calls == []
    assert summary.total_items == 0
    assert summary.total_failures == 1


def test_skip_target_does_not_retry() -> None:
    page = FakePage()
    scraped: list[str] = []

    def on_advance(p: FakePage, idx: int, call_num: int) -> None:
        if idx == -1:
            raise SkipTarget("404 in advance")

    def on_check(p: FakePage, call_num: int) -> None:
        if p.url == "https://a.test/1":
            raise SkipTarget("404 in check")

    def do_scrape(p: Any) -> None:
        if p.url == "https://a.test/2":
            raise SkipTarget("missing record in scrape")
        scraped.append(p.url)

    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1", "https://a.test/2", "https://a.test/3"],
        on_advance=on_advance,
        on_check=on_check,
    )
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(do_scrape), backoff=[5.0, 10.0]),
    )

    assert scraped == ["https://a.test/3"]
    assert seq.reload_calls == []
    assert summary.total_items == 1
    assert summary.total_failures == 3


def test_human_intervention_during_advance_assumes_on_target_page() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    intervention_snapshots: list[str] = []
    console = make_test_console()

    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1"],
        on_advance=lambda p, idx, n: (
            (_ for _ in ()).throw(
                RequireHumanIntervention("Login required", detail="Sign in and press R")
            )
            if idx == -1
            else None
        ),
    )

    runner_ref: list[_ScrapeRunner] = []

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        # Capture what the operator sees while waiting for intervention.
        snap_console = make_test_console()
        snap_console.print(runner_ref[0]._dashboard)
        intervention_snapshots.append(snap_console.export_text())
        # Simulate the human manually navigating / solving captcha in the browser
        page.url = "https://a.test/0-after-human"
        return KeyAction.RESUME

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)
    runner = _ScrapeRunner(
        page,  # type: ignore[arg-type]
        (ChicagoTriple(seq, CallbackPageScraper(lambda p: scraped.append(p.url))),),
        console=console,
        input_controller=ctrl,
        monotonic_fn=clock,
        bell_on_intervention=False,
        refresh_per_second=4.0,
    )
    runner_ref.append(runner)
    summary = runner.run()

    # Should NOT re-call advance for index -1 or reload; goes straight to check -> scrape
    assert seq.advance_calls == [-1, 0, 1]
    assert seq.reload_calls == []
    assert scraped == ["https://a.test/0-after-human", "https://a.test/1"]
    assert summary.total_items == 2
    assert summary.total_failures == 0
    assert len(intervention_snapshots) == 1
    assert "Login required" in intervention_snapshots[0]
    assert "Sign in and press R" in intervention_snapshots[0]
    assert "ACTION REQUIRED" in intervention_snapshots[0]


def test_human_intervention_loops_until_check_passes_and_ignores_stale_resume() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    check_attempts = 0
    waits_seen = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal waits_seen
        waits_seen += 1
        return KeyAction.RESUME

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)

    def on_check(p: FakePage, call_num: int) -> None:
        nonlocal check_attempts
        check_attempts += 1
        if check_attempts == 1:
            # Queue a stray RESUME before intervention — engine must discard it and still wait
            ctrl.push(KeyAction.RESUME)
            raise RequireHumanIntervention("Captcha #1", detail="Solve puzzle 1")
        if check_attempts == 2:
            raise RequireHumanIntervention("Captcha #2", detail="Still seeing captcha")

    seq = ScriptedSequence(["https://a.test/0"], on_check=on_check)
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: scraped.append(p.url))),
        input_controller=ctrl,
        clock=clock,
    )

    assert waits_seen == 2
    assert check_attempts == 3
    assert seq.reload_calls == []
    assert scraped == ["https://a.test/0"]
    assert summary.total_items == 1


def test_unrecoverable_error_halts_all_sequences() -> None:
    page = FakePage()
    seq2_touched = False

    def fail_on_second_target(p: FakePage, call_num: int) -> None:
        if p.url == "https://a.test/1":
            raise UnrecoverableTargetError("Account banned")

    def touch_seq2(p: FakePage, idx: int, call_num: int) -> None:
        nonlocal seq2_touched
        seq2_touched = True

    seq1 = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1"],
        desc="Seq 1",
        on_check=fail_on_second_target,
    )
    seq2 = ScriptedSequence(["https://b.test/0"], desc="Seq 2", on_advance=touch_seq2)

    with pytest.raises(UnrecoverableTargetError, match="Account banned"):
        run_engine(
            page,
            ChicagoTriple(seq1, CallbackPageScraper(lambda p: None)),
            ChicagoTriple(seq2, CallbackPageScraper(lambda p: None)),
        )

    assert seq2_touched is False


def test_unexpected_exception_wrapped_as_unrecoverable_and_halts_all() -> None:
    page = FakePage()
    seq2_touched = False

    def bad_scrape(p: Any) -> None:
        raise RuntimeError("boom in user scraper")

    def touch_seq2(p: FakePage, idx: int, call_num: int) -> None:
        nonlocal seq2_touched
        seq2_touched = True

    seq1 = ScriptedSequence(["https://a.test/0"], desc="Seq 1")
    seq2 = ScriptedSequence(["https://b.test/0"], desc="Seq 2", on_advance=touch_seq2)

    with pytest.raises(UnrecoverableTargetError) as exc_info:
        run_engine(
            page,
            ChicagoTriple(seq1, CallbackPageScraper(bad_scrape)),
            ChicagoTriple(seq2, CallbackPageScraper(lambda p: None)),
        )

    assert isinstance(exc_info.value.__cause__, RuntimeError)
    assert seq2.advance_calls == []
    assert seq2_touched is False


def test_pause_resume_and_ignore_resume_while_running() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    paused_wait_count = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal paused_wait_count
        paused_wait_count += 1
        if paused_wait_count == 1:
            # Pressing P while already paused should be ignored
            return KeyAction.PAUSE
        return KeyAction.RESUME

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)

    def do_scrape(p: Any) -> None:
        scraped.append(p.url)
        if p.url == "https://a.test/0":
            # Stray R while running is ignored; P triggers pause before next target
            ctrl.push(KeyAction.RESUME)
            ctrl.push(KeyAction.PAUSE)

    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"])
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(do_scrape)),
        input_controller=ctrl,
        clock=clock,
    )

    assert paused_wait_count == 2
    assert scraped == ["https://a.test/0", "https://a.test/1"]
    assert summary.total_items == 2
    assert summary.stopped_by_user is False


def test_quit_key_exits_cleanly_without_closing_page() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    ctrl = FakeInputController(clock=clock)

    def do_scrape(p: Any) -> None:
        scraped.append(p.url)
        if p.url == "https://a.test/0":
            ctrl.push(KeyAction.QUIT)

    seq1 = ScriptedSequence(["https://a.test/0", "https://a.test/1"], desc="Seq 1")
    seq2 = ScriptedSequence(["https://b.test/0"], desc="Seq 2")

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq1, CallbackPageScraper(do_scrape)),
        ChicagoTriple(seq2, CallbackPageScraper(lambda p: scraped.append(p.url))),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/0"]
    assert summary.stopped_by_user is True
    assert summary.total_items == 1
    assert summary.sequences[0].status == SequenceStatus.STOPPED
    assert summary.sequences[1].status == SequenceStatus.QUEUED
    assert page.closed is False


def test_quit_during_backoff_sleep_exits_immediately() -> None:
    page = FakePage()
    clock = FakeClock()
    wait_counter = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal wait_counter
        wait_counter += 1
        if wait_counter == 2:
            return KeyAction.QUIT
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)
    seq = ScriptedSequence(
        ["https://a.test/0"],
        on_check=lambda p, n: (_ for _ in ()).throw(RecoverableTargetError("retry me")),
    )

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None), backoff=[30.0]),
        input_controller=ctrl,
        clock=clock,
    )

    assert summary.stopped_by_user is True
    assert seq.reload_calls == []
    # Exited after ~0.1s instead of waiting the full 30s
    assert clock.now - 100.0 < 1.0


def test_pause_and_resume_during_backoff_sleep() -> None:
    page = FakePage()
    clock = FakeClock()
    fail_once = True
    scraped: list[str] = []
    phase = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal phase
        phase += 1
        if phase == 2:
            # Pause during backoff countdown
            return KeyAction.PAUSE
        if phase == 3:
            # Resume from pause
            return KeyAction.RESUME
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)

    def on_check(p: FakePage, call_num: int) -> None:
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RecoverableTargetError("transient")

    seq = ScriptedSequence(["https://a.test/0"], on_check=on_check)
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(
            seq,
            CallbackPageScraper(lambda p: scraped.append(p.url)),
            backoff=[0.5],
        ),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/0"]
    assert seq.reload_calls == [0]
    assert summary.total_items == 1
    assert summary.stopped_by_user is False


def test_keyboard_interrupt_exits_cleanly() -> None:
    page = FakePage()
    seq = ScriptedSequence(
        ["https://a.test/0"],
        on_check=lambda p, n: (_ for _ in ()).throw(KeyboardInterrupt()),
    )

    summary, _, ctrl, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None)),
    )

    assert summary.stopped_by_user is True
    assert summary.sequences[0].status == SequenceStatus.STOPPED
    assert ctrl.exited is True


def test_validation_rejects_negative_sequence_delay() -> None:
    page = FakePage()
    seq = UrlListTargetSequence(["https://a.test"])
    scraper = CallbackPageScraper(lambda p: None)
    with pytest.raises(ValueError, match="non-negative"):
        chicago_scrape(page, ChicagoTriple(seq, scraper), delay=-1.0)  # type: ignore[arg-type]


def test_default_target_delay_waits_between_targets_only() -> None:
    page = FakePage()
    clock = FakeClock()
    seq = UrlListTargetSequence(
        ["https://a.test/0", "https://a.test/1", "https://a.test/2"],
        description="Default delay",
    )
    assert seq.delay_seconds() == 2.0

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None)),
        sequence_delay=0.0,
        clock=clock,
    )

    assert summary.total_items == 3
    # 3 targets -> 2 inter-target gaps * 2.0s = 4.0s (no wait before first or after last)
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 4.0


def test_dynamic_target_delay_called_per_gap() -> None:
    page = FakePage()
    clock = FakeClock()
    delays = iter([1.0, 2.5])
    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1", "https://a.test/2"],
        delay=lambda: next(delays),
    )

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None)),
        clock=clock,
    )

    assert summary.total_items == 3
    assert seq.delay_calls == 2
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 3.5


def test_duck_typed_sequence_without_delay_seconds_defaults_to_two_seconds() -> None:
    page = FakePage()
    clock = FakeClock()

    class MinimalDuckSequence:
        def __init__(self) -> None:
            self._urls = ["https://a.test/0", "https://a.test/1"]

        def description(self) -> str:
            return "Duck"

        def advance(self, pg: Any, current_index: int = -1) -> None:
            nxt = current_index + 1
            if nxt >= len(self._urls):
                raise StopIteration
            pg.goto(self._urls[nxt])

        def reload(self, pg: Any, current_index: int = 0) -> None:
            pg.reload()

        def check(self, pg: Any) -> None:
            pass

        def estimate_remaining(self, pg: Any, current_index: int = -1) -> int:
            return max(0, len(self._urls) - (current_index + 1))

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(MinimalDuckSequence(), CallbackPageScraper(lambda p: None)),  # type: ignore[arg-type]
        clock=clock,
    )

    assert summary.total_items == 2
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 2.0


def test_sequence_delay_default_and_custom_between_sequences_only() -> None:
    page = FakePage()
    clock = FakeClock()
    ctrl = FakeInputController(clock=clock)
    console = make_test_console()

    seq1 = ScriptedSequence(["https://a.test/0"], desc="Seq 1", delay=0.0)
    seq2 = ScriptedSequence(["https://b.test/0"], desc="Seq 2", delay=0.0)
    seq3 = ScriptedSequence(["https://c.test/0"], desc="Seq 3", delay=0.0)

    # Default sequence_delay on _ScrapeRunner is 5.0s: 2 gaps between 3 sequences -> 10.0s
    runner = _ScrapeRunner(
        page,  # type: ignore[arg-type]
        (
            ChicagoTriple(seq1, CallbackPageScraper(lambda p: None)),
            ChicagoTriple(seq2, CallbackPageScraper(lambda p: None)),
            ChicagoTriple(seq3, CallbackPageScraper(lambda p: None)),
        ),
        console=console,
        input_controller=ctrl,
        monotonic_fn=clock,
        bell_on_intervention=False,
        refresh_per_second=4.0,
    )
    summary = runner.run()
    assert summary.total_items == 3
    assert pytest.approx(clock.now - 100.0, abs=0.05) == 10.0

    # Single sequence should not wait for sequence_delay at all
    clock2 = FakeClock()
    summary2, _, _, _ = run_engine(
        page,
        ChicagoTriple(
            ScriptedSequence(["https://solo.test/0"], delay=0.0),
            CallbackPageScraper(lambda p: None),
        ),
        sequence_delay=5.0,
        clock=clock2,
    )
    assert summary2.total_items == 1
    assert pytest.approx(clock2.now - 100.0, abs=0.05) == 0.0


def test_quit_during_inter_target_delay_stops_before_next_target() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    waits = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal waits
        waits += 1
        if waits == 2:
            return KeyAction.QUIT
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)
    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"], delay=10.0)

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: scraped.append(p.url))),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/0"]
    assert summary.stopped_by_user is True
    assert summary.sequences[0].status == SequenceStatus.STOPPED
    assert clock.now - 100.0 < 1.0


def test_quit_during_inter_sequence_delay_stops_before_next_sequence() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    waits = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal waits
        waits += 1
        if waits == 2:
            return KeyAction.QUIT
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)
    seq1 = ScriptedSequence(["https://a.test/0"], desc="Seq 1", delay=0.0)
    seq2 = ScriptedSequence(["https://b.test/0"], desc="Seq 2", delay=0.0)

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq1, CallbackPageScraper(lambda p: scraped.append(p.url))),
        ChicagoTriple(seq2, CallbackPageScraper(lambda p: scraped.append(p.url))),
        sequence_delay=10.0,
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/0"]
    assert summary.stopped_by_user is True
    assert summary.sequences[0].status == SequenceStatus.COMPLETED
    assert summary.sequences[1].status == SequenceStatus.QUEUED
    assert clock.now - 100.0 < 1.0


def test_pause_and_resume_during_inter_target_delay() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    waits = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal waits
        waits += 1
        if waits == 2:
            return KeyAction.PAUSE
        if waits == 3:
            return KeyAction.RESUME
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)
    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"], delay=0.4)

    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: scraped.append(p.url))),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/0", "https://a.test/1"]
    assert summary.total_items == 2
    assert summary.stopped_by_user is False


def test_negative_delay_seconds_raises_unrecoverable() -> None:
    page = FakePage()
    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"], delay=-0.5)

    with pytest.raises(UnrecoverableTargetError, match="non-negative"):
        run_engine(page, ChicagoTriple(seq, CallbackPageScraper(lambda p: None)))


def test_skip_key_during_human_intervention_skips_target_and_continues() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []

    ctrl = FakeInputController(clock=clock, on_wait=lambda c, t: KeyAction.SKIP)

    def on_advance(p: FakePage, idx: int, call_num: int) -> None:
        if idx == -1:
            raise RequireHumanIntervention("Blocked on target 0")

    def on_check(p: FakePage, call_num: int) -> None:
        if p.url == "https://a.test/1":
            raise RequireHumanIntervention("Broken captcha on target 1")

    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1", "https://a.test/2"],
        on_advance=on_advance,
        on_check=on_check,
    )
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: scraped.append(p.url))),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/2"]
    assert summary.total_items == 1
    assert summary.total_failures == 2
    assert summary.sequences[0].last_index == 2
    assert [s.index for s in summary.sequences[0].skipped] == [0, 1]
    assert "Blocked on target 0" in summary.sequences[0].skipped[0].reason
    assert "Broken captcha on target 1" in summary.sequences[0].skipped[1].reason


def test_skip_key_while_paused_on_active_target_skips_it() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    step = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal step
        step += 1
        if step == 1:
            return KeyAction.PAUSE
        if step == 2:
            return KeyAction.SKIP
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)

    def on_check(p: FakePage, call_num: int) -> None:
        if p.url == "https://a.test/0":
            raise RecoverableTargetError("flaky target 0")

    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"], on_check=on_check)
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(
            seq,
            CallbackPageScraper(lambda p: scraped.append(p.url)),
            backoff=[5.0, 10.0],
        ),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/1"]
    assert summary.total_items == 1
    assert summary.total_failures == 1
    assert summary.sequences[0].skipped == [
        SkippedTarget(index=0, reason="Skipped by user while paused")
    ]


def test_skip_key_ignored_while_running_and_when_paused_between_targets() -> None:
    page = FakePage()
    clock = FakeClock()
    scraped: list[str] = []
    phase = 0

    def on_wait(ctrl: FakeInputController, timeout: float | None) -> KeyAction | None:
        nonlocal phase
        phase += 1
        if phase == 2:
            return KeyAction.PAUSE
        if phase == 3:
            # Paused during inter-target delay (between targets) -> SKIP should be ignored
            return KeyAction.SKIP
        if phase == 4:
            return KeyAction.RESUME
        if timeout is not None:
            clock.advance(timeout)
        return None

    ctrl = FakeInputController(clock=clock, on_wait=on_wait)

    def do_scrape(p: Any) -> None:
        scraped.append(p.url)
        if p.url == "https://a.test/0":
            # Stray SKIP while running must be ignored
            ctrl.push(KeyAction.SKIP)

    seq = ScriptedSequence(["https://a.test/0", "https://a.test/1"], delay=0.4)
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(do_scrape)),
        input_controller=ctrl,
        clock=clock,
    )

    assert scraped == ["https://a.test/0", "https://a.test/1"]
    assert summary.total_items == 2
    assert summary.total_failures == 0


def test_sequence_result_tracks_last_index_and_skipped_details() -> None:
    page = FakePage()

    def on_check(p: FakePage, call_num: int) -> None:
        if p.url == "https://a.test/1":
            raise SkipTarget("404 Not Found")
        if p.url == "https://a.test/2":
            raise RecoverableTargetError("503 Unavailable")

    seq = ScriptedSequence(
        ["https://a.test/0", "https://a.test/1", "https://a.test/2"],
        on_check=on_check,
    )
    summary, _, _, _ = run_engine(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None), backoff=[0.1]),
    )

    res = summary.sequences[0]
    assert res.last_index == 2
    assert res.items_recorded == 1
    assert res.failures == 2
    assert res.skipped[0] == SkippedTarget(index=1, reason="404 Not Found")
    assert res.skipped[1].index == 2
    assert "503 Unavailable" in res.skipped[1].reason


def test_chicago_scrape_accepts_console_and_bell_kwargs() -> None:
    page: Any = FakePage()
    console = make_test_console()
    seq = UrlListTargetSequence(["https://a.test/0"], description="Public API", delay=0.0)
    summary = chicago_scrape(
        page,
        ChicagoTriple(seq, CallbackPageScraper(lambda p: None)),
        delay=0.0,
        console=console,
        bell=False,
    )
    assert summary.total_items == 1
    assert "Public API" in console.export_text()
