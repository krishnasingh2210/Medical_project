"""
MediNear AI — Centralized Environment-Based Configuration (config.py)
Enforces production secret management, secure cookies, database URI normalization,
demo-seeding gating, and upload/CORS boundaries.
"""

import logging
import os
import secrets
from datetime import timedelta

logger = logging.getLogger("medinear.config")

_WEAK_SECRET_MARKERS = {
    "medinear-ai-prototype-secret-2026",
    "medinear-ai-prototype-secret-2026-siliguri",
    "replace_with_strong_random_secret_key",
    "changeme",
    "secret",
}


def resolve_database_uri() -> str:
    """Resolves DATABASE_URL and normalizes legacy postgres:// scheme for SQLAlchemy 2.0."""
    db_url = (os.environ.get("DATABASE_URL") or "sqlite:///medinear.db").strip()
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)
    return db_url


def resolve_secret_key(is_production: bool) -> str:
    """
    Returns SECRET_KEY from environment.
    - In production: rejects missing or known weak placeholder keys.
    - In dev/testing: uses SECRET_KEY if set, otherwise generates an ephemeral runtime key.
    """
    env_key = (os.environ.get("SECRET_KEY") or "").strip()
    if is_production:
        if not env_key or env_key in _WEAK_SECRET_MARKERS or len(env_key) < 16:
            raise RuntimeError(
                "SECRET_KEY environment variable must be set to a strong random value (>=16 chars) in production."
            )
        return env_key
    if env_key and env_key not in _WEAK_SECRET_MARKERS:
        return env_key
    # Stable per-process ephemeral key for dev/testing when SECRET_KEY is unset
    return os.environ.setdefault("_MEDINEAR_DEV_SECRET_KEY", secrets.token_hex(32))


def resolve_cors_origins(is_production: bool):
    """Returns allowed CORS origins for SocketIO without defaulting to wildcard in production."""
    raw = (os.environ.get("CORS_ALLOWED_ORIGINS") or "").strip()
    if raw:
        return [o.strip() for o in raw.split(",") if o.strip()]
    base_url = (os.environ.get("APP_BASE_URL") or "").strip()
    if is_production:
        return [base_url] if base_url else []
    return "*"


def configure_app(app):
    """Applies environment-aware security, session, upload, and SQLAlchemy settings."""
    flask_env = (os.environ.get("FLASK_ENV") or "development").strip().lower()
    is_testing = bool(app.config.get("TESTING")) or flask_env == "testing"
    is_production = (flask_env == "production") and (not is_testing)

    db_uri = resolve_database_uri()
    if is_production and db_uri.startswith("sqlite"):
        logger.warning(
            "Production startup detected SQLite URI. Set DATABASE_URL to PostgreSQL for persistent multi-worker storage."
        )

    storage_root = (os.environ.get("STORAGE_ROOT") or app.instance_path).strip()
    upload_folder = os.path.join(storage_root, "uploads", "prescriptions")
    reports_folder = os.path.join(storage_root, "uploads", "medical_reports")
    scans_folder = os.path.join(storage_root, "uploads", "scanned_prescriptions")
    for folder in (upload_folder, reports_folder, scans_folder):
        os.makedirs(folder, exist_ok=True)

    lifetime_hours = int(os.environ.get("SESSION_LIFETIME_HOURS", "12") or 12)
    auto_seed_env = os.environ.get("AUTO_SEED_DEMO")
    if auto_seed_env is None:
        auto_seed_demo = not is_production
    else:
        auto_seed_demo = auto_seed_env.strip().lower() in ("1", "true", "yes", "on")

    app.secret_key = resolve_secret_key(is_production)
    app.config.update(
        ENV=flask_env,
        IS_PRODUCTION=is_production,
        SQLALCHEMY_DATABASE_URI=db_uri,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=is_production,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=lifetime_hours),
        UPLOAD_FOLDER=upload_folder,
        MEDICAL_REPORTS_FOLDER=reports_folder,
        SCANNED_PRESCRIPTIONS_FOLDER=scans_folder,
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
        ALLOWED_EXTENSIONS={"png", "jpg", "jpeg", "pdf"},
        AUTO_SEED_DEMO=auto_seed_demo,
        DEMO_MODE=(os.environ.get("DEMO_MODE", "true" if not is_production else "false").strip().lower() == "true"),
        CORS_ALLOWED_ORIGINS=resolve_cors_origins(is_production),
        MAX_LOGIN_ATTEMPTS=int(os.environ.get("MAX_LOGIN_ATTEMPTS", "5") or 5),
        LOGIN_LOCKOUT_MINUTES=int(os.environ.get("LOGIN_LOCKOUT_MINUTES", "15") or 15),
    )
    return app
