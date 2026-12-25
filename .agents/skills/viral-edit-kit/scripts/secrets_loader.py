"""
secrets_loader.py - 统一从环境变量或本地 secrets.json（已 .gitignore）读取 API Key，
避免在 GEMINI.md 或代码里明文硬编码密钥。
"""
import json
import os

_SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SECRETS_FILE = os.path.join(_SKILL_ROOT, "secrets.json")


def get_secret(env_name: str, cli_value: str = "") -> str:
    if cli_value:
        return cli_value.strip()
    v = os.environ.get(env_name, "").strip()
    if v:
        return v
    if os.path.exists(_SECRETS_FILE):
        try:
            with open(_SECRETS_FILE, encoding="utf-8-sig") as f:
                data = json.load(f)
            v = str(data.get(env_name, "")).strip()
            if v:
                return v
        except Exception:
            pass
    raise RuntimeError(
        f"缺少密钥 {env_name}：请设置系统环境变量 {env_name}，或在 {_SECRETS_FILE} 中配置。"
    )
