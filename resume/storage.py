"""Locked local CSV persistence for draft snapshots and completed answers."""

import csv
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
from typing import Iterator

import fcntl

from resume.models import AnswerSnapshot, ItemKey


RESUME_DIR = Path(__file__).resolve().parent
IN_PROGRESS_PATH = RESUME_DIR / "in_progress.csv"
COMPLETED_PATH = RESUME_DIR / "completed.csv"
LOCK_PATH = RESUME_DIR / ".resume-storage.lock"
HEADERS = ["기업", "직무", "항목", "답변"]
_PROCESS_LOCK = RLock()


def _key_for(snapshot: AnswerSnapshot) -> ItemKey:
    return snapshot.key


@contextmanager
def _storage_lock() -> Iterator[None]:
    """Serialize access across Streamlit sessions and app processes."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _PROCESS_LOCK:
        with LOCK_PATH.open("a+") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _load_snapshots_unlocked(path: Path) -> list[AnswerSnapshot]:
    if not path.exists():
        return []

    snapshots: list[AnswerSnapshot] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            if reader.fieldnames != HEADERS:
                raise ValueError(f"CSV 열 이름이 올바르지 않습니다: {path.name}")
            for row in reader:
                if None in row:
                    raise ValueError(f"CSV에 열이 추가된 행이 있습니다: {path.name}")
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
    except csv.Error:
        raise ValueError(f"CSV 형식을 읽을 수 없습니다: {path.name}") from None
    return snapshots


def load_snapshots(path: Path) -> list[AnswerSnapshot]:
    """Read answer snapshots in their persisted order."""
    with _storage_lock():
        return _load_snapshots_unlocked(path)


def _write_snapshots_unlocked(path: Path, snapshots: list[AnswerSnapshot]) -> None:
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


def append_snapshots(path: Path, new_snapshots: list[AnswerSnapshot]) -> None:
    """Append a batch with one locked atomic rewrite."""
    if not new_snapshots:
        return
    with _storage_lock():
        snapshots = _load_snapshots_unlocked(path)
        _write_snapshots_unlocked(path, [*snapshots, *new_snapshots])


def append_snapshot(path: Path, snapshot: AnswerSnapshot) -> None:
    """Append one full-answer version to the end of a CSV."""
    append_snapshots(path, [snapshot])


def save_draft_snapshots(
    changes: list[tuple[ItemKey | None, AnswerSnapshot]],
) -> int:
    """Rename existing draft histories and append changed answers atomically."""
    if not changes:
        return 0

    targets = [snapshot.key for _, snapshot in changes]
    if len(set(targets)) != len(targets):
        raise ValueError("같은 기업·직무·항목이 여러 번 입력되어 저장할 수 없습니다.")

    with _storage_lock():
        drafts = _load_snapshots_unlocked(IN_PROGRESS_PATH)
        completed = _load_snapshots_unlocked(COMPLETED_PATH)
        completed_keys = {snapshot.key for snapshot in completed}
        for target in targets:
            if target in completed_keys:
                raise ValueError("이미 완성된 항목은 작성 중 이력으로 저장할 수 없습니다.")

        rename_map: dict[ItemKey, ItemKey] = {}
        rename_sources = {
            old_key
            for old_key, snapshot in changes
            if old_key is not None and old_key != snapshot.key
            and old_key.company == snapshot.key.company
            and old_key.job == snapshot.key.job
        }
        for old_key, snapshot in changes:
            target = snapshot.key
            if (
                old_key is not None
                and old_key != target
                and old_key.company == target.company
                and old_key.job == target.job
            ):
                if old_key in rename_map and rename_map[old_key] != target:
                    raise ValueError("같은 기존 항목을 두 개의 새 항목으로 바꿀 수 없습니다.")
                if any(draft.key == target for draft in drafts) and target not in rename_sources:
                    raise ValueError("같은 기업·직무·항목이 이미 작성 중입니다.")
                rename_map[old_key] = target

        if rename_map:
            drafts = [
                AnswerSnapshot(key=rename_map.get(draft.key, draft.key), answer=draft.answer)
                for draft in drafts
            ]

        appended = 0
        for _, snapshot in changes:
            matching = [draft for draft in drafts if draft.key == snapshot.key]
            if matching and matching[-1].answer == snapshot.answer:
                continue
            drafts.append(snapshot)
            appended += 1

        if rename_map or appended:
            _write_snapshots_unlocked(IN_PROGRESS_PATH, drafts)
        return appended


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
    with _storage_lock():
        drafts = _load_snapshots_unlocked(IN_PROGRESS_PATH)
        completed = _load_snapshots_unlocked(COMPLETED_PATH)
        matching_drafts = [snapshot for snapshot in drafts if _key_for(snapshot) == key]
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
                _write_snapshots_unlocked(COMPLETED_PATH, deduplicated)
            if matching_drafts:
                _write_snapshots_unlocked(
                    IN_PROGRESS_PATH,
                    [snapshot for snapshot in drafts if _key_for(snapshot) != key],
                )
            return final_snapshot

        if not matching_drafts:
            raise KeyError("작성 중인 항목을 찾을 수 없습니다.")

        final_snapshot = matching_drafts[-1]
        _write_snapshots_unlocked(COMPLETED_PATH, [*completed, final_snapshot])
        _write_snapshots_unlocked(
            IN_PROGRESS_PATH,
            [snapshot for snapshot in drafts if _key_for(snapshot) != key],
        )
        return final_snapshot


def update_completed_answer(key: ItemKey, answer: str) -> None:
    """Replace the final answer for a completed item, preserving one row."""
    with _storage_lock():
        completed = _load_snapshots_unlocked(COMPLETED_PATH)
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
        _write_snapshots_unlocked(COMPLETED_PATH, result)


def reopen_completed_item(key: ItemKey, answer: str) -> AnswerSnapshot:
    """Move an over-limit final edit back to drafts, safely retryable."""
    with _storage_lock():
        completed = _load_snapshots_unlocked(COMPLETED_PATH)
        matching = [snapshot for snapshot in completed if _key_for(snapshot) == key]
        if not matching:
            raise KeyError("완성된 항목을 찾을 수 없습니다.")

        baseline = matching[-1]
        drafts = _load_snapshots_unlocked(IN_PROGRESS_PATH)
        matching_drafts = [snapshot for snapshot in drafts if _key_for(snapshot) == key]
        if not matching_drafts:
            drafts.append(baseline)
            drafts.append(AnswerSnapshot(key=key, answer=answer))
        elif matching_drafts[-1].answer == baseline.answer:
            drafts.append(AnswerSnapshot(key=key, answer=answer))
        elif matching_drafts[-1].answer != answer:
            drafts.extend([baseline, AnswerSnapshot(key=key, answer=answer)])

        _write_snapshots_unlocked(IN_PROGRESS_PATH, drafts)
        _write_snapshots_unlocked(
            COMPLETED_PATH,
            [snapshot for snapshot in completed if _key_for(snapshot) != key],
        )
        return AnswerSnapshot(key=key, answer=answer)
