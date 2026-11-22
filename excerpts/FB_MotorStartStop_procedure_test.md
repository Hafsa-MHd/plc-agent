# Procédure de test FB_MotorStartStop

Essais à exécuter en simulation. Renseigner le résultat obtenu après chaque essai.

| N° | Condition initiale | Action | Résultat attendu | Résultat obtenu |
| --- | --- | --- | --- | --- |
| 1 | Moteur arrêté, sans défaut | Impulsion Start | q_Run = TRUE | |
| 2 | Moteur en marche | Stop et Start actifs | q_Run = FALSE | |
| 3 | Moteur en marche | Défaut thermique avec Start actif | q_Run = FALSE | |
| 4 | Défaut actif, Start relâché | Supprimer le défaut | q_Run reste FALSE | |
| 5 | Défaut actif et Start maintenu à TRUE depuis le cycle précédent | Supprimer le défaut sans relâcher Start | q_Run reste FALSE jusqu'à un nouveau front montant | |
