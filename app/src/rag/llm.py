"""Chat models through OpenRouter."""

from __future__ import annotations

from langchain_openai import ChatOpenAI

from rag.config import get_settings


def chat(model: str, temperature: float = 0.0) -> ChatOpenAI:
    settings = get_settings()
    if settings.openrouter_api_key is None:
        raise RuntimeError("OPENROUTER_API_KEY is not set (see .env.example)")
    return ChatOpenAI(
        model=model,
        base_url=settings.openrouter_base_url,
        api_key=settings.openrouter_api_key,
        temperature=temperature,
        max_retries=3,
        timeout=120,
    )
