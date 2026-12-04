# SOS Resource Manager

## 1. Présentation du projet

**SOS Resource Manager** est une plateforme d'aide à la décision destinée à optimiser la gestion des ressources de **SOS Villages d'Enfants Tunisie** (8 villages/foyers `V01`–`V08`, 5 sites candidats `S01`–`S05`, 12 produits `P01`–`P12` sur un horizon de 12 mois).

Elle couvre toute la chaîne logistique : conception du réseau de dépôts, prévision des besoins, composition des menus, achats fournisseurs, gestion des stocks, allocation équitable, tournées de livraison et planification du personnel et des investissements.

L'organisation logistique retenue repose sur un entrepôt central (`S01`, Ben Arous) et des dépôts régionaux candidats (`S02`–`S05`).

## 2. Technologies utilisées

- **Python** : développement des modèles et de la plateforme.
- **Gurobi (`gurobipy`)** : résolution des modèles d'optimisation (PL, PLM, PLNE).
- **Pandas** : manipulation des données tabulaires.
- **Streamlit** : interface utilisateur web interactive (`app.py`).
- **Plotly** : graphiques interactifs.
- **Folium (`folium`, `streamlit-folium`)** : cartographie du réseau et des tournées.
- **OpenPyXL** : export des résultats au format Excel.
- **Pytest** : suite de tests automatisés.

## 3. Organisation des modules

| Module | Responsabilité | Modèle | Page IHM (`ui/pages/`) | Documentation |
| ------ | -------------- | ------ | ---------------------- | ------------- |
| **M1** | Optimisation du réseau logistique | `modules/module_1.py` | `01_module_01_reseau.py` (« M1 Réseau ») | [README_module_1.md](README_module_1.md) |
| **M2** | Prévision et dimensionnement des besoins | `modules/module_2.py` | `02_module_02_besoins.py` (« M2 Besoins ») | [README_module_2.md](README_module_2.md) |
| **M3** | Optimisation des menus et nutrition | `modules/module_3.py` | `03_module_03_menus.py` (« M3 Menus ») | [README_module_3.md](README_module_3.md) |
| **M4** | Optimisation des achats et fournisseurs | `modules/module_4.py` | `04_module_04_achats.py` (« M4 Achats ») | [README_module_4.md](README_module_4.md) |
| **M5** | Gestion des stocks et taille des lots | `modules/module_5.py` | `05_module_05_stocks.py` (« M5 Stocks ») | [README_module_5.md](README_module_5.md) |
| **M6** | Allocation équitable entre villages | `modules/module_6.py` | `06_module_06_allocation.py` (« M6 Allocation ») | [README_module_6.md](README_module_6.md) |
| **M7** | Optimisation des tournées de distribution | `modules/module_7.py` | `07_module_07_tournees.py` (« M7 Tournées ») | [README_module_7.md](README_module_7.md) |
| **M8** | Planification du personnel et investissements | `modules/module_8.py` | `08_module_08_planning.py` (« M8 Planning ») | [README_module_8.md](README_module_8.md) |

## 4. Organisation des échanges

Les modules échangent leurs résultats sous forme de fichiers CSV dans `outputs/<scenario>/module_X/`.

Flux principal :

`M3 → M2 → M4 → M5 → M6 → M7 → M8`

- **M1** fournit également la configuration du réseau (`reseau.csv`, `affectation.csv`, `flux.csv`) aux modules **M5**, **M6** et **M7**.
- **M7** calcule les coûts réels de transport (`couts_transport.csv`) qui peuvent ré-alimenter **M1**.
- En l'absence d'une sortie amont, chaque module bascule automatiquement sur ses fichiers de secours/test (`data/module_X/`) via `core/io.py`.

## 5. Conventions communes

- Encodage des fichiers CSV : UTF-8.
- Noms de colonnes : `snake_case`, sans accents.
- Identifiants : texte, par exemple `V01`, `S01`, `P01`.
- Coûts : DT.
- Distances : km.
- Quantités : kg.
- Périodes : entiers de 1 à 12.
- Les données de référence communes (`data/master/`) sont en lecture seule et ne doivent pas être modifiées directement par les modules.

## 6. Structure du dépôt (`ROP/`)

- `app.py` : point d'entrée de l'interface Streamlit.
- `assets/ui/` : ressources graphiques (arrière-plan et illustrations, voir [assets/ui/README.md](assets/ui/README.md)).
- `config/settings.py` : chemins communs et constantes du projet.
- `core/` : utilitaires communs (`io.py`, `results.py`, `scenarios.py`, `schemas.py`).
- `data/master/` : données de référence partagées (`villages.csv`, `sites_candidats.csv`, `produits.csv`, `periodes.csv`, `jours_periode.csv`, `distances.csv`).
- `data/module_X/` : données propres à chaque module (et jeux de secours/test).
- `modules/` : modèles d'optimisation `module_1.py` à `module_8.py`.
- `notebooks/` : notebook d'audit et de visualisation pour M8 (`audit_visualisation_module_8.ipynb`).
- `outputs/` : résultats générés par scénario (`outputs/<scenario>/module_X/`) et tableaux comparatifs.
- `scenarios/` : fichiers JSON de scénarios communs et spécifiques aux modules.
- `scripts/` : scripts de génération de données et d'exécution de scénarios (`generer_donnees*.py`, `lancer_m7.py`, `lancer_scenarios_m3_m4.py`, `scenarios_m7.py`).
- `tests/` : tests unitaires, fonctionnels et d'interface (`test_module_1.py` à `test_module_8.py`, `test_ui_module_*.py`).
- `ui/` : interface utilisateur Streamlit (`pages/` pour Accueil, M1–M8 et les 4 pages Outils ; `components/` pour les composants partagés ; `theme.py` et `assets_config.py`).

