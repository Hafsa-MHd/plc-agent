"""Auditer un sous-ensemble explicite de SCL."""
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel

from .library import Library
from .spec_loader import Spec


class Rule(BaseModel):
    id: str
    severity: str
    description: str


class Rules(BaseModel):
    max_line_length: int
    rules: list[Rule]


def load_rules(path: Path) -> Rules:
    """Lire les règles applicables."""
    return Rules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Violation:
    id: str
    severity: str
    message: str


COMMENTS = re.compile(r"//[^\n]*|\(\*[\s\S]*?\*\)")
DECL = re.compile(r"(?im)^\s*(\w+)\s*:\s*(\w+)(?:\s*:=.*?)?\s*;")
SECTION = re.compile(r"(?ims)^\s*(VAR(?:_INPUT|_OUTPUT|_IN_OUT|_TEMP|_CONSTANT|\s+CONSTANT)?)\s*\n(.*?)^\s*END_VAR\b")
SYMBOL = re.compile(r"#([A-Za-z_]\w*)")
ABSOLUTE = re.compile(r"%[IQM](?:[BWD])?\d+(?:\.\d+)?|%DB\d+\.", re.I)
ASSIGN = re.compile(r"#(\w+)\s*:=")
KEYWORDS = set("IF THEN ELSIF ELSE END_IF NOT AND OR XOR MOD TRUE FALSE RETURN".split())


def definite_outputs(body: str) -> set[str]:
    """Trouver les sorties écrites sur chaque chemin du fragment reconnu."""
    parts = re.split(r"\b(END_IF|ELSIF|ELSE|IF|THEN|RETURN)\b", body, flags=re.I)
    active: set[str] | None = set()
    exits: list[set[str]] = []
    stack: list[tuple[set[str] | None, list[set[str]], bool]] = []
    for part in parts:
        token = part.upper()
        if token == "IF":
            stack.append((None if active is None else set(active), [], False))
        elif token in {"ELSE", "ELSIF", "END_IF"}:
            if not stack:
                raise ValueError("Branche inattendue")
            base, paths, has_else = stack.pop()
            if active is not None:
                paths.append(active)
            if token == "END_IF":
                if not has_else and base is not None:
                    paths.append(base)
                active = set.intersection(*paths) if paths else None
            else:
                stack.append((base, paths, has_else or token == "ELSE"))
                active = None if base is None else set(base)
        elif token == "RETURN":
            if active is not None:
                exits.append(active)
            active = None
        elif token != "THEN" and active is not None:
            active.update(name.casefold() for name in ASSIGN.findall(part))
    if stack:
        raise ValueError("IF incomplet")
    if active is not None:
        exits.append(active)
    return set.intersection(*exits) if exits else set()


