from __future__ import annotations

from pathlib import Path

from top_anime_openings.make import (
    MakeReport,
    StageReport,
    default_make_lockfile_path,
)


def test_default_make_lockfile_path_uses_output_stem(tmp_path: Path) -> None:
    output = tmp_path / "top3-make.mp4"
    assert default_make_lockfile_path(output) == tmp_path / "top3-make.lock.json"


def test_make_report_serialization_roundtrip(tmp_path: Path) -> None:
    report = MakeReport(
        input_path=tmp_path / "top3.txt",
        output_path=tmp_path / "top3.mp4",
        lockfile_path=tmp_path / "top3.lock.json",
        stages=[
            StageReport(
                name="resolve",
                status="ok",
                detail="3/3 entries resolved",
                duration_seconds=0.123,
            )
        ],
        resolved_total=3,
        resolved_ok=3,
        downloaded_total=3,
        highlighted_total=3,
        entries_rendered=3,
        warnings=[],
    )

    loaded = MakeReport.model_validate_json(report.model_dump_json())

    assert loaded.input_path == tmp_path / "top3.txt"
    assert loaded.output_path == tmp_path / "top3.mp4"
    assert loaded.lockfile_path == tmp_path / "top3.lock.json"
    assert loaded.resolved_total == 3
    assert loaded.entries_rendered == 3
    assert loaded.stages[0].name == "resolve"
    assert loaded.stages[0].status == "ok"
