# app/core/config.py
from functools import lru_cache
from pydantic_settings import BaseSettings
from typing import List

# Development-only defaults. The app logs a warning at startup if they are still
# in use; set JWT_SECRET_KEY and JWT_REFRESH_SECRET_KEY in any real deployment.
DEFAULT_JWT_SECRET = "your-super-secret-key-change-this-in-production"
DEFAULT_REFRESH_SECRET = "your-refresh-secret-key-change-this-in-production"


class Settings(BaseSettings):
    # Database settings (keeping your existing default)
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/fastapi_db"
    
    # JWT Settings
    JWT_SECRET_KEY: str = DEFAULT_JWT_SECRET
    JWT_REFRESH_SECRET_KEY: str = DEFAULT_REFRESH_SECRET
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    
    # Security
    BCRYPT_ROUNDS: int = 12
    CORS_ORIGINS: List[str] = ["*"]
    
    class Config:
        env_file = ".env"
        case_sensitive = True

# Create a global settings instance
settings = Settings()

# Optional: Add cached settings getter
@lru_cache()
def get_settings() -> Settings:
    return Settings()