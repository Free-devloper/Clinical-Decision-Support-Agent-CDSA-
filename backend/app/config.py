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
    checkpoint_backend: Literal["memory", "postgres"] = "memory"
    database_url: str | None = None
    postgres_echo: bool = False
    cognito_region: str | None = None
    cognito_user_pool_id: str | None = None
    cognito_app_client_id: str | None = None
    cognito_issuer: str | None = None
    cognito_jwks_url: str | None = None
    allow_dev_tokens: bool = True
    opensearch_url: str | None = None
    opensearch_index: str = "medical-literature"
    opensearch_username: str | None = None
    opensearch_password: str | None = None
    opensearch_use_ssl: bool = False
    opensearch_verify_certs: bool = False
    ncbi_email: str | None = None
    ncbi_api_key: str | None = None
    ncbi_tool: str = "cdsa"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        low_confidence_threshold=float(os.getenv("CDSA_LOW_CONFIDENCE_THRESHOLD", "0.6")),
        default_download_format=os.getenv("CDSA_DEFAULT_DOWNLOAD_FORMAT", "pdf"),
        patient_gateway_mode=os.getenv("CDSA_PATIENT_GATEWAY_MODE", "mock"),
        storage_backend=os.getenv("CDSA_STORAGE_BACKEND", "memory"),
        checkpoint_backend=os.getenv(
            "CDSA_CHECKPOINT_BACKEND",
            os.getenv("CDSA_STORAGE_BACKEND", "memory"),
        ),
        database_url=os.getenv("CDSA_DATABASE_URL"),
        postgres_echo=_get_bool("CDSA_POSTGRES_ECHO", False),
        cognito_region=os.getenv("CDSA_COGNITO_REGION"),
        cognito_user_pool_id=os.getenv("CDSA_COGNITO_USER_POOL_ID"),
        cognito_app_client_id=os.getenv("CDSA_COGNITO_APP_CLIENT_ID"),
        cognito_issuer=os.getenv("CDSA_COGNITO_ISSUER"),
        cognito_jwks_url=os.getenv("CDSA_COGNITO_JWKS_URL"),
        allow_dev_tokens=_get_bool("CDSA_ALLOW_DEV_TOKENS", True),
        opensearch_url=os.getenv("CDSA_OPENSEARCH_URL"),
        opensearch_index=os.getenv("CDSA_OPENSEARCH_INDEX", "medical-literature"),
        opensearch_username=os.getenv("CDSA_OPENSEARCH_USERNAME"),
        opensearch_password=os.getenv("CDSA_OPENSEARCH_PASSWORD"),
        opensearch_use_ssl=_get_bool("CDSA_OPENSEARCH_USE_SSL", False),
        opensearch_verify_certs=_get_bool("CDSA_OPENSEARCH_VERIFY_CERTS", False),
        ncbi_email=os.getenv("CDSA_NCBI_EMAIL"),
        ncbi_api_key=os.getenv("CDSA_NCBI_API_KEY"),
        ncbi_tool=os.getenv("CDSA_NCBI_TOOL", "cdsa"),
    )
