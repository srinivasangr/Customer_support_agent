import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="shopnest-tests-"))
os.environ.update({
    "DATABASE_URL": f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "CHECKPOINT_PATH": str(_tmp / "checkpoints.db"),
    "GROUNDING_CHECK": "false",
    "EMBEDDING_PROVIDER": "fake",
    "RETRIEVAL_MIN_SIMILARITY": "0.2",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
})

import pytest  # noqa: E402  (the settings above must be in place before the app is imported)

from app.kb.index import build_index  # noqa: E402
from app.settings import settings  # noqa: E402
from scripts.seed import load_dataset, reset_database  # noqa: E402

# Empty values in the environment are ignored (so backend/.env would win): switch Langfuse off here instead.
settings.langfuse_public_key = settings.langfuse_secret_key = ""


@pytest.fixture
def fresh_db():
    reset_database()
    load_dataset()
    build_index()
