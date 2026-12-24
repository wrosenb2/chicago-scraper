# Interactive TUI & Controls

`chicago-scraper` renders a live terminal dashboard using `rich.live.Live` while listening for single-character keyboard commands on a lightweight background thread.

## Dashboard Layout

The TUI refreshes continuously and consists of five stacked panels:

1. **Header Bar**: Shows the current engine state badge (`RUNNING`, `RETRYING`, `PAUSED`, `ACTION REQUIRED`, `QUITTING`, `DONE`, or `ABORTED`), total items recorded, total failures, and elapsed wall-clock time.
2. **Target Sequences**: One progress bar per {class}`~chicago_scraper.ChicagoTriple` with a status glyph (`•` queued, `▶` running, `✓` completed, `■` stopped, `✗` aborted), completion count (`completed/total` or `completed/?` when `estimate_remaining()` returns `None`), per-sequence failure count, and elapsed time.
3. **Status / Intervention Panel**: Shows the current step (advancing, checking, scraping, waiting, retrying countdown). During `ACTION REQUIRED`, this expands into a highlighted yellow panel displaying `RequireHumanIntervention.message` and `detail`.
4. **Recent Events Log**: Appears once notable events occur (retries, interventions, skipped targets, completed sequences, aborts), retaining the 5 most recent timestamped entries.
5. **Controls Footer**: Dynamically lists the keys valid in the current state.

## Keyboard Controls & Safe Checkpoints

On POSIX terminals, `chicago-scraper` switches `stdin` into `cbreak` mode (no line buffering, no echoed characters, while preserving `Ctrl+C` and Rich formatting) and always restores terminal attributes when `chicago_scrape()` exits. On Windows, it uses `msvcrt`.

Keypresses are processed at safe checkpoints so browser operations are never interrupted mid-statement:

- **During active Playwright calls** (`advance`, `reload`, `check`, `scrape`): Pressing `P` or `Q` immediately displays a yellow pending notice (for example, `"Pause requested — pausing after current step..."`) and takes effect at the very next checkpoint.
- **During delays and retry backoff sleeps**: Sleeps wake every 0.1s, so `P` and `Q` respond almost immediately. Pausing during a sleep freezes the remaining countdown until you press `R`.
- **Skip (`S`) availability**: `S` is always available during `ACTION REQUIRED`, and is available while `PAUSED` once a target is active (after `advance()` has begun retrying or succeeded).
- **Stale key protection**: When `RequireHumanIntervention` triggers, any previously buffered `P`, `R`, or `S` keypresses are discarded so an accidental earlier keypress cannot immediately dismiss the prompt (an already-queued `Q` is still honored).

## Terminal Bell Alerts

When `bell=True` (the default) and `console.is_terminal` is true, entering `ACTION REQUIRED` emits a terminal BEL (`\a`) character to get your attention if you are working in another window. Disable it with:

```python
summary = chicago_scrape(page, triple, bell=False)
```

## Custom Rich Console & Non-TTY Environments

You can pass your own `rich.console.Console` instance—useful for forcing width, redirecting output, or capturing logs in tests:

```python
from rich.console import Console

console = Console(width=120)
summary = chicago_scrape(page, triple, console=console)
```

When `stdin` is not attached to a TTY (such as piped input, CI runners, or headless background jobs), the input controller automatically falls back to a clean no-op without raising `termios` errors.
