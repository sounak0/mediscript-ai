from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[3] / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )
    draft_interval_seconds: int = Field(120, ge=5, le=3600)
    draft_min_words: int = Field(50, ge=1, le=2000)
    draft_max_intermediate: int = Field(4, ge=0, le=20)
    draft_demo_mode: bool = False
    draft_demo_interval_seconds: int = Field(15, ge=2, le=120)
    draft_demo_min_words: int = Field(10, ge=1, le=200)
    draft_flush_seconds: int = Field(35, ge=1, le=55)
    llm_requests_per_minute: int = Field(6, ge=1, le=600)
    llm_tokens_per_minute: int = Field(30000, ge=1, le=2000000)
    llm_max_output_tokens: int = Field(4096, ge=128, le=16384)
    llm_provider: str = Field("groq", min_length=1)
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = Field("openai/gpt-oss-120b", min_length=1)
    langfuse_enabled: bool = True
    langfuse_public_key: SecretStr = SecretStr("")
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_capture_content: bool = False
    groq_api_key: SecretStr = SecretStr("")
    nvidia_api_key: SecretStr = SecretStr("")
    nvidia_model: str = Field("nvidia/nemotron-3-ultra-550b-a55b", min_length=1)
    llm_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: int = Field(45, ge=1, le=180)
    llm_max_retries: int = Field(2, ge=0, le=3)
    whisper_model_size: str = "medium.en"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_language: str = "en"
    whisper_cpu_threads: int = Field(6, ge=1)
    whisper_num_workers: int = Field(1, ge=1)
    whisper_temperature: float = Field(0.0, ge=0, le=1)
    whisper_medical_prompt: bool = True
    whisper_beam_size: int = Field(5, ge=1, le=10)
    whisper_no_speech_threshold: float = Field(0.6, ge=0, le=1)
    whisper_log_prob_threshold: float = Field(-1.0, lt=0)
    whisper_compression_ratio_threshold: float = Field(2.4, gt=0)
    whisper_repetition_penalty: float = Field(1.1, ge=1)
    whisper_no_repeat_ngram_size: int = Field(3, ge=0)
    whisper_max_tokens_per_second: float = Field(8, gt=0)
    vad_short_speech_ms: int = Field(160, ge=64, le=2000)
    vad_short_threshold: float = Field(0.9, gt=0, le=1)
    vad_threshold: float = Field(0.50, gt=0, lt=1)
    vad_min_speech_ms: int = Field(250, ge=32, le=2000)
    vad_min_silence_ms: int = Field(1200, ge=200, le=3000)
    vad_speech_pad_ms: int = Field(400, ge=0, le=800)
    vad_min_rms: float = Field(0.0005, ge=0, lt=1)
    max_segment_duration_seconds: int = Field(25, ge=2, le=25)
    stun_urls: str = ""
    turn_url: str = ""
    turn_username: str = ""
    turn_credential: SecretStr = SecretStr("")
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=60, ge=1, le=1440)
    cookie_secure: bool = False
    app_timezone: ZoneInfo = ZoneInfo("Asia/Kolkata")
    hospital_name: str = Field(
        "MediScribe Demonstration Hospital", min_length=1, max_length=100
    )
    app_env: str = "development"
    demo_password: SecretStr | None = Field(default=None, min_length=1, max_length=256)
    frontend_port: int = 5173
    frontend_origin: str | None = None
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 15432
    postgres_user: str = "mediscribe"
    postgres_db: str = "mediscribe"
    postgres_password: SecretStr
    redis_host: str = "127.0.0.1"
    redis_port: int = 16379

    @field_validator("whisper_model_size")
    @classmethod
    def english_model(cls, value: str) -> str:
        # Migrate the previous multilingual default, including existing .env files.
        return "small.en" if value.strip().lower() == "small" else value

    @field_validator("whisper_language")
    @classmethod
    def english_only(cls, value: str) -> str:
        return "en"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def origin(self) -> str:
        return self.frontend_origin or f"http://localhost:{self.frontend_port}"


settings = Settings()
