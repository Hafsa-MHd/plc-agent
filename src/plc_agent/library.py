"""Charger et contrôler les interfaces de la bibliothèque."""
from pathlib import Path

import yaml
from pydantic import BaseModel


class Block(BaseModel):
    description: str
    inputs: dict[str, str]
    outputs: dict[str, str]


class Library(BaseModel):
    blocks: dict[str, Block]


def load_library(path: Path) -> Library:
    """Lire la bibliothèque déclarative."""
    return Library.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