## 7. Contrat commun des modules

Chaque module expose une fonction :

```python
run(entrees: dict, params: dict) -> dict
```

Elle retourne un dictionnaire standardisé contenant :

- `status` : état de l'exécution (`OPTIMAL`, `INFEASIBLE`, `TIME_LIMIT`, etc.).
- `resultats` : résultats sous forme de DataFrames Pandas.
- `kpi` : liste d'indicateurs de performance (`{nom, valeur, unite, ...}`).
- `graphiques` : données nécessaires aux visualisations.
- `meta` : métadonnées (temps de résolution, valeur de l'objectif, taille du modèle, sources lues, etc.).

## 8. Instructions d'exécution pour reproduire les résultats

Toutes les commandes ci-dessous s'exécutent depuis le dossier `ROP/`.

### 8.1 Installation de l'environnement

```bash
cd ROP
python -m venv .venv

# Activation de l'environnement virtuel :
source .venv/bin/activate          # Linux / macOS
# .venv\Scripts\Activate.ps1       # Windows (PowerShell)

pip install -r requirements.txt
```

> **Note Gurobi** : la taille des instances par défaut est compatible avec la licence d'évaluation/pip de `gurobipy` (M5 utilise une décomposition par site automatique si nécessaire).

### 8.2 Lancer l'interface graphique complète (recommandé)

```bash
streamlit run app.py
```

L'application donne accès à :
- **Accueil** et aux **8 pages modules** (`M1 Réseau` à `M8 Planning`) pour paramétrer, résoudre, visualiser les KPI/graphiques/cartes et exporter les résultats ;
- le menu **Outils** (en haut à droite) : *Gestion des données*, *Historique*, *Bibliothèque de scénarios* et *Rapports & Exports*.

### 8.3 Reproduire la chaîne complète en ligne de commande (scénario `base`)

Pour régénérer tous les résultats du scénario de référence dans `outputs/base/` en respectant l'ordre des dépendances (`M3 → M2 → M1 → M4 → M5 → M6 → M7 → M8`) :

```bash
# 1. (Optionnel) Régénérer les données maîtres et les jeux de données synthétiques (graine fixe)
python scripts/generer_donnees.py
python data/module_2/generer_donnees.py
python scripts/generer_donnees_m3.py
python scripts/generer_donnees_m4.py
python data/module_5/generate_test_data.py
python data/module_6/generer_donne_factices.py

# 2. Exécuter les modules dans l'ordre du flux
python -m modules.module_3                         # écrit outputs/base/module_3/menus.csv
python -m modules.module_2                         # lit M3 -> écrit outputs/base/module_2/demande.csv
python -m modules.module_1 --scenario base         # lit M2 -> écrit outputs/base/module_1/
python -m modules.module_4                         # lit M1, M2, M3 -> écrit outputs/base/module_4/achats.csv
python -m modules.module_5                         # lit M1, M2, M4 -> calcule les KPI et compare les scénarios
python -m modules.module_6                         # lit M1, M2, M5 -> écrit outputs/base/module_6/allocation.csv
python scripts/lancer_m7.py                        # lit M6 -> écrit outputs/base/module_7/
python -c "from core.io import charger_entrees, sauvegarder_sorties; from modules import module_8; e = charger_entrees(module_8.ENTREES, 'base'); r = module_8.run(e, {}); print(r['status']); sauvegarder_sorties(r['resultats'], 8, 'base')"
```

> **Note pour M5** : l'appel `python -m modules.module_5` lance `run()` avec `ecrire=True` par défaut (écrit `outputs/base/module_5/stocks.csv`) puis affiche le tableau comparatif des scénarios.

### 8.4 Reproduire les comparaisons de scénarios

Des scripts et options dédiés permettent de rejouer les benchmarks multi-scénarios :

```bash
python -m modules.module_2 --compare               # compare les scénarios de data/module_2/scenarios_m2.json
python scripts/lancer_scenarios_m3_m4.py           # écrit outputs/comparaison_scenarios_m3.csv et m4.csv
python scripts/scenarios_m7.py                     # écrit outputs/comparaison_scenarios_m7.csv
```

Pour exécuter un scénario particulier sur M1, M2, M3 ou M4 :

```bash
python -m modules.module_1 --scenario budget_reduit
python -m modules.module_2 --scenario hausse_demande
python -m modules.module_3 --scenario m3_normes_renforcees
python -m modules.module_4 --scenario m4_dons_doubles
```

### 8.5 Lancer la suite de tests automatisés

Pour vérifier l'ensemble des modèles, contrats d'échange et pages d'interface :

```bash
python -m pytest tests -v
```

*(108 tests couvrant les modules M1 à M8 et les pages UI).*
