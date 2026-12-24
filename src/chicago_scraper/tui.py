from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from enum import StrEnum

from rich.console import Console, Group, RenderableType
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    Progress,
    ProgressColumn,
    Task,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table
from rich.text import Text

from chicago_scraper.types import SequenceStatus


class EngineState(StrEnum):
    """High-level execution state displayed in the TUI."""

    RUNNING = "running"
    RETRYING = "retrying"
    PAUSED = "paused"
    INTERVENTION = "intervention"
    QUITTING = "quitting"
    DONE = "done"
    ABORTED = "aborted"


_STATE_STYLES: dict[EngineState, tuple[str, str, str]] = {
    # state: (label, badge_style, border_style)
    EngineState.RUNNING: ("RUNNING", "bold white on green", "cyan"),
    EngineState.RETRYING: ("RETRYING", "bold black on cyan", "cyan"),
    EngineState.PAUSED: ("PAUSED", "bold black on yellow", "yellow"),
    EngineState.INTERVENTION: ("ACTION REQUIRED", "bold white on red", "bold yellow"),
    EngineState.QUITTING: ("QUITTING", "bold black on yellow", "yellow"),
    EngineState.DONE: ("DONE", "bold white on blue", "green"),
    EngineState.ABORTED: ("ABORTED", "bold white on red", "red"),
}

_SEQ_STATUS_BADGES: dict[SequenceStatus, Text] = {
    SequenceStatus.QUEUED: Text("•", style="dim"),
    SequenceStatus.RUNNING: Text("▶", style="bold cyan"),
    SequenceStatus.COMPLETED: Text("✓", style="bold green"),
    SequenceStatus.ABORTED: Text("✗", style="bold red"),
    SequenceStatus.STOPPED: Text("■", style="bold yellow"),
}


class _StatusBadgeColumn(ProgressColumn):
    """Displays a colored status glyph for each sequence."""

    def render(self, task: Task) -> Text:
        status = task.fields.get("seq_status", SequenceStatus.QUEUED)
        return _SEQ_STATUS_BADGES.get(status, Text("•", style="dim")).copy()


class _CountColumn(ProgressColumn):
    """Displays completed/total counts, handling unknown totals cleanly."""

    def render(self, task: Task) -> Text:
        completed = int(task.completed)
        if task.total is None:
            return Text(f"{completed}/?", style="progress.download")
        return Text(f"{completed}/{int(task.total)}", style="progress.download")


class _FailuresColumn(ProgressColumn):
    """Displays per-sequence failure count."""

    def render(self, task: Task) -> Text:
        failures = int(task.fields.get("failures", 0))
        if failures > 0:
            return Text(f"✗ {failures}", style="bold red")
        return Text("✗ 0", style="dim")


def _format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


