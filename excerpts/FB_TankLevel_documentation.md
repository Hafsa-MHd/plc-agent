# FB_TankLevel

Auteur : Hafsa Mehdaoui — version 1.1

## Objectif

Commander une vanne de remplissage avec hystérésis.

## Entrées et sorties

| Sens | Symbole | Type | Adresse symbolique |
| --- | --- | --- | --- |
| Entrée | i_Level | INT | TankLevel |
| Entrée | i_Fault | BOOL | LevelSensorFault |
| Sortie | q_Open | BOOL | InletValve |

## Logique spécifiée

- Ouvrir à 30 ou moins et fermer à 70 ou plus. Mémoriser l'état entre les seuils.

## Contraintes

- En cas de défaut capteur, fermer la vanne et réinitialiser la mémoire.

## Blocs demandés

- FB_Valve — Modèle fictif de commande de vanne.

## Règles appliquées

- R01 — Préfixes i_, q_, s_/t_, FB_ et inst_.
- R02 — Déclarer les variables utilisées.
- R03 — Utiliser les variables déclarées.
- R04 — Utiliser des symboles sans adresses absolues.
- R05 — Indiquer auteur, date, description et version dans le commentaire initial.
- R06 — Déclarer les valeurs numériques dans VAR CONSTANT.
- R07 — Affecter chaque sortie sur tous les chemins.
- R08 — Donner la priorité au défaut ou à l’arrêt d’urgence.
- R09 — Se limiter aux blocs autorisés de la bibliothèque.
- R10 — Limiter les lignes à 100 caractères et commenter au moins une ligne sur dix.
