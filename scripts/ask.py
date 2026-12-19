"""Ask OptiBot a question using the File Search store (sanity check / screenshot).

Usage: python scripts/ask.py "How do I add a YouTube video?"
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

from optibot.config import ROOT, load_settings  # noqa: E402
from optibot.vector_store import make_client  # noqa: E402

SYSTEM_PROMPT = (ROOT / "prompts" / "system_prompt.txt").read_text(encoding="utf-8")


def find_store(client: genai.Client, display_name: str) -> str:
    for store in client.file_search_stores.list():
        if store.display_name == display_name:
            return store.name
    sys.exit(f"store '{display_name}' not found: run main.py first")


def main() -> None:
    question = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
    settings = load_settings()
    # Show the SDK's retries (503 "high demand" / 504) instead of looking frozen.
    logging.basicConfig(level=logging.WARNING, format="  [retry] %(message).160s")
    logging.getLogger("google_genai._api_client").setLevel(logging.INFO)
    print(f"Asking {settings.gemini_model}...", flush=True)
    client = make_client(settings.gemini_api_key)
    store = find_store(client, settings.store_name)

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[store]))],
        ),
    )

    print(f"Q: {question}\n")
    print(response.text or "(no text answer)")

    grounding = response.candidates[0].grounding_metadata if response.candidates else None
    sources = sorted({c.retrieved_context.title for c in (grounding.grounding_chunks or [])
                      if c.retrieved_context} if grounding else set())
    print("\nRetrieved from:", ", ".join(sources) if sources else "(nothing)")


if __name__ == "__main__":
    main()
