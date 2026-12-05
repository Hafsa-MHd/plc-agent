"""Vérifier la génération, chaque règle d'audit et les corrections automatiques."""
import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from plc_agent.auditor import audit, definite_outputs, load_rules
from plc_agent.cli import app
from plc_agent.fixer import correct
from plc_agent.generator import generate
from plc_agent.library import load_library
from plc_agent.spec_loader import Spec, load_spec

ROOT = Path(__file__).resolve().parents[1]
RULES = load_rules(ROOT / "standards/rules.yaml")
LIBRARY = load_library(ROOT / "library/function_blocks.yaml")
MOTOR_SPEC = load_spec(ROOT / "specs/motor_startstop.yaml")
TANK_SPEC = load_spec(ROOT / "specs/tank_level.yaml")
MOTOR = generate(MOTOR_SPEC, LIBRARY, date(2026, 12, 5))
HEADER = "".join(MOTOR.splitlines(keepends=True)[:4])


@pytest.mark.parametrize("spec", [MOTOR_SPEC, TANK_SPEC], ids=lambda s: s.name)
def test_generated_code_is_clean(spec: Spec) -> None:
    """Le code généré respecte les dix règles et ne dépend que de la spécification."""
    code = generate(spec, LIBRARY, date(2026, 12, 5))
    assert audit(code, RULES, LIBRARY, spec) == []
    assert code == generate(spec, LIBRARY, date(2026, 12, 5))
    assert "// Date : 2026-12-05" in code


@pytest.mark.parametrize(("rule", "bad"), [
    ("R01", MOTOR.replace("s_Run", "run_memory")),
    ("R02", MOTOR.replace("#i_Start", "#i_Unknown")),
    ("R03", MOTOR.replace("    s_Run : BOOL;", "    s_Run : BOOL;\n    s_Unused : BOOL;")),
    ("R04", MOTOR.replace("#inst_Motor.q_Running", "%I0.0")),
    ("R05", MOTOR.removeprefix(HEADER)),
    ("R06", MOTOR.replace("#i_Start", "(2 > 1)")),
    ("R07", MOTOR.replace("    #q_Run := #inst_Motor.q_Running;", "")),
    ("R08", MOTOR.replace("#q_Run := FALSE;", "#q_Run := TRUE;")),
    ("R09", MOTOR.replace("inst_Motor : FB_Motor", "inst_Motor : FB_Unknown")),
    ("R10", MOTOR + "// " + ("x" * 101)),
])
def test_rule(rule: str, bad: str) -> None:
    """Vérifier un cas conforme et une violation par règle."""
    assert rule not in {v.id for v in audit(MOTOR, RULES, LIBRARY)}
    assert rule in {v.id for v in audit(bad, RULES, LIBRARY)}


def test_absolute_address_is_not_an_unknown_identifier() -> None:
    """Une adresse %Q0.0 relève de R04, pas de R02."""
    ids = {v.id for v in audit(MOTOR.replace("#inst_Motor.q_Running", "%Q0.0"), RULES, LIBRARY)}
    assert "R04" in ids and "R02" not in ids


def test_unknown_symbol_in_logic() -> None:
    """Refuser une expression qui cite un symbole absent de la spécification."""
    spec = MOTOR_SPEC.model_copy(deep=True)
    assert spec.logic is not None
    spec.logic.reset = "i_Stop OR i_Missing"
    with pytest.raises(ValueError, match="i_Missing"):
        generate(spec, LIBRARY)


def test_literal_in_logic_is_flagged() -> None:
    """Un seuil écrit en dur dans la logique est détecté par R06."""
    spec = TANK_SPEC.model_copy(deep=True)
    assert spec.logic is not None
    spec.logic.set = "i_Level <= 30"
    spec.constants = {"t_High": 70}
    assert "R06" in {v.id for v in audit(generate(spec, LIBRARY), RULES, LIBRARY, spec)}


def test_fixer_repairs_mechanical_rules() -> None:
    """Le brouillon de cuve est entièrement corrigé : R03, R05 et R06."""
    draft = (ROOT / "exemples/FB_TankLevel_brouillon.scl").read_text(encoding="utf-8")
    result = correct(draft, RULES, LIBRARY, TANK_SPEC, author="Auteur", today=date(2026, 12, 5))
    assert {"R03", "R05", "R06"} <= {v.id for v in result.history[0]}
    assert result.remaining == ()
    assert result.fixes == (("R03", "R05", "R06"),)
    assert "t_Const30 : INT := 30;" in result.code and "s_Counter" not in result.code


