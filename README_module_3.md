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
streamlit run ui/pages/3_Menus.py             # page IHM seule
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
| `coef_prix_produits` | {} | ex. `{"P13": 1.4}` : hausse ciblée |
| `coef_normes` | {} | ex. `{"prot": 1.15}` : minimum relevé de 15 % |
| `denrees_exclues` | [] | denrées indisponibles |
| `periodes` | None | sous-ensemble de mois |
| `time_limit`, `mip_gap` | 60, 0 | réglages du solveur (`mip_gap` sans effet : modèle continu) |

## Sorties (`outputs/<scenario>/module_3/`)

| Fichier | Colonnes | Lu par |
|---|---|---|
| **menus.csv** (contrat) | tranche_age, produit_id, kg_par_enfant_jour | M2, M4 |
| menus_par_periode.csv | tranche_age, produit_id, periode, kg_par_enfant_jour, cout_dt_jour | tableau de bord |
| apports.csv | tranche_age, nutriment, apport, apport_base, min, max, couverture_pct, couverture_base_pct | IHM |
| couts_menus.csv | tranche_age, periode, cout_opt_dt_jour, cout_base_dt_jour | IHM |
| prix_marginaux.csv | tranche_age, nutriment, prix_marginal_dt, mois_contrainte_active | IHM, rapport |
| kpi.json | statut, KPI, méta-données | tableau de bord |

`menus.csv` est le menu **moyen sur l'année** : comme toutes les contraintes sont linéaires et identiques chaque
mois, la moyenne de menus réalisables reste réalisable.

**Tranches d'âge** : `4-6`, `7-12`, `13-18`. M2 doit utiliser exactement ces libellés dans `effectifs.csv`.

## Résultat du scénario de base

2,66 DT par enfant et par jour (contre 4,69 DT pour le menu actuel, soit −43,4 %), 21 normes sur 21 respectées
(le menu actuel en viole 9), 9 denrées, 504 variables, 432 contraintes, résolu en 0,1 s.
Cas infaisable de test : scénario `m3_normes_impossibles_infaisable` (minimum de calcium doublé).
