from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class CoachUnavailableError(RuntimeError):
    """Raised when the LLM provider is unconfigured, offline, or returns an error."""


class LLMProvider(Protocol):
    def generate_structured(self, system_prompt: str, user_prompt: str, schema: type[T]) -> T:
        ...


class GeminiProvider:
    """Google GenAI SDK Interactions API provider using structured JSON output."""

    def __init__(self, api_key: str, model: str = "gemini-helium") -> None:
        self.api_key = api_key
        self.model = model

    def generate_structured(self, system_prompt: str, user_prompt: str, schema: type[T]) -> T:
        try:
            from google import genai
        except Exception as exc:
            raise CoachUnavailableError(
                f"google-genai SDK를 불러올 수 없습니다: {exc}"
            ) from exc

        try:
            client = genai.Client(api_key=self.api_key)
            interaction = client.interactions.create(
                model=self.model,
                input=user_prompt,
                system_instruction=system_prompt,
                store=False,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema.model_json_schema(),
                },
            )
            raw_text = interaction.output_text
            if not raw_text:
                raise CoachUnavailableError("Gemini 응답이 비어 있습니다.")
            return schema.model_validate_json(raw_text)
        except CoachUnavailableError:
            raise
        except Exception as exc:
            raise CoachUnavailableError(
                f"Gemini API 호출에 실패했습니다 (오프라인이거나 API 키/모델 설정을 확인해 주세요): {exc}"
            ) from exc
