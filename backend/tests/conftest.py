"""Tests never see a real Gemini key: no env var, and backend/.env is not read.

Without this, any test that reaches the real `get_service` would make live, billed model calls with the
developer's own key.
"""
import os

os.environ.pop("GEMINI_API_KEY", None)

from app.config import Settings  # noqa: E402

Settings.model_config["env_file"] = None
