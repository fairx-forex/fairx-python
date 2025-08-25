"""Load configuration from environment variables"""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """SDK Configuration"""

    fairx_api_key: str
