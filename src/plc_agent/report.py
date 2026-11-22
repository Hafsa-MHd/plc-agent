"""Exporter le bilan réel des passages d'audit."""
from dataclasses import asdict
from typing import TypedDict

from .auditor import Rules
from .fixer_loop import Run


class Summary(TypedDict):
    iterations: int
    score_conformite: float
    regles_evaluees: int
    violations_restantes: list[dict[str, str]]
    historique: list[list[dict[str, str]]]


def summarize(run: Run, rules: Rules) -> Summary:
    """Calculer le taux de règles sans violation détectée."""
    total = len(rules.rules)
    failed = len({v.id for v in run.remaining})
    return {
        "iterations": len(run.history), "score_conformite": round(100 * (total - failed) / total, 2),
        "regles_evaluees": total, "violations_restantes": [asdict(v) for v in run.remaining],
        "historique": [[asdict(v) for v in iteration] for iteration in run.history],
    }


def markdown(summary: Summary) -> str:
    """Présenter le résultat et l'historique des écarts."""
    lines = ["# Rapport d’audit statique", "", f"- Passages : {summary['iterations']}",
             f"- Conformité aux règles : {summary['score_conformite']:g} %",
             f"- Écarts restants : {len(summary['violations_restantes'])}", "", "## Historique", ""]
    for index, findings in enumerate(summary["historique"], 1):
        lines.append(f"### Passage {index}")
        lines.extend(f"- {v['id']} ({v['severity']}) — {v['message']}" for v in findings)
        if not findings:
            lines.append("- Aucun écart détecté.")
        lines.append("")
    return "\n".join(lines)
