"""Upstage document parsing and Solar chat requests."""

import json
import re
from typing import Any

import requests

from resume.models import AnswerSnapshot, EditSuggestion, FinalReview, ItemKey


BASE_URL = "https://api.upstage.ai/v1"
CHAT_MODEL = "solar-mini-4"
CHAT_URL = f"{BASE_URL}/chat/completions"
DOCUMENT_PARSE_URL = f"{BASE_URL}/document-digitization"
REQUEST_TIMEOUT = (10, 120)


class UpstageAPIError(RuntimeError):
    """Safe user-facing API error that never includes request credentials."""


def extract_text(filename: str, content: bytes, api_key: str) -> str:
    """Read text locally or extract text through the Document Parse API."""
    if filename.lower().endswith(".txt"):
        for encoding in ("utf-8-sig", "utf-8", "cp949"):
            try:
                extracted = content.decode(encoding)
                if not extracted.strip():
                    raise UpstageAPIError("파일에서 읽을 수 있는 글자를 찾지 못했습니다.")
                return extracted
            except UnicodeDecodeError:
                continue
        raise UpstageAPIError("TXT 파일의 문자 인코딩을 읽을 수 없습니다.")

    headers = {"Authorization": f"Bearer {api_key}"}
    files = {"document": (filename, content)}
    data = {
        "model": "document-parse",
        "ocr": "force",
        "output_formats": "['text']",
    }
    try:
        response = requests.post(
            DOCUMENT_PARSE_URL,
            headers=headers,
            files=files,
            data=data,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        raise UpstageAPIError("파일에서 글자를 읽지 못했습니다. 파일을 확인한 뒤 다시 시도해 주세요.") from None

    content_result = result.get("content", {}) if isinstance(result, dict) else {}
    extracted = content_result.get("text", "") if isinstance(content_result, dict) else ""
    if not isinstance(extracted, str) or not extracted.strip():
        raise UpstageAPIError("파일에서 읽을 수 있는 글자를 찾지 못했습니다.")
    return extracted


def _paragraphs(answer: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", answer.strip()) if part.strip()]


def _paragraph_sources(answer: str) -> list[dict[str, Any]]:
    """Give the model exact, numbered source paragraphs to quote in proposals."""
    return [
        {"paragraph_index": index, "source_exact": paragraph}
        for index, paragraph in enumerate(_paragraphs(answer))
    ]


def _normalize_anchor(text: str) -> str:
    """Ignore only whitespace differences when matching a model quote to source."""
    return re.sub(r"\s+", " ", text).strip()


def _edit_schema(*, include_item: bool) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "paragraph_index": {"type": "integer"},
        "original": {"type": "string"},
        "revised": {"type": "string"},
        "reason": {"type": "string"},
    }
    required = ["paragraph_index", "original", "revised", "reason"]
    if include_item:
        properties = {"item": {"type": "string"}, **properties}
        required = ["item", *required]
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": required,
    }


def _request_json(
    messages: list[dict[str, str]], schema: dict[str, Any], api_key: str
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": CHAT_MODEL,
        "messages": messages,
        "temperature": 0.2,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "resume_review",
                "strict": True,
                "schema": schema,
            },
        },
    }
    try:
        response = requests.post(
            CHAT_URL, headers=headers, json=payload, timeout=REQUEST_TIMEOUT
        )
        response.raise_for_status()
        result = response.json()
        content = result["choices"][0]["message"]["content"]
        data = json.loads(content)
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        return data
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        raise UpstageAPIError("AI 첨삭 요청에 실패했습니다. 잠시 후 다시 시도해 주세요.") from None


