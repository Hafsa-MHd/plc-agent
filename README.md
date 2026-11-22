# PLC Agent — Génération et audit de code automate Siemens

Prototype Python qui transforme une spécification YAML en brouillon de code SCL Siemens. Le pipeline vérifie dix règles de programmation, renvoie les écarts au modèle pour une nouvelle génération et produit une documentation ainsi qu’une procédure d’essai en simulation.

Prototype développé avec assistance IA.

## Problème

Comment accélérer un premier brouillon d’automate tout en rendant sa revue traçable ?

## Chaîne

```
spécification YAML → génération SCL → audit → correction → documentation et essais
```

Entrée : un fichier YAML (entrées/sorties, logique, contraintes).  
Sortie : un brouillon `.scl`, une documentation, une procédure d’essai et un rapport d’écarts.

## Installation et utilisation

```shell
python -m pip install -e ".[dev]"
plc-agent run specs/motor_startstop.yaml
plc-agent run specs/tank_level.yaml
python -m pytest
```

Le mode par défaut est hors ligne (MockLLM). Pour un backend Anthropic optionnel : `pip install -e ".[anthropic]"`, copier `.env.example` vers `.env`, renseigner la clé, puis `plc-agent run … --backend anthropic`.

## Avant / après — moteur (`FB_MotorStartStop`)

Extraits issus des fichiers générés (pas de code inventé).

**Avant** — adresse absolue et commande laissée à TRUE en défaut :

```scl
    IF #i_Fault OR #i_Stop THEN
        #s_Run := FALSE;
        #inst_Motor(i_Enable := #s_Run);
        #q_Run := TRUE;
        RETURN;
    END_IF;
    // ...
    #q_Run := %Q0.0;
```

**Après** — commande forcée à FALSE, sortie lue sur le bloc (plus d’adresse `%Q0.0`) :

```scl
    IF #i_Fault OR #i_Stop THEN
        #s_Run := FALSE;
        #inst_Motor(i_Enable := #s_Run);
        #q_Run := FALSE;
        RETURN;
    END_IF;
    // ...
    #q_Run := #inst_Motor.q_Running;
```

Le démarrage est mémorisé sur **front montant** (`t_StartEdge := i_Start AND NOT s_StartPrevious`). Si le bouton Start reste maintenu pendant un défaut, la disparition du défaut ne relance pas le moteur : il faut un nouveau front (relâcher puis réappuyer). C’est le scénario n°5 de la procédure d’essai.

## Deuxième cas — cuve (`FB_TankLevel`)

Régulation à deux seuils avec hystérésis : ouverture en bas (`t_Low = 30`), fermeture en haut (`t_High = 70`), état conservé entre les deux. Un défaut capteur ferme la vanne avant toute décision de niveau.

Cas d’essai concret (procédure générée) :

| Condition initiale | Action | Résultat attendu |
| --- | --- | --- |
| Vanne ouverte, sans défaut | Niveau = 70 | `q_Open = FALSE` |

## Résultats d’exécution (MockLLM)

Exécution hors ligne avec un MockLLM déterministe : premiers brouillons volontairement fautifs, puis correction. Ces résultats testent la logique d’audit, pas un modèle de langage réel.

| Exemple | Diagnostics 1er passage | Diagnostics 2e passage |
| --- | ---: | ---: |
| Moteur | 4 (R02, R04, R05, R08) | 0 |
| Cuve | 4 (R02, R03, R05, R06) | 0 |

Les diagnostics peuvent se recouper d’un exemple à l’autre. Les **16 tests Python** passent. Le code SCL reste un **brouillon** à compiler et à tester dans TIA Portal ou sur un environnement de simulation adapté. Le score interne du rapport n’est pas présenté ici comme un taux de fiabilité, un gain de temps ou une certification.

## Outils

Python · Pydantic · Typer · PyYAML · pytest · Siemens SCL  

Backend Anthropic disponible en option (non présenté comme testé ici).

## Extraits

Fichiers sources des citations (générés, non inventés) :

- [`excerpts/FB_MotorStartStop_brouillon_initial.scl`](excerpts/FB_MotorStartStop_brouillon_initial.scl)
- [`excerpts/FB_MotorStartStop.scl`](excerpts/FB_MotorStartStop.scl)
- [`excerpts/FB_MotorStartStop_rapport.json`](excerpts/FB_MotorStartStop_rapport.json)
- [`excerpts/FB_TankLevel_rapport.json`](excerpts/FB_TankLevel_rapport.json)
- [`excerpts/FB_MotorStartStop_procedure_test.md`](excerpts/FB_MotorStartStop_procedure_test.md)
- [`excerpts/FB_TankLevel_procedure_test.md`](excerpts/FB_TankLevel_procedure_test.md)

## Limites

- Bibliothèque de blocs fictive : à adapter avant compilation TIA Portal.
- L’audit couvre un sous-ensemble SCL (déclarations, affectations, IF/ELSIF/ELSE, appels symboliques). Les structures non prises en charge pour le contrôle de chemins sont signalées par R07.
- Les champs YAML facultatifs `interlocks` et `safe_outputs` indiquent les signaux à vérifier avec R08 ; sans eux, R08 s’appuie sur une heuristique de nommage.
- Aucune validation sur équipement réel ; un arrêt d’urgence industriel exige une architecture de sécurité dédiée.
- Les artefacts restent des brouillons : compilation et essais dans TIA Portal ou un simulateur adapté sont à faire séparément.
