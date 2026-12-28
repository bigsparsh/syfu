"""Gemini configuration. Secret values never leave the OS credential store via HTTP."""
import os
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, SecretStr

from syfu.core.db import db

router = APIRouter(prefix="/provider")
SERVICE = "SYFU Desktop"
CONFIG = Path(db.url.database).with_name("model.txt")


def vault():
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring as Backend
    elif sys.platform == "darwin":
        from keyring.backends.macOS import Keyring as Backend
    else:
        from keyring.backends.SecretService import Keyring as Backend
    return Backend()


def read_key():
    if not os.getenv("SYFU_HOME"):
        return None
    try:
        return vault().get_password(SERVICE, "gemini")
    except Exception:
        return None


def models(defaults):
    name = CONFIG.read_text().strip() if CONFIG.is_file() else ""
    return [name] if name else defaults


class Settings(BaseModel):
    model: str = Field(default="", max_length=100, pattern=r"^[A-Za-z0-9._-]*$")
    key: SecretStr | None = None


@router.get("")
def status():
    from syfu.agents.agent import GEMINI_LITE_MODELS
    return dict(saved=bool(read_key()), environment=bool(os.getenv("GOOGLE_API_KEY") or
                os.getenv("GEMINI_API_KEY")), model=models([""])[0], defaults=GEMINI_LITE_MODELS)


@router.put("")
def configure(data: Settings):
    from syfu.agents.agent import get_llm
    if data.key and data.key.get_secret_value().strip():
        try:
            vault().set_password(SERVICE, "gemini", data.key.get_secret_value().strip())
        except Exception:
            raise HTTPException(503, "Unlock your OS credential store and retry.") from None
    CONFIG.write_text(data.model)
    get_llm.cache_clear()
    return status()


@router.delete("")
def clear():
    from syfu.agents.agent import get_llm
    try:
        vault().delete_password(SERVICE, "gemini")
    except Exception:
        raise HTTPException(503, "Could not remove the saved key.") from None
    get_llm.cache_clear()
    return status()
