from __future__ import annotations

import time
from collections.abc import Callable
from enum import Enum
from typing import TYPE_CHECKING

from rich.console import Console
from rich.live import Live
from rich.progress import TaskID

from chicago_scraper.exceptions import (
    RecoverableTargetError,
    RequireHumanIntervention,
    SkipTarget,
    UnrecoverableTargetError,
)
from chicago_scraper.input import InputController, KeyAction, TerminalInputController
from chicago_scraper.tui import Dashboard, EngineState
from chicago_scraper.types import (
    DEFAULT_SEQUENCE_DELAY,
    DEFAULT_TARGET_DELAY,
    ChicagoTriple,
    PageScraper,
    ScrapeSummary,
    SequenceResult,
    SequenceStatus,
    SkippedTarget,
    TargetSequence,
)

if TYPE_CHECKING:
    from playwright.sync_api import Page


class _ControlAction(Enum):
    CONTINUE = "continue"
    SKIP = "skip"
    QUIT = "quit"


class _AdvanceOutcome(Enum):
    ADVANCED = "advanced"
    EXHAUSTED = "exhausted"
    SKIP = "skip"
    QUIT = "quit"


class _TargetOutcome(Enum):
    SUCCESS = "success"
    SKIP = "skip"
    QUIT = "quit"


