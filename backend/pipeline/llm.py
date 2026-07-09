"""Thin OpenAI wrapper: structured output + one retry on validation failure.

This is the only file that talks to the OpenAI SDK. Everything else passes
prompts in and gets validated Pydantic objects out.
"""

import json
from typing import TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from backend.app.config import settings

client = AsyncOpenAI(api_key=settings.openai_api_key)

T = TypeVar("T", bound=BaseModel)


async def complete_structured(
    system: str,
    user: str,
    schema: type[T],
    model: str | None = None,
    temperature: float = 0.7,
) -> T:
    """One LLM call returning a validated `schema` instance.

    Uses OpenAI structured outputs (json_schema mode). If the response fails
    Pydantic validation, retries once with the validation error appended.
    """
    model = model or settings.generation_model
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]

    for attempt in range(2):
        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                },
            },
        )
        raw = response.choices[0].message.content
        try:
            return schema.model_validate(json.loads(raw))
        except (ValidationError, json.JSONDecodeError) as err:
            if attempt == 1:
                raise
            messages.append({"role": "assistant", "content": raw})
            messages.append({
                "role": "user",
                "content": f"That response failed validation:\n{err}\n"
                           f"Return a corrected JSON object only.",
            })
    raise RuntimeError("unreachable")
