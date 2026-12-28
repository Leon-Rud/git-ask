import os
from dotenv import load_dotenv

load_dotenv()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_data")

# LLM provider: "ollama" (default, local) or "openai" (requires OPENAI_API_KEY)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# Browser origins allowed to call the API, comma-separated
DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def parse_origins(value: str | None) -> list[str]:
    return [o.strip().rstrip("/") for o in (value or DEFAULT_ORIGINS).split(",") if o.strip()]


ALLOWED_ORIGINS = parse_origins(os.getenv("ALLOWED_ORIGINS"))