def audit(code: str, rules: Rules, library: Library, spec: Spec | None = None) -> list[Violation]:
    """Évaluer les règles déclarées et conserver leurs diagnostics."""
    findings: dict[str, list[str]] = {}

    def add(rule: str, message: str) -> None:
        findings.setdefault(rule, []).append(message)

    text = COMMENTS.sub(lambda m: "\n" * m.group().count("\n") or " ", code)
    text = re.sub(r"'(?:[^']|'')*'", "''", text)
    header, sep, body = re.split(r"\b(BEGIN)\b", text, maxsplit=1, flags=re.I) if re.search(
        r"\bBEGIN\b", text, re.I
    ) else (text, "", "")
    body = re.sub(r"\bEND_FUNCTION_BLOCK\b.*", "", body, flags=re.I | re.S)
    fb = re.search(r'\bFUNCTION_BLOCK\s+"?(\w+)', header, re.I)
    if not fb or not fb[1].startswith("FB_"):
        add("R01", "Nom du bloc attendu avec FB_.")
    declared: dict[str, str] = {}
    outputs: set[str] = set()
    interlocks: set[str] = set()
    instances: dict[str, str] = {}
    prefixes: tuple[str, ...]
    for section, lines in SECTION.findall(header):
        for name, kind in DECL.findall(lines):
            key = name.casefold()
            declared[key] = kind
            if section.upper() == "VAR_OUTPUT":
                outputs.add(key)
                prefixes = ("q_",)
            elif section.upper() in {"VAR_INPUT", "VAR_IN_OUT"}:
                prefixes = ("i_",)
                if re.search(r"fault|estop|emergency|defaut|arret", name, re.I):
                    interlocks.add(key)
            elif kind.upper().startswith("FB_") or name.startswith("inst_"):
                prefixes = ("inst_",)
                instances[key] = kind
            else:
                prefixes = ("s_", "t_")
            if not name.startswith(prefixes):
                add("R01", f"Préfixe inattendu : {name}.")
    used = {n.casefold() for n in SYMBOL.findall(body)}
    for name in sorted(used - declared.keys()):
        add("R02", f"Symbole non déclaré : {name}.")
    bare = re.sub(r"#\w+(?:\.\w+)?|\b\w+\s*(?=:=|=>)|\b[A-Z]+\#\d+", " ", ABSOLUTE.sub(" ", body))
    for name in sorted(set(re.findall(r"\b[A-Za-z_]\w*\b", bare))):
        if name.upper() not in KEYWORDS and name.casefold() not in declared:
            add("R02", f"Identifiant non reconnu : {name}.")
    for name in sorted(declared.keys() - used):
        add("R03", f"Déclaration inutilisée : {name}.")
    if ABSOLUTE.search(body):
        add("R04", "Adresse automate absolue dans le corps.")
    leading = re.match(r"\s*((?:(?://[^\n]*|\(\*[\s\S]*?\*\))\s*)+)", code)
    if not leading or any(
        not re.search(rf"\b{field}\s*:\s*[^\s*]", leading[1], re.I)
        for field in ("auteur", "date", "description", "version")
    ):
        add("R05", "Métadonnées incomplètes dans le commentaire initial.")
    outside_constants = SECTION.sub(
        lambda m: "" if "CONSTANT" in m[1].upper() else m[0], header
    )
    if re.search(r"(?<![\w.%])\d+(?:\.\d+)?(?!\w)", ABSOLUTE.sub("", outside_constants + body)):
        add("R06", "Littéral numérique en dehors de VAR CONSTANT.")
    if spec:
        expected = {s.name.casefold() for s in spec.outputs}
        if expected != outputs:
            add("R07", "Les sorties déclarées diffèrent de la spécification.")
        outputs |= expected
    try:
        if not sep or re.search(r"\b(CASE|FOR|WHILE|REPEAT|GOTO|EXIT)\b", body, re.I):
            raise ValueError("Structure absente ou non prise en charge")
        for name in sorted(outputs - definite_outputs(body)):
            add("R07", f"Sortie non affectée sur au moins un chemin : {name}.")
    except ValueError as exc:
        add("R07", str(exc))
    safe_outputs = dict.fromkeys(outputs, False)
    if spec and spec.interlocks:
        interlocks = {name.casefold() for name in spec.interlocks}
        safe_outputs = {name.casefold(): value for name, value in spec.safe_outputs.items()}
    if interlocks:
        # Autoriser le calcul et la mémorisation de fronts avant la garde.
        edge_prefix = re.match(
            r"(?:\s*#t_\w+\s*:=\s*#(i_\w+)\s+AND\s+NOT\s+#(s_\w+)\s*;\s*"
            r"#\2\s*:=\s*#\1\s*;)+", body, re.I,
        )
        guard_body = body[edge_prefix.end():] if edge_prefix else body
        guard = re.match(r"\s*IF\s+(.+?)\s+THEN\b(.*?)(?=\b(?:ELSE|ELSIF|END_IF)\b)", guard_body, re.I | re.S)
        condition = re.split(r"\s+or\s+", guard[1].strip().casefold()) if guard else []
        positive = {term[1:] for term in condition if re.fullmatch(r"#\w+", term)}
        safe_branch = guard[2] if guard else ""
        safe_branch = re.sub(
            r"#(inst_\w+)\s*\(\s*\w+\s*:=\s*#\w+\s*\)\s*;",
            lambda match: "" if match[1].casefold() in instances else match[0],
            safe_branch,
            flags=re.I,
        )
        tail = guard_body[guard.end():] if guard else ""
        has_safe_exit = bool(re.fullmatch(
            r"\s*(?:#\w+\s*:=\s*(?:TRUE|FALSE)\s*;\s*)*(?:RETURN\s*;\s*)?",
            safe_branch, re.I,
        )) and (
            bool(re.search(r"\bRETURN\b", safe_branch, re.I))
            or (bool(re.search(r"\bELSE\b", tail, re.I))
                and bool(re.search(r"\bEND_IF\s*;\s*$", tail, re.I)))
        )
        if not interlocks <= positive or not interlocks <= declared.keys() or not safe_outputs or not has_safe_exit or any(
            re.findall(rf"#{re.escape(name)}\s*:=\s*(\w+)", safe_branch, re.I) == []
            or any(v.casefold() != str(value).lower() for v in re.findall(
                rf"#{re.escape(name)}\s*:=\s*(\w+)", safe_branch, re.I
            ))
            for name, value in safe_outputs.items()
        ):
            add("R08", "Prévoir une garde prioritaire qui impose les états sûrs déclarés.")
    allowed = {key.casefold() for key in (spec.blocks if spec else library.blocks)}
    known = {key.casefold() for key in library.blocks}
    for name in re.findall(r"#(\w+)\s*\(", body):
        if name.casefold() not in instances:
            add("R09", f"Appel hors bibliothèque : {name}.")
    for instance, kind in instances.items():
        if kind.casefold() not in allowed & known:
            add("R09", f"Type de bloc non autorisé : {kind}.")
        if spec and not re.search(rf"#{re.escape(instance)}\s*\(", body, re.I):
            add("R09", f"Instance non appelée : {instance}.")
    if spec and allowed - {kind.casefold() for kind in instances.values()}:
        add("R09", "Un bloc demandé par la spécification manque.")
    lines = code.splitlines()
    if any(len(line) > rules.max_line_length for line in lines):
        add("R10", f"Limite de {rules.max_line_length} caractères dépassée.")
    code_lines = sum(bool(line.strip()) for line in text.splitlines())
    comment_lines = len({code.count("\n", 0, match.start()) for match in COMMENTS.finditer(code)})
    if comment_lines * 10 < code_lines:
        add("R10", "Ajouter des commentaires pour atteindre une ligne sur dix.")
    return [Violation(rule.id, rule.severity, msg) for rule in rules.rules
            for msg in findings.get(rule.id, [])]
