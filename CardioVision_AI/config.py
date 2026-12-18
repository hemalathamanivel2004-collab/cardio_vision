"""Central configuration. All secrets come from environment variables (.env locally)."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def build_database_uri() -> str:
    """Build the SQLAlchemy URI from DATABASE_URL or the DB_* variables."""
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+psycopg2://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        return url
    return URL.create(
        drivername="postgresql+psycopg2",
        username=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", ""),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "cardiovision"),
        query={"sslmode": os.getenv("DB_SSLMODE", "prefer")},
    ).render_as_string(hide_password=False)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-key")
    SQLALCHEMY_DATABASE_URI = build_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    UPLOAD_DIR = BASE_DIR / "uploads"
    RESULTS_DIR = BASE_DIR / "results"
    LOG_DIR = BASE_DIR / "logs"
    MODELS_DIR = BASE_DIR / "models"

    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "500"))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
    MAX_UNZIPPED_MB = int(os.getenv("MAX_UNZIPPED_MB", "2000"))
    MAX_ZIP_FILES = int(os.getenv("MAX_ZIP_FILES", "5000"))
    ALLOWED_EXTENSIONS = {".zip", ".dcm", ".dicom", ".ima", ""}  # "" = extension-less DICOM files
    KEEP_UPLOADS = _bool("KEEP_UPLOADS", False)

    DEFAULT_THRESHOLD = float(os.getenv("DEFAULT_THRESHOLD", "0.5"))
    INFERENCE_BATCH_SIZE = int(os.getenv("INFERENCE_BATCH_SIZE", "8"))
    MODEL_NAME = "CardioVision 2D U-Net (best_model.pth)"
