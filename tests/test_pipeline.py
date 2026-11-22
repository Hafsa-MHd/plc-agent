"""Vérifier chaque règle et la correction hors ligne."""
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from plc_agent.auditor import audit, load_rules
from plc_agent.cli import app
from plc_agent.library import load_library
from plc_agent.llm_client import HEADER, MOTOR
from plc_agent.spec_loader import load_spec

ROOT = Path(__file__).resolve().parents[1]
RULES = load_rules(ROOT / "standards/rules.yaml")
LIBRARY = load_library(ROOT / "library/function_blocks.yaml")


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


@pytest.mark.parametrize("name", ["motor_startstop", "tank_level"])
def test_pipeline(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lancer la CLI hors ligne et vérifier les artefacts produits."""
    monkeypatch.chdir(ROOT)
    result = CliRunner().invoke(app, ["run", f"specs/{name}.yaml", "--output", str(tmp_path)])
    assert result.exit_code == 0, result.output
    (folder,) = tmp_path.iterdir()
    summary = json.loads((folder / "rapport.json").read_text(encoding="utf-8"))
    assert summary["iterations"] == 2
    first = {v["id"] for v in summary["historique"][0]}
    expected = {"R04", "R05", "R08"} if name == "motor_startstop" else {"R02", "R05", "R06"}
    assert expected <= first
    assert summary["violations_restantes"] == []
    assert summary["score_conformite"] == 100
    assert (folder / "brouillon_initial.scl").read_text(encoding="utf-8") != (
        folder / f"{folder.name}.scl"
    ).read_text(encoding="utf-8")
    assert len(list(folder.iterdir())) == 6


def test_explicit_interlock_with_custom_name() -> None:
    """Auditer une entrée de défaut dont le nom ne contient aucun mot-clé."""
    spec = load_spec(ROOT / "specs/motor_startstop.yaml")
    spec.interlocks = ["i_Protect"]
    program = MOTOR.replace("i_Fault", "i_Protect")
    assert "R08" not in {v.id for v in audit(program, RULES, LIBRARY, spec)}
    wrong_state = program.replace("#q_Run := FALSE;", "#q_Run := TRUE;")
    assert "R08" in {v.id for v in audit(wrong_state, RULES, LIBRARY, spec)}


def test_output_with_default_before_if() -> None:
    """Accepter une sortie qui a une valeur par défaut avant un IF sans ELSE."""
    from plc_agent.auditor import definite_outputs

    assert definite_outputs("#q_Run := FALSE; IF #i_Start THEN #q_Run := TRUE; END_IF;") == {"q_run"}
    assert definite_outputs("IF #i_Start THEN #q_Run := TRUE; END_IF;") == set()


def test_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retourner une erreur exploitable lorsque la clé manque."""
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = CliRunner().invoke(app, ["generate", "specs/motor_startstop.yaml", "--backend", "anthropic"])
    assert result.exit_code == 2
    assert "ANTHROPIC_API_KEY" in result.output


def test_invalid_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Traiter une erreur de syntaxe YAML."""
    monkeypatch.chdir(ROOT)
    spec = tmp_path / "invalid.yaml"
    spec.write_text("name: [", encoding="utf-8")
    result = CliRunner().invoke(app, ["run", str(spec)])
    assert result.exit_code == 2
    assert "Erreur" in result.output
