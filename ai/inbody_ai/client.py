from dataclasses import dataclass
from decimal import Decimal
import json
import os

from openai import APIError, APIStatusError, OpenAI


MODEL = "gpt-6.1-terra"
MAX_OUTPUT_TOKENS = 8000


def cost(input_tokens: int, output_tokens: int) -> Decimal:
    return Decimal(input_tokens + 5 * output_tokens).scaleb(-6)


def maximum_cost(document: str, instructions: str, output_format: dict) -> Decimal:
    # 입력은 UTF-8 바이트로 보수적으로 세고, 메시지·스키마 포장 비용도 더한다.
    wire = document + instructions + json.dumps(output_format)
    return cost(len(wire.encode("utf-8")) + 4096, MAX_OUTPUT_TOKENS)


@dataclass(frozen=True)
class Reply:
    text: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    attempted: bool = True


def request(document: str, instructions: str, output_format: dict) -> Reply:
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        return Reply(error="OPENAI_API_KEY가 설정되지 않았습니다.", attempted=False)

    try:
        with OpenAI(api_key=key, base_url="https://api.openai.com/v1", max_retries=0, timeout=180) as client:
            response = client.responses.create(
                model=MODEL,
                instructions=instructions,
                input=document,
                reasoning={"effort": "low"},
                text={"format": output_format},
                max_output_tokens=MAX_OUTPUT_TOKENS,
                truncation="disabled",
                store=False,
            )
        usage = response.usage
        if usage is None:
            return Reply(error="응답에 토큰 사용량이 없습니다.")
        error = None
        if response.status != "completed" or not response.output_text:
            error = "OpenAI 응답이 완료되지 않았거나 구조화된 결과가 비어 있습니다."
        return Reply(response.output_text, usage.input_tokens, usage.output_tokens, error)
    except APIStatusError as error:
        return Reply(error=f"OpenAI API 호출 실패 (HTTP {error.status_code}).")
    except APIError:
        return Reply(error="OpenAI API 연결 또는 응답 처리에 실패했습니다.")
    except (AttributeError, TypeError, ValueError):
        return Reply(error="OpenAI 응답 형식을 읽을 수 없습니다.")
