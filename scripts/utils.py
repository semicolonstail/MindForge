"""
MindForge shared utilities.
Loaded by fetch_feishu.py and fetch_telegram.py via:  from utils import VAULT, load_env
"""

import os

def load_env():
    """
    Load .env from the vault root (scripts/../.env).
    Falls back to environment variables already set.
    Uses python-dotenv if available, otherwise parses manually.
    """
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    env_path = os.path.normpath(env_path)

    if not os.path.exists(env_path):
        return  # rely on system env vars

    try:
        from dotenv import load_dotenv
        load_dotenv(env_path, override=False)
    except ImportError:
        # Manual fallback parser (no dependencies)
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val


def get_vault_path():
    """Vault root: prefer VAULT_PATH env var, else this repository root."""
    load_env()
    default_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.environ.get("VAULT_PATH", default_path)
