"""Exposer les commandes de génération, d'audit et de documentation."""
import json
import logging
from pathlib import Path

import typer
import yaml
from dotenv import load_dotenv

from .auditor import Rules, audit, load_rules
from .doc_generator import documentation, procedure
from .fixer_loop import run_pipeline
from .generator import generate
from .library import Library, load_library
from .llm_client import LLM, AnthropicLLM, MockLLM
from .report import markdown, summarize
from .spec_loader import Spec, load_spec

app = typer.Typer(no_args_is_help=True)
LIBRARY = Path("library/function_blocks.yaml")
RULES = Path("standards/rules.yaml")
OUTPUT = Path("output")


def context() -> tuple[Library, Rules]:
    """Charger la configuration du répertoire courant."""
    return load_library(LIBRARY), load_rules(RULES)


def client(backend: str) -> LLM:
    """Sélectionner explicitement le backend."""
    if backend == "mock":
        return MockLLM()
    if backend == "anthropic":
        load_dotenv(override=False)
        return AnthropicLLM()
    raise ValueError("Backend attendu : mock ou anthropic.")


def fail(exc: Exception) -> typer.Exit:
    """Présenter une erreur de saisie ou de fichier."""
    typer.echo(f"Erreur : {exc}", err=True)
    return typer.Exit(2)


def write_docs(folder: Path, spec: Spec, library: Library, rules: Rules, llm: LLM | None = None) -> None:
    """Écrire les deux documents associés au programme."""
    test_plan = procedure(spec, llm)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "documentation.md").write_text(documentation(spec, library, rules), encoding="utf-8")
    (folder / "procedure_test.md").write_text(test_plan, encoding="utf-8")


@app.command("generate")
def generate_cmd(specification: Path, backend: str = "mock") -> None:
    """Générer et afficher un premier brouillon SCL."""
    try:
        lib, rules = context()
        typer.echo(generate(load_spec(specification), lib, rules, client(backend)), nl=False)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc


@app.command("audit")
def audit_cmd(programme: Path, specification: Path | None = None) -> None:
    """Auditer un fichier SCL, avec une spécification optionnelle."""
    try:
        lib, rules = context()
        spec = load_spec(specification) if specification else None
        violations = audit(programme.read_text(encoding="utf-8"), rules, lib, spec)
        for v in violations:
            typer.echo(f"{v.id} ({v.severity}) — {v.message}")
        if not violations:
            typer.echo("Aucun écart détecté.")
        if any(v.severity == "erreur" for v in violations):
            raise typer.Exit(1)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc


@app.command("doc")
def doc_cmd(
    specification: Path, programme: Path, output: Path = OUTPUT, backend: str = "mock"
) -> None:
    """Écrire la documentation et la procédure de test d'un programme."""
    try:
        spec = load_spec(specification)
        programme.read_text(encoding="utf-8")
        lib, rules = context()
        missing = spec.blocks and set(spec.blocks) - lib.blocks.keys()
        if missing:
            raise ValueError("Blocs absents de la bibliothèque : " + ", ".join(sorted(missing)))
        write_docs(output / spec.name, spec, lib, rules, client(backend) if backend != "mock" else None)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc


@app.command()
def run(specification: Path, backend: str = "mock", output: Path = OUTPUT) -> None:
    """Exécuter le pipeline et écrire les artefacts et rapports."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        lib, rules = context()
        spec = load_spec(specification)
        llm = client(backend)
        result = run_pipeline(spec, lib, rules, llm)
        folder = output / spec.name
        write_docs(folder, spec, lib, rules, llm if backend == "anthropic" else None)
        (folder / f"{spec.name}.scl").write_text(result.code, encoding="utf-8")
        (folder / "brouillon_initial.scl").write_text(result.initial_code, encoding="utf-8")
        summary = summarize(result, rules)
        (folder / "rapport.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
        report = markdown(summary)
        (folder / "rapport.md").write_text(report, encoding="utf-8")
        typer.echo(report)
        if any(v.severity == "erreur" for v in result.remaining):
            raise typer.Exit(1)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        raise fail(exc) from exc


if __name__ == "__main__":
    app()
