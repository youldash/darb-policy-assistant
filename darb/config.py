"""Setup: API key, Groq model and policy index.

`require_key` and `pick_groq_model` come from the Day 3 local notebook
(Steps 2 and 4), so the project uses the same .env file format.
"""

import os
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY_DIR = ROOT / "data" / "policies"
LOG_DIR = ROOT / "logs"

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

PREFERRED_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
]
NOT_CHAT_MODELS = ("whisper", "guard", "tts", "orpheus", "compound", "distil")


def require_key(name):
    """Read a key from .env, or ask for it with the input hidden."""
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    value = os.environ.get(name, "").strip()
    if not value or "your_key_here" in value:
        value = getpass(f"{name} not found in .env. Paste it here (input hidden): ").strip()
    if not value:
        raise ValueError(f"{name} is required. Add it to your .env file.")
    os.environ[name] = value
    return value


def pick_groq_model(api_key, requested=None):
    """Pick a model this key can use, because Groq retires models regularly."""
    from groq import Groq

    try:
        available = [m.id for m in Groq(api_key=api_key).models.list().data]
    except Exception as error:
        print(f"Could not list Groq models ({type(error).__name__}); using the default.")
        return requested or PREFERRED_MODELS[0]

    if requested:
        if requested in available:
            return requested
        print(f"Requested model '{requested}' is not available for your key. Choosing another.")

    for model_id in PREFERRED_MODELS:
        if model_id in available:
            return model_id

    chat_models = [m for m in available if not any(t in m.lower() for t in NOT_CHAT_MODELS)]
    if not chat_models:
        raise RuntimeError(f"No usable chat model found. Models returned by Groq: {available}")
    return chat_models[0]


def build_llm():
    """Return the one LLM shared by the agents."""
    from langchain_groq import ChatGroq

    api_key = require_key("GROQ_API_KEY")
    model = pick_groq_model(api_key, os.environ.get("GROQ_MODEL", "").strip() or None)
    options = {}
    if model.startswith("openai/gpt-oss"):
        # Hidden reasoning counts towards max_tokens, so keep it short.
        options["reasoning_effort"] = "low"
    print(f"Model: {model}")
    return ChatGroq(
        model=model, temperature=0, max_tokens=2000, timeout=60, max_retries=3, **options
    )


def build_vector_store():
    """Index each policy file as one document in an in-memory Chroma store."""
    os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

    from langchain_chroma import Chroma
    from langchain_core.documents import Document
    from langchain_huggingface import HuggingFaceEmbeddings

    policy_files = sorted(POLICY_DIR.glob("*.md"))
    if not policy_files:
        raise FileNotFoundError("No policy files found in data/policies")

    documents = [
        Document(page_content=f.read_text(encoding="utf-8"), metadata={"policy_id": f.stem})
        for f in policy_files
    ]
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    # Fixed ids stop duplicates when a notebook cell is run twice.
    store = Chroma.from_documents(documents, embeddings, ids=[f.stem for f in policy_files])
    print(f"Indexed {len(documents)} policy documents")
    return store
