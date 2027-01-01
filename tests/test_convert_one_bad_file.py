"""An error of one file, and Ctrl-C, leave ``convert`` with what it did so far."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import threading
import time
import zipfile

import pytest

from email_to_disk.archive import control
from email_to_disk.archive.provenance import SIDECAR_MANIFEST_NAME, read_manifest
from email_to_disk.convert import driver, limits, pdf
from email_to_disk.convert.base import ConversionResult, Converter
from email_to_disk.convert.driver import run_extraction
from email_to_disk.convert.registry import ConverterRegistry
from email_to_disk.convert.zipped import ZipConverter


class Told(Converter):
    """Reads a file, and first does what the test registered for its name."""

    name = "told"
    suffixes = (".txt",)

    def __init__(self, **before) -> None:
        self.before = before

    def to_markdown(self, path, settings):
        self.before.get(path.stem, lambda: None)()
        return ConversionResult.success(path.read_text(encoding="utf-8"), self.name)


def registry(**before) -> ConverterRegistry:
    found = ConverterRegistry()
    found.register(Told(**before))
    return found


def unit(root: Path, name: str, *stems: str) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "unit_metadata.json").write_text('{"kind": "mail"}', encoding="utf-8")
    for stem in stems:
        (folder / f"{stem}.txt").write_text(f"Text {stem}", encoding="utf-8")
    return folder


def statuses(folder: Path) -> dict[str, str]:
    return {name: row.status for name, row in read_manifest(folder).items()}


@pytest.mark.parametrize("workers", [1, 2])
def test_an_unexpected_error_of_one_file_fails_that_file_only(
    tmp_path, settings_for, monkeypatch, capsys, workers
):
    """id: ADR-0006"""
    folder = unit(tmp_path, "2026-03-01_0900_A_1", "a", "b", "c")
    digest = driver.sidecar_digest

    def unreadable_for_b(path):
        if Path(path).name.startswith("b."):
            raise OSError(5, "Input/output error", str(path))
        return digest(path)

    monkeypatch.setattr(driver, "sidecar_digest", unreadable_for_b)

    history = run_extraction(
        settings_for(tmp_path, **{"extraction.workers": workers}), registry=registry()
    )

    assert (history.converted, history.failed) == (2, 1)
    out = capsys.readouterr().out
    assert (
        "❌ Error converting [2026-03-01_0900_A_1/b.txt]: Input/output error\n" in out
    )
    assert str(tmp_path) not in out
    found = statuses(folder)
    assert (found["a.txt.md"], found["c.txt.md"]) == ("converted", "converted")


def test_a_folder_has_its_manifest_before_the_next_folder_starts(
    tmp_path, settings_for
):
    """A closed terminal then costs the folder in work, and no folder before it.

    id: ADR-0006
    """
    first = unit(tmp_path, "2026-03-01_0900_A_1", "a")
    unit(tmp_path, "2026-03-02_0900_B_2", "b")
    seen = []

    run_extraction(
        settings_for(tmp_path),
        registry=registry(b=lambda: seen.append(statuses(first))),
    )

    assert seen == [{"a.txt.md": "converted"}]


def interrupt() -> None:
    raise KeyboardInterrupt


def test_ctrl_c_keeps_the_rows_of_the_files_that_are_done(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = unit(tmp_path, "2026-03-01_0900_A_1", "a", "b", "c")

    with pytest.raises(KeyboardInterrupt):
        run_extraction(settings_for(tmp_path), registry=registry(b=interrupt))

    assert statuses(folder) == {"a.txt.md": "converted"}
    assert "run the same command again to continue" in capsys.readouterr().out

    run_extraction(settings_for(tmp_path), registry=registry())

    assert statuses(folder) == {
        "a.txt.md": "skipped",
        "b.txt.md": "converted",
        "c.txt.md": "converted",
    }


@pytest.fixture
def ctrl_c_as_convert_gets_it():
    """A ``summarize`` in an earlier test leaves its own handler of Ctrl-C behind."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


@pytest.fixture(autouse=True)
def programs_may_start_again():
    yield
    limits.interrupted.clear()


