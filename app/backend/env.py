"""Loads .env into the environment, without overriding what is already set."""
import os
from pathlib import Path

env_file = Path(__file__).resolve().parents[2] / ".env"
if env_file.is_file():
    for line in env_file.read_text().splitlines():
        key, separator, value = line.partition("=")
        if separator and not key.strip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
