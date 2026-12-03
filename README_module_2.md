# Module 2 — Prévision et dimensionnement des besoins

Fichier : `modules/module_2.py` · Page : `ui/pages/02_module_02_besoins.py` · Tests : `tests/test_module_2.py`, `tests/test_ui_module_2.py` · Données : `data/module_2/`

## 1. Question métier

Quelle quantité de chaque produit (kg) chaque village SOS consommera-t-il chaque mois ? La prévision doit tenir compte :

- des effectifs par tranche d'âge ;
- des menus ;
- des besoins non alimentaires ;
- de la saisonnalité (Ramadan, été, rentrée), estimée sur l'historique de consommation.

C'est la donnée d'entrée de toute la chaîne : `demande.csv` est lu par M4 (achats), M5 (stocks) et M6 (allocation).

## 2. Type de modèle : PL (programme linéaire)

Les facteurs saisonniers sont calibrés par une **régression quantile**, c'est-à-dire en minimisant une perte asymétrique où sous-estimer coûte plus cher que surestimer. Cette régression s'écrit exactement comme un programme linéaire grâce aux variables d'écart positives `u` et `o`. Le modèle n'a aucune variable entière. Gurobi le résout en moins d'une seconde, et la solution est optimale de façon garantie (pas d'heuristique).

## 3. Modèle mathématique

### Ensembles
- `V` : villages ; `A` : tranches d'âge ; `P` : produits ; `T = {1..12}` : mois.
- `G` : familles de produits (`sec`, `frais`, `non_alim`) ; `g(p)` : famille du produit `p`.
- `Y` : années d'historique utilisées pour la calibration (la dernière est réservée au test).

### Paramètres
| Symbole | Signification | Unité | Source |
|---|---|---|---|
| `n[v,a]` | nombre d'enfants | – | `effectifs.csv` |
| `m[a,p]` | ration alimentaire | kg/enfant/jour | `menus.csv` (M3) |
| `q[a,p]`, `k[a,p]` | norme non alimentaire, poids d'une unité | unités/enfant/mois, kg/unité | `norme_non_alim.csv` |
| `j[t]` | jours du mois | jours | `jours_periode.csv` |
| `π[g,t]` | profil saisonnier a priori (moyenne 1) | – | `facteurs_saisonniers.csv`, sinon `periodes.csv` |
| `h[v,p,t,y]` | consommation observée | kg | `historique_consommation.csv` |
| `τ` | quantile visé (> 0,5 : prudent) | – | paramètre `tau` |
| `λ` | poids du rappel vers le prior | – | paramètre `lambda_prior` |

**Besoin théorique** (sans saison) :
`base[v,p,t] = Σ_a n[v,a] · ( m[a,p] · j[t] + q[a,p] · k[a,p] )`

**Intensité du village** (calculée en pandas, bornée à [0,5 ; 2]) :
`c[v] = Σ h[v,·,·,y] / Σ base[v,·,·] · π[g,·]`, sur les années de calibration.

**Agrégats par famille :**
- `B[g,t] = Σ_{v, p∈g} base[v,p,t] · c[v]`
- `H[g,y,t] = Σ_{v, p∈g} h[v,p,t,y]`

### Variables
- `f[g,t] ∈ [f_min, f_max]` : facteur saisonnier calibré.
- `u[g,t,y] ≥ 0` : sous-estimation (observé > ajusté) ; `o[g,t,y] ≥ 0` : surestimation.
- `dp[g,t] ≥ 0`, `dm[g,t] ≥ 0` : écart positif et négatif au prior.

### Objectif
`min Σ_{g,t,y} ( τ · u[g,t,y] + (1 − τ) · o[g,t,y] ) + λ · Σ_{g,t} B[g,t] · ( dp[g,t] + dm[g,t] )`

