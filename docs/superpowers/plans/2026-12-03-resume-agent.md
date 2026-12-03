# 자기소개서 첨삭 에이전트 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** `resume/requirements.md`에 맞춰 자기소개서 문단 첨삭, 선택적 반영, CSV 이력 관리를 제공하는 로컬 Streamlit 앱을 만든다.

**Architecture:** `resume/app.py`가 화면과 세션 상태를 관리한다. `resume/storage.py`는 작성 중 스냅샷과 완성 답변 CSV를 관리하고, `resume/upstage.py`는 문서 파싱과 Solar Chat Completions 요청을 담당한다. `resume/config.py`에서 저장소 바깥의 `.env`를 읽으며 비밀 값은 UI나 로그에 내보내지 않는다.

**Tech Stack:** Python 3.12+, Streamlit, requests, python-dotenv, Upstage Document Parse, Upstage Chat Completions (`solar-mini-4`), uv, CSV

**Spec:** `resume/requirements.md`

## Global Constraints

- 저장소 루트에서 `uv run streamlit run resume/app.py`로 실행한다.
- Upstage 키는 `../sesac-day02/.env`의 `UPSTAGE_API_KEY`에서 읽는다.
- 첨삭 모델은 `solar-mini-4`를 사용한다.
- 작성 중 파일은 `resume/in_progress.csv`, 완성 파일은 `resume/completed.csv`이며 CSV 헤더는 `기업,직무,항목,답변`이다.
- CSV는 UTF-8 BOM으로 읽고 쓴다. 수정 이력은 작성 중 CSV의 행 순서로 표현하고, 완성 CSV에는 항목별 최종 답변만 둔다.
- 거절한 제안은 이후 API 문맥에 포함하지 않는다. 기업 또는 직무가 바뀌면 앱 메모리의 문맥을 비운다.
- API 키, 사용자 CSV, 업로드 원본은 커밋하거나 로그/화면/API 오류 메시지에 키 값을 포함하지 않는다.
- 자동화 테스트를 추가하거나 실행하지 않는다. 구현 중 테스트 실행을 원하면 사용자에게 요청한다.

## Review Focus

- CSV 필드에 쉼표, 따옴표, 줄바꿈이 있는 답변을 저장하고 다시 읽을 때 원문이 유지되는지 살핀다.
- 같은 기업·직무·항목을 다시 열었을 때 작성 중 행의 순서와 마지막 답변을 보존하는지 살핀다.
- 완성 처리가 중복 행이나 과거 스냅샷을 완성 CSV에 복사하지 않는지 살핀다.
- 거절한 문단 제안이 이후 요청 문맥에 섞이지 않고, 기업/직무 변경에 문맥이 초기화되는지 살핀다.
- 파일 파싱 실패, API 오류, 키 누락 때 원본 답변과 CSV가 보존되고 키 값이 표시되지 않는지 살핀다.

## 파일 구성

- `resume/app.py`: Streamlit 입력/첨삭/완성 화면, 파일 업로드, 세션 및 대화 상태.
- `resume/models.py`: 항목 키, 답변 스냅샷, 문단 제안, 최종 리뷰의 자료 구조.
- `resume/config.py`: 외부 `.env`에서 API 키를 안전하게 읽는 설정.
- `resume/storage.py`: CSV 읽기/쓰기, 작성 중 스냅샷 추가, 완성 이동과 최종 답변 갱신.
- `resume/upstage.py`: 로컬 TXT 읽기, Document Parse 호출, Solar Chat 요청과 응답 구조 확인.
- `pyproject.toml`, `uv.lock`: `requests`와 `python-dotenv` 의존성 선언.
- `.gitignore`: `resume/in_progress.csv`와 `resume/completed.csv` 제외.

## 작업 단계

### Task 1: 자료 구조와 안전한 API 설정

**Files:**
- Create: `resume/models.py`
- Create: `resume/config.py`
- Modify: `pyproject.toml`, `uv.lock`, `.gitignore`

