from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    keitaro_base_url: str
    keitaro_api_key: str
    keitaro_domain_id: int
    keitaro_group_id: int
    keitaro_source_id: int
    campaign_prefix: str
    database_url: str = "sqlite:///./keitaro_wrapper.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
