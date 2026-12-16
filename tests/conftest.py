"""Stand-ins for Groq and Chroma, so the tests need no API key, network or model."""

import json
import re
from types import SimpleNamespace

import pytest

from darb.config import POLICY_DIR
from darb.manager import PolicyManager
from tools import search_policies


class FakeLLM:
    """Returns scripted replies in order and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def invoke(self, messages):
        self.prompts.append("\n".join(m.content for m in messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text, finish_reason = reply if isinstance(reply, tuple) else (reply, "stop")
        return SimpleNamespace(
            content=text,
            response_metadata={"finish_reason": finish_reason},
            usage_metadata={"total_tokens": 100},
        )


COMMON_WORDS = {"a", "an", "and", "are", "at", "does", "for", "how", "i", "is", "much", "the", "to"}


def keywords(text):
    return set(re.findall(r"\w+", text.lower())) - COMMON_WORDS


class FakeStore:
    """Ranks the policies by shared keywords instead of embeddings."""

    def __init__(self, policies):
        self.policies = policies

    def similarity_search(self, query, k=3):
        words = keywords(query)
        # Ties are broken by policy ID, so file order never changes the result.
        ranked = sorted(
            self.policies.items(), key=lambda item: (-len(words & keywords(item[1])), item[0])
        )
        return [
            SimpleNamespace(page_content=text, metadata={"policy_id": pid})
            for pid, text in ranked[:k]
        ]


def review(verdict, final_answer="", issues=()):
    """Build a Review Agent reply."""
    return json.dumps({"verdict": verdict, "issues": list(issues), "final_answer": final_answer})


@pytest.fixture
def policies():
    return {f.stem: f.read_text(encoding="utf-8") for f in sorted(POLICY_DIR.glob("*.md"))}


@pytest.fixture
def evidence(policies):
    return "\n\n".join(f"### [{pid}]\n{text}" for pid, text in policies.items())


@pytest.fixture
def make_manager(policies, tmp_path):
    def build(*replies, store=None):
        llm = FakeLLM(*replies)
        manager = PolicyManager(
            llm, search_policies, store or FakeStore(policies), log_dir=tmp_path, verbose=False
        )
        return manager, llm

    return build
