"""Produire des livrables Markdown traçables à la spécification."""
from html import escape

from .auditor import Rules
from .library import Library
from .spec_loader import Spec


def cell(value: str) -> str:
    """Protéger les cellules Markdown multilignes."""
    return escape(value, quote=False).replace("|", "&#124;").replace("\n", "<br>")


def documentation(spec: Spec, library: Library, rules: Rules) -> str:
    """Décrire l'objectif, les interfaces, la logique et les règles."""
    lines = [
        f"# {spec.name}", "", f"Auteur : {spec.author} — version {spec.version}", "",
        "## Objectif", "", spec.description, "",
        "## Entrées et sorties", "", "| Sens | Symbole | Type | Adresse symbolique |",
        "| --- | --- | --- | --- |",
    ]
    for direction, signals in (("Entrée", spec.inputs), ("Sortie", spec.outputs)):
        for s in signals:
            lines.append("| " + " | ".join(map(cell, (direction, s.name, s.type, s.address))) + " |")
    for title, items in (("Logique spécifiée", spec.sequences), ("Contraintes", spec.safety),
                         ("Blocs demandés", [f"{n} — {library.blocks[n].description}" for n in spec.blocks]),
                         ("Règles appliquées", [f"{r.id} — {r.description}" for r in rules.rules])):
        lines.extend(["", f"## {title}", "", *(f"- {item}" for item in items)])
    return "\n".join(lines) + "\n"


def procedure(spec: Spec) -> str:
    """Construire un tableau d'essais à exécuter sur un environnement de validation."""
    lines = [
        f"# Procédure de test {spec.name}", "",
        "Essais à exécuter en simulation. Renseigner le résultat obtenu après chaque essai.", "",
        "| N° | Condition initiale | Action | Résultat attendu | Résultat obtenu |",
        "| --- | --- | --- | --- | --- |",
    ]
    scenarios = spec.tests
    if scenarios:
        for index, s in enumerate(scenarios, 1):
            lines.append(f"| {index} | {cell(s.initial)} | {cell(s.action)} | {cell(s.expected)} | |")
    else:
        for index, requirement in enumerate(spec.sequences + spec.safety, 1):
            lines.append(f"| {index} | À préciser | À définir pour cette exigence | {cell(requirement)} | |")
    return "\n".join(lines) + "\n"
