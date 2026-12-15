from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    eula: bool = False
    game_host: str = "127.0.0.1"
    image: str = "itzg/minecraft-server:latest"
    database_url: str = "sqlite:///craft.db"
    backup_dir: str = "backups"

    default_version: str = "26.3"
    first_port: int = 25565
    max_worlds: int = 10

    # stop a world after this many minutes with nobody on. 0 turns it off
    auto_stop_minutes: int = 15
    sample_seconds: int = 30


settings = Settings()
