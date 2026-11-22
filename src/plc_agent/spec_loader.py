"""Valider les spécifications déclaratives."""
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Signal(Schema):
    name: str = Field(pattern=r"^[A-Za-z_]\w*$")
    type: str = Field(min_length=1)
    address: str = Field(min_length=1)


class Scenario(Schema):
    initial: str
    action: str
    expected: str


class Spec(Schema):
    name: str = Field(pattern=r"^FB_[A-Za-z0-9_]+$")
    description: str = Field(min_length=1)
    inputs: list[Signal] = Field(min_length=1)
    outputs: list[Signal] = Field(min_length=1)
    sequences: list[str] = Field(min_length=1)
    safety: list[str] = Field(min_length=1)
    interlocks: list[str] = Field(default_factory=list)
    safe_outputs: dict[str, bool] = Field(default_factory=dict)
    blocks: list[str]
    tests: list[Scenario] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_signals(self) -> "Spec":
        """Vérifier l'unicité des noms et les préfixes d'interface."""
        names = [s.name.casefold() for s in self.inputs + self.outputs]
        if len(names) != len(set(names)):
            raise ValueError("Noms de signaux dupliqués")
        if any(not s.name.startswith("i_") for s in self.inputs):
            raise ValueError("Une entrée doit commencer par i_")
        if any(not s.name.startswith("q_") for s in self.outputs):
            raise ValueError("Une sortie doit commencer par q_")
        bool_inputs = {s.name for s in self.inputs if s.type.upper() == "BOOL"}
        bool_outputs = {s.name for s in self.outputs if s.type.upper() == "BOOL"}
        if self.interlocks and (not self.safe_outputs or set(self.interlocks) - bool_inputs):
            raise ValueError("Les interlocks exigent des entrées BOOL et au moins une sortie sûre.")
        if self.safe_outputs and (not self.interlocks or set(self.safe_outputs) - bool_outputs):
            raise ValueError("Les sorties sûres doivent être des sorties BOOL avec interlock déclaré.")
        return self


def load_spec(path: Path) -> Spec:
    """Lire et valider un fichier YAML."""
    return Spec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
