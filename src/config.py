# Моя задача в этом файле — Единый доступ к config.yaml и секретам из .env.
# Я читаю части файла так: load_config проверяет секции; get_database_config добавляет пароль.
# Команды запуска и структура проекта: README.md.

from pathlib import Path
import math
import os

import yaml
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


def load_config(config_path: str) -> dict:
    """
    Загружает YAML-конфигурацию проекта.
    """
    path = Path(config_path)

    if not path.exists():
        raise FileNotFoundError(f"Файл конфигурации не найден: {path}")

    with path.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    if not isinstance(config, dict):
        raise ValueError("config.yaml должен содержать YAML-объект.")

    if "db" not in config:
        raise ValueError("В config.yaml отсутствует секция 'db'.")

    if "logic" not in config:
        raise ValueError("В config.yaml отсутствует секция 'logic'.")

    logic = config["logic"]
    delays = logic.get("domain_delays", {})
    if not isinstance(delays, dict):
        raise ValueError("logic.domain_delays должен содержать задержки по доменам.")
    for name, value in [("delay_seconds", logic.get("delay_seconds", 1)), *delays.items()]:
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f"Недопустимая задержка для {name}: {value}")

    return config


def get_database_config(config: dict) -> dict:
    """
    Возвращает параметры подключения к PostgreSQL.

    Пароль берётся из .env и не хранится в config.yaml.
    """
    db = config["db"]

    # libpq uses the local socket and OS account by default.
    # Environment settings can redirect the project to a remote server.
    options = dict(db)
    for name, variable in (("host", "POSTGRES_HOST"), ("port", "POSTGRES_PORT"),
                           ("database", "POSTGRES_DB"), ("user", "POSTGRES_USER"),
                           ("password", "POSTGRES_PASSWORD")):
        if os.getenv(variable):
            options[name] = os.environ[variable]
    return options
