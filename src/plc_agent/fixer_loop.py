"""Orchestrer les passages de génération et d'audit."""
import logging
from dataclasses import dataclass

from .auditor import Rules, Violation, audit
from .generator import generate
from .library import Library
from .llm_client import LLM
from .spec_loader import Spec

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Run:
    code: str
    initial_code: str
    history: tuple[tuple[Violation, ...], ...]

    @property
    def remaining(self) -> tuple[Violation, ...]:
        """Retourner les écarts du dernier passage."""
        return self.history[-1]


def run_pipeline(spec: Spec, library: Library, rules: Rules, llm: LLM) -> Run:
    """Effectuer au maximum trois passages et tracer les diagnostics."""
    code = ""
    initial_code = ""
    history: list[tuple[Violation, ...]] = []
    remaining: tuple[Violation, ...] = ()
    for iteration in range(1, 4):
        code = generate(spec, library, rules, llm, code, remaining)
        if iteration == 1:
            initial_code = code
        remaining = tuple(audit(code, rules, library, spec))
        history.append(remaining)
        logger.info("Passage %s, %s écart(s) %s", iteration, len(remaining),
                    ", ".join(v.id for v in remaining))
        if not remaining:
            break
    return Run(code, initial_code, tuple(history))
