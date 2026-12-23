"""Server configuration. No provider secret is ever sent to the browser."""
from dataclasses import dataclass
import os
from pathlib import Path

def flag(name, default=False):
    return os.getenv(name, "1" if default else "0").lower() in ("1","true","yes")

@dataclass(frozen=True)
class Settings:
    db_path: str
    provider: str
    base_url: str
    model: str
    key: str
    secure_cookies: bool
    guest_llm: bool
    max_active: int = 4
    max_llm_daily: int = 30
    timeout: float = 45.0
    max_calls: int = 10
    @property
    def llm_configured(self):
        return self.provider == "ollama" or (self.provider == "openai" and bool(self.key))

def get_settings():
    # Existing v1 LLM_API_KEY configuration still works.
    key = os.getenv("LLM_API_KEY","")
    provider = os.getenv("TASKPILOT_PROVIDER", "openai" if key else "demo").lower()
    if provider not in {"demo","ollama","openai"}:
        raise ValueError("TASKPILOT_PROVIDER must be demo, ollama or openai")
    url = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1" if provider=="ollama" else "https://api.openai.com/v1").rstrip("/")
    path = os.getenv("TASKPILOT_DB_PATH", str(Path(__file__).resolve().parent.parent/"data"/"taskpilot-v2.db"))
    return Settings(path,provider,url,os.getenv("LLM_MODEL","qwen2.5:3b" if provider=="ollama" else "gpt-4o-mini"),key,flag("TASKPILOT_SECURE_COOKIES"),flag("TASKPILOT_GUEST_LLM"),max_llm_daily=max(1,min(int(os.getenv("TASKPILOT_LLM_DAILY_LIMIT","30")),500)),timeout=max(2,min(float(os.getenv("TASKPILOT_LLM_TIMEOUT","45")),90)))
