"""Streamlit demo front end built on the medrag research code (imports it, never changes it)."""

from pathlib import Path  # noqa: E402

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"   # for medrag.generation.load_prompt
