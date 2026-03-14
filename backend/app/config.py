import os
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings(BaseModel):
    app_name: str = "Clinical Decision Support Agent"
    app_version: str = "0.1.0"
    disclaimer: str = (
        "Decision support only. A licensed clinician must review all outputs before use."
    )
    low_confidence_threshold: float = 0.6
    default_download_format: str = "pdf"
    patient_gateway_mode: str = "mock"
    storage_backend: Literal["memory", "postgres"] = "memory"
    database_url: str | None = None
    postgres_echo: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        low_confidence_threshold=float(os.getenv("CDSA_LOW_CONFIDENCE_THRESHOLD", "0.6")),
        default_download_format=os.getenv("CDSA_DEFAULT_DOWNLOAD_FORMAT", "pdf"),
        patient_gateway_mode=os.getenv("CDSA_PATIENT_GATEWAY_MODE", "mock"),
        storage_backend=os.getenv("CDSA_STORAGE_BACKEND", "memory"),
        database_url=os.getenv("CDSA_DATABASE_URL"),
        postgres_echo=_get_bool("CDSA_POSTGRES_ECHO", False),
    )
