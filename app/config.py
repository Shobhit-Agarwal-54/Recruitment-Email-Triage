"""Settings from .env. The safe choice is the default: private mode, rules only."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from app.rules import RulesExtractor

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


@dataclass
class Settings:
    mode: str            # private or demo
    extractor_name: str  # rules or llm
    db_path: Path


def load() -> Settings:
    load_dotenv(ROOT / ".env")
    mode = os.getenv("APP_MODE", "private").strip().lower()
    name = os.getenv("EXTRACTOR", "rules").strip().lower()
    if mode not in ("private", "demo") or name not in ("rules", "llm"):
        raise SystemExit("APP_MODE must be private or demo. EXTRACTOR must be rules or llm.")
    # Two databases, so real emails can never be sent to the LLM by switching modes.
    folder = ROOT / ("private" if mode == "private" else "data")
    folder.mkdir(exist_ok=True)
    return Settings(mode, name, folder / f"triage-{mode}.db")


def make_extractor(mode: str, name: str):
    if name == "rules":
        return RulesExtractor()
    if mode != "demo":
        raise SystemExit("Private mode never uses the LLM. Set EXTRACTOR=rules, or APP_MODE=demo for made-up emails.")
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise SystemExit("GEMINI_API_KEY is missing. Add it to the .env file.")
    from app import llm
    return llm.LLMExtractor(llm.make_client(key), os.getenv("GEMINI_MODEL") or DEFAULT_MODEL, ROOT / ".cache" / "llm")