**Interfaces:**
- `ItemKey(company: str, job: str, item: str)`: CSV의 답변 한 항목을 식별한다.
- `AnswerSnapshot(key: ItemKey, answer: str)`: CSV 한 행의 네 필드를 나타낸다.
- `EditSuggestion(key: ItemKey, paragraph_index: int, original: str, revised: str, reason: str)`: 어느 항목의 어느 문단인지 식별하는 제안.
- `FinalReview(comment: str, suggestions: list[EditSuggestion])`: 전체 첨삭 의견과 항목별 적용 제안.
- `load_upstage_api_key() -> str`: `resume/config.py` 위치에서 저장소 루트를 계산해 `../sesac-day02/.env`의 `UPSTAGE_API_KEY`만 읽고, 누락 시 값이 포함되지 않은 오류를 반환한다.

- [ ] `ItemKey`, `AnswerSnapshot`, `EditSuggestion`, `FinalReview` 자료 구조를 정의한다.
- [ ] `python-dotenv`를 사용해 `.env`에서 키를 읽고, 키가 없거나 비었을 때 안전한 오류를 정의한다.
- [ ] `requests`와 `python-dotenv`를 uv 프로젝트 의존성으로 추가한다.
- [ ] 두 resume CSV 경로를 `.gitignore`에 추가한다.

### Task 2: CSV 작성 이력과 완성 상태 저장

**Files:**
- Create: `resume/storage.py`
- Uses: `resume/models.py`

**Interfaces:**
- `load_snapshots(path: Path) -> list[AnswerSnapshot]`: UTF-8 BOM CSV를 행 순서대로 읽는다. 파일이 없으면 빈 목록을 반환한다.
- `append_snapshot(path: Path, snapshot: AnswerSnapshot) -> None`: 헤더가 없으면 생성하고 새 전체 답변을 한 행 추가한다.
- `load_draft_history(key: ItemKey) -> list[AnswerSnapshot]`: 같은 키의 작성 중 스냅샷을 순서대로 반환한다.
- `complete_item(key: ItemKey) -> AnswerSnapshot`: 같은 키의 작성 중 이력 중 최신 답변만 완성 CSV에 기록하고 작성 중 행은 제거한다.
- `update_completed_answer(key: ItemKey, answer: str) -> None`: 완성 CSV의 해당 항목 최종 답변을 갱신한다.
- `reopen_completed_item(key: ItemKey, answer: str) -> AnswerSnapshot`: 최종 편집으로 글자 수가 초과하면 기존 완성 답변과 수정본을 작성 중 이력으로 옮기고 완성 행을 제거한다.

- [ ] Python `csv` 모듈로 네 열(`기업`, `직무`, `항목`, `답변`)을 보존해 읽고 쓴다.
- [ ] 직접 입력/반영 저장은 `append_snapshot`으로만 작성 중 이력에 추가한다.
- [ ] 완성 이동은 먼저 작성 중 최신 스냅샷을 확인한 뒤 CSV 파일을 갱신해 과거 스냅샷이 완성 파일로 복사되지 않게 한다.
- [ ] 동일 키가 완성 CSV에 이미 있으면 중복 완성 행을 만들지 않고 현재 최종 답변을 사용한다.

### Task 3: Upstage 문서 추출과 첨삭 클라이언트

**Files:**
- Create: `resume/upstage.py`
- Uses: `resume/config.py`, `resume/models.py`

**Interfaces:**
- `extract_text(filename: str, content: bytes, api_key: str) -> str`: `.txt`는 UTF-8 계열로 로컬에서 읽고, PDF/이미지/DOCX는 Upstage Document Parse 결과의 텍스트를 반환한다.
- `suggest_edits(company: str, job: str, item: str, answer: str, accepted_history: list[AnswerSnapshot], api_key: str) -> list[EditSuggestion]`: 현재 답변을 문단별로 검토하고 구조화된 제안 목록을 반환한다.
- `suggest_completion(company: str, job: str, item: str, answer: str, api_key: str) -> tuple[bool, str]`: AI의 완성 제안 여부와 이유를 반환한다. 완성 처리 자체는 하지 않는다.
- `suggest_final_review(company: str, job: str, snapshots: list[AnswerSnapshot], api_key: str) -> FinalReview`: 완성 항목들을 종합한 코멘트와 선택적 수정 제안을 반환한다.