def test_ctrl_c_with_workers_records_no_text_that_was_finished_after_it(
    tmp_path, settings_for, monkeypatch, ctrl_c_as_convert_gets_it
):
    """The terminal ends the tools of the other workers too, so their text can lack a part.

    id: ADR-0006
    """
    folder = unit(tmp_path, "2026-03-01_0900_A_1", "a", "b", "c", "d", "e")
    b_is_read, interrupted = threading.Event(), threading.Event()
    real = driver._FolderManifests.interrupt

    def interrupt_seen(manifests) -> None:
        real(manifests)
        interrupted.set()

    monkeypatch.setattr(driver._FolderManifests, "interrupt", interrupt_seen)

    def wait_in_b() -> None:
        b_is_read.set()
        assert interrupted.wait(10)

    def press_ctrl_c_while_b_is_read() -> None:
        assert b_is_read.wait(10)
        os.kill(os.getpid(), signal.SIGINT)

    with pytest.raises(KeyboardInterrupt):
        run_extraction(
            settings_for(tmp_path, **{"extraction.workers": 2}),
            registry=registry(b=wait_in_b, c=press_ctrl_c_while_b_is_read),
        )

    assert statuses(folder)["a.txt.md"] == "converted"
    assert not (folder / "b.txt.md").exists()
    assert statuses(folder).get("b.txt.md") is None
    # Every text on disk has a row that says where it came from.
    sidecars = {p.name for p in folder.glob("*.txt.md")}
    rows = json.loads((folder / SIDECAR_MANIFEST_NAME).read_text(encoding="utf-8"))
    assert sidecars == set(rows["sidecars"])


def test_no_program_starts_after_ctrl_c():
    """A worker that waited for the transcriber would hear its whole recording.

    id: ADR-0006
    """
    started = []
    run = limits.limited(lambda argv, timeout: started.append(argv), 60)
    page = limits.Deadline("Tesseract", 60)
    run(["before"])

    limits.interrupted.set()

    with pytest.raises(limits.Interrupted):
        run(["after"])
    with pytest.raises(limits.Interrupted):
        page.remaining()
    assert started == [["before"]]


def test_the_rest_of_a_zip_is_not_tried_after_three_files_that_hang(
    tmp_path, settings_for
):
    """id: ADR-0006"""
    tried = []

    class Hanging(Converter):
        name = "hanging"
        suffixes = (".png",)

        def to_markdown(self, path, settings):
            tried.append(path)
            return ConversionResult.failure(
                self.name, str(limits.ToolTimeout("Tesseract"))
            )

    found = registry()
    found.register(Hanging())
    found.register(ZipConverter(found))
    folder = unit(tmp_path, "2026-03-01_0900_A_1")
    with zipfile.ZipFile(folder / "post.zip", "w") as archive:
        archive.writestr("brief.txt", "Bitte zahlen.")
        for number in range(6):
            archive.writestr(f"foto{number}.png", b"png")
        archive.writestr("zuletzt.txt", "Nach den Bildern.")

    run_extraction(settings_for(tmp_path), registry=found)

    text = (folder / "post.zip.md").read_text(encoding="utf-8")
    assert len(tried) == limits.MAX_TIMED_OUT_MEMBERS
    assert "Bitte zahlen." in text
    assert "Nach den Bildern." in text
    assert text.count("did not finish within its time limit") == 3
    assert (
        text.count(
            "not tried, because other files of this kind in this ZIP took too long"
        )
        == 3
    )


def test_ctrl_c_ends_a_paused_run_and_lets_no_program_start(
    tmp_path, settings_for, monkeypatch, ctrl_c_as_convert_gets_it
):
    """A worker thread does not hear Ctrl-C, and nobody may come to resume the run.

    id: ADR-0006
    """
    unit(tmp_path, "2026-03-01_0900_A_1", "a", "b", "c")
    control.write_state(tmp_path, control.PAUSED)
    waited = []

    def press_ctrl_c(_seconds) -> None:
        if not waited:
            os.kill(os.getpid(), signal.SIGINT)
        waited.append(1)
        if len(waited) > 100:
            control.write_state(tmp_path, control.RUNNING)
        pause(0.05)

    pause = time.sleep
    monkeypatch.setattr(control.time, "sleep", press_ctrl_c)

    with pytest.raises(KeyboardInterrupt):
        run_extraction(
            settings_for(tmp_path, **{"extraction.workers": 2}), registry=registry()
        )

    assert len(waited) < 100
    with pytest.raises(limits.Interrupted):
        limits.Deadline("Tesseract", 60).remaining()


def test_a_run_after_ctrl_c_may_start_programs(tmp_path, settings_for):
    """``corpus serve`` converts again in the same process.

    id: ADR-0006
    """
    unit(tmp_path, "2026-03-01_0900_A_1", "a")
    limits.interrupted.set()

    run_extraction(settings_for(tmp_path), registry=registry())

    assert limits.Deadline("Tesseract", 60).remaining() > 0


def test_no_page_of_a_pdf_is_looked_at_after_ctrl_c(tmp_path):
    """id: ADR-0006"""
    limits.interrupted.set()

    with pytest.raises(limits.Interrupted):
        pdf._page_count(tmp_path / "a.pdf")
    with pytest.raises(limits.Interrupted):
        pdf._page_images(tmp_path / "a.pdf", 1)
