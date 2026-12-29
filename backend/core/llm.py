import os
from langchain_groq import ChatGroq

DEFAULT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

GROQ_MODELS = [
    DEFAULT_MODEL,
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
]


def get_groq_llm(
    temperature: float = 0.1,
    max_tokens: int = 350,
    model_kwargs: dict = None,
    model_name: str = None,
) -> ChatGroq:
    """
    Initialize ChatGroq using an active free-tier model with strict token limits.
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY environment variable is not set")

    target_model = model_name or GROQ_MODELS[0]
    kwargs = {
        "temperature": temperature,
        "max_tokens": max_tokens,
        "groq_api_key": api_key,
    }

    extra_kwargs = dict(model_kwargs) if model_kwargs else {}

    # Pass reasoning_effort as an explicit top-level parameter (never in model_kwargs)
    if "reasoning_effort" in extra_kwargs:
        kwargs["reasoning_effort"] = extra_kwargs.pop("reasoning_effort")
    elif "gpt-oss" in target_model:
        kwargs["reasoning_effort"] = "low"

    if extra_kwargs:
        kwargs["model_kwargs"] = extra_kwargs

    return ChatGroq(model=target_model, **kwargs)