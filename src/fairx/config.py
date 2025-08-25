"""Load configuration from environment variables"""

from pydantic import AnyHttpUrl
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """SDK Configuration"""

    fairx_url: AnyHttpUrl = 'https://api.fairx.forex'
    fairx_api_key: str