def _validated_suggestions(
    raw_suggestions: Any,
    company: str,
    job: str,
    item: str,
    answer: str,
    *,
    include_item: bool = False,
    known_items: set[str] | None = None,
) -> list[EditSuggestion]:
    if not isinstance(raw_suggestions, list):
        raise UpstageAPIError("AI가 올바른 첨삭 제안을 반환하지 않았습니다.")

    answer_paragraphs = _paragraphs(answer)
    suggestions: list[EditSuggestion] = []
    for raw in raw_suggestions:
        if not isinstance(raw, dict):
            raise UpstageAPIError("AI가 올바른 첨삭 제안을 반환하지 않았습니다.")
        target_item = raw.get("item", item) if include_item else item
        index = raw.get("paragraph_index")
        original = raw.get("original")
        revised = raw.get("revised")
        reason = raw.get("reason")
        if (
            not isinstance(target_item, str)
            or (known_items is not None and target_item not in known_items)
            or not isinstance(index, int)
            or isinstance(index, bool)
            or index < 0
            or not isinstance(original, str)
            or not isinstance(revised, str)
            or not revised.strip()
            or not isinstance(reason, str)
            or not reason.strip()
        ):
            raise UpstageAPIError("AI의 문단 제안을 원문에 안전하게 연결하지 못했습니다.")

        matches = [
            paragraph_index
            for paragraph_index, paragraph in enumerate(answer_paragraphs)
            if _normalize_anchor(paragraph) == _normalize_anchor(original)
        ]
        if (
            index < len(answer_paragraphs)
            and _normalize_anchor(answer_paragraphs[index]) == _normalize_anchor(original)
        ):
            resolved_index = index
        elif len(matches) == 1:
            # The exact source text is a stronger anchor than a model-generated index.
            resolved_index = matches[0]
        elif len(matches) > 1 and index in matches:
            resolved_index = index
        else:
            raise UpstageAPIError(
                "AI 제안의 원문 문단을 입력한 답변에서 찾지 못했습니다. 답변은 변경되지 않았습니다. 문단별 첨삭을 다시 요청해 주세요."
            )
        suggestions.append(
            EditSuggestion(
                key=ItemKey(company=company, job=job, item=target_item),
                paragraph_index=resolved_index,
                original=answer_paragraphs[resolved_index],
                revised=revised,
                reason=reason,
            )
        )
    return suggestions


def suggest_edits(
    company: str,
    job: str,
    item: str,
    answer: str,
    accepted_history: list[AnswerSnapshot],
    api_key: str,
) -> list[EditSuggestion]:
    """Return paragraph-level proposals grounded in the accepted answer history."""
    key = ItemKey(company=company, job=job, item=item)
    history = [
        snapshot.answer
        for snapshot in accepted_history
        if snapshot.key == key
    ]
    user_content = {
        "company": company,
        "job_information": job,
        "question_and_limit": item,
        "current_answer": answer,
        "source_paragraphs": _paragraph_sources(answer),
        "saved_answer_history": history,
        "instruction": (
            "답변 사실을 새로 만들지 말고, 사용자의 경험을 해당 직무 요구와 연결해 첨삭하세요. "
            "source_paragraphs에 있는 문단 단위로 필요할 때만 제안을 반환하세요. paragraph_index는 "
            "source_paragraphs의 0부터 시작하는 번호여야 합니다. original은 source_exact 값을 "
            "공백이나 문장부호를 바꾸지 말고 그대로 복사하세요. 수정 이유도 한국어로 작성하세요."
        ),
    }
    messages = [
        {
            "role": "system",
            "content": "당신은 한국어 자기소개서 첨삭 전문가입니다. 요청한 JSON 구조만 반환하세요.",
        }
    ]
    for saved_answer in history[:-1]:
        messages.extend(
            [
                {
                    "role": "user",
                    "content": f"사용자가 저장한 이전 답변 버전입니다. 이 버전만 승인된 이력으로 기억하세요.\n{saved_answer}",
                },
                {
                    "role": "assistant",
                    "content": "저장된 답변 버전을 확인했습니다. 이후 제안은 승인된 답변 이력을 기준으로 하겠습니다.",
                },
            ]
        )
    messages.append(
        {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)}
    )
    result = _request_json(
        messages,
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {"suggestions": {"type": "array", "items": _edit_schema(include_item=False)}},
            "required": ["suggestions"],
        },
        api_key,
    )
    return _validated_suggestions(
        result.get("suggestions"), company, job, item, answer
    )