- [ ] 업로드된 파일 바이트를 임시 파일로 영구 저장하지 않고 Document Parse 요청에 전달한다.
- [ ] Chat Completions 요청에 `model="solar-mini-4"`와 현재 기업/직무/항목/답변 정보를 전달한다.
- [ ] 응답의 JSON 구조와 원문 문단 대응을 확인하고, 파싱 실패는 사용자 답변을 바꾸지 않는 안전한 오류로 처리한다.
- [ ] 예외 메시지와 로깅에 Authorization 헤더나 API 키를 포함하지 않는다.

### Task 4: 입력·파일 불러오기·작성 중 기록 UI

**Files:**
- Create: `resume/app.py`
- Uses: `resume/models.py`, `resume/config.py`, `resume/storage.py`, `resume/upstage.py`

**Interfaces:**
- `render_app() -> None`: 앱 진입점 및 화면 렌더링.
- `st.session_state`의 `active_key`, `answer`, `accepted_history`, `conversation_key`를 활성 항목의 UI/문맥 상태로 사용한다.

- [ ] 기업/직무 정보와 반복 가능한 자기소개서 항목/제한/답변 입력을 제공한다.
- [ ] 각 입력 영역에 개별 파일 업로드를 두고 TXT/PDF/JPG/JPEG/PNG/DOCX를 처리한다. 추출 결과는 편집 가능한 입력 칸에 넣고 사용자가 확인하게 한다.
- [ ] 작성 중 CSV의 항목을 선택하면 최신 답변과 이전 답변 스냅샷을 불러오며, 완성 CSV에만 있는 항목은 완성 상태로 표시한다.
- [ ] 빈 답변은 저장할 수 있지만 첨삭 선택 목록에는 답변이 있는 항목만 제공한다.
- [ ] 새 초안을 저장하고 직접 수정한 답변을 저장할 때 전체 답변 스냅샷을 작성 중 CSV에 추가한다.

### Task 5: 문단 제안, 승인/거절, 완성 이동 및 최종 리뷰

**Files:**
- Modify: `resume/app.py`, `resume/storage.py`, `resume/upstage.py`

**Interfaces:**
- `apply_suggestion(answer: str, suggestion: EditSuggestion) -> str`: 현재 답변의 지정 문단만 수정본으로 교체한다.
- `reset_conversation_if_needed(previous: tuple[str, str] | None, current: tuple[str, str]) -> None`: 기업 또는 직무가 바뀌면 해당 앱 세션의 accepted history와 대화 상태를 비운다.

- [ ] 사용자가 선택한 답변만 `첨삭하기` 요청에 포함한다.
- [ ] 각 제안에 원문, 수정본, 직무와 연결한 이유, `반영`/`거절` 버튼을 표시한다.
- [ ] 반영 시 문단만 교체하고 새 전체 답변 행을 추가한다. 거절은 답변/CSV/후속 문맥을 변경하지 않는다.
- [ ] 답변 길이를 공백 포함으로 표시하고 제한 초과를 경고한다. 초과 답변은 편집할 수 있지만 완성 이동은 거부한다.
- [ ] 사용자 직접 완성 또는 AI 완성 제안에 대한 사용자 동의 후에만 최신 답변을 완성 CSV에 옮긴다.
- [ ] AI 완성 판단은 별도 API 요청으로 제안만 받고, 승인 버튼을 누르기 전에는 상태와 CSV를 바꾸지 않는다.
- [ ] 지원 건의 모든 항목이 완성되면 전체 코멘트와 전체 흐름/구조 제안을 표시하고, 반영한 변경만 완성 CSV 최종 답변에 갱신한다.
- [ ] 앱 재실행 시 CSV 스냅샷으로 새 문맥을 만들고, 저장된 채팅 전문은 복원하지 않는다.

## 구현 후 확인 경로

자동화 테스트는 추가하거나 실행하지 않는다. 구현을 마친 뒤 사용자가 원하면 `resume/samples/`의 세 파일을 입력해 요구사항 체크리스트를 직접 확인한다.
