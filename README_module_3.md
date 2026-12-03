# M3 — Menus et mélange nutritionnel (PL)

**Question** : quel menu (kg de chaque denrée par enfant et par jour) respecte les normes nutritionnelles de chaque
tranche d'âge au meilleur prix, mois par mois ? **Base de comparaison** : le menu actuel (`menu_actuel.csv`).

**Modèle (minimal)** : variables $x_{a,d,t}$ (kg/enfant/jour) ; objectif min coût ; C1 apport ≥ minimum ;
C2 apport ≤ maximum ; C3 portion ≤ maximum par denrée (0 si la denrée est indisponible).

## Lancer

```bash
python scripts/generer_donnees_m3.py          # (re)crée les données par défaut
python -m modules.module_3                    # scénario de base -> outputs/base/module_3/
python -m modules.module_3 --scenario test --params '{"prix_denrees": 1.2}'
python -m pytest tests/test_module_3.py -v
streamlit run app.py                          # application, puis onglet « M3 Menus »
```

Depuis Python (intégration) :

```python
from modules import module_3
entrees = module_3.charger_entrees(racine=".", scenario="base")          # ou remplacements={"denrees": df}
res = module_3.run(entrees, {"prix_denrees": 1.1, "time_limit": 60})
module_3.sauvegarder_sorties(res, ".", "base")
```

## Entrées (`ENTREES`)

| Nom | Fichier | Colonnes lues |
|---|---|---|
| produits | data/master/produits.csv | produit_id, nom |
| denrees | data/module_3/denrees.csv | produit_id, groupe, prix_kg, kcal_100g, prot_100g, lip_100g, fibres_100g, ca_100g, fe_100g, vitc_100g |
| normes | data/module_3/normes.csv | tranche_age, nutriment, min, max |
| limites_denrees | data/module_3/limites_denrees.csv | tranche_age, produit_id, max_kg_jour |
| saisonnalite | data/module_3/saisonnalite.csv | produit_id, periode, coef_prix, disponible |
| menu_actuel | data/module_3/menu_actuel.csv | tranche_age, produit_id, kg_par_enfant_jour |

## Paramètres (`params`)

| Clé | Défaut | Effet |
|---|---|---|
| `prix_denrees` | 1.0 | coefficient commun des scénarios JSON |
| `coef_prix_denrees` | 1.0 | coefficient propre au module |
| `coef_prix_produits` | {} | ex. `{"P07": 1.4}` : hausse ciblée |
| `coef_normes` | {} | ex. `{"prot": 1.15}` : minimum relevé de 15 % |
| `denrees_exclues` | [] | denrées indisponibles |
| `periodes` | None | sous-ensemble de mois |
| `time_limit`, `mip_gap` | 60, 0 | réglages du solveur (`mip_gap` sans effet : modèle continu) |

## Sortie (`outputs/<scenario>/module_3/`)

| Fichier | Colonnes | Lu par |
|---|---|---|
| **menus.csv** (contrat) | tranche_age, produit_id, kg_par_enfant_jour | M2, M4 |

Les KPI, les données des graphiques et les tableaux de détail (apports, coûts par mois, prix marginaux) sont
retournés par `run()` et affichés dans l'IHM ; ils ne sont pas écrits en fichiers.

`menus.csv` est le menu **moyen sur l'année** : comme toutes les contraintes sont linéaires et identiques chaque
mois, la moyenne de menus réalisables reste réalisable.

**Tranches d'âge** : `0-3`, `4-6`, `7-12`, `13-17`, les mêmes que dans `effectifs.csv` de M2, qui lit `menus.csv`.

**Produits** : M3 utilise les produits alimentaires du fichier maître `data/master/produits.csv` (familles `sec` et
`frais`, P01 à P10). Il ne l'écrit pas (fichier maître en lecture seule).

**Scénarios** : format commun `{"coefficients": {...}, "modules": {"module_3": {...}}, "portee": ...}`. M3 lit le
coefficient commun `prix_denrees` et sa section `modules.module_3` (voir `params_scenario()` dans `module_3.py`).

## Résultat du scénario de base

2,36 DT par enfant et par jour (contre 3,66 DT pour le menu actuel, soit −35,5 %), 28 normes sur 28 respectées
(le menu actuel en viole 12), 8 denrées, 480 variables, 576 contraintes, résolu en 0,1 s.
Cas infaisable de test : scénario `m3_normes_impossibles_infaisable` (minimum de calcium doublé).
