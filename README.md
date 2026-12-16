# Sondages présidentielle 2027

Site statique qui affiche la **moyenne des sondages** de l'élection présidentielle française de 2027, configuration par configuration (une configuration = les sondages qui testent exactement les mêmes candidats).

## Règles d'affichage

- Sondages dont le terrain s'est terminé dans les **30 derniers jours** (la fenêtre glisse chaque jour dans la page).
- Seules les configurations testées par **au moins 2 sondages** sont gardées.
- Moyenne arithmétique simple. Au 1er tour : les 6 premiers et les ex æquo du 6e rang, 10 candidats au plus.
- Neutralité : classement par score uniquement, couleurs usuelles des partis.
- **Réserve électorale** : aucun sondage n'est publié du vendredi 0 h au dimanche 20 h (heure de Paris) de chaque tour, dates dans `data/scrutin.json`.

## Mise à jour automatique

Le workflow `.github/workflows/mise-a-jour.yml` tourne chaque heure :

1. `build/build.py` télécharge les sondages de [Mieux Voter](https://github.com/MieuxVoter/presidentielle2027) (MIT) et de [Sondax](https://sondax.fr/donnees) (CC BY-SA 4.0, d'après Wikipédia), ajoute `data/sondages_saisis.csv` (saisie manuelle), supprime les doublons et calcule `data/configurations.json` ;
2. il régénère `index.html` à partir de `build/template.html` ;
3. s'il y a du nouveau, il enregistre les fichiers et republie le site sur GitHub Pages.

Pour forcer une mise à jour : onglet **Actions** › « Mise à jour des sondages » › **Run workflow**.

## Corriger ou ajouter des données

- Un sondage manquant : ajouter ses lignes dans `data/sondages_saisis.csv` (une ligne par candidat).
- Le parti d'un candidat : `data/candidats.json`.
- Les dates des tours : `data/scrutin.json`.

## Licence

Les moyennes publiées dérivent en partie de données Sondax/Wikipédia et sont donc partagées sous licence [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/deed.fr). Photos : Wikimedia Commons, licences libres.
