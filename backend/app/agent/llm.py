from langchain_core.language_models import BaseChatModel

from app.settings import settings

TIMEOUT_SECONDS = 45
MAX_RETRIES = 2


def chat_model(model: str | None = None) -> BaseChatModel:
    name = model or settings.llm_model
    if settings.llm_provider == "gemini" and not settings.llm_api_key:
        raise ValueError("LLM_API_KEY is not set. Add it to backend/.env (see .env.example).")
    if settings.llm_provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=name, google_api_key=settings.llm_api_key,
                                      reasoning_effort=settings.llm_reasoning_effort or None,
                                      timeout=TIMEOUT_SECONDS, max_retries=MAX_RETRIES)
    if settings.llm_provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=name, api_key=settings.llm_api_key, base_url=settings.llm_base_url,
                          temperature=0, timeout=TIMEOUT_SECONDS, max_retries=MAX_RETRIES, stream_usage=True)
    if settings.llm_provider == "bedrock":
        from langchain_aws import ChatBedrockConverse

        # Amazon Bedrock: no API key; the AWS role (or local AWS profile) is used.
        return ChatBedrockConverse(model=name, region_name=settings.aws_region, temperature=0, max_tokens=2048)
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")


def judge_model() -> BaseChatModel:
    return chat_model(settings.judge_model)


def fallback_model() -> BaseChatModel | None:
    return chat_model(settings.fallback_model) if settings.fallback_model else None


def text_of(content) -> str:
    """Message content as plain text. Some providers return a list of parts."""
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
