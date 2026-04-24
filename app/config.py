import os


class Settings:
    database_url: str = os.environ.get(
        "DATABASE_URL",
        "postgresql+asyncpg://taskflow:taskflow@postgres:5432/taskflow",
    )
    jwt_secret: str = os.environ.get("JWT_SECRET", "keploy-taskflow-dev-secret")
    jwt_algorithm: str = "HS256"
    jwt_ttl_seconds: int = 60 * 60 * 24
    app_name: str = "keploy-taskflow-sample"
    debug: bool = os.environ.get("DEBUG", "0") == "1"


settings = Settings()
