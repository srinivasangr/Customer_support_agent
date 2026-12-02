from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore", env_ignore_empty=True)

    # SQLite for quick local runs and tests; PostgreSQL (with pgvector) locally in Docker and in the cloud.
    database_url: str = f"sqlite:///{BACKEND_DIR / 'shopnest.db'}"
    checkpoint_path: str = str(BACKEND_DIR / "checkpoints.db")

    # Business rules use this date as "today", so the demo scenarios stay true. Empty = real time.
    demo_clock: str = "2026-12-01T09:00:00Z"

    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.8-flash"
    llm_reasoning_effort: str = "low"
    llm_api_key: str = ""
    llm_base_url: str | None = None
    aws_region: str = "us-east-1"              # for LLM_PROVIDER=bedrock
    judge_model: str | None = None
    fallback_model: str | None = "gemini-3.7-flash"
    # Provider of the backup model. Empty = same as LLM_PROVIDER. On AWS the backup runs on Bedrock
    # (gpt-oss-120b), so a Gemini outage doesn't take out both models.
    fallback_provider: str = ""
    grounding_check: bool = True

    # Policy search. "fake" needs no API key and is used by the tests.
    embedding_provider: str = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768
    # A policy passage counts as relevant only above this similarity (0 to 1). Tuned per embedding model:
    # with gemini-embedding-001, store questions scored 0.656 to 0.779 and off-topic ones at most 0.619.
    retrieval_min_similarity: float = 0.64

    @property
    def uses_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    # US dollars per million tokens, (input, output), per model. Used for the cost in the app (drawer, Desk,
    # spend cap) and sent to Langfuse at startup, so both show the same numbers. From Google's Gemini API price
    # page (paid tier, December 2026). Override with MODEL_PRICES='{"model-name": [input, output], ...}'.
    model_prices: dict[str, tuple[float, float]] = {
        "gemini-3.8-flash": (0.75, 3.75),       # Google: rises to (1.50, 7.50) on 2027-01-01
        "gemini-3.7-flash": (0.75, 3.75),       # not on Google's price page; assumed equal to 3.8 Flash
        "gemini-3.5-flash-lite": (0.30, 2.50),
        # Amazon Bedrock, us-east-1 on-demand (December 2026).
        "openai.gpt-oss-120b-1:0": (0.15, 0.60),
        "openai.gpt-oss-20b-1:0": (0.07, 0.30),
    }
    # For a model that is not in MODEL_PRICES.
    price_input_per_million: float = 0.75
    price_output_per_million: float = 3.75

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    # Where people open Langfuse in a browser, when the backend reaches it at another address. Empty = base URL.
    langfuse_public_url: str = ""
    langfuse_project_id: str = ""
    # Separates traces by where they came from: "local", "aws", and "evals" for evaluation runs.
    langfuse_environment: str = "local"
    # On AWS, Langfuse runs only when needed. This SSM parameter says "on" or "off"; empty = always on.
    langfuse_switch_parameter: str = ""
    # Send traces at the end of every turn (Lambda pauses the process right after a response).
    flush_traces_each_turn: bool = False

    # Per customer. Desk admins can change one customer's token limit, reset usage, or pause chat.
    messages_per_minute: int = 20
    messages_per_day: int = 200
    daily_tokens_per_customer: int = 100_000   # model tokens (in + out); one turn is usually 3,000-8,000
    max_message_words: int = 300               # longest message a customer can type or say
    # For the whole app: stop calling the model once today's estimated cost reaches this.
    daily_spend_cap_usd: float = 5.0

    # List the seeded demo logins on the sign-in pages (synthetic data). Turn off for anything real.
    show_demo_accounts: bool = True

    # Hosting. Create the tables and demo data when the database is empty (first start on AWS).
    seed_if_empty: bool = False
    # When set, only requests carrying this value in X-Origin-Verify are served (CloudFront adds it), so the
    # backend can't be called around the CDN.
    origin_secret: str = ""

    frontend_origin: str = "http://localhost:3000"
    cookie_secure: bool = False
    session_hours: int = 24


settings = Settings()
