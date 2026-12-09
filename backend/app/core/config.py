"""Environment-backed application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Set

from dotenv import load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_FILE)


class Settings(BaseSettings):
    """Typed application settings loaded from backend/.env."""

    APP_NAME: str = "IIT Madras WhatsApp Registration API"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api"
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://localhost:5174,http://localhost:5175,"
        "http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:5175"
    )

    # Database
    DATABASE_URL: str = "postgresql+psycopg2://postgres:iitm_local_dev_password@localhost:5432/iitm_whatsapp_portal"

    # Security / JWT / OTP
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    USER_TOKEN_EXPIRE_MINUTES: int = 60
    ADMIN_TOKEN_EXPIRE_MINUTES: int = 120
    OTP_HMAC_SECRET: str = ""
    OTP_EXPIRY_SECONDS: int = 180
    OTP_MAX_ATTEMPTS: int = 3
    OTP_MAX_RESETS: int = 3

    # Reverse Proxy & Rate Limiting
    TRUSTED_PROXIES: str = "127.0.0.1,::1"
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    RATE_LIMIT_LDAP_LOGIN: int = 10
    RATE_LIMIT_ADMIN_LOGIN: int = 10
    RATE_LIMIT_SEND_OTP: int = 5
    RATE_LIMIT_VERIFY_OTP: int = 10
    RATE_LIMIT_RESET_OTP: int = 5
    ADMIN_LOGIN_MAX_FAILURES: int = 5
    ADMIN_LOGIN_COOLDOWN_SECONDS: int = 300

    # IITM LDAP (values supplied via backend/.env; never invent search bases, attributes, or TLS defaults)
    LDAP_URL: str = "ldap://10.24.1.50:389"
    LDAP_BIND_DN: str = ""
    LDAP_BIND_PASSWORD: str = ""
    LDAP_SEARCH_BASES: str = ""
    LDAP_USER_ATTR: str = ""
    LDAP_USE_STARTTLS: Optional[bool] = None
    LDAP_USE_SSL: Optional[bool] = None
    LDAP_VALIDATE_CERT: bool = True
    LDAP_CA_CERT_FILE: str = ""
    LDAP_TIMEOUT_SECONDS: int = 5

    # QikChat WhatsApp API
    QIKCHAT_API_URL: str = ""
    QIKCHAT_API_KEY: str = ""
    QIKCHAT_AUTH_HEADER: str = "Authorization"
    QIKCHAT_AUTH_PREFIX: str = "Bearer"
    QIKCHAT_TIMEOUT_SECONDS: int = 10

    # Bootstrap Admin Account (optional, only used when admins table is empty)
    ADMIN_BOOTSTRAP_USERNAME: str = ""
    ADMIN_BOOTSTRAP_PASSWORD: str = ""
    ADMIN_BOOTSTRAP_FULL_NAME: str = "Computer Centre Admin"

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("LDAP_USE_STARTTLS", "LDAP_USE_SSL", mode="before")
    @classmethod
    def parse_optional_bool(cls, value):
        """Allow empty string in .env to represent an unconfigured TLS setting."""
        if value == "" or value is None:
            return None
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_postgres_url(cls, value: str) -> str:
        """Reject non-PostgreSQL URLs in production/development configuration."""
        if not value.startswith(("postgresql://", "postgresql+psycopg2://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection string.")
        return value

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def ldap_search_bases_list(self) -> List[str]:
        return [b.strip() for b in self.LDAP_SEARCH_BASES.split(";") if b.strip()]

    @property
    def trusted_proxies_set(self) -> Set[str]:
        return {p.strip() for p in self.TRUSTED_PROXIES.split(",") if p.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
