"""Exporter le bilan réel des passages d'audit."""
from dataclasses import asdict
from typing import TypedDict

from .auditor import Rules
from .fixer import Run


class Summary(TypedDict):
    iterations: int
    score_conformite: float
    regles_evaluees: int
    violations_restantes: list[dict[str, str]]
    historique: list[list[dict[str, str]]]
    corrections: list[list[str]]


def summarize(run: Run, rules: Rules) -> Summary:
    """Calculer le taux de règles sans violation détectée."""
    total = len(rules.rules)
    failed = len({v.id for v in run.remaining})
    return {
        "iterations": len(run.history), "score_conformite": round(100 * (total - failed) / total, 2),
        "regles_evaluees": total, "violations_restantes": [asdict(v) for v in run.remaining],
        "historique": [[asdict(v) for v in iteration] for iteration in run.history],
        "corrections": [list(fix) for fix in run.fixes],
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
        if index <= len(summary["corrections"]):
            lines.append("- Corrections automatiques : " + ", ".join(summary["corrections"][index - 1]))
        lines.append("")
    if summary["violations_restantes"]:
        lines += ["## À corriger manuellement", ""]
        lines.extend(sorted({f"- {v['id']} — {v['message']}" for v in summary["violations_restantes"]}))
        lines.append("")
    return "\n".join(lines)
