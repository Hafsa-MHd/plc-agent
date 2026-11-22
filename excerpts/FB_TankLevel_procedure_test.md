# Procédure de test FB_TankLevel

Essais à exécuter en simulation. Renseigner le résultat obtenu après chaque essai.

| N° | Condition initiale | Action | Résultat attendu | Résultat obtenu |
| --- | --- | --- | --- | --- |
| 1 | Vanne fermée, sans défaut | Niveau = 30 | q_Open = TRUE | |
| 2 | Vanne ouverte, sans défaut | Niveau = 50 | q_Open reste TRUE | |
| 3 | Vanne ouverte, sans défaut | Niveau = 70 | q_Open = FALSE | |
| 4 | Vanne ouverte | Activer le défaut pour un niveau à 30 | q_Open = FALSE | |