class _ScrapeRunner:
    """Internal stateful runner coordinating sequences, retries, controls, and TUI."""

    def __init__(
        self,
        page: Page,
        triples: tuple[ChicagoTriple, ...],
        *,
        sequence_delay: float = DEFAULT_SEQUENCE_DELAY,
        console: Console | None = None,
        input_controller: InputController | None = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        bell_on_intervention: bool = True,
        refresh_per_second: float = 10.0,
    ) -> None:
        self._page = page
        self._triples = triples
        self._sequence_delay = float(sequence_delay)
        self._monotonic = monotonic_fn
        self._refresh_per_second = refresh_per_second

        self._dashboard = Dashboard(
            console=console,
            monotonic_fn=monotonic_fn,
            bell_on_intervention=bell_on_intervention,
        )
        self._input: InputController = (
            input_controller if input_controller is not None else TerminalInputController()
        )
        self._live: Live | None = None

        self._results: list[SequenceResult] = []
        self._task_ids: list[TaskID] = []
        for triple in self._triples:
            desc = triple.targets.description()
            self._results.append(SequenceResult(description=desc, status=SequenceStatus.QUEUED))
            self._task_ids.append(self._dashboard.add_sequence(desc, total=None))

    def _refresh(self) -> None:
        if self._live is not None:
            self._live.refresh()

    def _on_key_received(self, action: KeyAction) -> None:
        if action == KeyAction.QUIT:
            self._dashboard.request_pending_notice("Quit requested — exiting after current step...")
        elif action == KeyAction.PAUSE:
            self._dashboard.request_pending_notice(
                "Pause requested — pausing after current step..."
            )

    def _check_controls(self, *, allow_skip: bool = False) -> _ControlAction:
        """Process queued key actions at a safe checkpoint."""
        pause_requested = False
        while (action := self._input.poll_action()) is not None:
            if action == KeyAction.QUIT:
                self._dashboard.set_quitting()
                self._refresh()
                return _ControlAction.QUIT
            if action == KeyAction.PAUSE:
                pause_requested = True
            # RESUME and SKIP are ignored while actively running.
        if pause_requested:
            return self._wait_while_paused(allow_skip=allow_skip)
        return _ControlAction.CONTINUE

    def _wait_while_paused(self, *, allow_skip: bool = False) -> _ControlAction:
        """Block until the user presses R (resume), S (skip, if allowed), or Q (quit)."""
        self._dashboard.set_paused(allow_skip=allow_skip)
        self._refresh()
        while True:
            action = self._input.wait_for_action(timeout=0.1)
            if action == KeyAction.QUIT:
                self._dashboard.set_quitting()
                self._refresh()
                return _ControlAction.QUIT
            if action == KeyAction.RESUME:
                self._dashboard.set_running("Resuming collection...")
                self._refresh()
                return _ControlAction.CONTINUE
            if action == KeyAction.SKIP and allow_skip:
                self._dashboard.set_running("Skipping current target...")
                self._refresh()
                return _ControlAction.SKIP

    def _wait_for_intervention(
        self,
        exc: RequireHumanIntervention,
        *,
        seq_desc: str,
        target_index: int,
    ) -> _ControlAction:
        """Pause for human intervention until R (resume), S (skip), or Q (quit)."""
        # Honor an already-queued quit, but discard stale P/R/S keys pressed before intervention.
        while (queued := self._input.poll_action()) is not None:
            if queued == KeyAction.QUIT:
                self._dashboard.set_quitting()
                self._refresh()
                return _ControlAction.QUIT

        self._dashboard.add_log(
            f"Intervention needed on {seq_desc} target #{target_index}: {exc.message}",
            style="bold yellow",
        )
        self._dashboard.set_intervention(exc.message, exc.detail)
        self._refresh()

        while True:
            action = self._input.wait_for_action(timeout=0.1)
            if action == KeyAction.QUIT:
                self._dashboard.set_quitting()
                self._refresh()
                return _ControlAction.QUIT
            if action == KeyAction.RESUME:
                self._dashboard.add_log(
                    f"Intervention acknowledged on {seq_desc} target #{target_index}",
                    style="green",
                )
                self._dashboard.set_running("Intervention acknowledged — verifying page...")
                self._refresh()
                return _ControlAction.CONTINUE
            if action == KeyAction.SKIP:
                self._dashboard.set_running("Skipping current target...")
                self._refresh()
                return _ControlAction.SKIP

    def _interruptible_sleep(
        self,
        duration: float,
        *,
        state: EngineState,
        message_fn: Callable[[float], str],
        allow_skip: bool = False,
    ) -> _ControlAction:
        """Sleep interruptibly for ``duration`` seconds."""
        remaining = float(duration)
        if remaining <= 0:
            return self._check_controls(allow_skip=allow_skip)

        while remaining > 0:
            msg = message_fn(remaining)
            if state == EngineState.RETRYING:
                self._dashboard.set_retrying(msg)
            else:
                self._dashboard.set_running(msg)
            self._refresh()

            slice_time = min(0.1, remaining)
            t0 = self._monotonic()
            action = self._input.wait_for_action(timeout=slice_time)
            elapsed = max(0.0, self._monotonic() - t0)

            if action == KeyAction.QUIT:
                self._dashboard.set_quitting()
                self._refresh()
                return _ControlAction.QUIT
            if action == KeyAction.PAUSE:
                remaining = max(0.0, remaining - elapsed)
                ctrl = self._wait_while_paused(allow_skip=allow_skip)
                if ctrl != _ControlAction.CONTINUE:
                    return ctrl
                continue

            # When timeout expires cleanly (action is None), advance by at least slice_time
            # so constant/fake clocks still terminate deterministically.
            step_elapsed = max(elapsed, slice_time) if action is None else elapsed
            remaining = max(0.0, remaining - step_elapsed)

        return self._check_controls(allow_skip=allow_skip)

    def _sleep_with_backoff(
        self,
        delay: float,
        attempt: int,
        total_attempts: int,
        context_label: str,
    ) -> _ControlAction:
        """Sleep interruptibly for a retry backoff delay."""
        if delay <= 0:
            self._dashboard.set_retrying(
                f"{context_label} — retrying now (attempt {attempt}/{total_attempts})..."
            )
            self._refresh()
            return self._check_controls(allow_skip=True)

        return self._interruptible_sleep(
            delay,
            state=EngineState.RETRYING,
            message_fn=lambda rem: (
                f"{context_label} — retrying in {rem:.1f}s (attempt {attempt}/{total_attempts})..."
            ),
            allow_skip=True,
        )

    def _safe_delay_seconds(self, targets: TargetSequence, seq_desc: str) -> float:
        delay_fn = getattr(targets, "delay_seconds", None)
        if not callable(delay_fn):
            return DEFAULT_TARGET_DELAY
        try:
            delay = float(delay_fn())
        except UnrecoverableTargetError:
            raise
        except Exception as exc:
            raise UnrecoverableTargetError(
                f"Unexpected error in delay_seconds() for {seq_desc!r}: {exc}"
            ) from exc
        if delay < 0:
            raise UnrecoverableTargetError(
                f"Target delay_seconds() for {seq_desc!r} must be non-negative; got {delay!r}."
            )
        return delay

    def _safe_estimate_remaining(
        self,
        targets: TargetSequence,
        current_index: int,
        seq_desc: str,
    ) -> int | None:
        try:
            return targets.estimate_remaining(self._page, current_index)
        except UnrecoverableTargetError:
            raise
        except Exception as exc:
            raise UnrecoverableTargetError(
                f"Unexpected error in estimate_remaining() for {seq_desc!r}: {exc}"
            ) from exc

    def _advance_target(
        self,
        targets: TargetSequence,
        current_index: int,
        backoff: list[float],
        seq_desc: str,
    ) -> tuple[_AdvanceOutcome, str | None]:
        """Advance to the next target, retrying via advance() on RecoverableTargetError."""
        attempt = 0
        next_index = current_index + 1

        while True:
            ctrl = self._check_controls(allow_skip=attempt > 0)
            if ctrl == _ControlAction.QUIT:
                return _AdvanceOutcome.QUIT, None
            if ctrl == _ControlAction.SKIP:
                return _AdvanceOutcome.SKIP, "Skipped by user while paused"

            self._dashboard.set_running(f"{seq_desc}: advancing to target #{next_index}...")
            self._refresh()

            try:
                targets.advance(self._page, current_index)
                return _AdvanceOutcome.ADVANCED, None
            except StopIteration:
                return _AdvanceOutcome.EXHAUSTED, None
            except RecoverableTargetError as exc:
                reason = str(exc) or "recoverable error"
                if attempt >= len(backoff):
                    return (
                        _AdvanceOutcome.SKIP,
                        f"Retries exhausted during advance ({reason})",
                    )
                delay = backoff[attempt]
                attempt += 1
                self._dashboard.add_log(
                    f"Retry {attempt}/{len(backoff)} for {seq_desc} advance #{next_index}: "
                    f"{reason}",
                    style="yellow",
                )
                ctrl = self._sleep_with_backoff(
                    delay,
                    attempt,
                    len(backoff),
                    f"{seq_desc}: advance to #{next_index} failed ({reason})",
                )
                if ctrl == _ControlAction.QUIT:
                    return _AdvanceOutcome.QUIT, None
                if ctrl == _ControlAction.SKIP:
                    return _AdvanceOutcome.SKIP, "Skipped by user while paused"
            except SkipTarget as exc:
                return _AdvanceOutcome.SKIP, str(exc) or "Skipped during advance"
            except RequireHumanIntervention as exc:
                ctrl = self._wait_for_intervention(exc, seq_desc=seq_desc, target_index=next_index)
                if ctrl == _ControlAction.QUIT:
                    return _AdvanceOutcome.QUIT, None
                if ctrl == _ControlAction.SKIP:
                    return (
                        _AdvanceOutcome.SKIP,
                        f"Skipped by user during intervention ({exc.message})",
                    )
                # After human intervention, assume the browser is now on the target page.
                return _AdvanceOutcome.ADVANCED, None
            except UnrecoverableTargetError:
                raise
            except KeyboardInterrupt:
                raise
            except Exception as exc:
                raise UnrecoverableTargetError(
                    f"Unexpected error in advance() for {seq_desc!r} "
                    f"at index {current_index}: {exc}"
                ) from exc

    def _process_current_target(
        self,
        targets: TargetSequence,
        scraper: PageScraper,
        current_index: int,
        backoff: list[float],
        seq_desc: str,
    ) -> tuple[_TargetOutcome, str | None]:
        """Run check() and scrape() on the current target, retrying via reload()."""
        attempt = 0
        need_reload = False

        while True:
            ctrl = self._check_controls(allow_skip=True)
            if ctrl == _ControlAction.QUIT:
                return _TargetOutcome.QUIT, None
            if ctrl == _ControlAction.SKIP:
                return _TargetOutcome.SKIP, "Skipped by user while paused"

            try:
                if need_reload:
                    self._dashboard.set_running(
                        f"{seq_desc}: reloading target #{current_index} "
                        f"(attempt {attempt}/{len(backoff)})..."
                    )
                    self._refresh()
                    targets.reload(self._page, current_index)
                    need_reload = False

                    ctrl = self._check_controls(allow_skip=True)
                    if ctrl == _ControlAction.QUIT:
                        return _TargetOutcome.QUIT, None
                    if ctrl == _ControlAction.SKIP:
                        return _TargetOutcome.SKIP, "Skipped by user while paused"

                self._dashboard.set_running(f"{seq_desc}: checking target #{current_index}...")
                self._refresh()
                targets.check(self._page)

                ctrl = self._check_controls(allow_skip=True)
                if ctrl == _ControlAction.QUIT:
                    return _TargetOutcome.QUIT, None
                if ctrl == _ControlAction.SKIP:
                    return _TargetOutcome.SKIP, "Skipped by user while paused"

                self._dashboard.set_running(f"{seq_desc}: scraping target #{current_index}...")
                self._refresh()
                scraper.scrape(self._page)

                return _TargetOutcome.SUCCESS, None

            except RecoverableTargetError as exc:
                reason = str(exc) or "recoverable error"
                if attempt >= len(backoff):
                    return _TargetOutcome.SKIP, f"Retries exhausted ({reason})"
                delay = backoff[attempt]
                attempt += 1
                self._dashboard.add_log(
                    f"Retry {attempt}/{len(backoff)} for {seq_desc} target #{current_index}: "
                    f"{reason}",
                    style="yellow",
                )
                ctrl = self._sleep_with_backoff(
                    delay,
                    attempt,
                    len(backoff),
                    f"{seq_desc}: target #{current_index} failed ({reason})",
                )
                if ctrl == _ControlAction.QUIT:
                    return _TargetOutcome.QUIT, None
                if ctrl == _ControlAction.SKIP:
                    return _TargetOutcome.SKIP, "Skipped by user while paused"
                need_reload = True

            except SkipTarget as exc:
                return _TargetOutcome.SKIP, str(exc) or "Skipped target"

            except RequireHumanIntervention as exc:
                ctrl = self._wait_for_intervention(
                    exc, seq_desc=seq_desc, target_index=current_index
                )
                if ctrl == _ControlAction.QUIT:
                    return _TargetOutcome.QUIT, None
                if ctrl == _ControlAction.SKIP:
                    return (
                        _TargetOutcome.SKIP,
                        f"Skipped by user during intervention ({exc.message})",
                    )
                # Assume we are on the right page after intervention: re-check and scrape
                # without reloading, with a fresh retry budget.
                need_reload = False
                attempt = 0

            except UnrecoverableTargetError:
                raise
            except KeyboardInterrupt:
                raise
            except Exception as exc:
                raise UnrecoverableTargetError(
                    f"Unexpected error processing target #{current_index} in {seq_desc!r}: {exc}"
                ) from exc

    def run(self) -> ScrapeSummary:
        stopped_by_user = False
        active_seq_idx: int | None = None

        self._input.set_on_action(self._on_key_received)

        try:
            with (
                self._input,
                Live(
                    self._dashboard,
                    console=self._dashboard.console,
                    refresh_per_second=self._refresh_per_second,
                    transient=False,
                ) as live,
            ):
                self._live = live
                try:
                    for seq_idx, triple in enumerate(self._triples):
                        if self._check_controls() == _ControlAction.QUIT:
                            stopped_by_user = True
                            break

                        active_seq_idx = seq_idx
                        seq_result = self._results[seq_idx]
                        task_id = self._task_ids[seq_idx]
                        targets = triple.targets
                        scraper = triple.scraper
                        backoff = list(triple.backoff)
                        seq_desc = seq_result.description

                        seq_result.status = SequenceStatus.RUNNING
                        initial_total = self._safe_estimate_remaining(targets, -1, seq_desc)
                        self._dashboard.start_sequence(task_id, total=initial_total)
                        self._refresh()

                        current_index = -1
                        has_processed_target = False
                        last_remaining = initial_total

                        while True:
                            if has_processed_target and last_remaining != 0:
                                target_delay = self._safe_delay_seconds(targets, seq_desc)

                                def _target_wait_msg(rem: float, desc: str = seq_desc) -> str:
                                    return f"{desc}: waiting {rem:.1f}s before next target..."

                                if (
                                    target_delay > 0
                                    and self._interruptible_sleep(
                                        target_delay,
                                        state=EngineState.RUNNING,
                                        message_fn=_target_wait_msg,
                                    )
                                    == _ControlAction.QUIT
                                ):
                                    seq_result.status = SequenceStatus.STOPPED
                                    self._dashboard.finish_sequence(task_id, SequenceStatus.STOPPED)
                                    stopped_by_user = True
                                    self._refresh()
                                    break

                            adv_outcome, adv_skip_reason = self._advance_target(
                                targets, current_index, backoff, seq_desc
                            )

                            if adv_outcome == _AdvanceOutcome.EXHAUSTED:
                                seq_result.status = SequenceStatus.COMPLETED
                                self._dashboard.finish_sequence(task_id, SequenceStatus.COMPLETED)
                                self._dashboard.add_log(
                                    f"Completed {seq_desc} "
                                    f"({seq_result.items_recorded} items, "
                                    f"{seq_result.failures} failures)",
                                    style="green",
                                )
                                self._refresh()
                                break

                            if adv_outcome == _AdvanceOutcome.QUIT:
                                seq_result.status = SequenceStatus.STOPPED
                                self._dashboard.finish_sequence(task_id, SequenceStatus.STOPPED)
                                stopped_by_user = True
                                self._refresh()
                                break

                            current_index += 1
                            seq_result.last_index = current_index
                            has_processed_target = True

                            if adv_outcome == _AdvanceOutcome.SKIP:
                                reason = adv_skip_reason or "Skipped during advance"
                                seq_result.failures += 1
                                seq_result.skipped.append(
                                    SkippedTarget(index=current_index, reason=reason)
                                )
                                self._dashboard.record_failure(task_id)
                                self._dashboard.add_log(
                                    f"Skipped {seq_desc} target #{current_index}: {reason}",
                                    style="red",
                                )
                                last_remaining = self._safe_estimate_remaining(
                                    targets, current_index, seq_desc
                                )
                                self._dashboard.update_sequence_total(task_id, last_remaining)
                                self._refresh()
                                continue

                            target_outcome, target_skip_reason = self._process_current_target(
                                targets, scraper, current_index, backoff, seq_desc
                            )

                            if target_outcome == _TargetOutcome.QUIT:
                                seq_result.status = SequenceStatus.STOPPED
                                self._dashboard.finish_sequence(task_id, SequenceStatus.STOPPED)
                                stopped_by_user = True
                                self._refresh()
                                break

                            if target_outcome == _TargetOutcome.SKIP:
                                reason = target_skip_reason or "Skipped target"
                                seq_result.failures += 1
                                seq_result.skipped.append(
                                    SkippedTarget(index=current_index, reason=reason)
                                )
                                self._dashboard.record_failure(task_id)
                                self._dashboard.add_log(
                                    f"Skipped {seq_desc} target #{current_index}: {reason}",
                                    style="red",
                                )
                            else:
                                seq_result.items_recorded += 1
                                self._dashboard.record_success(task_id)

                            last_remaining = self._safe_estimate_remaining(
                                targets, current_index, seq_desc
                            )
                            self._dashboard.update_sequence_total(task_id, last_remaining)
                            self._refresh()

                        if stopped_by_user:
                            break
                        active_seq_idx = None

                        if seq_idx + 1 < len(self._triples) and self._sequence_delay > 0:
                            next_desc = self._results[seq_idx + 1].description

                            def _seq_wait_msg(rem: float, desc: str = next_desc) -> str:
                                return f"Waiting {rem:.1f}s before next sequence ({desc})..."

                            if (
                                self._interruptible_sleep(
                                    self._sequence_delay,
                                    state=EngineState.RUNNING,
                                    message_fn=_seq_wait_msg,
                                )
                                == _ControlAction.QUIT
                            ):
                                stopped_by_user = True
                                break

                except KeyboardInterrupt:
                    stopped_by_user = True
                    if active_seq_idx is not None:
                        self._results[active_seq_idx].status = SequenceStatus.STOPPED
                        self._dashboard.finish_sequence(
                            self._task_ids[active_seq_idx], SequenceStatus.STOPPED
                        )
                except UnrecoverableTargetError as fatal_exc:
                    if active_seq_idx is not None:
                        res = self._results[active_seq_idx]
                        res.status = SequenceStatus.ABORTED
                        res.error = fatal_exc
                        self._dashboard.finish_sequence(
                            self._task_ids[active_seq_idx], SequenceStatus.ABORTED
                        )
                        self._dashboard.add_log(
                            f"Aborted {res.description}: {fatal_exc}",
                            style="bold red",
                        )
                    self._dashboard.set_aborted(str(fatal_exc) or repr(fatal_exc))
                    self._refresh()
                    raise

                if stopped_by_user:
                    self._dashboard.set_done("Collection stopped by user.")
                else:
                    self._dashboard.set_done("All sequences complete.")
                self._refresh()
        finally:
            self._live = None
            self._input.set_on_action(None)

        return ScrapeSummary(
            total_items=sum(r.items_recorded for r in self._results),
            total_failures=sum(r.failures for r in self._results),
            elapsed_seconds=self._dashboard.elapsed_seconds(),
            stopped_by_user=stopped_by_user,
            sequences=self._results,
        )