def test_fixer_keeps_manual_rules() -> None:
    """Les écarts de sécurité ne sont jamais corrigés à l'aveugle."""
    draft = (ROOT / "exemples/FB_MotorStartStop_brouillon.scl").read_text(encoding="utf-8")
    result = correct(draft, RULES, LIBRARY, MOTOR_SPEC)
    assert {v.id for v in result.remaining} == {"R04", "R08"}
    assert "%Q0.0" in result.code


def test_fixer_ignores_comments_and_addresses() -> None:
    """Les nombres dans les commentaires, chaînes et adresses ne deviennent pas des constantes."""
    code = MOTOR.replace("    // Recopier", "    // Seuil 42 dans un commentaire\n    // Recopier")
    assert correct(code, RULES, LIBRARY).code == code


@pytest.mark.parametrize("name", ["motor_startstop", "tank_level"])
def test_run(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lancer la CLI et vérifier les artefacts produits."""
    monkeypatch.chdir(ROOT)
    result = CliRunner().invoke(app, ["run", f"specs/{name}.yaml", "--output", str(tmp_path)])
    assert result.exit_code == 0, result.output
    (folder,) = tmp_path.iterdir()
    summary = json.loads((folder / "rapport.json").read_text(encoding="utf-8"))
    assert summary["iterations"] == 1
    assert summary["violations_restantes"] == []
    assert summary["score_conformite"] == 100
    assert sorted(p.name for p in folder.iterdir()) == sorted([
        "documentation.md", "procedure_test.md", "rapport.json", "rapport.md", f"{folder.name}.scl",
    ])


def test_fix_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """La commande fix écrit le programme corrigé et renvoie 1 s'il reste une erreur."""
    monkeypatch.chdir(ROOT)
    target = tmp_path / "moteur.scl"
    result = CliRunner().invoke(app, ["fix", "exemples/FB_MotorStartStop_brouillon.scl",
                                      "--specification", "specs/motor_startstop.yaml",
                                      "--output", str(target)])
    assert result.exit_code == 1
    assert "À corriger manuellement" in result.output
    assert target.read_text(encoding="utf-8").startswith("// Auteur : non renseigné")


def test_custom_paths(tmp_path: Path) -> None:
    """Les options --library et --rules permettent de lancer l'outil hors du dépôt."""
    result = CliRunner().invoke(app, [
        "generate", str(ROOT / "specs/tank_level.yaml"), "--library", str(ROOT / "library/function_blocks.yaml"),
    ])
    assert result.exit_code == 0, result.output
    assert 'FUNCTION_BLOCK "FB_TankLevel"' in result.output


def test_explicit_interlock_with_custom_name() -> None:
    """Auditer une entrée de défaut dont le nom ne contient aucun mot-clé."""
    spec = MOTOR_SPEC.model_copy(deep=True)
    spec.interlocks = ["i_Protect"]
    program = MOTOR.replace("i_Fault", "i_Protect")
    assert "R08" not in {v.id for v in audit(program, RULES, LIBRARY, spec)}
    wrong_state = program.replace("#q_Run := FALSE;", "#q_Run := TRUE;")
    assert "R08" in {v.id for v in audit(wrong_state, RULES, LIBRARY, spec)}


def test_output_with_default_before_if() -> None:
    """Accepter une sortie qui a une valeur par défaut avant un IF sans ELSE."""
    assert definite_outputs("#q_Run := FALSE; IF #i_Start THEN #q_Run := TRUE; END_IF;") == {"q_run"}
    assert definite_outputs("IF #i_Start THEN #q_Run := TRUE; END_IF;") == set()


def test_invalid_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Traiter une erreur de syntaxe YAML."""
    monkeypatch.chdir(ROOT)
    spec = tmp_path / "invalid.yaml"
    spec.write_text("name: [", encoding="utf-8")
    result = CliRunner().invoke(app, ["run", str(spec)])
    assert result.exit_code == 2
    assert "Erreur" in result.output
