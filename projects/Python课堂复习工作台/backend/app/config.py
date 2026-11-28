from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[1]
PRODUCT = BACKEND.parent
OWNER = "local"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", env_file_encoding="utf-8-sig", extra="ignore")

    db_path: Path = PRODUCT / "data" / "learning.sqlite3"
    course_root: Path = PRODUCT / "courses"
    evaluator_root: Path = PRODUCT / "data" / "evaluator"
    web_origin: str = "http://127.0.0.1:3000"
    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    model_timeout_seconds: float = Field(default=30, gt=0, le=60)
    model_max_output_tokens: int = Field(default=600, ge=300, le=1000)
    model_monthly_limit_cny: int = Field(default=20, ge=0, le=20)
    model_input_price: int = Field(default=2, ge=2)
    model_output_price: int = Field(default=8, ge=8)

    @property
    def model_configured(self) -> bool:
        return bool(self.deepseek_api_key.get_secret_value().strip())