class Dashboard:
    """Thread-safe Rich renderable representing the interactive scraping TUI."""

    def __init__(
        self,
        *,
        console: Console | None = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        bell_on_intervention: bool = True,
        max_log_entries: int = 5,
    ) -> None:
        self._lock = threading.RLock()
        self._console = console or Console()
        self._monotonic = monotonic_fn
        self._bell_on_intervention = bell_on_intervention

        self._started_at = self._monotonic()
        self._ended_at: float | None = None
        self._state = EngineState.RUNNING
        self._total_items = 0
        self._total_failures = 0
        self._status_message = "Initializing..."
        self._pending_notice: str | None = None
        self._intervention_message: str | None = None
        self._intervention_detail: str | None = None
        self._abort_error: str | None = None
        self._allow_skip = False
        self._logs: deque[tuple[str, str, str]] = deque(maxlen=max_log_entries)

        self._progress = Progress(
            _StatusBadgeColumn(),
            TextColumn("{task.description}", style="bold", markup=False),
            BarColumn(bar_width=None),
            _CountColumn(),
            _FailuresColumn(),
            TimeElapsedColumn(),
            console=self._console,
            expand=True,
        )
        self._task_ids: list[TaskID] = []

    @property
    def console(self) -> Console:
        return self._console

    def add_sequence(self, description: str, total: int | None = None) -> TaskID:
        with self._lock:
            task_id = self._progress.add_task(
                description,
                total=total,
                start=False,
                seq_status=SequenceStatus.QUEUED,
                failures=0,
            )
            self._task_ids.append(task_id)
            return task_id

    def start_sequence(self, task_id: TaskID, total: int | None = None) -> None:
        with self._lock:
            self._progress.start_task(task_id)
            self._progress.update(
                task_id,
                total=total,
                seq_status=SequenceStatus.RUNNING,
            )

    def update_sequence_total(self, task_id: TaskID, remaining: int | None) -> None:
        with self._lock:
            if remaining is None:
                return
            task = self._progress.tasks[task_id]
            new_total = int(task.completed) + max(0, int(remaining))
            self._progress.update(task_id, total=new_total)

    def record_success(self, task_id: TaskID) -> None:
        with self._lock:
            self._total_items += 1
            self._progress.advance(task_id, 1)

    def record_failure(self, task_id: TaskID) -> None:
        with self._lock:
            self._total_failures += 1
            task = self._progress.tasks[task_id]
            failures = int(task.fields.get("failures", 0)) + 1
            self._progress.advance(task_id, 1)
            self._progress.update(task_id, failures=failures)

    def finish_sequence(self, task_id: TaskID, status: SequenceStatus) -> None:
        with self._lock:
            task = self._progress.tasks[task_id]
            if status == SequenceStatus.COMPLETED:
                # Snap total to completed so finished sequences always display 100%.
                self._progress.update(
                    task_id,
                    total=int(task.completed),
                    seq_status=status,
                )
            else:
                self._progress.update(task_id, seq_status=status)
            self._progress.stop_task(task_id)

    def add_log(self, message: str, *, style: str = "dim") -> None:
        with self._lock:
            timestamp = _format_duration(self.elapsed_seconds())
            self._logs.append((timestamp, style, message))

    def set_running(self, status_message: str) -> None:
        with self._lock:
            self._state = EngineState.RUNNING
            self._status_message = status_message
            self._intervention_message = None
            self._intervention_detail = None
            self._allow_skip = False

    def set_retrying(self, status_message: str) -> None:
        with self._lock:
            self._state = EngineState.RETRYING
            self._status_message = status_message
            self._allow_skip = False

    def set_paused(
        self,
        status_message: str = "Collection paused by user.",
        *,
        allow_skip: bool = False,
    ) -> None:
        with self._lock:
            self._state = EngineState.PAUSED
            self._status_message = status_message
            self._pending_notice = None
            self._allow_skip = allow_skip

    def _ring_bell(self) -> None:
        if not self._bell_on_intervention or not self._console.is_terminal:
            return
        if not self._console.is_dumb_terminal:
            self._console.bell()
        else:
            try:
                self._console.file.write("\a")
                self._console.file.flush()
            except OSError:
                pass

    def set_intervention(self, message: str, detail: str | None = None) -> None:
        with self._lock:
            self._state = EngineState.INTERVENTION
            self._intervention_message = message
            self._intervention_detail = detail
            self._pending_notice = None
            self._allow_skip = True
        # Ring the terminal bell outside self._lock to avoid lock-order inversion with Live.
        self._ring_bell()

    def set_quitting(self, status_message: str = "Exiting collection...") -> None:
        with self._lock:
            self._state = EngineState.QUITTING
            self._status_message = status_message
            self._pending_notice = None
            self._allow_skip = False

    def request_pending_notice(self, notice: str) -> None:
        """Atomically display a pending control notice only if currently running/retrying."""
        with self._lock:
            if self._state in (EngineState.RUNNING, EngineState.RETRYING):
                self._pending_notice = notice

    def set_pending_notice(self, notice: str | None) -> None:
        with self._lock:
            self._pending_notice = notice

    def set_done(self, status_message: str = "All sequences complete.") -> None:
        with self._lock:
            self._state = EngineState.DONE
            self._status_message = status_message
            self._pending_notice = None
            self._intervention_message = None
            self._intervention_detail = None
            self._allow_skip = False
            self._ended_at = self._monotonic()

    def set_aborted(self, error_message: str) -> None:
        with self._lock:
            self._state = EngineState.ABORTED
            self._abort_error = error_message
            self._pending_notice = None
            self._intervention_message = None
            self._intervention_detail = None
            self._allow_skip = False
            self._ended_at = self._monotonic()

    def elapsed_seconds(self) -> float:
        with self._lock:
            end = self._ended_at if self._ended_at is not None else self._monotonic()
            return max(0.0, end - self._started_at)

    def _render_header(self) -> Panel:
        label, badge_style, border_style = _STATE_STYLES[self._state]
        elapsed = _format_duration(self.elapsed_seconds())

        grid = Table.grid(expand=True)
        grid.add_column(justify="left", ratio=1)
        grid.add_column(justify="center", ratio=1)
        grid.add_column(justify="center", ratio=1)
        grid.add_column(justify="right", ratio=1)

        badge = Text(f" {label} ", style=badge_style)
        items_text = Text.assemble(
            ("Items Recorded: ", "dim"),
            (str(self._total_items), "bold green"),
        )
        failures_style = "bold red" if self._total_failures > 0 else "dim"
        failures_text = Text.assemble(
            ("Failures: ", "dim"),
            (str(self._total_failures), failures_style),
        )
        elapsed_text = Text.assemble(("Elapsed: ", "dim"), (elapsed, "bold"))

        grid.add_row(badge, items_text, failures_text, elapsed_text)
        return Panel(
            grid,
            title="[bold]chicago_scraper[/]",
            border_style=border_style,
            padding=(0, 1),
        )

    def _render_progress(self) -> Panel:
        body: RenderableType = (
            self._progress if self._task_ids else Text("No target sequences provided.", style="dim")
        )
        return Panel(
            body,
            title="[bold]Target Sequences[/]",
            border_style="blue",
            padding=(0, 1),
        )

    def _render_status(self) -> Panel:
        if self._state == EngineState.INTERVENTION:
            lines: list[RenderableType] = [
                Text(self._intervention_message or "Human intervention required.", style="bold"),
            ]
            if self._intervention_detail:
                lines.append(Text(""))
                lines.append(Text(self._intervention_detail))
            lines.append(Text(""))
            lines.append(
                Text(
                    "Complete the required action in the browser, then press [R] to resume, "
                    "[S] to skip target, or [Q] to quit.",
                    style="dim",
                )
            )
            return Panel(
                Group(*lines),
                title="[bold yellow]Human Intervention Required[/]",
                border_style="bold yellow",
                padding=(1, 2),
            )

        if self._state == EngineState.ABORTED:
            return Panel(
                Text(self._abort_error or "Unrecoverable error encountered.", style="bold red"),
                title="[bold red]Scraping Aborted[/]",
                border_style="bold red",
                padding=(0, 1),
            )

        if self._state == EngineState.PAUSED:
            prompt = (
                "Collection is paused. Press [R] to resume, [S] to skip target, or [Q] to quit."
                if self._allow_skip
                else "Collection is paused. Press [R] to resume or [Q] to quit."
            )
            return Panel(
                Text(prompt, style="yellow"),
                title="[bold yellow]Paused[/]",
                border_style="yellow",
                padding=(0, 1),
            )

        lines = [Text(self._status_message)]
        if self._pending_notice:
            lines.append(Text(self._pending_notice, style="bold yellow"))

        border = "green" if self._state == EngineState.DONE else "dim"
        return Panel(
            Group(*lines),
            title="Status",
            border_style=border,
            padding=(0, 1),
        )

    def _render_logs(self) -> Panel | None:
        if not self._logs:
            return None
        entries: list[RenderableType] = [
            Text.assemble((f"[{ts}] ", "dim"), (msg, style)) for ts, style, msg in self._logs
        ]
        return Panel(
            Group(*entries),
            title="Recent Events",
            border_style="dim",
            padding=(0, 1),
        )

    def _render_footer(self) -> Text:
        if self._state in (EngineState.RUNNING, EngineState.RETRYING):
            return Text.assemble(
                (" Controls: ", "dim"),
                ("[P]", "bold cyan"),
                (" Pause   ", ""),
                ("[Q]", "bold cyan"),
                (" Quit", ""),
            )
        if self._state in (EngineState.PAUSED, EngineState.INTERVENTION):
            if self._allow_skip:
                return Text.assemble(
                    (" Controls: ", "dim"),
                    ("[R]", "bold green"),
                    (" Resume   ", ""),
                    ("[S]", "bold yellow"),
                    (" Skip Target   ", ""),
                    ("[Q]", "bold cyan"),
                    (" Quit", ""),
                )
            return Text.assemble(
                (" Controls: ", "dim"),
                ("[R]", "bold green"),
                (" Resume   ", ""),
                ("[Q]", "bold cyan"),
                (" Quit", ""),
            )
        if self._state == EngineState.QUITTING:
            return Text(" Exiting cleanly...", style="yellow")
        return Text(" Session finished.", style="dim")

    def __rich__(self) -> RenderableType:
        with self._lock:
            parts: list[RenderableType] = [
                self._render_header(),
                self._render_progress(),
                self._render_status(),
            ]
            logs_panel = self._render_logs()
            if logs_panel is not None:
                parts.append(logs_panel)
            parts.append(self._render_footer())
            return Group(*parts)