### Contraintes
1. **Ajustement** (pour chaque `(g,t,y)` présent dans l'historique) : `B[g,t] · f[g,t] + u[g,t,y] − o[g,t,y] = H[g,y,t]`
2. **Normalisation** : `Σ_t f[g,t] = |T|`, c'est-à-dire des facteurs de moyenne 1 pour chaque famille.
3. **Écart au prior** : `f[g,t] − π[g,t] = dp[g,t] − dm[g,t]`
4. **Lissage** (si `delta_max` est fixé) : `|f[g,t] − f[g,t−1]| ≤ delta_max`
5. **Bornes** : `f_min ≤ f[g,t] ≤ f_max`

Les triplets `(g,y,t)` absents de l'historique sont ignorés ; ils ne sont pas traités comme une consommation nulle.

### Demande livrée (sortie)
`demande[v,p,t] = base[v,p,t] · c[v] · f[g(p),t] · (1 + marge_securite) · (1 + taux_croissance_effectifs) · coef_demande`

## 4. Solution de base et évaluation

- **Base** : moyenne mensuelle du besoin théorique, sans saisonnalité, sans intensité par village et sans marge.
- **Évaluation hors échantillon** : la dernière année d'historique n'est pas utilisée pour calibrer (`holdout`). Le modèle et la base y sont comparés avec deux indicateurs :
  - **WAPE** = Σ |observé − prévu| / Σ observé ;
  - **sous-estimation** = Σ max(observé − prévu, 0) / Σ observé, c'est-à-dire la part des besoins qui n'auraient pas été couverts.

## 5. Entrées

Pour chaque entrée, la source réelle est lue en priorité. Le fichier de test (`source_test`) ne sert que si elle n'existe pas encore.

| Nom | Source | Colonnes | Obligatoire |
|---|---|---|---|
| menus | `outputs/<scenario>/module_3/menus.csv` (test : `data/module_2/menus_test.csv`) | tranche_age, produit_id, kg_par_enfant_jour | oui |
| effectifs | `data/module_2/effectifs.csv` | village_id, tranche_age, nb_enfants | oui |
| norme_non_alim | `data/module_2/norme_non_alim.csv` | produit_id, tranche_age, qte_par_enfant_mois (+ kg_par_unite) | oui |
| produits | `data/master/produits.csv` | produit_id, famille | oui |
| periodes | `data/master/periodes.csv` | periode (+ facteur_saisonnier) | oui |
| villages | `data/master/villages.csv` | village_id | non (vérifie les identifiants) |
| jours | `data/master/jours_periode.csv` | periode, jours | non (30 jours par défaut) |
| facteurs_saisonniers | `data/module_2/facteurs_saisonniers.csv` | periode, famille, facteur | non |
| historique | `data/module_2/historique_consommation.csv` | annee, village_id, produit_id, periode, quantite_kg | non (sans historique : facteurs du prior, pas de PL) |

## 6. Sorties

- `outputs/<scenario>/module_2/demande.csv` — **contrat d'échange** : `village_id, produit_id, periode, quantite_kg` (kg).
- `outputs/<scenario>/module_2/complements/` contient :
  - `facteurs_saisonniers.csv` (calibrés et prior) ;
  - `intensite_village.csv` ;
  - `comparaison_base.csv` ;
  - `kpi.csv`.

`run()` renvoie `{"status", "resultats", "kpi", "graphiques", "meta"}`.

- **KPI** :
  - demande annuelle ;
  - pic mensuel ;
  - ratio pic / moyenne ;
  - nombre de lignes ;
  - WAPE et sous-estimation, pour le modèle et pour la base.
- **Graphiques** :
  - demande mensuelle (modèle et base) ;
  - facteurs saisonniers ;
  - demande par village ;
  - demande par famille ;
  - erreur du modèle et de la base.

Si le PL est infaisable (par exemple `f_max` trop petit pour une moyenne de 1), le statut vaut `INFEASIBLE` et les résultats sont vides. Une entrée invalide (colonne manquante, identifiant inconnu, valeur négative, période hors 1–12) lève une `ValueError` avec un message explicite.

## 7. Paramètres

| Clé | Défaut | Rôle |
|---|---|---|
| coef_demande | 1.0 | multiplicateur global (clé de scénario partagée `demande`) |
| taux_croissance_effectifs | 0.0 | +10 % d'enfants = 0.10 |
| marge_securite | 0.05 | marge ajoutée à la demande livrée |
| utiliser_historique | True | False : facteurs du prior, sans PL |
| holdout | True | réserve la dernière année pour l'évaluation |
| calibrer_intensite_village | True | calcule `c[v]` sur l'historique |
| tau | 0.6 | quantile visé (0,5 = médiane ; > 0,5 = prudent) |
| lambda_prior | 0.5 | rappel vers le profil a priori |
| f_min, f_max | 0, 6 | bornes des facteurs |
| delta_max | None | variation maximale d'un mois à l'autre |
| jours_defaut | 30 | si `jours_periode.csv` est absent |
| time_limit, mip_gap | 60, 1e-4 | `mip_gap` sans effet (PL) |

## 8. Exécution

```bash
# (re)générer les données de test (graine 42)
python data/module_2/generer_donnees.py

# scénario de base : écrit outputs/base/module_2/
python -m modules.module_2

# un scénario partagé de scenarios/ (format commun ou à plat)
python -m modules.module_2 --scenario hausse_demande

# comparaison des scénarios de data/module_2/scenarios_m2.json
python -m modules.module_2 --compare

# tests
python -m pytest tests/test_module_2.py tests/test_ui_module_2.py -v

# interface
python -m streamlit run app.py
```

## 9. Scénarios et résultats (données de test, graine 42)

| Scénario | Demande annuelle (kg) | Pic mensuel (kg) | WAPE modèle / base | Sous-estimation modèle / base |
|---|---|---|---|---|
| référence | 250 696 | 23 940 | 6,45 % / 12,12 % | 2,49 % / 8,18 % |
| baisse_demande_20 | 200 556 | 19 152 | 6,45 % / 12,12 % | 2,49 % / 8,18 % |
| croissance_effectifs_10 | 275 765 | 26 334 | 6,45 % / 12,12 % | 2,49 % / 8,18 % |
| prudence_elevee (τ = 0,8, marge 10 %) | 262 689 | 25 080 | 8,22 % / 12,12 % | **0,95 %** / 8,18 % |
| sans_historique | 248 403 | 22 688 | — | — |
| saison_lissee (δ ≤ 0,3) | 250 696 | 23 940 | 6,49 % / 12,12 % | 2,51 % / 8,18 % |

Sur l'année 2025, que le modèle n'a pas vue, il divise l'erreur par deux par rapport à la base et réduit la sous-estimation d'un facteur 3. La prudence (τ = 0,8) diminue encore les besoins non couverts, au prix d'un léger surstock.

Le dossier `scenarios/` peut aussi contenir des scénarios communs. M2 en lit `coefficients.demande` et le bloc `modules.module_2`. Le bouton « Enregistrer comme scénario » de la page écrit `scenarios/m2_<nom>.json` au format commun.

## 10. Données de test

`data/module_2/generer_donnees.py` (graine 42) génère des données cohérentes avec les données maîtres de l'équipe :

- les villages V01–V08 de `data/master/villages.csv` ;
- les 12 produits et les familles `sec`, `frais` et `non_alim` de `data/master/produits.csv`.

Il produit :

- les menus de test et les normes non alimentaires, par règles par mot-clé (à remplacer par la sortie de M3) ;
- les effectifs, limités aux villages maîtres ;
- le profil saisonnier a priori par famille ;
- un historique 2023–2025 = besoin théorique × intensité du village (0,85 à 1,15) × vrai profil saisonnier × tendance annuelle × bruit N(1 ; 0,08).

Le vrai profil saisonnier est volontairement différent du prior. Le PL doit le retrouver à partir de l'historique.

## 11. Limites

- **Saisonnalité par famille** : les facteurs sont estimés par famille (`sec`, `frais`, `non_alim`), pas par produit. Deux produits d'une même famille ont le même profil.
- **Intensité constante** : l'intensité d'un village est la même toute l'année et pour tous les produits.
- **Tendance non modélisée** : la tendance d'une année sur l'autre n'est pas estimée. La marge de sécurité et τ > 0,5 compensent une légère croissance.
- **Historique synthétique** : il est généré. Les chiffres de la section 9 illustrent la méthode ; ils ne mesurent pas la précision réelle.
- **Menus de test** : tant que M3 n'a pas produit `menus.csv`, les menus de test sont utilisés et le statut affiche « données fictives ».
