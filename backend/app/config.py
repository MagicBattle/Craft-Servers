from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    eula: bool = False
    game_host: str = "127.0.0.1"
    image: str = "itzg/minecraft-server:latest"
    # sharing goes through pinggy, which only needs normal ssh and no account.
    # the image is a fixed version, so what runs here never changes by itself
    tunnel_image: str = (
        "kroniak/ssh-client@sha256:3aef87e1a00b2ece104c6600fa2635890e92b54ece89a18b720a9caad8193578"
    )
    tunnel_server: str = "free.pinggy.io"
    database_url: str = "sqlite:///craft.db"
    backup_dir: str = "backups"

    default_version: str = "26.3"
    first_port: int = 25565
    max_worlds: int = 10

    # stop a world after this many minutes with nobody on. 0 turns it off
    auto_stop_minutes: int = 15
    sample_seconds: int = 30


settings = Settings()