def suggest_completion(
    company: str,
    job: str,
    item: str,
    answer: str,
    api_key: str,
) -> tuple[bool, str]:
    """Ask whether an answer appears complete; the user remains the decision maker."""
    messages = [
        {
            "role": "system",
            "content": "당신은 자기소개서 답변의 완성 가능성을 검토합니다. 사용자가 최종 결정합니다.",
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "company": company,
                    "job_information": job,
                    "question_and_limit": item,
                    "answer": answer,
                    "instruction": (
                        "문항에 직접 답했는지, 직무 관련 구체적 경험이 있는지, "
                        "읽기 쉬운 구조인지, 제한 글자 수를 지키는지 보고 "
                        "완성 제안 여부와 한국어 이유를 반환하세요. 새로운 사실은 만들지 마세요."
                    ),
                },
                ensure_ascii=False,
            ),
        },
    ]
    result = _request_json(
        messages,
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "ready": {"type": "boolean"},
                "reason": {"type": "string"},
            },
            "required": ["ready", "reason"],
        },
        api_key,
    )
    ready = result.get("ready")
    reason = result.get("reason")
    if not isinstance(ready, bool) or not isinstance(reason, str) or not reason.strip():
        raise UpstageAPIError("AI가 완성 제안을 올바르게 반환하지 않았습니다.")
    return ready, reason


def suggest_final_review(
    company: str,
    job: str,
    snapshots: list[AnswerSnapshot],
    api_key: str,
) -> FinalReview:
    """Review all completed answers for one application as a whole."""
    application_answers = [
        snapshot
        for snapshot in snapshots
        if snapshot.key.company == company and snapshot.key.job == job
    ]
    if not application_answers:
        raise UpstageAPIError("최종 첨삭할 완성 답변이 없습니다.")

    answers = [
        {"item": snapshot.key.item, "answer": snapshot.answer}
        for snapshot in application_answers
    ]
    user_content = {
        "company": company,
        "job_information": job,
        "completed_answers": answers,
        "source_paragraphs": {
            snapshot.key.item: _paragraph_sources(snapshot.answer)
            for snapshot in application_answers
        },
        "instruction": (
            "항목 간 흐름과 전체 구조를 고려해 한국어 최종 코멘트를 작성하세요. "
            "필요한 문단 수정만 제안하고 새 경험이나 사실을 만들지 마세요. "
            "각 제안은 정확한 item 값과 source_paragraphs의 paragraph_index, source_exact를 "
            "그대로 복사한 원문, 수정문, 직무와 연결된 이유를 포함하세요."
        ),
    }
    messages = [
        {
            "role": "system",
            "content": "당신은 한국어 자기소개서 전체 흐름을 첨삭하는 전문가입니다. 요청한 JSON 구조만 반환하세요.",
        },
        {"role": "user", "content": json.dumps(user_content, ensure_ascii=False)},
    ]
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "comment": {"type": "string"},
            "suggestions": {"type": "array", "items": _edit_schema(include_item=True)},
        },
        "required": ["comment", "suggestions"],
    }
    result = _request_json(messages, schema, api_key)
    comment = result.get("comment")
    if not isinstance(comment, str) or not comment.strip():
        raise UpstageAPIError("AI가 최종 코멘트를 반환하지 않았습니다.")

    item_by_name = {snapshot.key.item: snapshot.answer for snapshot in application_answers}
    raw_suggestions = result.get("suggestions")
    if not isinstance(raw_suggestions, list):
        raise UpstageAPIError("AI가 올바른 최종 첨삭 제안을 반환하지 않았습니다.")
    if any(
        not isinstance(raw, dict)
        or not isinstance(raw.get("item"), str)
        or raw.get("item") not in item_by_name
        for raw in raw_suggestions
    ):
        raise UpstageAPIError("AI의 최종 제안을 답변 항목에 연결하지 못했습니다.")

    final_suggestions: list[EditSuggestion] = []
    for snapshot in application_answers:
        item_suggestions = [
            suggestion
            for suggestion in raw_suggestions
            if suggestion.get("item") == snapshot.key.item
        ]
        final_suggestions.extend(
            _validated_suggestions(
                item_suggestions,
                company,
                job,
                snapshot.key.item,
                item_by_name[snapshot.key.item],
                include_item=True,
                known_items=set(item_by_name),
            )
        )

    return FinalReview(comment=comment, suggestions=final_suggestions)
