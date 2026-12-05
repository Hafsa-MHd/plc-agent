"""Exposer les commandes de génération, d'audit, de correction et de documentation."""
import json
import logging
from pathlib import Path

import typer
import yaml

from .auditor import Rules, Violation, audit, load_rules
from .doc_generator import documentation, procedure
from .fixer import Run, correct
from .generator import generate
from .library import Library, load_library
from .report import markdown, summarize
from .spec_loader import Spec, load_spec

app = typer.Typer(no_args_is_help=True, help="Générer, auditer et documenter des blocs SCL Siemens.")
OUTPUT = Path("output")
LibraryOpt = typer.Option(Path("library/function_blocks.yaml"), "--library", help="Bibliothèque de blocs.")
RulesOpt = typer.Option(Path("standards/rules.yaml"), "--rules", help="Règles d'audit.")


def fail(exc: Exception) -> typer.Exit:
    """Présenter une erreur de saisie ou de fichier."""
    typer.echo(f"Erreur : {exc}", err=True)
    return typer.Exit(2)


def has_errors(violations: tuple[Violation, ...] | list[Violation]) -> bool:
    return any(v.severity == "erreur" for v in violations)


def write_docs(folder: Path, spec: Spec, library: Library, rules: Rules) -> None:
    """Écrire les deux documents associés au programme."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "documentation.md").write_text(documentation(spec, library, rules), encoding="utf-8")
    (folder / "procedure_test.md").write_text(procedure(spec), encoding="utf-8")


def write_report(folder: Path, result: Run, rules: Rules) -> str:
    """Écrire le rapport JSON et Markdown, puis renvoyer ce dernier."""
    folder.mkdir(parents=True, exist_ok=True)
    summary = summarize(result, rules)
    (folder / "rapport.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")
    report = markdown(summary)
    (folder / "rapport.md").write_text(report, encoding="utf-8")
    return report


@app.command("generate")
def generate_cmd(specification: Path, library: Path = LibraryOpt) -> None:
    """Générer et afficher le bloc SCL décrit par la spécification."""
    try:
        typer.echo(generate(load_spec(specification), load_library(library)), nl=False)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc


@app.command("audit")
def audit_cmd(programme: Path, specification: Path | None = None,
              library: Path = LibraryOpt, rules: Path = RulesOpt) -> None:
    """Auditer un fichier SCL, avec une spécification optionnelle."""
    try:
        spec = load_spec(specification) if specification else None
        violations = audit(programme.read_text(encoding="utf-8"), load_rules(rules), load_library(library), spec)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc
    for v in violations:
        typer.echo(f"{v.id} ({v.severity}) — {v.message}")
    if not violations:
        typer.echo("Aucun écart détecté.")
    if has_errors(violations):
        raise typer.Exit(1)


@app.command("fix")
def fix_cmd(programme: Path, specification: Path | None = None, output: Path | None = None,
            author: str = typer.Option("non renseigné", "--auteur", help="Auteur ajouté à l'en-tête."),
            library: Path = LibraryOpt, rules: Path = RulesOpt) -> None:
    """Corriger automatiquement R03, R05 et R06, puis lister ce qui reste à reprendre."""
    try:
        spec = load_spec(specification) if specification else None
        rule_set = load_rules(rules)
        result = correct(programme.read_text(encoding="utf-8"), rule_set, load_library(library), spec,
                         author=author)
        target = output or programme.with_name(programme.stem + "_corrige.scl")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(result.code, encoding="utf-8")
        typer.echo(write_report(target.parent / (target.stem + "_rapport"), result, rule_set))
        typer.echo(f"Programme corrigé : {target}")
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc
    if has_errors(result.remaining):
        raise typer.Exit(1)


@app.command("doc")
def doc_cmd(specification: Path, output: Path = OUTPUT,
            library: Path = LibraryOpt, rules: Path = RulesOpt) -> None:
    """Écrire la documentation et la procédure de test d'une spécification."""
    try:
        spec, lib = load_spec(specification), load_library(library)
        missing = set(spec.blocks) - lib.blocks.keys()
        if missing:
            raise ValueError("Blocs absents de la bibliothèque : " + ", ".join(sorted(missing)))
        write_docs(output / spec.name, spec, lib, load_rules(rules))
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc


@app.command()
def run(specification: Path, output: Path = OUTPUT,
        library: Path = LibraryOpt, rules: Path = RulesOpt) -> None:
    """Générer, auditer, corriger et documenter un bloc à partir de sa spécification."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        spec, lib, rule_set = load_spec(specification), load_library(library), load_rules(rules)
        result = correct(generate(spec, lib), rule_set, lib, spec, author=spec.author)
        folder = output / spec.name
        write_docs(folder, spec, lib, rule_set)
        (folder / f"{spec.name}.scl").write_text(result.code, encoding="utf-8")
        typer.echo(write_report(folder, result, rule_set))
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc
    if has_errors(result.remaining):
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
