"""Private local configuration for the resume editing app."""

from pathlib import Path

from dotenv import dotenv_values


def load_upstage_api_key() -> str:
    """Read the existing Upstage key without exposing it in errors or logs."""
    repository_root = Path(__file__).resolve().parents[1]
    env_path = repository_root.parent / "sesac-day02" / ".env"
    values = dotenv_values(env_path)
    api_key = values.get("UPSTAGE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Upstage API 키를 찾지 못했습니다. sesac-day02/.env 설정을 확인해 주세요."
        )
    return api_key