def _validate_triples(args: tuple[object, ...]) -> tuple[ChicagoTriple, ...]:
    validated: list[ChicagoTriple] = []
    for idx, item in enumerate(args):
        if not isinstance(item, ChicagoTriple):
            raise TypeError(
                f"All positional arguments after 'page' must be ChicagoTriple instances; "
                f"got {type(item).__name__} at index {idx}."
            )
        for b_idx, delay in enumerate(item.backoff):
            if delay < 0:
                raise ValueError(
                    f"Backoff delays must be non-negative; got {delay!r} at "
                    f"triple[{idx}].backoff[{b_idx}]."
                )
        validated.append(item)
    return tuple(validated)


def chicago_scrape(
    page: Page,
    *args: ChicagoTriple,
    delay: float = DEFAULT_SEQUENCE_DELAY,
    console: Console | None = None,
    bell: bool = True,
) -> ScrapeSummary:
    """Run interactive, human-supervised scraping across one or more triples.

    The caller retains full ownership of ``page`` (as well as its browser and
    context) before and after this function returns.

    Args:
        page: A Playwright synchronous ``Page`` owned and configured by the caller.
        *args: One or more :class:`~chicago_scraper.ChicagoTriple` instances to
            execute sequentially.
        delay: Delay in seconds to wait between consecutive target sequences
            (default ``5.0``).
        console: Optional Rich ``Console`` instance to render the TUI to.
        bell: Whether to emit a terminal BEL alert on human intervention
            (default ``True``).

    Returns:
        A :class:`~chicago_scraper.ScrapeSummary` detailing items recorded,
        failures, elapsed time, and per-sequence status.

    Raises:
        TypeError: If any positional item in ``args`` is not a
            :class:`~chicago_scraper.ChicagoTriple`.
        ValueError: If ``delay`` or any backoff duration is negative.
        UnrecoverableTargetError: If a sequence raises
            :exc:`~chicago_scraper.UnrecoverableTargetError` or any unexpected
            exception, halting the entire scraping session.
    """
    if delay < 0:
        raise ValueError(f"Inter-sequence delay must be non-negative; got {delay!r}.")
    triples = _validate_triples(args)
    runner = _ScrapeRunner(
        page,
        triples,
        sequence_delay=delay,
        console=console,
        bell_on_intervention=bell,
    )
    return runner.run()
