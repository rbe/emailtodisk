"""Pause, resume and stop a long run without killing it.

Why a control file rather than a daemon. The pipeline is already resumable -
every message writes its own ``analysis.json``, so a killed run loses at most
the message in flight. What was missing is not durability, it is being able to
hand the GPU to something else for twenty minutes and take it back, without
re-reading the mailbox, re-running preflight, and re-deciding what is stale.

That needs one bit of state shared between a running process and a terminal,
which is a file. A daemon would add a lifecycle to supervise, a pidfile to go
stale, an orphan to notice, and a log to rotate - for the same one bit. If a
daemon is wanted later it can read this file too; nothing here forecloses it.

**Pausing does not free the model's memory.** It stops new inference, so the
GPU goes idle, but the loaded weights stay resident in the server - 5-10 GB for
a local 9B. Stopping the run does not unload them either; only the server does
that, on its own keep-alive. Said here because "I need the machine back" and
"the run is paused" are not the same sentence, and finding that out during the
twenty minutes is worse than reading it now.

Granularity is one message. A model call is a blocking HTTP request that cannot
be suspended part-way, so the longest wait before a pause takes effect is one
message - which on a slow archive is a couple of minutes.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from email_to_disk.archive import timestamps
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.units import atomic_write_text

#: Hidden, so ``list_unit_dirs`` and every other scan skip it.
CONTROL_FILENAME = ".run-control.json"

RUNNING = "running"
PAUSED = "paused"
STOPPING = "stopping"

VALID_STATES = (RUNNING, PAUSED, STOPPING)

#: How often a paused run re-reads the file. Short enough that resuming feels
#: immediate, long enough to be free.
POLL_SECONDS = 2.0


@dataclass(frozen=True)
class ControlState:
    state: str = RUNNING
    note: str = ""

    @property
    def is_paused(self) -> bool:
        return self.state == PAUSED

    @property
    def is_stopping(self) -> bool:
        return self.state == STOPPING


def control_path(output_dir) -> Path:
    return Path(output_dir) / CONTROL_FILENAME


def read_state(output_dir) -> ControlState:
    """The current state. A missing or unreadable file means ``running``.

    Deliberately fails open: a corrupt control file must not be able to halt a
    run that is otherwise fine, and "no file" is the overwhelmingly common case.
    """
    path = control_path(output_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ControlState()
    state = str(data.get("state", RUNNING))
    if state not in VALID_STATES:
        return ControlState()
    return ControlState(state=state, note=str(data.get("note", "") or ""))


def write_state(output_dir, state: str, note: str = "") -> ControlState:
    """Set the state. Raises ValueError for anything not in ``VALID_STATES``."""
    if state not in VALID_STATES:
        raise ValueError(
            f"Unknown run state {state!r}. Use one of: {', '.join(VALID_STATES)}"
        )
    path = control_path(output_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"state": state, "note": note, "updated_at": timestamps.now()}
    # Atomic, because a read fails open to `running`: a paused run polling
    # between a bare write_text's truncate and its write read a stop as a
    # resume (2 November review, N14). The temp file's name starts with this
    # one's dot, so every scan of the archive skips it too.
    atomic_write_text(path, json.dumps(payload, indent=2) + "\n")
    return ControlState(state=state, note=note)


def clear(output_dir) -> bool:
    """Remove the control file. True when there was one."""
    path = control_path(output_dir)
    try:
        path.unlink()
        return True
    except OSError:
        return False


def honor_stop(output_dir) -> bool:
    """Consume a stop request. True when there was one to consume.

    A stop asks the *running* command to wind up; it is not a state the archive
    keeps. A stage that obeys one and leaves the file behind arms the next run
    of the same command - the run its own "re-run to continue" message asks for
    - to stop before it does anything, which is how a stop turned into a
    standing instruction to do nothing.

    Only a stop is consumed. A pause is left alone: it means the machine is
    still wanted elsewhere, and a stage ending is no reason to decide otherwise.
    """
    if not read_state(output_dir).is_stopping:
        return False
    return clear(output_dir)


#: Serialises the wait so a thread pool announces one pause, not one per worker.
#: The first thread in prints and blocks; the rest queue on the lock and, by the
#: time they hold it, the state is running again - so they return silently. That
#: is also why the fast path below is outside the lock: an unpaused run must not
#: make eight workers contend on a mutex to learn there is nothing to wait for.
_wait_lock = threading.Lock()


def wait_while_paused(
    output_dir,
    *,
    poll_seconds: float = POLL_SECONDS,
    model_backed: bool = False,
    ended: Callable[[], bool] = lambda: False,
) -> ControlState:
    """Block while the run is paused. Returns the state that ended the wait.

    Prints once on entering and once on leaving, never per poll: a run left
    paused overnight must not fill a terminal, and a run that was never paused
    must print nothing at all. Safe to call from several threads.
    ``ended`` also ends the wait: a worker thread does not hear Ctrl-C itself.

    ``model_backed`` decides whether the "this does not free the model's memory"
    caveat is printed, because it is only true where a model is loaded.
    ``convert`` runs OCR and subprocesses, and pausing it genuinely does return
    the whole machine - telling its user otherwise would be a lie that costs
    them the twenty minutes they were trying to reclaim.
    """
    if not read_state(output_dir).is_paused:
        return read_state(output_dir)

    with _wait_lock:
        return _wait_locked(output_dir, poll_seconds, model_backed, ended)


def _wait_locked(
    output_dir, poll_seconds: float, model_backed: bool, ended: Callable[[], bool]
) -> ControlState:
    state = read_state(output_dir)
    if not state.is_paused:
        return state

    since = time.time()
    suffix = f" ({state.note})" if state.note else ""
    caveat = (
        " The model stays loaded in the server; this frees the GPU, not its memory."
        if model_backed
        else ""
    )
    print(
        f"\n⏸  Paused{suffix}.{caveat}\n   Resume with:  corpus control --resume\n",
        flush=True,
    )
    while state.is_paused:
        if ended():
            return state
        time.sleep(poll_seconds)
        state = read_state(output_dir)

    waited = time.time() - since
    verb = "Stopping" if state.is_stopping else "Resuming"
    print(f"▶️  {verb} after {waited / 60:.1f} minutes paused.\n", flush=True)
    return state


def format_status(output_dir) -> str:
    state = read_state(output_dir)
    path = control_path(output_dir)
    if not path.is_file():
        return f"running (no control file at {shown_path(path, output_dir)})"
    note = f" - {state.note}" if state.note else ""
    return f"{state.state}{note}"
