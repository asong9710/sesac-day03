"""Local Streamlit app for reviewing and improving cover-letter answers."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from resume.config import load_upstage_api_key
from resume.models import AnswerSnapshot, EditSuggestion, ItemKey
from resume.storage import (
    IN_PROGRESS_PATH,
    append_snapshot,
    complete_item,
    load_completed_answers,
    load_draft_history,
    load_snapshots,
    reopen_completed_item,
    save_draft_snapshots,
    update_completed_answer,
)
from resume.upstage import (
    UpstageAPIError,
    extract_text,
    suggest_completion,
    suggest_edits,
    suggest_final_review,
)


SUPPORTED_UPLOADS = ["txt", "pdf", "jpg", "jpeg", "png", "docx"]
ITEM_LIMIT_RE = re.compile(r"\s*\((\d+)\s*자\s*이내\)\s*$")


def _new_item(
    item_id: int,
    prompt: str = "",
    limit: str = "",
    answer: str = "",
    saved_key: ItemKey | None = None,
) -> dict[str, Any]:
    return {
        "id": item_id,
        "prompt": prompt,
        "limit": limit,
        "answer": answer,
        "saved_key": saved_key,
    }


def _split_item_label(item_label: str) -> tuple[str, str]:
    match = ITEM_LIMIT_RE.search(item_label)
    if not match:
        return item_label, ""
    return item_label[: match.start()].rstrip(), match.group(1)


def _item_label(prompt: str, limit: str) -> str:
    prompt = prompt.strip()
    limit = limit.strip()
    if not limit:
        return prompt
    if not limit.isdigit():
        raise ValueError("글자 수 제한은 1 이상의 숫자로 입력해 주세요.")
    try:
        numeric_limit = int(limit)
    except ValueError:
        raise ValueError("글자 수 제한은 1 이상의 숫자로 입력해 주세요.") from None
    if numeric_limit < 1:
        raise ValueError("글자 수 제한은 1 이상의 숫자로 입력해 주세요.")
    return f"{prompt} ({numeric_limit}자 이내)"


def _key_tuple(key: ItemKey) -> tuple[str, str, str]:
    return (key.company, key.job, key.item)


def reset_conversation_if_needed(
    previous: tuple[str, str] | None, current: tuple[str, str]
) -> None:
    """Clear in-memory review context when the employer or role changes."""
    if previous is not None and previous != current:
        st.session_state["accepted_history"] = []
        st.session_state["pending_suggestions"] = {}
        st.session_state["pending_final_suggestions"] = []
        st.session_state["completion_proposals"] = {}
        st.session_state["final_review"] = None


def _unique_applications(
    drafts: list[AnswerSnapshot], completed: list[AnswerSnapshot]
) -> list[tuple[str, str]]:
    applications: list[tuple[str, str]] = []
    for snapshot in [*drafts, *completed]:
        pair = (snapshot.key.company, snapshot.key.job)
        if pair not in applications:
            applications.append(pair)
    return applications


def _load_application(
    pair: tuple[str, str],
    drafts: list[AnswerSnapshot],
    completed: list[AnswerSnapshot],
) -> list[dict[str, Any]]:
    ordered_keys: list[ItemKey] = []
    for snapshot in [*drafts, *completed]:
        key = snapshot.key
        if key.company == pair[0] and key.job == pair[1] and key not in ordered_keys:
            ordered_keys.append(key)

    items: list[dict[str, Any]] = []
    for item_id, key in enumerate(ordered_keys, start=1):
        final_matches = [snapshot for snapshot in completed if snapshot.key == key]
        draft_matches = [snapshot for snapshot in drafts if snapshot.key == key]
        latest = final_matches[-1] if final_matches else draft_matches[-1]
        prompt, limit = _split_item_label(key.item)
        items.append(_new_item(item_id, prompt, limit, latest.answer, key))
    st.session_state["next_item_id"] = len(items) + 1
    return items


def _reset_item_widget_state() -> None:
    for state_key in list(st.session_state.keys()):
        if state_key.startswith("item_"):
            del st.session_state[state_key]


def _load_file_into_state(
    label: str, state_key: str, widget_key: str, button_key: str
) -> None:
    uploaded = st.file_uploader(
        f"{label} 파일",
        type=SUPPORTED_UPLOADS,
        key=widget_key,
    )
    if st.button(f"{label} 파일 읽기", key=button_key):
        if uploaded is None:
            st.warning("먼저 파일을 선택해 주세요.")
        else:
            try:
                api_key = "" if uploaded.name.lower().endswith(".txt") else load_upstage_api_key()
                extracted = extract_text(
                    uploaded.name, uploaded.getvalue(), api_key
                )
                if not extracted.strip():
                    raise UpstageAPIError("파일에서 읽을 수 있는 글자를 찾지 못했습니다.")
                st.session_state[state_key] = extracted
                st.success("파일 내용을 입력 칸에 불러왔습니다. 내용을 확인해 주세요.")
            except (UpstageAPIError, RuntimeError, OSError, UnicodeError) as error:
                st.error(str(error))


def _render_upload_and_text(
    label: str,
    state_key: str,
    widget_key: str,
    button_key: str,
    *,
    height: int,
) -> str:
    _load_file_into_state(label, state_key, widget_key, button_key)
    return st.text_area(label, key=state_key, height=height)


def _snapshot_for_item(
    company: str, job: str, item: dict[str, Any]
) -> AnswerSnapshot | None:
    prompt = st.session_state.get(f"item_{item['id']}_prompt", item["prompt"])
    limit = st.session_state.get(f"item_{item['id']}_limit", item["limit"])
    answer = st.session_state.get(f"item_{item['id']}_answer", item["answer"])
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    if not isinstance(limit, str):
        raise ValueError("글자 수 제한은 1 이상의 숫자로 입력해 주세요.")
    return AnswerSnapshot(
        key=ItemKey(company=company.strip(), job=job.strip(), item=_item_label(prompt, limit)),
        answer=answer,
    )


def _save_drafts(
    company: str, job: str, items: list[dict[str, Any]]
) -> tuple[int, str | None]:
    if not company.strip() or not job.strip():
        return 0, "기업 정보와 직무 정보를 먼저 입력해 주세요."
    try:
        changes = []
        seen: set[ItemKey] = set()
        completed_keys = {snapshot.key for snapshot in load_completed_answers()}
        for item in items:
            snapshot = _snapshot_for_item(company.strip(), job.strip(), item)
            if snapshot is None:
                continue
            if snapshot.key in seen:
                return 0, "중복된 항목 이름과 글자 수 제한이 있습니다. 항목을 구분해 주세요."
            seen.add(snapshot.key)
            if snapshot.key in completed_keys:
                continue
            old_key = item.get("saved_key")
            if old_key is not None and (old_key.company, old_key.job) != (snapshot.key.company, snapshot.key.job):
                old_key = None
            changes.append((old_key, snapshot))
        saved = save_draft_snapshots(changes)
        for item in items:
            snapshot = _snapshot_for_item(company.strip(), job.strip(), item)
            if snapshot is not None:
                item["saved_key"] = snapshot.key
        return saved, None
    except (OSError, ValueError) as error:
        return 0, str(error)


def _all_app_items(company: str, job: str, items: list[dict[str, Any]]) -> list[AnswerSnapshot]:
    snapshots = []
    for item in items:
        snapshot = _snapshot_for_item(company.strip(), job.strip(), item)
        if snapshot is not None:
            snapshots.append(snapshot)
    return snapshots


def _answer_widget_key(item_id: int) -> str:
    return f"item_{item_id}_answer"


def _limit_for_item_label(item_label: str) -> int | None:
    match = ITEM_LIMIT_RE.search(item_label)
    return int(match.group(1)) if match else None


def _apply_suggestion(answer: str, suggestion: EditSuggestion) -> str:
    """Replace exactly one matching paragraph and retain surrounding spacing."""
    parts = re.split(r"(\n\s*\n)", answer)
    paragraph_part_indexes = [
        index for index, part in enumerate(parts) if part.strip()
    ]
    if suggestion.paragraph_index >= len(paragraph_part_indexes):
        raise ValueError("답변 문단이 바뀌어 이 제안을 적용할 수 없습니다.")
    part_index = paragraph_part_indexes[suggestion.paragraph_index]
    current_paragraph = parts[part_index]
    if current_paragraph.strip() != suggestion.original.strip():
        raise ValueError("답변 문단이 바뀌어 이 제안을 적용할 수 없습니다.")
    leading = current_paragraph[: len(current_paragraph) - len(current_paragraph.lstrip())]
    trailing = current_paragraph[len(current_paragraph.rstrip()) :]
    parts[part_index] = f"{leading}{suggestion.revised.strip()}{trailing}"
    return "".join(parts)


def _remove_pending_suggestion(
    key: ItemKey, suggestion: EditSuggestion, *, is_final: bool
) -> None:
    if is_final:
        current = st.session_state.get("pending_final_suggestions", [])
        st.session_state["pending_final_suggestions"] = [
            value for value in current if value != suggestion
        ]
    else:
        pending = st.session_state.get("pending_suggestions", {})
        key_id = _key_tuple(key)
        pending[key_id] = [value for value in pending.get(key_id, []) if value != suggestion]
        if not pending[key_id]:
            pending.pop(key_id)
        st.session_state["pending_suggestions"] = pending


def _reject_suggestion_callback(
    key: ItemKey, suggestion: EditSuggestion, is_final: bool
) -> None:
    _remove_pending_suggestion(key, suggestion, is_final=is_final)
    st.session_state["last_action_message"] = "수정 제안을 거절했습니다. 답변과 저장 이력은 그대로입니다."


def _apply_suggestion_callback(
    suggestion: EditSuggestion, item_id: int, is_final: bool
) -> None:
    answer_key = _answer_widget_key(item_id)
    current_answer = st.session_state.get(answer_key, "")
    current_key = st.session_state.get("item_keys_by_id", {}).get(item_id)
    if current_key != suggestion.key:
        st.session_state["last_action_error"] = "항목 정보가 바뀌어 제안을 적용할 수 없습니다. 다시 첨삭해 주세요."
        return
    try:
        revised_answer = _apply_suggestion(current_answer, suggestion)
        if revised_answer == current_answer:
            raise ValueError("답변에 적용할 변경이 없습니다.")
        snapshot = AnswerSnapshot(key=suggestion.key, answer=revised_answer)
        limit = _limit_for_item_label(suggestion.key.item)
        exceeds_limit = limit is not None and len(revised_answer) > limit
        if is_final and exceeds_limit:
            reopen_completed_item(suggestion.key, revised_answer)
            st.session_state["final_review"] = None
            st.session_state["pending_final_suggestions"] = []
            st.session_state["last_action_message"] = (
                "수정안을 반영했습니다. 글자 수 제한을 넘겨 작성 중으로 다시 이동했습니다."
            )
        elif is_final:
            update_completed_answer(suggestion.key, revised_answer)
            st.session_state["last_action_message"] = "최종 답변에 수정안을 반영했습니다."
        else:
            append_snapshot(IN_PROGRESS_PATH, snapshot)
            st.session_state["last_action_message"] = "수정안을 반영하고 답변 이력을 저장했습니다."
        st.session_state[answer_key] = revised_answer
        accepted = st.session_state.get("accepted_history", [])
        accepted.append(snapshot)
        st.session_state["accepted_history"] = accepted
        _remove_pending_suggestion(suggestion.key, suggestion, is_final=is_final)
    except (OSError, ValueError, KeyError) as error:
        st.session_state["last_action_error"] = str(error)


def _complete_item_callback(key: ItemKey, item_id: int) -> None:
    answer = st.session_state.get(_answer_widget_key(item_id), "")
    prompt = st.session_state.get(f"item_{item_id}_prompt", "")
    limit_text = st.session_state.get(f"item_{item_id}_limit", "")
    company = st.session_state.get("company_input", "").strip()
    job = st.session_state.get("job_input", "").strip()
    if not company or not job or not isinstance(prompt, str) or not prompt.strip():
        st.session_state["last_action_error"] = "기업·직무 정보와 항목을 입력한 뒤 완성 처리해 주세요."
        return
    try:
        current_key = ItemKey(company, job, _item_label(prompt, limit_text))
    except (TypeError, ValueError):
        st.session_state["last_action_error"] = "글자 수 제한은 1 이상의 숫자로 입력해 주세요."
        return
    if current_key != key:
        st.session_state["last_action_error"] = "항목 정보가 바뀌었습니다. 화면을 확인한 뒤 다시 완성 처리해 주세요."
        return
    if not answer.strip():
        st.session_state["last_action_error"] = "답변을 입력한 뒤 완성 처리해 주세요."
        return
    limit = _limit_for_item_label(key.item)
    if limit is not None and len(answer) > limit:
        st.session_state["last_action_error"] = "글자 수 제한을 넘은 답변은 완성할 수 없습니다."
        return
    try:
        history = load_draft_history(key)
        if not history or history[-1].answer != answer:
            append_snapshot(
                IN_PROGRESS_PATH,
                AnswerSnapshot(key=key, answer=answer),
            )
        complete_item(key)
        st.session_state.get("completion_proposals", {}).pop(_key_tuple(key), None)
        pending = st.session_state.get("pending_suggestions", {})
        pending.pop(_key_tuple(key), None)
        st.session_state["pending_suggestions"] = pending
        st.session_state["last_action_message"] = "항목을 완성 CSV에 저장했습니다."
    except (OSError, ValueError, KeyError) as error:
        st.session_state["last_action_error"] = str(error)


def _render_item(
    item: dict[str, Any],
    company: str,
    job: str,
    completed_keys: set[ItemKey],
) -> None:
    item_id = item["id"]
    prompt_key = f"item_{item_id}_prompt"
    limit_key = f"item_{item_id}_limit"
    answer_key = _answer_widget_key(item_id)
    st.session_state.setdefault(prompt_key, item["prompt"])
    st.session_state.setdefault(limit_key, item["limit"])
    st.session_state.setdefault(answer_key, item["answer"])
    initial_prompt = st.session_state[prompt_key]
    try:
        initial_item_label = _item_label(initial_prompt, st.session_state[limit_key])
        initial_key = ItemKey(company.strip(), job.strip(), initial_item_label)
    except (TypeError, ValueError):
        initial_key = None
    is_complete = initial_key in completed_keys if initial_key else False

    heading = initial_prompt.strip() or f"자기소개서 항목 {item_id}"
    with st.expander(heading, expanded=True):
        if not is_complete:
            _load_file_into_state(
                f"항목 {item_id} 문구",
                prompt_key,
                f"item_{item_id}_prompt_upload",
                f"item_{item_id}_prompt_load",
            )
        prompt = st.text_input("자기소개서 항목", key=prompt_key, disabled=is_complete)
        limit_text = st.text_input("글자 수 제한", key=limit_key, disabled=is_complete)
        valid_limit = True
        limit_value: int | None = None
        if limit_text.strip():
            if not limit_text.strip().isdigit():
                st.error("글자 수 제한은 1 이상의 숫자로 입력해 주세요.")
                valid_limit = False
            else:
                try:
                    limit_value = int(limit_text.strip())
                    if limit_value < 1:
                        raise ValueError
                except ValueError:
                    st.error("글자 수 제한은 1 이상의 숫자로 입력해 주세요.")
                    valid_limit = False
        key = None
        if company.strip() and job.strip() and prompt.strip() and valid_limit:
            try:
                key = ItemKey(company.strip(), job.strip(), _item_label(prompt, limit_text))
            except ValueError:
                valid_limit = False
        is_complete = key in completed_keys if key else False
        if not is_complete:
            _load_file_into_state(
                f"항목 {item_id} 답변",
                answer_key,
                f"item_{item_id}_answer_upload",
                f"item_{item_id}_answer_load",
            )
        answer = st.text_area(
            "내 답변",
            key=answer_key,
            height=180,
            disabled=is_complete,
        )

        if limit_value is not None:
            st.caption(f"글자 수 {len(answer)} / {limit_value}자 (공백 포함)")
            if len(answer) > limit_value:
                st.warning(f"글자 수 제한을 {len(answer) - limit_value}자 초과했습니다.")
        else:
            st.caption(f"글자 수 {len(answer)}자 (공백 포함)")

        if is_complete:
            st.success("완성")
        elif answer.strip():
            st.info("작성 중")
        else:
            st.caption("미작성")

        if key is None:
            st.warning("기업·직무 정보, 항목, 글자 수 제한을 확인해 주세요.")
            return

        st.session_state.setdefault("item_keys_by_id", {})[item_id] = key
        if not is_complete:
            st.checkbox(
                "첨삭받을 항목 선택",
                key=f"item_{item_id}_selected",
                disabled=not answer.strip() or not valid_limit,
            )
            limit_exceeded = limit_value is not None and len(answer) > limit_value
            button_columns = st.columns(2)
            button_columns[0].button(
                "완성으로 표시",
                key=f"complete_{item_id}",
                disabled=not answer.strip() or limit_exceeded or not valid_limit,
                on_click=_complete_item_callback,
                args=(key, item_id),
                use_container_width=True,
            )
            if button_columns[1].button(
                "AI 완성 제안",
                key=f"suggest_completion_{item_id}",
                disabled=not answer.strip() or not valid_limit,
                use_container_width=True,
            ):
                try:
                    api_key = load_upstage_api_key()
                    ready, reason = suggest_completion(
                        key.company, key.job, key.item, answer, api_key
                    )
                    proposals = st.session_state.setdefault("completion_proposals", {})
                    proposals[_key_tuple(key)] = {"ready": ready, "reason": reason}
                except (UpstageAPIError, RuntimeError) as error:
                    st.error(str(error))

            proposal = st.session_state.get("completion_proposals", {}).get(_key_tuple(key))
            if proposal:
                if proposal["ready"]:
                    st.info(f"AI 완성 제안: {proposal['reason']}")
                    st.button(
                        "제안에 동의하고 완성",
                        key=f"accept_completion_{item_id}",
                        disabled=limit_exceeded,
                        on_click=_complete_item_callback,
                        args=(key, item_id),
                    )
                else:
                    st.caption(f"AI 의견: 아직 다듬을 부분이 있습니다. {proposal['reason']}")


def _render_pending_suggestions(
    item_ids_by_key: dict[tuple[str, str, str], int]
) -> None:
    pending = st.session_state.get("pending_suggestions", {})
    if not pending:
        return
    st.subheader("문단별 첨삭 제안")
    for key_id, suggestions in pending.items():
        st.markdown(f"**{key_id[2]}**")
        for index, suggestion in enumerate(list(suggestions)):
            st.markdown(f"**문단 {suggestion.paragraph_index + 1} — 원문**\n\n{suggestion.original}")
            st.markdown(f"**수정 제안**\n\n{suggestion.revised}")
            st.caption(f"이유: {suggestion.reason}")
            columns = st.columns(2)
            item_id = item_ids_by_key.get(key_id)
            if item_id is None:
                st.warning("항목이 바뀌어 이 제안은 적용할 수 없습니다.")
                continue
            columns[0].button(
                "반영",
                key=f"accept_edit_{item_id}_{index}",
                on_click=_apply_suggestion_callback,
                args=(suggestion, item_id, False),
                use_container_width=True,
            )
            columns[1].button(
                "거절",
                key=f"reject_edit_{item_id}_{index}",
                on_click=_reject_suggestion_callback,
                args=(suggestion.key, suggestion, False),
                use_container_width=True,
            )


def _render_final_review(
    item_ids_by_key: dict[tuple[str, str, str], int]
) -> None:
    review = st.session_state.get("final_review")
    if review is None:
        return
    st.subheader("최종 코멘트")
    st.write(review.comment)
    suggestions = st.session_state.get("pending_final_suggestions", [])
    if not suggestions:
        st.caption("선택할 최종 수정 제안이 없습니다.")
        return
    st.subheader("전체 흐름을 고려한 최종 수정 제안")
    for index, suggestion in enumerate(list(suggestions)):
        item_id = item_ids_by_key.get(_key_tuple(suggestion.key))
        st.markdown(f"**{suggestion.key.item} · 문단 {suggestion.paragraph_index + 1}**")
        st.markdown(f"**원문**\n\n{suggestion.original}")
        st.markdown(f"**수정 제안**\n\n{suggestion.revised}")
        st.caption(f"이유: {suggestion.reason}")
        if item_id is None:
            st.warning("항목이 바뀌어 이 제안은 적용할 수 없습니다.")
            continue
        columns = st.columns(2)
        columns[0].button(
            "최종안 반영",
            key=f"accept_final_{index}",
            on_click=_apply_suggestion_callback,
            args=(suggestion, item_id, True),
            use_container_width=True,
        )
        columns[1].button(
            "거절",
            key=f"reject_final_{index}",
            on_click=_reject_suggestion_callback,
            args=(suggestion.key, suggestion, True),
            use_container_width=True,
        )


def render_app() -> None:
    st.set_page_config(page_title="자기소개서 첨삭", page_icon="✍️", layout="wide")
    st.title("자기소개서 첨삭")
    st.caption("직무에 맞춰 문단별 첨삭안을 검토하고, 원하는 수정만 반영하세요.")

    try:
        drafts = load_snapshots(IN_PROGRESS_PATH)
        completed = load_completed_answers()
    except (OSError, ValueError) as error:
        st.error(f"지원 이력 CSV를 읽지 못했습니다: {error}")
        st.stop()

    applications = _unique_applications(drafts, completed)
    selection = st.selectbox(
        "작성 중 또는 완성된 지원 건 불러오기",
        options=[None, *applications],
        format_func=lambda pair: "새 지원 건" if pair is None else f"{pair[0]} · {pair[1]}",
        key="application_selector",
    )

    st.session_state.setdefault("loaded_pair", None)
    if selection != st.session_state["loaded_pair"]:
        _reset_item_widget_state()
        st.session_state["loaded_pair"] = selection
        st.session_state["company_input"] = selection[0] if selection else ""
        st.session_state["job_input"] = selection[1] if selection else ""
        st.session_state["items"] = _load_application(selection, drafts, completed) if selection else []
        st.session_state["next_item_id"] = len(st.session_state["items"]) + 1
        st.session_state["accepted_history"] = []
        st.session_state["conversation_key"] = selection
        st.session_state["pending_suggestions"] = {}
        st.session_state["pending_final_suggestions"] = []
        st.session_state["completion_proposals"] = {}
        st.session_state["final_review"] = None

    st.session_state.setdefault("company_input", "")
    st.session_state.setdefault("job_input", "")
    st.session_state.setdefault("items", [])
    st.session_state.setdefault("next_item_id", 1)
    st.session_state.setdefault("accepted_history", [])
    st.session_state.setdefault("pending_suggestions", {})
    st.session_state.setdefault("pending_final_suggestions", [])
    st.session_state.setdefault("completion_proposals", {})
    st.session_state.setdefault("conversation_key", None)
    st.session_state.setdefault("final_review", None)
    st.session_state.setdefault("item_keys_by_id", {})

    company = _render_upload_and_text(
        "기업 정보",
        "company_input",
        "company_file_upload",
        "company_file_load",
        height=110,
    )
    job = _render_upload_and_text(
        "직무 정보 및 채용 공고",
        "job_input",
        "job_file_upload",
        "job_file_load",
        height=180,
    )

    current_conversation_key = (company.strip(), job.strip())
    if current_conversation_key != st.session_state["conversation_key"]:
        reset_conversation_if_needed(
            st.session_state["conversation_key"], current_conversation_key
        )
        st.session_state["conversation_key"] = current_conversation_key

    st.subheader("자기소개서 항목")
    if not st.session_state["items"]:
        st.session_state["items"].append(_new_item(st.session_state["next_item_id"]))
        st.session_state["next_item_id"] += 1

    completed_keys = {snapshot.key for snapshot in completed}
    st.session_state["item_keys_by_id"] = {}
    item_ids_by_key: dict[tuple[str, str, str], int] = {}
    for item in list(st.session_state["items"]):
        _render_item(item, company, job, completed_keys)
        key = st.session_state["item_keys_by_id"].get(item["id"])
        if key is not None:
            item_ids_by_key[_key_tuple(key)] = item["id"]

    action_columns = st.columns([1, 1, 2])
    if action_columns[0].button("항목 추가", use_container_width=True):
        st.session_state["items"].append(_new_item(st.session_state["next_item_id"]))
        st.session_state["next_item_id"] += 1
        st.rerun()

    if action_columns[1].button("작성 중으로 저장", type="primary", use_container_width=True):
        saved, error = _save_drafts(company, job, st.session_state["items"])
        if error:
            st.error(error)
        else:
            st.success(f"{saved}개 항목의 답변 이력을 저장했습니다.")
            st.rerun()

    if action_columns[2].button("선택 항목 첨삭하기", use_container_width=True):
        if not company.strip() or not job.strip():
            st.error("기업 정보와 직무 정보를 먼저 입력해 주세요.")
        else:
            selected_items = []
            selection_error = None
            try:
                for item in st.session_state["items"]:
                    if not st.session_state.get(f"item_{item['id']}_selected", False):
                        continue
                    snapshot = _snapshot_for_item(company, job, item)
                    if snapshot is not None and snapshot.answer.strip() and snapshot.key not in completed_keys:
                        selected_items.append(snapshot)
            except ValueError as error:
                selection_error = str(error)
            if selection_error:
                st.error(selection_error)
            elif not selected_items:
                st.warning("답변이 있는 첨삭 항목을 선택해 주세요.")
            else:
                try:
                    api_key = load_upstage_api_key()
                    staged_suggestions: dict[tuple[str, str, str], list[EditSuggestion]] = {}
                    draft_changes: list[tuple[ItemKey | None, AnswerSnapshot]] = []
                    with st.spinner("선택한 항목을 첨삭하고 있습니다..."):
                        for snapshot in selected_items:
                            item = next(
                                row for row in st.session_state["items"]
                                if _snapshot_for_item(company, job, row) == snapshot
                            )
                            old_key = item.get("saved_key")
                            if old_key is not None and (old_key.company, old_key.job) != (snapshot.key.company, snapshot.key.job):
                                old_key = None
                            history = load_draft_history(old_key) if old_key else []
                            history = [
                                AnswerSnapshot(key=snapshot.key, answer=entry.answer)
                                for entry in history
                            ]
                            identity_changed = (
                                old_key is not None and old_key != snapshot.key
                            )
                            answer_changed = not history or history[-1].answer != snapshot.answer
                            if answer_changed:
                                history.append(snapshot)
                            if answer_changed or identity_changed:
                                draft_changes.append((old_key, snapshot))
                            staged_suggestions[_key_tuple(snapshot.key)] = suggest_edits(
                                snapshot.key.company,
                                snapshot.key.job,
                                snapshot.key.item,
                                snapshot.answer,
                                history,
                                api_key,
                            )
                    save_draft_snapshots(draft_changes)
                    for snapshot in selected_items:
                        item = next(
                            row for row in st.session_state["items"]
                            if _snapshot_for_item(company, job, row) == snapshot
                        )
                        item["saved_key"] = snapshot.key
                    st.session_state["pending_suggestions"] = {
                        **st.session_state["pending_suggestions"],
                        **staged_suggestions,
                    }
                    st.session_state["accepted_history"] = [
                        entry
                        for snapshot in selected_items
                        for entry in load_draft_history(snapshot.key)
                    ]
                    st.success("첨삭 제안을 준비했습니다.")
                except (UpstageAPIError, RuntimeError, OSError, ValueError) as error:
                    st.error(str(error))

    if st.session_state.get("last_action_error"):
        st.error(st.session_state.pop("last_action_error"))
    if st.session_state.get("last_action_message"):
        st.success(st.session_state.pop("last_action_message"))

    _render_pending_suggestions(item_ids_by_key)

    current_snapshots: list[AnswerSnapshot] = []
    valid_current_items = True
    try:
        for editor_item in st.session_state["items"]:
            snapshot = _snapshot_for_item(company, job, editor_item)
            if snapshot is None:
                valid_current_items = False
            else:
                current_snapshots.append(snapshot)
    except ValueError:
        valid_current_items = False
    if len({snapshot.key for snapshot in current_snapshots}) != len(current_snapshots):
        valid_current_items = False
    completed_all = load_completed_answers()
    drafts_all = load_snapshots(IN_PROGRESS_PATH)
    current_pair = (company.strip(), job.strip())
    persisted_keys = {
        snapshot.key
        for snapshot in [*drafts_all, *completed_all]
        if (snapshot.key.company, snapshot.key.job) == current_pair
    }
    current_keys = {snapshot.key for snapshot in current_snapshots}
    required_keys = persisted_keys | current_keys
    completed_now = {snapshot.key for snapshot in completed_all}
    all_complete = (
        bool(current_pair[0] and current_pair[1])
        and valid_current_items
        and bool(required_keys)
        and required_keys.issubset(completed_now)
    )
    if all_complete:
        st.success("이 지원 건의 모든 자기소개서 항목이 완성되었습니다.")
        if st.button("최종 첨삭 받기", type="primary"):
            try:
                api_key = load_upstage_api_key()
                with st.spinner("전체 답변의 흐름과 구조를 살펴보고 있습니다..."):
                    review = suggest_final_review(
                        company.strip(),
                        job.strip(),
                        load_completed_answers(),
                        api_key,
                    )
                st.session_state["final_review"] = review
                st.session_state["pending_final_suggestions"] = list(review.suggestions)
            except (UpstageAPIError, RuntimeError) as error:
                st.error(str(error))
    else:
        st.session_state["final_review"] = None
        st.session_state["pending_final_suggestions"] = []
    _render_final_review(item_ids_by_key)


if __name__ == "__main__":
    render_app()
