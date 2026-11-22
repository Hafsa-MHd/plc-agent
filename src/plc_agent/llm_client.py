"""Fournir un backend distant et des exemples hors ligne."""
import os
from importlib import import_module
from typing import Protocol


class LLM(Protocol):
    def complete(self, system: str, prompt: str) -> str:
        """Retourner le texte produit."""


class AnthropicLLM:
    def complete(self, system: str, prompt: str) -> str:
        """Envoyer une requête au modèle configuré."""
        key, model = os.getenv("ANTHROPIC_API_KEY"), os.getenv("MODEL_NAME")
        if not key or not model:
            raise ValueError("Renseigner ANTHROPIC_API_KEY et MODEL_NAME.")
        try:
            sdk = import_module("anthropic")
        except ImportError as exc:
            raise ValueError("Installer plc-agent[anthropic].") from exc
        client = sdk.Anthropic(api_key=key)
        try:
            result = client.messages.create(
                model=model, max_tokens=4096, system=system,
                messages=[{"role": "user", "content": prompt}],
            )
        except sdk.APIError as exc:
            raise ValueError(f"Erreur Anthropic ({type(exc).__name__}).") from exc
        return "".join(block.text for block in result.content if block.type == "text")


HEADER = """// Auteur : plc-agent
// Date : 2026-11-22
// Description : exemple de logique cyclique
// Version : 1.0
"""
MOTOR = HEADER + """FUNCTION_BLOCK "FB_MotorStartStop"
VAR_INPUT
    i_Start : BOOL;
    i_Stop : BOOL;
    i_Fault : BOOL;
END_VAR
VAR_OUTPUT
    q_Run : BOOL;
END_VAR
VAR
    s_Run : BOOL;
    s_StartPrevious : BOOL;
    inst_Motor : FB_Motor;
END_VAR
VAR_TEMP
    t_StartEdge : BOOL;
END_VAR
BEGIN
    // Observer le front même pendant l'arrêt ou le défaut.
    #t_StartEdge := #i_Start AND NOT #s_StartPrevious;
    #s_StartPrevious := #i_Start;
    // Le défaut et l'arrêt réinitialisent la mémoire de marche.
    IF #i_Fault OR #i_Stop THEN
        #s_Run := FALSE;
        #inst_Motor(i_Enable := #s_Run);
        #q_Run := FALSE;
        RETURN;
    END_IF;
    // Une impulsion de démarrage mémorise la demande.
    #s_Run := #s_Run OR #t_StartEdge;
    // L'état remonté par le bloc pilote la sortie en marche normale.
    #inst_Motor(i_Enable := #s_Run);
    #q_Run := #inst_Motor.q_Running;
END_FUNCTION_BLOCK
"""
TANK = HEADER + """FUNCTION_BLOCK "FB_TankLevel"
VAR_INPUT
    i_Level : INT;
    i_Fault : BOOL;
END_VAR
VAR_OUTPUT
    q_Open : BOOL;
END_VAR
VAR
    s_Open : BOOL;
    inst_Valve : FB_Valve;
END_VAR
VAR CONSTANT
    t_Low : INT := 30;
    t_High : INT := 70;
END_VAR
BEGIN
    // Le défaut capteur ferme la vanne avant toute décision de niveau.
    IF #i_Fault THEN
        #s_Open := FALSE;
        #inst_Valve(i_Open := #s_Open);
        #q_Open := FALSE;
        RETURN;
    END_IF;
    // L'état est conservé entre les deux seuils.
    // Les seuils sont nommés dans la section des constantes.
    IF #i_Level <= #t_Low THEN
        #s_Open := TRUE;
    ELSIF #i_Level >= #t_High THEN
        #s_Open := FALSE;
    END_IF;
    // Appliquer la décision puis lire l'état du bloc.
    #inst_Valve(i_Open := #s_Open);
    #q_Open := #inst_Valve.q_Open;
END_FUNCTION_BLOCK
"""


class MockLLM:
    def complete(self, system: str, prompt: str) -> str:
        """Renvoyer un exemple déterministe avec une première omission d'en-tête."""
        import json
        request = json.loads(prompt)
        name = request["specification"]["name"]
        examples = {"FB_MotorStartStop": MOTOR, "FB_TankLevel": TANK}
        if name not in examples:
            raise ValueError("Mode mock : utiliser l'une des deux spécifications d'exemple.")
        code = examples[name]
        if not request["violations"]:
            if name == "FB_MotorStartStop":
                code = code.replace("#q_Run := #inst_Motor.q_Running;", "#q_Run := %Q0.0;")
                code = code.replace("#q_Run := FALSE;", "#q_Run := TRUE;")
            else:
                code = code.replace("#q_Open := #inst_Valve.q_Open;", "#q_Open := #i_Unknown;")
                code = code.replace("#i_Level <= #t_Low", "#i_Level <= 30")
            code = code.removeprefix(HEADER)
        return chr(96) * 3 + "scl\n" + code + chr(96) * 3
