"""Configuration of angel-service: TOML file read at startup (§4)."""

from angel_service.config.load import load_config
from angel_service.config.model import Config
from angel_service.config.reader import ConfigError

__all__ = ["Config", "ConfigError", "load_config"]
