# Module M7 — Tournées de véhicules (VRP)

Organise les livraisons de l'entrepôt central vers les villages au moindre coût, en respectant
les capacités des camions, les fenêtres horaires et l'heure limite de retour.
Type : programmation linéaire en nombres entiers (variables binaires de routage ; deux familles
de variables continues pour le temps et l'ordre de visite). Solveur : Gurobi (`gurobipy`).

## Ce que le module lit (`ENTREES`)

| Entrée | Fichier | Colonnes utilisées | Producteur |
|---|---|---|---|
| allocation | `outputs/<scenario>/module_6/allocation.csv` (secours : `data/module_7/allocation_secours.csv`) | site_id, village_id, periode, quantite_kg | M6 |
| distances | `data/master/distances.csv` | origine, destination, km, minutes | fichier maître |
| villages | `data/master/villages.csv` | village_id, nom, lat, lon | fichier maître |
| vehicules | `data/module_7/vehicules.csv` | vehicule_id, site_id, capacite_kg, cout_km, cout_fixe_dt | M7 |
| fenetres | `data/module_7/fenetres.csv` | village_id, debut_h, fin_h, duree_service_min | M7 |
| parametres | `data/module_7/parametres.csv` | parametre, valeur (depart_depot_h, retour_max_h) | M7 |

## Ce que le module produit (`outputs/<scenario>/module_7/`)

- `tournees.csv` (contrat) : tournee_id, vehicule_id, site_id, ordre, village_id, heure_arrivee, heure_depart, quantite_kg
- `couts_transport.csv` (contrat) : site_id, periode, distance_totale_km, duree_totale_h, cout_total_dt
- `resume_tournees.csv` : une ligne par tournée (charge, taux de remplissage, retour, vérifications)
- `comparaison_base.csv` : coût mensuel optimisé et coût de la solution de base

Heures en heures décimales (8.5 = 8h30). `run(entrees, params)` retourne
`status`, `resultats`, `kpi`, `graphiques`, `meta` (format du Cadrage).
Paramètres : `time_limit` (60 s), `mip_gap` (0.01), `periodes`, `site`, `avec_temps` (True).

## Lancer

```bash
pip install -r requirements.txt            # gurobipy, pandas, streamlit, etc.
python scripts/lancer_m7.py                # scénario base, 12 périodes, écrit les CSV
python scripts/scenarios_m7.py             # 4 scénarios + tableau comparatif
python -m pytest tests/test_module_7.py -v # tests (cas à la main, infaisable, contrat)
streamlit run app.py                       # application, puis onglet « M7 Tournées »
```
Toujours depuis la racine `ROP/`.

## Modèle mathématique (une période, un dépôt)

**Ensembles** : V villages, N = {dépôt} ∪ V, K véhicules.
**Paramètres** : d_i demande (kg, somme des produits), Q_k capacité, c_ij distance (km),
τ_ij durée (h), u_k coût au km, F_k coût fixe, s_i durée de service (h), [a_i, b_i] fenêtre
d'arrivée, h_0 départ du dépôt (7h), h_max retour limite (19h).
**Variables** : x_ijk ∈ {0,1} (k va de i à j) ; y_k ∈ {0,1} (k utilisé) ;
r_ik ≥ 0 rang de visite ; t_ik ∈ [a_i, b_i] heure d'arrivée.
**Objectif** : min Σ_k F_k y_k + Σ_k Σ_(i,j) u_k c_ij x_ijk

| N° | Contrainte |
|---|---|
| C1 | Chaque village est visité exactement une fois |
| C2 | Un camion qui arrive dans un village en repart |
| C3 | Un camion part du dépôt une seule fois, et seulement s'il est utilisé |
| C4 | Charge livrée par un camion ≤ capacité (si utilisé) |
| C5 | Pas de sous-tours (variables de rang, formulation MTZ) |
| C6 | Enchaînement des heures : t_jk ≥ t_ik + s_i + τ_ij si k va de i à j (et depuis le dépôt à h_0) |
| C7 | Retour au dépôt avant h_max |
| C8 | Arrivée dans la fenêtre [a_i, b_i] (bornes de t_ik) |

## Hypothèses

- Un village est livré en une seule fois, par un seul camion (pas de livraison fractionnée).
- La demande d'un village est la somme de ses produits (M7 raisonne en kg).
- Un camion qui arrive avant l'ouverture attend ; la fenêtre porte sur l'heure d'**arrivée**.
- Une tournée par camion et par période ; un seul dépôt (`S01`) ; vitesse moyenne 60 km/h.
- Le coût des scénarios « transport » multiplie le coût au km, pas le coût fixe.
- **Données synthétiques** (graine 42, `generer_donnees.py`) : villages réels pour 4 sites,
  5 villages fictifs ; distances à vol d'oiseau × 1,3 ; allocation factice de M6.
  À remplacer par les vrais fichiers à l'intégration, sans modifier le code.

## Solution de base et résultats (données synthétiques)

Base : un camion par village (le moins cher pouvant porter la demande), sans limite de flotte
ni de temps — une borne de comparaison, pas un plan réalisable avec 4 camions.

| Scénario | Mois résolus | Coût mensuel moyen | vs base | Économie vs solution de base |
|---|---|---|---|---|
| base | 12/12 | 1 610 DT | — | 22,9 % |
| hausse_cout_transport (×1,3) | 12/12 | 2 055 DT | +27,6 % | 22,8 % |
| baisse_demande (×0,7) | 12/12 | 1 420 DT | −11,8 % | 32,0 % |
| panne_vehicule (VEH03 indisponible) | 11/12 (mois 9 infaisable) | 1 695 DT | +6,2 % (mêmes 11 mois) | 18,9 % |

Sans les contraintes de temps, 8 tournées sur 41 rentraient après 19h (coût annuel 18 778 DT) ;
avec elles, 0 sur 43 (19 324 DT, +2,9 %).

## Limites

Résolution mois par mois (pas de lien entre périodes) ; un seul dépôt ; durées de trajet
estimées ; pas de pauses ni de coûts horaires de main-d'œuvre (ils relèvent de M8) ;
résolution séquentielle avec les autres modules (le retour des coûts vers M1 se fait via
`couts_transport.csv`).
