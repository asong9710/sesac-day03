"""Shared data structures for resume editing and CSV persistence."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ItemKey:
    company: str
    job: str
    item: str


@dataclass(frozen=True)
class AnswerSnapshot:
    key: ItemKey
    answer: str


@dataclass(frozen=True)
class EditSuggestion:
    key: ItemKey
    paragraph_index: int
    original: str
    revised: str
    reason: str


@dataclass(frozen=True)
class FinalReview:
    comment: str
    suggestions: list[EditSuggestion]
