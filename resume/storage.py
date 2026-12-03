"""Local CSV persistence for draft snapshots and completed answers."""

import csv
import os
import tempfile
from pathlib import Path

from resume.models import AnswerSnapshot, ItemKey


RESUME_DIR = Path(__file__).resolve().parent
IN_PROGRESS_PATH = RESUME_DIR / "in_progress.csv"
COMPLETED_PATH = RESUME_DIR / "completed.csv"
HEADERS = ["기업", "직무", "항목", "답변"]


def _key_for(snapshot: AnswerSnapshot) -> ItemKey:
    return snapshot.key


def load_snapshots(path: Path) -> list[AnswerSnapshot]:
    """Read answer snapshots in their persisted order."""
    if not path.exists():
        return []

    snapshots: list[AnswerSnapshot] = []
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames != HEADERS:
            raise ValueError(f"CSV 열 이름이 올바르지 않습니다: {path.name}")
        for row in reader:
            values = [row.get(header) for header in HEADERS]
            if any(value is None for value in values):
                raise ValueError(f"CSV 행 형식이 올바르지 않습니다: {path.name}")
            company, job, item, answer = values
            snapshots.append(
                AnswerSnapshot(
                    key=ItemKey(company=company, job=job, item=item),
                    answer=answer,
                )
            )
    return snapshots


def _write_snapshots(path: Path, snapshots: list[AnswerSnapshot]) -> None:
    """Atomically rewrite a CSV while retaining its Excel-friendly BOM."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8-sig",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            writer = csv.DictWriter(temporary_file, fieldnames=HEADERS)
            writer.writeheader()
            for snapshot in snapshots:
                writer.writerow(
                    {
                        "기업": snapshot.key.company,
                        "직무": snapshot.key.job,
                        "항목": snapshot.key.item,
                        "답변": snapshot.answer,
                    }
                )
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def append_snapshot(path: Path, snapshot: AnswerSnapshot) -> None:
    """Append one full-answer version to the end of a snapshot CSV."""
    snapshots = load_snapshots(path)
    snapshots.append(snapshot)
    _write_snapshots(path, snapshots)


def load_draft_history(key: ItemKey) -> list[AnswerSnapshot]:
    """Return all in-progress snapshots for one company, job, and item."""
    return [
        snapshot
        for snapshot in load_snapshots(IN_PROGRESS_PATH)
        if _key_for(snapshot) == key
    ]


def load_completed_answers() -> list[AnswerSnapshot]:
    """Return final answers currently stored in the completed CSV."""
    return load_snapshots(COMPLETED_PATH)


def complete_item(key: ItemKey) -> AnswerSnapshot:
    """Move only the latest draft snapshot into the completed CSV."""
    drafts = load_snapshots(IN_PROGRESS_PATH)
    matching_drafts = [snapshot for snapshot in drafts if _key_for(snapshot) == key]
    completed = load_snapshots(COMPLETED_PATH)
    matching_completed = [
        snapshot for snapshot in completed if _key_for(snapshot) == key
    ]

    if matching_completed:
        final_snapshot = matching_completed[-1]
        if len(matching_completed) > 1:
            deduplicated: list[AnswerSnapshot] = []
            inserted = False
            for snapshot in completed:
                if _key_for(snapshot) == key:
                    if not inserted:
                        deduplicated.append(final_snapshot)
                        inserted = True
                else:
                    deduplicated.append(snapshot)
            _write_snapshots(COMPLETED_PATH, deduplicated)
        _write_snapshots(
            IN_PROGRESS_PATH,
            [snapshot for snapshot in drafts if _key_for(snapshot) != key],
        )
        return final_snapshot

    if not matching_drafts:
        raise KeyError("작성 중인 항목을 찾을 수 없습니다.")

    final_snapshot = matching_drafts[-1]
    _write_snapshots(COMPLETED_PATH, [*completed, final_snapshot])
    _write_snapshots(
        IN_PROGRESS_PATH,
        [snapshot for snapshot in drafts if _key_for(snapshot) != key],
    )
    return final_snapshot


def update_completed_answer(key: ItemKey, answer: str) -> None:
    """Replace the final answer for a completed item, preserving one row."""
    completed = load_snapshots(COMPLETED_PATH)
    matching = [snapshot for snapshot in completed if _key_for(snapshot) == key]
    if not matching:
        raise KeyError("완성된 항목을 찾을 수 없습니다.")

    updated = AnswerSnapshot(key=key, answer=answer)
    result: list[AnswerSnapshot] = []
    inserted = False
    for snapshot in completed:
        if _key_for(snapshot) == key:
            if not inserted:
                result.append(updated)
                inserted = True
        else:
            result.append(snapshot)
    _write_snapshots(COMPLETED_PATH, result)


def reopen_completed_item(key: ItemKey, answer: str) -> AnswerSnapshot:
    """Move a completed answer back to drafts after an over-limit final edit."""
    completed = load_snapshots(COMPLETED_PATH)
    matching = [snapshot for snapshot in completed if _key_for(snapshot) == key]
    if not matching:
        raise KeyError("완성된 항목을 찾을 수 없습니다.")

    baseline = matching[-1]
    drafts = load_snapshots(IN_PROGRESS_PATH)
    drafts.extend([baseline, AnswerSnapshot(key=key, answer=answer)])
    _write_snapshots(IN_PROGRESS_PATH, drafts)
    _write_snapshots(
        COMPLETED_PATH,
        [snapshot for snapshot in completed if _key_for(snapshot) != key],
    )
    return AnswerSnapshot(key=key, answer=answer)
