from __future__ import annotations

import calendar
import html
import sqlite3
from datetime import date
from pathlib import Path

import streamlit as st


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "todos.db"
WEEKDAYS = ("일", "월", "화", "수", "목", "금", "토")


def get_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due_date TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0
            )
            """
        )


def get_todos() -> list[sqlite3.Row]:
    with get_connection() as connection:
        return connection.execute(
            "SELECT id, title, due_date, completed FROM todos ORDER BY id"
        ).fetchall()


def get_todo(todo_id: int) -> sqlite3.Row | None:
    with get_connection() as connection:
        return connection.execute(
            "SELECT id, title, due_date, completed FROM todos WHERE id = ?",
            (todo_id,),
        ).fetchone()


def add_todo(title: str, due_date: date) -> None:
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO todos (title, due_date) VALUES (?, ?)",
            (title, due_date.isoformat()),
        )


def update_todo(todo_id: int, title: str, due_date: date) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE todos SET title = ?, due_date = ? WHERE id = ?",
            (title, due_date.isoformat(), todo_id),
        )


def set_completed(todo_id: int, completed: bool) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE todos SET completed = ? WHERE id = ?",
            (int(completed), todo_id),
        )


def delete_todo(todo_id: int) -> None:
    with get_connection() as connection:
        connection.execute("DELETE FROM todos WHERE id = ?", (todo_id,))


def select_date(day: date) -> None:
    st.session_state.selected_day = day
    st.session_state.calendar_year = day.year
    st.session_state.calendar_month = day.month
    st.session_state.add_deadline = day


def move_month(offset: int) -> None:
    month_index = st.session_state.calendar_year * 12 + st.session_state.calendar_month - 1 + offset
    st.session_state.calendar_year, month_zero_based = divmod(month_index, 12)
    st.session_state.calendar_month = month_zero_based + 1


def add_todo_from_form() -> None:
    title = st.session_state.get("task_title", "").strip()
    due_date = st.session_state.get("add_deadline", st.session_state.selected_day)
    st.session_state.add_error = ""
    if not title:
        st.session_state.add_error = "할 일 제목을 적어 주세요."
        return

    add_todo(title, due_date)
    select_date(due_date)
    st.session_state.task_title = ""


def toggle_todo(todo_id: int) -> None:
    set_completed(todo_id, st.session_state[f"todo_done_{todo_id}"])


def cancel_edit(todo_id: int) -> None:
    st.session_state.active_edit = None
    st.session_state.edit_error = ""
    st.session_state.pop(f"edit_title_{todo_id}", None)
    st.session_state.pop(f"edit_date_{todo_id}", None)


@st.dialog("할 일 수정")
def render_edit_dialog(todo_id: int) -> None:
    todo = get_todo(todo_id)
    if todo is None:
        st.session_state.active_edit = None
        return

    title_key = f"edit_title_{todo_id}"
    date_key = f"edit_date_{todo_id}"
    st.session_state.setdefault(title_key, todo["title"])
    st.session_state.setdefault(date_key, date.fromisoformat(todo["due_date"]))

    with st.form(f"edit_form_{todo_id}"):
        st.text_input("할 일 제목", key=title_key)
        st.date_input("마감 날짜", key=date_key, format="YYYY/MM/DD")
        if st.session_state.get("edit_error"):
            st.warning(st.session_state.edit_error)
        save_col, cancel_col = st.columns(2)
        with save_col:
            save_clicked = st.form_submit_button("저장", type="primary", use_container_width=True)
        with cancel_col:
            cancel_clicked = st.form_submit_button("취소", use_container_width=True)

    if save_clicked:
        title = st.session_state.get(title_key, "").strip()
        due_date = st.session_state.get(date_key, date.today())
        if not title:
            st.session_state.edit_error = "할 일 제목을 적어 주세요."
            st.rerun()
        update_todo(todo_id, title, due_date)
        st.session_state.edit_error = ""
        st.session_state.active_edit = None
        select_date(due_date)
        st.rerun()
    if cancel_clicked:
        cancel_edit(todo_id)
        st.rerun()


@st.dialog("할 일 삭제")
def render_delete_dialog(todo_id: int) -> None:
    todo = get_todo(todo_id)
    if todo is None:
        st.session_state.active_delete = None
        return

    st.write("이 할 일을 삭제할까요?")
    st.markdown(f'<div class="delete-title">{html.escape(todo["title"])}</div>', unsafe_allow_html=True)
    delete_col, cancel_col = st.columns(2)
    with delete_col:
        if st.button("삭제", type="primary", use_container_width=True):
            delete_todo(todo_id)
            st.session_state.active_delete = None
            st.rerun()
    with cancel_col:
        if st.button("취소", use_container_width=True, key=f"cancel_delete_{todo_id}"):
            st.session_state.active_delete = None
            st.rerun()


def inject_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp { background: #fff; }
        .block-container { max-width: 1500px; padding-top: 2.2rem; padding-bottom: 4rem; }
        h1 { letter-spacing: -0.055em; }
        .calendar-heading { display:flex; align-items:center; justify-content:center; min-height:3rem; }
        .calendar-heading h2 { margin:0; font-size:1.75rem; }
        .weekday { text-align:center; padding:.4rem 0; font-weight:650; color:#575757; }
        .st-key-calendar_grid [data-testid="stButton"] button {
            height: 6.2rem; min-height: 6.2rem; padding: .35rem .2rem;
            white-space: pre-line; overflow: visible; line-height:1.45;
        }
        .st-key-calendar_grid [data-testid="stButton"] button p {
            white-space: pre-line; overflow-wrap:anywhere; line-height:1.45;
        }
        .st-key-calendar_grid [data-testid="stButton"] { margin-bottom:.35rem; }
        .todo-title { overflow-wrap:anywhere; white-space:pre-wrap; line-height:1.55; padding:.35rem 0; }
        .todo-title.done { color:#858585; text-decoration:line-through; }
        .delete-title { overflow-wrap:anywhere; white-space:pre-wrap; padding:.65rem 0 1rem; }
        [data-testid="stCheckbox"] label p { overflow-wrap:anywhere; }
        @media (max-width: 800px) {
            .block-container { padding:1.2rem 1rem 3rem; }
            .st-key-calendar_grid [data-testid="stButton"] button { height:5.2rem; min-height:5.2rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_calendar(todo_rows: list[sqlite3.Row]) -> None:
    selected = st.session_state.selected_day
    year = st.session_state.calendar_year
    month = st.session_state.calendar_month
    counts: dict[str, int] = {}
    for todo in todo_rows:
        counts[todo["due_date"]] = counts.get(todo["due_date"], 0) + 1

    previous, month_col, next_col, today_col = st.columns([1.05, 1.45, 1.05, 0.85])
    with previous:
        st.button("‹  이전 달", use_container_width=True, on_click=move_month, args=(-1,))
    with month_col:
        st.markdown(f'<div class="calendar-heading"><h2>{year}년 {month}월</h2></div>', unsafe_allow_html=True)
    with next_col:
        st.button("다음 달  ›", use_container_width=True, on_click=move_month, args=(1,))
    with today_col:
        st.button("오늘", use_container_width=True, on_click=select_date, args=(date.today(),))

    with st.container(key="calendar_grid"):
        weekday_cols = st.columns(7, gap="small")
        for column, weekday in zip(weekday_cols, WEEKDAYS):
            with column:
                st.markdown(f'<div class="weekday">{weekday}</div>', unsafe_allow_html=True)

        month_rows = calendar.Calendar(firstweekday=6).monthdayscalendar(year, month)
        for week in month_rows:
            day_cols = st.columns(7, gap="small")
            for column, day_number in zip(day_cols, week):
                with column:
                    if day_number == 0:
                        st.markdown("<div style='height:6.55rem'></div>", unsafe_allow_html=True)
                        continue
                    day = date(year, month, day_number)
                    label_parts = [str(day_number)]
                    if day == date.today():
                        label_parts.append("오늘")
                    count = counts.get(day.isoformat(), 0)
                    if count:
                        label_parts.append(f"{count}개")
                    st.button(
                        "\n".join(label_parts),
                        key=f"calendar_{year}_{month}_{day_number}",
                        type="primary" if day == selected else "secondary",
                        use_container_width=True,
                        on_click=select_date,
                        args=(day,),
                    )


def render_todo_list(todo_rows: list[sqlite3.Row]) -> None:
    selected = st.session_state.selected_day
    weekday = WEEKDAYS[(selected.weekday() + 1) % 7]
    st.subheader(f"{selected.month}월 {selected.day}일({weekday}) 할 일")

    day_todos = [todo for todo in todo_rows if todo["due_date"] == selected.isoformat()]
    completed_count = sum(bool(todo["completed"]) for todo in day_todos)
    st.write(f"완료 {completed_count}개 / 전체 {len(day_todos)}개")

    filter_col, spacer = st.columns([1, 2])
    with filter_col:
        view = st.radio("보기", ("전체", "진행 중", "완료"), horizontal=True, key="todo_view")

    if not day_todos:
        st.info("이 날짜에는 할 일이 없습니다.")
        return

    if view == "진행 중":
        visible_todos = [todo for todo in day_todos if not todo["completed"]]
    elif view == "완료":
        visible_todos = [todo for todo in day_todos if todo["completed"]]
    else:
        visible_todos = day_todos

    if not visible_todos:
        if view == "진행 중":
            st.info("진행 중인 할 일이 없습니다.")
        elif view == "완료":
            st.info("완료한 할 일이 없습니다.")
        return

    for todo in visible_todos:
        todo_id = todo["id"]
        check_col, title_col, edit_col, delete_col = st.columns([0.55, 5.6, 1.1, 1.1], vertical_alignment="center")
        with check_col:
            st.checkbox(
                f"완료: {todo['title']}",
                value=bool(todo["completed"]),
                key=f"todo_done_{todo_id}",
                label_visibility="collapsed",
                on_change=toggle_todo,
                args=(todo_id,),
            )
        with title_col:
            state_class = "done" if todo["completed"] else ""
            st.markdown(
                f'<div class="todo-title {state_class}">{html.escape(todo["title"])}</div>',
                unsafe_allow_html=True,
            )
        with edit_col:
            if st.button("수정", key=f"edit_{todo_id}", use_container_width=True):
                st.session_state.active_edit = todo_id
                st.session_state.edit_error = ""
                st.rerun()
        with delete_col:
            if st.button("삭제", key=f"delete_{todo_id}", use_container_width=True):
                st.session_state.active_delete = todo_id
                st.rerun()


def main() -> None:
    st.set_page_config(page_title="할 일", page_icon="🗓️", layout="wide")
    inject_styles()
    initialize_database()

    today = date.today()
    st.session_state.setdefault("selected_day", today)
    st.session_state.setdefault("calendar_year", today.year)
    st.session_state.setdefault("calendar_month", today.month)
    st.session_state.setdefault("add_deadline", st.session_state.selected_day)
    st.session_state.setdefault("task_title", "")
    st.session_state.setdefault("add_error", "")
    st.session_state.setdefault("active_edit", None)
    st.session_state.setdefault("active_delete", None)

    st.title("할 일")
    with st.form("add_task_form", clear_on_submit=False):
        title_col, date_col, submit_col = st.columns([5.5, 2.1, 1])
        with title_col:
            st.text_input("할 일 제목", placeholder="예: 3일차 실습 자료 미리 읽기", key="task_title")
        with date_col:
            st.date_input("마감 날짜", key="add_deadline", format="YYYY/MM/DD")
        with submit_col:
            st.markdown("<div style='height:1.85rem'></div>", unsafe_allow_html=True)
            st.form_submit_button("추가", type="primary", use_container_width=True, on_click=add_todo_from_form)
    if st.session_state.add_error:
        st.warning(st.session_state.add_error)

    todo_rows = get_todos()
    calendar_col, list_col = st.columns([1.25, 1], gap="large")
    with calendar_col:
        render_calendar(todo_rows)
    with list_col:
        render_todo_list(todo_rows)

    if st.session_state.active_edit is not None:
        render_edit_dialog(st.session_state.active_edit)
    if st.session_state.active_delete is not None:
        render_delete_dialog(st.session_state.active_delete)


if __name__ == "__main__":
    main()
