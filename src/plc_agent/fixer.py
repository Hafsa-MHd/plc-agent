"""Appliquer des corrections sûres et mécaniques, puis ré-auditer."""
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from .auditor import ABSOLUTE, COMMENTS, Rules, Violation, audit
from .library import Library
from .spec_loader import Spec

logger = logging.getLogger(__name__)

STRINGS = re.compile(r"'(?:[^']|'')*'")
TYPED = re.compile(r"\b\w+#[\w.]+")
NUMBER = re.compile(r"(?<![\w.%#])\d+(?:\.\d+)?(?!\w)")


@dataclass(frozen=True)
class Run:
    code: str
    initial_code: str
    history: tuple[tuple[Violation, ...], ...]
    fixes: tuple[tuple[str, ...], ...]

    @property
    def remaining(self) -> tuple[Violation, ...]:
        """Retourner les écarts du dernier passage."""
        return self.history[-1]


def mask(code: str) -> str:
    """Remplacer commentaires, chaînes et adresses par des blancs de même longueur."""
    for pattern in (COMMENTS, STRINGS, ABSOLUTE, TYPED):
        code = pattern.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), code)
    return code


def begin(masked: str) -> int:
    """Position du mot-clé BEGIN hors commentaire, ou -1."""
    match = re.search(r"\bBEGIN\b", masked, re.I)
    return match.start() if match else -1


def fix_header(code: str, spec: Spec | None, author: str, today: date) -> str:
    """Compléter le commentaire initial avec les champs manquants."""
    leading = re.match(r"\s*((?:(?://[^\n]*|\(\*[\s\S]*?\*\))\s*)*)", code)
    present = leading[1] if leading else ""
    values = {
        "Auteur": author,
        "Date": today.isoformat(),
        "Description": spec.description if spec else "à compléter",
        "Version": spec.version if spec else "1.0",
    }
    missing = [f"// {field} : {value}\n" for field, value in values.items()
               if not re.search(rf"\b{field}\s*:\s*[^\s*]", present, re.I)]
    return "".join(missing) + code.lstrip("\n")


def constant_name(literal: str) -> str:
    return "t_Const" + literal.replace(".", "_")


def fix_literals(code: str) -> str:
    """Déplacer les littéraux numériques du corps vers une section VAR CONSTANT."""
    masked = mask(code)
    start = begin(masked)
    if start < 0:
        return code
    end_match = re.search(r"\bEND_FUNCTION_BLOCK\b", masked[start:], re.I)
    end = start + end_match.start() if end_match else len(code)
    found = list(NUMBER.finditer(masked, start, end))
    if not found:
        return code
    for match in reversed(found):
        code = code[: match.start()] + "#" + constant_name(match[0]) + code[match.end():]
    literals = dict.fromkeys(match[0] for match in found)
    declared = {name.casefold() for name in re.findall(r"(?m)^\s*(\w+)\s*:", code[:start])}
    lines = [f"    {constant_name(v)} : {'REAL' if '.' in v else 'INT'} := {v};\n"
             for v in literals if constant_name(v).casefold() not in declared]
    if not lines:
        return code
    section = re.search(r"(?ims)^\s*VAR\s+CONSTANT\s*\n.*?^(\s*END_VAR\b)", mask(code)[:start])
    if section:
        end_var = section.start(1)
        return code[:end_var] + "".join(lines).rstrip("\n") + "\n" + code[end_var:].lstrip("\n")
    begin_line = re.search(r"(?m)^[ \t]*BEGIN\b", code[: start + 6])
    position = begin_line.start() if begin_line else start
    return code[:position] + "VAR CONSTANT\n" + "".join(lines) + "END_VAR\n" + code[position:]


def fix_unused(code: str, violations: tuple[Violation, ...]) -> str:
    """Retirer les déclarations internes inutilisées (jamais l'interface)."""
    unused = {m.casefold() for v in violations if v.id == "R03"
              for m in re.findall(r"Déclaration inutilisée : (\w+)\.", v.message)}
    start = begin(mask(code))
    if not unused or start < 0:
        return code
    header, body = code[:start], code[start:]

    def clean(section: re.Match[str]) -> str:
        if section[1].upper() in {"VAR_INPUT", "VAR_OUTPUT", "VAR_IN_OUT"}:
            return section[0]
        return re.sub(r"(?m)^[ \t]*(\w+)[ \t]*:[^;\n]*;[^\n]*\n",
                      lambda d: "" if d[1].casefold() in unused else d[0], section[0])

    header = re.sub(r"(?ims)^[ \t]*(VAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP)?(?:\s+CONSTANT)?)[ \t]*\n.*?END_VAR\b",
                    clean, header)
    return header + body


def apply_fixes(code: str, violations: tuple[Violation, ...], spec: Spec | None,
                author: str, today: date) -> tuple[str, tuple[str, ...]]:
    """Appliquer les corrections disponibles et lister les règles traitées."""
    ids = {v.id for v in violations}
    applied: list[str] = []
    steps: dict[str, Callable[[str], str]] = {
        "R03": lambda c: fix_unused(c, violations),
        "R06": fix_literals,
        "R05": lambda c: fix_header(c, spec, author, today),
    }
    for rule, step in steps.items():
        if rule in ids:
            fixed = step(code)
            if fixed != code:
                code = fixed
                applied.append(rule)
    return code, tuple(sorted(applied))


def correct(code: str, rules: Rules, library: Library, spec: Spec | None = None,
            author: str = "non renseigné", today: date | None = None, passes: int = 3) -> Run:
    """Auditer, corriger ce qui est mécanique, et recommencer au plus `passes` fois."""
    today = today or date.today()
    current = code
    history: list[tuple[Violation, ...]] = []
    fixes: list[tuple[str, ...]] = []
    for iteration in range(1, passes + 1):
        violations = tuple(audit(current, rules, library, spec))
        history.append(violations)
        logger.info("Passage %s, %s écart(s) %s", iteration, len(violations),
                    ", ".join(v.id for v in violations))
        if not violations or iteration == passes:
            break
        current, applied = apply_fixes(current, violations, spec, author, today)
        if not applied:
            break
        fixes.append(applied)
    return Run(current, code, tuple(history), tuple(fixes))
