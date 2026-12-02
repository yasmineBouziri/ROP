# M4 — Achats et choix des fournisseurs (PLM)

**Question** : chez quel fournisseur acheter chaque produit, chaque mois, et en quelle quantité ?
**Base de comparaison** : « toujours le moins cher » (chaque produit chez le fournisseur au plus petit prix catalogue).

**Modèle (simple)** : variables $q_{f,p,k,t}$ (kg achetés au palier $k$) et $y_{f,p,k,t}$ binaires (palier utilisé) ;
objectif min coût des achats ; C1 achats + dons ≥ demande ; C2 achats ≤ capacité du fournisseur ;
C3 quantité dans l'intervalle du palier choisi, un seul palier ; C4 dépense du mois ≤ budget du mois.

## Lancer

```bash
python scripts/generer_donnees_m4.py          # après M3 : données + fichiers factices
python -m modules.module_4                    # scénario de base -> outputs/base/module_4/
python -m modules.module_4 --params '{"budget": 0.95}'
python -m pytest tests/test_module_4.py -v
streamlit run ui/pages/4_Achats.py
```

```python
from modules import module_4
entrees = module_4.charger_entrees(racine=".", scenario="base")   # lit outputs/base/module_2/demande.csv, sinon le factice
res = module_4.run(entrees, {"prix_denrees": 1.05})
module_4.sauvegarder_sorties(res, ".", "base")
```

## Entrées (`ENTREES`)

| Nom | Fichier (factice si absent) | Colonnes lues |
|---|---|---|
| demande | outputs/<scenario>/module_2/demande.csv | village_id, produit_id, periode, quantite_kg |
| affectation | outputs/<scenario>/module_1/affectation.csv | village_id, site_principal |
| menus (facultatif) | outputs/<scenario>/module_3/menus.csv | tranche_age, produit_id, kg_par_enfant_jour |
| produits | data/master/produits.csv | produit_id, nom, famille |
| fournisseurs | data/module_4/fournisseurs.csv | fournisseur_id, nom |
| prix | data/module_4/prix.csv | fournisseur_id, produit_id, palier, qmin, prix_unitaire |
| capacites | data/module_4/capacites.csv | fournisseur_id, produit_id, capacite_kg_mois |
| dons | data/module_4/dons.csv | produit_id, periode, quantite_kg |
| budget | data/module_4/budget.csv | periode, budget_dt |

## Paramètres (`params`)

| Clé | Défaut | Effet |
|---|---|---|
| `prix_denrees`, `budget` | 1.0 | coefficients communs des scénarios JSON (prix alimentaires, budget) |
| `coef_prix`, `coef_budget`, `coef_dons` | 1.0 | coefficients propres au module (curseurs IHM) |
| `coef_demande` | 1.0 | seulement si M4 tourne seul : la demande de M2 inclut déjà le scénario |
| `fournisseurs_exclus` | [] | fournisseurs indisponibles |
| `time_limit`, `mip_gap` | 60, 1e-5 | réglages du solveur |

## Sorties (`outputs/<scenario>/module_4/`)

| Fichier | Colonnes | Lu par |
|---|---|---|
| **achats.csv** (contrat) | fournisseur_id, site_id, produit_id, periode, quantite_kg, cout_dt (+ palier, prix_unitaire_dt) | M5 |
| commandes.csv | fournisseur_id, nom, periode, nb_produits, quantite_kg, cout_dt | IHM |
| couverture.csv | produit_id, periode, demande_kg, dons_kg, achats_kg, surplus_kg | M5, IHM |
| budget_suivi.csv | periode, budget_dt, depense_dt, depense_base_dt | IHM |
| achats_base.csv | solution de base | rapport |
| kpi.json | statut, KPI, méta-données | tableau de bord |

`site_id` : chaque achat est réparti entre les sites au prorata de la demande des villages affectés à chaque site
(`affectation.csv` de M1). `surplus_kg` > 0 signale un achat volontairement supérieur au besoin pour obtenir un
palier : c'est à M5 de le stocker.

## Résultat du scénario de base

662 001 DT sur l'année contre 694 132 DT pour la base (−4,6 %, soit 32 131 DT), 66 180 DT de remises, budget utilisé
à 91,6 %. 792 variables dont 276 binaires, 792 contraintes, optimum prouvé en 0,2 s.
Cas infaisable de test : scénario commun `hausse_prix_denrees` (+10 %) — le budget de janvier ne suffit plus.
