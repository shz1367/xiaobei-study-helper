import json
import sys
from pathlib import Path
# 统一 4 行 BASE_DIR
BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
DB_PATH = BASE_DIR / "xiaobei.db"
CONFIG_PATH = BASE_DIR / "config.json"
SAMPLES_DIR = BASE_DIR / "samples"

DEFAULT_CONFIG = {
    "api_key": "",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-chat"
}

def load_config():
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    try:
        return {**DEFAULT_CONFIG, **json.loads(CONFIG_PATH.read_text(encoding="utf-8"))}
    except Exception:
        return dict(DEFAULT_CONFIG)

def save_config(cfg):
    data = {**DEFAULT_CONFIG, **(cfg or {})}
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
