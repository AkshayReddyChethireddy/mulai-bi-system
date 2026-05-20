"""LLM factory — returns the right LangChain chat model based on which API
key is present in the environment. Agents call get_llm() instead of
hardcoding a specific provider.

Provider priority (first key found wins):
  1. Groq         — free, fast, great for structured output (no vision)
  2. Google Gemini — free tier (requires a project without billing)
  3. OpenAI       — paid after trial credits
  4. Anthropic    — paid only
"""

from __future__ import annotations

from langchain_core.language_models import BaseChatModel

from app.config import get_settings


def get_llm(temperature: float = 0, max_tokens: int = 4096) -> BaseChatModel:
    """Return a configured LangChain chat model for the detected provider."""
    settings = get_settings()

    if settings.provider == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            model=settings.llm_model,
            api_key=settings.groq_api_key,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if settings.provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.llm_model,
            google_api_key=settings.google_api_key,
            temperature=temperature,
            max_output_tokens=max_tokens,
        )

    if settings.provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.llm_model,
            api_key=settings.openai_api_key,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if settings.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=settings.llm_model,
            api_key=settings.anthropic_api_key,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    raise EnvironmentError(
        "No LLM API key found. Set one of: GROQ_API_KEY (free), "
        "GOOGLE_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY in your .env file."
    )
