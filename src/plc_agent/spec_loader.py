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


class Actuator(Schema):
    """Instance d'un bloc de la bibliothèque pilotée par la mémoire d'état."""

    block: str = Field(pattern=r"^FB_\w+$")
    instance: str = Field(pattern=r"^inst_\w+$")
    input: str = Field(pattern=r"^[A-Za-z_]\w*$")


class Logic(Schema):
    """Logique à mémoire : enclenchement, réinitialisation prioritaire, sorties."""

    memory: str = Field(pattern=r"^s_\w+$")
    set: str = Field(min_length=1)
    reset: str = Field(min_length=1)
    actuator: Actuator | None = None
    outputs: dict[str, str] = Field(min_length=1)


class Spec(Schema):
    name: str = Field(pattern=r"^FB_[A-Za-z0-9_]+$")
    description: str = Field(min_length=1)
    author: str = Field(default="non renseigné", min_length=1)
    version: str = Field(default="1.0", min_length=1)
    inputs: list[Signal] = Field(min_length=1)
    outputs: list[Signal] = Field(min_length=1)
    sequences: list[str] = Field(min_length=1)
    safety: list[str] = Field(min_length=1)
    interlocks: list[str] = Field(default_factory=list)
    safe_outputs: dict[str, bool] = Field(default_factory=dict)
    constants: dict[str, int | float] = Field(default_factory=dict)
    logic: Logic | None = None
    blocks: list[str]
    tests: list[Scenario] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_signals(self) -> "Spec":
        """Vérifier l'unicité des noms et les préfixes d'interface."""
        names = [s.name.casefold() for s in self.inputs + self.outputs]
        names += [c.casefold() for c in self.constants]
        if len(names) != len(set(names)):
            raise ValueError("Noms de signaux ou de constantes dupliqués")
        if any(not s.name.startswith("i_") for s in self.inputs):
            raise ValueError("Une entrée doit commencer par i_")
        if any(not s.name.startswith("q_") for s in self.outputs):
            raise ValueError("Une sortie doit commencer par q_")
        if any(not c.startswith("t_") for c in self.constants):
            raise ValueError("Une constante doit commencer par t_")
        bool_inputs = {s.name for s in self.inputs if s.type.upper() == "BOOL"}
        bool_outputs = {s.name for s in self.outputs if s.type.upper() == "BOOL"}
        if self.interlocks and (not self.safe_outputs or set(self.interlocks) - bool_inputs):
            raise ValueError("Les interlocks exigent des entrées BOOL et au moins une sortie sûre.")
        if self.safe_outputs and (not self.interlocks or set(self.safe_outputs) - bool_outputs):
            raise ValueError("Les sorties sûres doivent être des sorties BOOL avec interlock déclaré.")
        if self.logic:
            if set(self.logic.outputs) != {s.name for s in self.outputs}:
                raise ValueError("logic.outputs doit affecter chaque sortie de la spécification.")
            actuator = self.logic.actuator
            if actuator and actuator.block not in self.blocks:
                raise ValueError(f"Le bloc {actuator.block} doit figurer dans blocks.")
            if self.interlocks and set(self.logic.outputs) - set(self.safe_outputs):
                raise ValueError("Avec un interlock, chaque sortie doit avoir un état sûr.")
        return self


def load_spec(path: Path) -> Spec:
    """Lire et valider un fichier YAML."""
    return Spec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
