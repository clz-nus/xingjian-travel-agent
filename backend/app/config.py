import os
from pathlib import Path
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
FILE = {k: v for k, v in dotenv_values(ROOT / ".env").items() if v}

def setting(name, default=""):
    local={k:v for k,v in dotenv_values(ROOT / ".env.local").items() if v}
    return local.get(name) or os.environ.get(name) or FILE.get(name) or default

def present(name):
    value = setting(name)
    return bool(value and not any(x in value for x in ("填写", "你的", "your_", "your-")))

def model_key():
    local=dotenv_values(ROOT / ".env.local")
    return local.get("OPENAI_API_KEY") or setting(setting("LLM_API_KEY_ENV", "OPENAI_API_KEY"))

def model_base():
    return setting("LLM_BASE_URL") or setting("OPENAI_BASE_URL") or setting("STOCK_MODEL_BASE_URL") or "https://api.openai.com/v1"
