"""Application configuration loaded cleanly from environment variables."""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Typed runtime configuration for MEETPU AI."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "MEETPU AI"
    app_env: str = "development"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Paths & persistence
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'meetpu.db').as_posix()}"
    storage_dir: Path = Field(default=PROJECT_ROOT / "data" / "storage")
    models_dir: Path = Field(default=PROJECT_ROOT / "data" / "models")
    sample_data_dir: Path = Field(default=PROJECT_ROOT / "sample_data")

    # Auth & security
    auth_secret_key: str = ""
    auth_token_ttl_minutes: int = 720
    auth_demo_login_enabled: bool = True
    auth_operator_username: str = "operator"
    auth_operator_password: str = "meetpu-operator-dev"
    auth_viewer_username: str = "viewer"
    auth_viewer_password: str = "meetpu-viewer-dev"

    # Limits
    max_upload_mb: int = 250
    rate_limit_requests_per_min: int = 120

    # Vision & edge pipeline
    vision_backend: str = "auto"  # auto | onnx | ultralytics
    vision_device: str = "auto"  # auto | cpu | cuda
    yolo_model_name: str = "yolov8n.pt"
    yolo_onnx_path: Path = Field(default=PROJECT_ROOT / "data" / "models" / "yolov8n.onnx")
    vision_conf_threshold: float = 0.28
    vision_iou_threshold: float = 0.45
    vision_imgsz: int = 640
    vision_sample_fps: float = 2.0
    vision_duplicate_mad_threshold: float = 2.0

    # Provider-agnostic LLM settings (used in Phase 5+)
    llm_mode: str = "deterministic"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    llm_api_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    _ephemeral_dev_secret: str = ""

    def resolved_secret_key(self) -> str:
        """Return configured secret key or fail fast outside development."""
        placeholder = "replace-with-a-32-byte-random-hex-secret"
        if self.auth_secret_key and self.auth_secret_key != placeholder:
            return self.auth_secret_key
        if self.app_env != "development":
            raise RuntimeError("AUTH_SECRET_KEY must be set to a strong random value outside development.")
        if not self._ephemeral_dev_secret:
            object.__setattr__(self, "_ephemeral_dev_secret", secrets.token_hex(32))
        return self._ephemeral_dev_secret

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite:///"):
            db_path = Path(self.database_url.removeprefix("sqlite:///"))
            if not db_path.is_absolute():
                db_path = PROJECT_ROOT / db_path
            db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
