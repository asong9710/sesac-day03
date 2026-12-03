"""Solar Mini 4를 이용하는 간단한 멀티턴 면접 챗봇."""

import json
import os
import sys
from pathlib import Path

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
API_URL = "https://api.upstage.ai/v1/chat/completions"
# solar-mini-4 별칭은 2026-12-03부터 Mini 4.5로 연결되므로 Mini 4 버전을 고정합니다.
MODEL = "solar-mini-4-260922"
MAX_ANSWERS = 5

SYSTEM_PROMPT = """너는 한국어로 진행하는 친절하고 현실적인 IT 직무 면접관이다.
지원자의 첫 입력은 자기소개다. 자기소개에는 점수를 매기지 말고, 내용을 바탕으로 직무 관련 첫 질문을 하나 한다.
그 뒤 지원자의 답변마다 답변의 구체적인 내용을 짚어 꼬리 질문을 하나만 한다.
모든 응답은 자연스러운 한국어로 간결하게 작성한다."""

FINAL_SYSTEM_PROMPT = """너는 면접을 마무리하는 평가자다. 지금까지의 대화와 지원자의 마지막 답변을 바탕으로
한국어로 짧은 최종 총평을 작성하라. 감사 인사 한 문장, 지원자의 구체적인 강점 한 가지,
다음에 보완하면 좋을 점 한 가지를 포함한다. 질문은 절대로 하지 않는다.
마지막 문장은 마침표로 끝내고, 질문표를 쓰지 않는다."""


def load_api_key() -> str:
    """환경 변수 또는 프로젝트/형제 프로젝트의 .env에서 API 키를 읽습니다."""
    api_key = os.environ.get("UPSTAGE_API_KEY", "").strip()
    if api_key:
        return api_key

    env_files = (
        PROJECT_ROOT / ".env",
        PROJECT_ROOT.parent / "sesac-day02" / ".env",
    )
    for env_file in env_files:
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            name, separator, value = line.partition("=")
            if separator and name.strip() == "UPSTAGE_API_KEY":
                value = value.strip().strip("\"'")
                if value:
                    return value

    raise SystemExit(
        "UPSTAGE_API_KEY를 찾지 못했습니다. .env에 UPSTAGE_API_KEY=키를 설정해 주세요."
    )


def chat(messages: list[dict[str, str]], api_key: str) -> str:
    """대화 기록 전체를 Upstage Chat Completions API로 보내고 답을 돌려줍니다."""
    try:
        response = requests.post(
            API_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": MODEL, "messages": messages},
            timeout=60,
        )
        response.raise_for_status()
        result = response.json()
    except requests.HTTPError as error:
        status = error.response.status_code if error.response is not None else "알 수 없음"
        raise RuntimeError(f"Upstage API 요청 실패 (HTTP {status})") from None
    except requests.RequestException as error:
        raise RuntimeError(f"Upstage API에 연결하지 못했습니다: {error}") from None
    except json.JSONDecodeError:
        raise RuntimeError("Upstage API 응답을 JSON으로 읽지 못했습니다.") from None

    try:
        return result["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        raise RuntimeError("Upstage API 응답에서 답변을 찾지 못했습니다.") from None


def main() -> None:
    api_key = load_api_key()
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
    ]
    answer_count = 0

    print("Solar 면접 연습을 시작합니다.")
    print("첫 입력에 자기소개를 적어 주세요. '종료'를 입력하면 언제든 끝납니다.\n")

    while True:
        try:
            user_text = input("나: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n면접을 마칩니다.")
            break

        if user_text == "종료":
            print("면접을 마칩니다.")
            break
        if not user_text:
            continue

        messages.append({"role": "user", "content": user_text})
        is_intro = answer_count == 0 and len(messages) == 2
        if not is_intro:
            answer_count += 1

        request_messages = messages
        if answer_count == MAX_ANSWERS:
            # 마지막 호출에는 면접 문답 대신 지원자 발언만 전달해 총평만 받습니다.
            candidate_answers = "\n".join(
                f"지원자 발언 {number}: {message['content']}"
                for number, message in enumerate(
                    (item for item in messages if item["role"] == "user"), start=1
                )
            )
            request_messages = [
                {"role": "system", "content": FINAL_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": "아래 지원자 발언을 읽고 면접 최종 총평을 작성하세요.\n\n"
                    + candidate_answers,
                },
            ]

        try:
            answer = chat(request_messages, api_key)
        except RuntimeError as error:
            # 실패한 user 메시지는 기록에서 빼서 다음 입력으로 다시 시도할 수 있게 합니다.
            messages.pop()
            if not is_intro:
                answer_count -= 1
            print(f"오류: {error}", file=sys.stderr)
            continue

        messages.append({"role": "assistant", "content": answer})
        print(f"\n면접관: {answer}\n")

        if answer_count == MAX_ANSWERS:
            break


if __name__ == "__main__":
    main()
