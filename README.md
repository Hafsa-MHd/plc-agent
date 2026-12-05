# PLC Agent — Génération, audit et correction de code automate Siemens

[![ci](https://github.com/Hafsa-MHd/plc-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Hafsa-MHd/plc-agent/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![Licence](https://img.shields.io/badge/licence-MIT-green)

Outil Python en ligne de commande qui transforme une spécification YAML en bloc fonctionnel SCL Siemens. Il audite ensuite le code selon dix règles de programmation, corrige seul les écarts mécaniques et produit une documentation ainsi qu’une procédure d’essai en simulation.

La génération est **entièrement déterministe** : la même spécification donne toujours le même code. Il n’y a ni service externe, ni clé d’API, ni connexion réseau.

## Problème

Comment produire rapidement un premier bloc d’automate propre, et rendre sa revue traçable, y compris pour du code écrit à la main ?

## Chaîne

```
spécification YAML → génération SCL → audit (10 règles) → corrections automatiques → documentation et essais
```

| Commande | Rôle |
| --- | --- |
| `plc-agent run spec.yaml` | Chaîne complète : génère, audite, corrige, écrit le `.scl`, la documentation, la procédure d’essai et le rapport. |
| `plc-agent generate spec.yaml` | Affiche le bloc SCL généré. |
| `plc-agent audit prog.scl [--specification spec.yaml]` | Liste les écarts. Code retour 1 en cas d’erreur. |
| `plc-agent fix prog.scl [--specification spec.yaml] [--auteur NOM]` | Corrige R03, R05 et R06 sur un programme existant, puis liste ce qui reste à reprendre à la main. |
| `plc-agent doc spec.yaml` | Écrit la documentation et la procédure d’essai. |

Les options `--library` et `--rules` permettent d’utiliser une autre bibliothèque de blocs ou un autre jeu de règles, et donc de lancer l’outil depuis n’importe quel dossier.

## Installation et utilisation

```shell
python -m pip install -e ".[dev]"
plc-agent run specs/motor_startstop.yaml
plc-agent run specs/tank_level.yaml
plc-agent fix exemples/FB_TankLevel_brouillon.scl --specification specs/tank_level.yaml --auteur "Hafsa Mehdaoui"
python -m pytest
```

## Décrire la logique

Les deux exemples suivent le même schéma : une garde de sécurité prioritaire, une mémoire d’état à enclenchement et réinitialisation, puis un bloc de bibliothèque piloté par cette mémoire. La section `logic` le décrit avec des expressions lisibles. Le `#` des symboles SCL est ajouté automatiquement.

```yaml
constants: {t_Low: 30, t_High: 70}
logic:
  memory: s_Open
  set: i_Level <= t_Low          # enclenchement
  reset: i_Level >= t_High       # réinitialisation, prioritaire
  actuator: {block: FB_Valve, instance: inst_Valve, input: i_Open}
  outputs: {q_Open: inst_Valve.q_Open}
```

- `rising(i_Start)` crée la détection de front montant (`t_StartEdge`, `s_StartPrevious`). Elle est évaluée à chaque cycle, avant la garde.
- `interlocks` et `safe_outputs` produisent la garde : mémoire remise à zéro, sorties forcées à leur état sûr, puis `RETURN`.
- Un symbole inconnu dans une expression est refusé. Un seuil écrit en dur (`i_Level <= 30`) est accepté, mais l’audit le signale (R06).

## Bloc généré — moteur (`FB_MotorStartStop`)

Extrait de [`excerpts/FB_MotorStartStop.scl`](excerpts/FB_MotorStartStop.scl) :

```scl
    // Détecter les fronts montants à chaque cycle, même pendant un défaut.
    #t_StartEdge := #i_Start AND NOT #s_StartPrevious;
    #s_StartPrevious := #i_Start;
    // Garde prioritaire : imposer les états sûrs déclarés puis quitter le bloc.
    IF #i_Fault THEN
        #s_Run := FALSE;
        #inst_Motor(i_Enable := #s_Run);
        #q_Run := FALSE;
        RETURN;
    END_IF;
    // La réinitialisation est prioritaire sur l'enclenchement.
    IF #i_Stop THEN
        #s_Run := FALSE;
    ELSIF #t_StartEdge THEN
        #s_Run := TRUE;
    END_IF;
```

Le démarrage est mémorisé sur **front montant**. Si le bouton Start reste maintenu pendant un défaut, la disparition du défaut ne relance pas le moteur : il faut un nouveau front. C’est le scénario n°5 de la [procédure d’essai](excerpts/FB_MotorStartStop_procedure_test.md). Stop l’emporte sur Start lorsque les deux sont actifs.

## Correction d’un programme écrit à la main

Le correcteur ne traite que les écarts qu’il peut résoudre **sans changer le comportement** du bloc :

| Règle | Correction automatique |
| --- | --- |
| R03 | Supprime les variables internes inutilisées (jamais l’interface). |
| R05 | Complète l’en-tête : auteur, date, description, version. |
| R06 | Déplace les littéraux numériques du corps vers `VAR CONSTANT` (`30` → `#t_Const30`). Les nombres dans les commentaires, les chaînes et les adresses ne sont pas touchés. |

Les écarts de sécurité ou de structure (R04, R07, R08…) ne sont jamais corrigés à l’aveugle. Ils figurent dans la section « À corriger manuellement » du rapport.

| Brouillon | Écarts au 1er passage | Corrigés seuls | Restants |
| --- | --- | --- | --- |
| [`FB_TankLevel_brouillon.scl`](exemples/FB_TankLevel_brouillon.scl) | R03, R05, R06, R10 | R03, R05, R06 (R10 levé par l’en-tête) | aucun → [résultat](excerpts/FB_TankLevel_corrige.scl) |
| [`FB_MotorStartStop_brouillon.scl`](exemples/FB_MotorStartStop_brouillon.scl) | R04, R05, R08 | R05 | R04 (`%Q0.0`), R08 (sortie à TRUE en défaut) |

Rapports : [cuve](excerpts/FB_TankLevel_correction_rapport.json), [moteur](excerpts/FB_MotorStartStop_correction_rapport.json).

## Les dix règles

| Id | Gravité | Règle |
| --- | --- | --- |
| R01 | erreur | Préfixes `i_`, `q_`, `s_`/`t_`, `FB_`, `inst_`. |
| R02 | erreur | Toute variable utilisée est déclarée. |
| R03 | avertissement | Toute variable déclarée est utilisée. |
| R04 | erreur | Pas d’adresse absolue (`%I`, `%Q`, `%M`, `%DB`) dans le corps. |
| R05 | avertissement | En-tête avec auteur, date, description et version. |
| R06 | erreur | Valeurs numériques déclarées dans `VAR CONSTANT`. |
| R07 | erreur | Chaque sortie est affectée sur tous les chemins. |
| R08 | erreur | Garde prioritaire du défaut qui impose les états sûrs. |
| R09 | erreur | Uniquement les blocs autorisés de la bibliothèque. |
| R10 | avertissement | Lignes de 100 caractères au plus, une ligne de commentaire sur dix. |

Les règles sont décrites dans [`standards/rules.yaml`](standards/rules.yaml) ; la gravité « erreur » donne un code retour non nul.

## Résultats

| Exemple | Écarts du bloc généré |
| --- | ---: |
| Moteur | 0 |
| Cuve | 0 |

**25 tests** couvrent chaque règle (un cas conforme et un cas fautif), la génération, le correcteur et la ligne de commande. La CI exécute ruff, mypy en mode strict et pytest sous Python 3.11, 3.12 et 3.13, puis rejoue les exemples. Le code SCL reste un **brouillon** à compiler et à tester dans TIA Portal ou sur un simulateur adapté. Le score du rapport indique la part des règles respectées : ce n’est pas une certification.

## Organisation

```
src/plc_agent/
  spec_loader.py    validation des spécifications (Pydantic)
  generator.py      génération SCL déterministe
  auditor.py        dix règles d'audit statique
  fixer.py          corrections automatiques et passages successifs
  doc_generator.py  documentation et procédure d'essai
  report.py         rapports JSON et Markdown
  cli.py            commandes Typer
specs/  library/  standards/  exemples/  excerpts/  tests/
```

Outils : Python · Pydantic · Typer · PyYAML · pytest · ruff · mypy · Siemens SCL

## Limites

- Bibliothèque de blocs fictive : à adapter avant compilation dans TIA Portal.
- Le générateur couvre le schéma garde → mémoire à enclenchement/réinitialisation → bloc piloté. Les séquences à étapes (GRAFCET, `CASE`) ne sont pas encore générées.
- L’audit couvre un sous-ensemble du SCL (déclarations, affectations, IF/ELSIF/ELSE, appels symboliques). Les structures non prises en charge pour le contrôle des chemins sont signalées par R07.
- Sans `interlocks` ni `safe_outputs`, R08 s’appuie sur une heuristique de nommage (`fault`, `estop`, `defaut`…).
- Aucune validation sur équipement réel ; un arrêt d’urgence industriel exige une architecture de sécurité dédiée.

## Licence

MIT — voir [LICENSE](LICENSE).
