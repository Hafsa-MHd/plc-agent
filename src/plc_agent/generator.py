"""Générer un bloc SCL déterministe à partir d'une spécification structurée."""
import re
from datetime import date

from .library import Library
from .spec_loader import Spec

INDENT = " " * 4
OPERATORS = {"AND", "OR", "XOR", "NOT", "MOD", "TRUE", "FALSE"}
RISING = re.compile(r"\brising\s*\(\s*(\w+)\s*\)", re.I)
TOKEN = re.compile(r"\b[A-Za-z_]\w*(?:\.\w+)*")


def constant_type(value: int | float) -> str:
    """Choisir le type SCL d'une constante numérique."""
    return "INT" if isinstance(value, int) else "REAL"


def edge_names(signal: str) -> tuple[str, str]:
    """Nommer la variable de front et sa mémoire à partir de l'entrée."""
    stem = signal.removeprefix("i_")
    return f"t_{stem}Edge", f"s_{stem}Previous"


class Translator:
    """Convertir une expression YAML lisible en expression SCL symbolique."""

    def __init__(self, spec: Spec, symbols: set[str]) -> None:
        self.inputs = {s.name for s in spec.inputs}
        self.symbols = symbols
        self.edges: list[str] = []

    def __call__(self, expression: str) -> str:
        def rising(match: re.Match[str]) -> str:
            signal = match[1]
            if signal not in self.inputs:
                raise ValueError(f"rising() attend une entrée déclarée : {signal}.")
            if signal not in self.edges:
                self.edges.append(signal)
                self.symbols.add(edge_names(signal)[0])
            return edge_names(signal)[0]

        def symbol(match: re.Match[str]) -> str:
            word = match[0]
            if word.upper() in OPERATORS:
                return word.upper()
            if word.split(".")[0] not in self.symbols:
                raise ValueError(f"Symbole inconnu dans l'expression : {word}.")
            return "#" + word

        return TOKEN.sub(symbol, RISING.sub(rising, expression.strip()))


def declare(names: dict[str, str], section: str) -> list[str]:
    """Écrire une section de déclarations si elle n'est pas vide."""
    if not names:
        return []
    return [section, *(f"{INDENT}{n} : {t};" for n, t in names.items()), "END_VAR"]


def generate(spec: Spec, library: Library, today: date | None = None) -> str:
    """Produire un bloc SCL conforme aux règles à partir de la spécification."""
    if spec.logic is None:
        raise ValueError("La spécification doit contenir une section logic pour la génération.")
    missing = set(spec.blocks) - library.blocks.keys()
    if missing:
        raise ValueError("Blocs inconnus : " + ", ".join(sorted(missing)))
    logic, actuator = spec.logic, spec.logic.actuator
    if actuator and actuator.input not in library.blocks[actuator.block].inputs:
        raise ValueError(f"Entrée {actuator.input} absente du bloc {actuator.block}.")

    symbols = {s.name for s in spec.inputs + spec.outputs} | set(spec.constants) | {logic.memory}
    if actuator:
        symbols.add(actuator.instance)
    translate = Translator(spec, symbols)
    set_expr, reset_expr = translate(logic.set), translate(logic.reset)
    output_exprs = {name: translate(expr) for name, expr in logic.outputs.items()}
    for name, expr in output_exprs.items():
        if actuator and expr.startswith(f"#{actuator.instance}."):
            port = expr.split(".", 1)[1]
            if port not in library.blocks[actuator.block].outputs:
                raise ValueError(f"Sortie {port} absente du bloc {actuator.block} ({name}).")

    statics = {logic.memory: "BOOL"}
    temps: dict[str, str] = {}
    for signal in translate.edges:
        edge, previous = edge_names(signal)
        temps[edge], statics[previous] = "BOOL", "BOOL"
    if actuator:
        statics[actuator.instance] = actuator.block
    call = f"#{actuator.instance}({actuator.input} := #{logic.memory});" if actuator else ""

    lines = [
        f"// Auteur : {spec.author}",
        f"// Date : {(today or date.today()).isoformat()}",
        f"// Description : {spec.description}",
        f"// Version : {spec.version}",
        f'FUNCTION_BLOCK "{spec.name}"',
        *declare({s.name: s.type for s in spec.inputs}, "VAR_INPUT"),
        *declare({s.name: s.type for s in spec.outputs}, "VAR_OUTPUT"),
        *declare(statics, "VAR"),
        *declare(temps, "VAR_TEMP"),
        *(["VAR CONSTANT", *(f"{INDENT}{n} : {constant_type(v)} := {v};" for n, v in spec.constants.items()),
           "END_VAR"] if spec.constants else []),
        "BEGIN",
    ]
    body: list[str] = []
    if translate.edges:
        body.append("// Détecter les fronts montants à chaque cycle, même pendant un défaut.")
        for signal in translate.edges:
            edge, previous = edge_names(signal)
            body += [f"#{edge} := #{signal} AND NOT #{previous};", f"#{previous} := #{signal};"]
    if spec.interlocks:
        condition = " OR ".join(f"#{name}" for name in spec.interlocks)
        safe = [f"{INDENT}#{name} := {str(spec.safe_outputs[name]).upper()};" for name in logic.outputs]
        body += [
            "// Garde prioritaire : imposer les états sûrs déclarés puis quitter le bloc.",
            f"IF {condition} THEN",
            f"{INDENT}#{logic.memory} := FALSE;",
            *([INDENT + call] if call else []),
            *safe,
            f"{INDENT}RETURN;",
            "END_IF;",
        ]
    body += [
        "// La réinitialisation est prioritaire sur l'enclenchement.",
        f"IF {reset_expr} THEN",
        f"{INDENT}#{logic.memory} := FALSE;",
        f"ELSIF {set_expr} THEN",
        f"{INDENT}#{logic.memory} := TRUE;",
        "END_IF;",
    ]
    if call:
        body += ["// Piloter le bloc de la bibliothèque avec la mémoire d'état.", call]
    body.append("// Recopier l'état calculé sur les sorties.")
    body += [f"#{name} := {expr};" for name, expr in output_exprs.items()]
    lines += [INDENT + line for line in body]
    lines.append("END_FUNCTION_BLOCK")
    return "\n".join(lines) + "\n"
