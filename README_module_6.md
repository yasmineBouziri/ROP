# Module M6 — Allocation équitable entre villages


## 1. Problème et objectif

Quand le stock disponible dans les sites ne suffit pas à satisfaire la demande de tous les villages, il faut décider **combien envoyer de chaque produit, de chaque site vers chaque village, pour chaque période**.

Le module répartit le stock de façon **équitable** (le village le moins bien servi est favorisé), en donnant la **priorité aux produits essentiels**, puis au **moindre coût d'acheminement**.

**Solution de base de comparaison :** répartition proportionnelle (chaque village d'un site reçoit la même fraction de sa demande).

## 2. Données

### Entrées (déclarées dans `ENTREES`)

| Entrée | Fichier lu (dans l'ordre de priorité) | Producteur | Colonnes lues |
|---|---|---|---|
| `demande` | `outputs/<scénario>/module_2/demande.csv` → `outputs/base/module_2/…` → `data/module_6/factices/demande.csv` | M2 | `village_id, produit_id, periode, quantite_kg` |
| `stocks` | `outputs/<scénario>/module_5/stocks.csv` → `outputs/base/module_5/…` → `data/module_6/factices/stocks.csv` | M5 | `site_id, produit_id, periode, stock_debut_kg, entree_kg` |
| `reseau` | `outputs/<scénario>/module_1/reseau.csv` → `outputs/base/module_1/…` → `data/module_6/factices/reseau.csv` | M1 | `site_id, periode, ouvert` |
| `affectation` | `outputs/<scénario>/module_1/affectation.csv` → `outputs/base/module_1/…` → `data/module_6/factices/affectation.csv` | M1 | `village_id, site_principal, site_secours` |
| `priorites` | `data/module_6/priorites.csv` | M6 | `produit_id, poids` |
| `couts` | `data/module_6/couts_acheminement.csv` | M6 | `site_id, village_id, cout_kg` |

**Repli :** tant qu'un module amont n'a pas encore écrit sa sortie, M6 lit le fichier factice de
`data/module_6/factices/` (mêmes colonnes, mêmes identifiants S01–S05, V01–V08, P01–P12).
`diagnostic_entrees()` indique pour chaque entrée son état (`ok` ou `secours`) ; la page l'affiche
dans le bloc « Dépendances » (orange = fichier factice). Les fichiers propres à M6 sont dans
`data/module_6/`. Les autres modules ne sont jamais modifiés.

### Sortie

| Fichier          | Colonnes                                                | Lu par |
| `outputs/<scénario>/module_6/allocation.csv` | `site_id, village_id, produit_id, periode, quantite_kg` | M7 |

### Paramètres modifiables par l'utilisateur

| Paramètre               | Rôle                                         | Valeur par défaut |
| `gamma`                 | poids du terme « usage du stock »            | 0.01 |
| `epsilon`               | poids du terme « coût d'acheminement »       | 0.0001 |
| `z_min`                 | satisfaction minimale imposée (optionnel)    | aucune |
| `facteur_demande`       | coefficient appliqué à la demande (scénario) | 1.0 |
| `facteur_stock`         | coefficient appliqué au stock (scénario)     | 1.0 |
| `sites_fermes`          | sites en panne (scénario)                    | aucun |
| `time_limit`, `mip_gap` | paramètres du solveur                        | 60 s, — |

## 3. Modèle mathématique

### 3.1 Ensembles

| Symbole | Signification | Taille de test |
|---|---|---|
| S, indice s | sites (dépôts) | 5 |
| V, indice v | villages | 8 |
| P, indice p | produits | 12 |
| T, indice t | périodes (mois 1 à 12) | 12 |
| A ⊆ S × V | arcs autorisés : s est le site principal ou de secours de v | ≈ 16 |

### 3.2 Paramètres

| Symbole  | Signification                                             | Unité | Source |
| D[v,p,t] | demande du village v pour le produit p en période t       | kg    | `demande.csv` (`quantite_kg`) |
| St[s,p,t]| stock disponible au site s = `stock_debut_kg + entree_kg` | kg    | `stocks.csv` |
| o[s,t]   | 1 si le site s est ouvert en t, 0 sinon                   | —     | `reseau.csv` (`ouvert`) |
| c[s,v]   | coût d'acheminement du site s au village v                | DT/kg | `couts_acheminement.csv` |
| w[p]     | poids de priorité du produit p                            | —     | `priorites.csv` |
| γ, ε     | poids des objectifs secondaires, avec 0 < ε ≪ γ ≪ 1      | —     | utilisateur |
| Q[s,t]   | limite de transport sortant du site s (optionnel)         | kg    | M7 |
| z_min    | satisfaction minimale imposée (optionnel)                 | —     | utilisateur |

> **Hypothèse à confirmer avec M5 :** le stock disponible est `stock_debut_kg + entree_kg`. La colonne `sortie_kg` n'est pas utilisée, car la sortie est la décision que prend M6.

### 3.3 Variables de décision (toutes continues)

- `x[s,v,p,t] ≥ 0` : quantité du produit p envoyée du site s au village v en période t (kg), pour (s,v) ∈ A.
- `z[p,t] ≥ 0` : taux de satisfaction minimal garanti à **tous** les villages pour le produit p en période t (sans unité).

### 3.4 Fonction objectif

```
max   Σ_{p,t} w[p] · z[p,t]                              (1) équité max-min pondérée
    + γ · Σ_{v,p,t} w[p] · ( Σ_s x[s,v,p,t] ) / D[v,p,t]  (2) usage du stock
    − ε · Σ_{s,v,p,t} c[s,v] · x[s,v,p,t]                (3) coût d'acheminement
```

- **(1)** relève le taux de satisfaction du village le moins bien servi, surtout pour les produits prioritaires.
- **(2)** évite de laisser du stock inutilisé : sans lui, le max-min seul pourrait ne pas distribuer le surplus.
- **(3)** choisit les routes les moins chères à satisfaction égale.
- Comme 1 ≫ γ ≫ ε, les trois critères sont traités dans cet ordre de priorité (optimisation lexicographique approchée).
- Les termes (2) et (3) restent linéaires, car D et c sont des paramètres.

### 3.5 Contraintes

```
(C1)  Σ_v x[s,v,p,t] ≤ o[s,t] · St[s,p,t]        ∀ s ∈ S, p ∈ P, t ∈ T
(C2)  Σ_s x[s,v,p,t] ≤ D[v,p,t]                  ∀ v ∈ V, p ∈ P, t ∈ T
(C3)  Σ_s x[s,v,p,t] ≥ z[p,t] · D[v,p,t]         ∀ v ∈ V, p ∈ P, t ∈ T
(C4)  z[p,t] ≤ 1                                 ∀ p ∈ P, t ∈ T
```

| N° | Rôle 
| C1 | **Stock** : un site ne distribue pas plus que son stock, et rien s'il est fermé ou en panne. |
| C2 | **Demande** : un village ne reçoit pas plus que sa demande. |
| C3 | **Équité (max-min)** : chaque village reçoit au moins la fraction z de sa demande. |
| C4 | Le taux de satisfaction ne dépasse pas 100 %. |

**Contraintes de signe :**

```
x[s,v,p,t] ≥ 0   ∀ (s,v) ∈ A, p ∈ P, t ∈ T
z[p,t]     ≥ 0   ∀ p ∈ P, t ∈ T
```

**Contraintes optionnelles :**

```
(C5)  Σ_{v,p} x[s,v,p,t] ≤ Q[s,t]     ∀ s ∈ S, t ∈ T   limite de transport fournie par M7
(C6)  z[p,t] ≥ z_min                   ∀ p ∈ P, t ∈ T   sert à construire le cas infaisable
```

Seules des inégalités faibles (≤, ≥) sont utilisées.

### 3.6 Formulation matricielle

En regroupant les variables dans X = (x, z), le modèle s'écrit :

```
max   cᵀ X
s.t.  A X ≤ b
      X ≥ 0
```

C1, C2 et C3 (réécrite `z[p,t]·D[v,p,t] − Σ_s x[s,v,p,t] ≤ 0`) forment les lignes de A et de b.

### 3.7 Validité du modèle

- **Réalisable :** x = 0 et z = 0 respectent toutes les contraintes, donc le domaine réalisable n'est jamais vide (sauf avec C6).
- **Borné :** x ≤ St (C1) et z ≤ 1 (C4), donc l'objectif est borné.
- **Conclusion :** le PL est finiment optimal. L'optimum peut ne pas être unique.
- **Cas infaisable :** il apparaît uniquement avec C6 lorsque z_min est trop élevé par rapport au stock.
- **Contraintes actives à l'optimum :** C1 pour les produits en pénurie, C3 pour les villages les moins bien servis.

### 3.8 Taille de l'instance de test

| Élément     | Nombre approximatif |
| Variables x | 16 arcs × 12 produits × 12 périodes ≈ 2 300 |
| Variables z | 12 × 12 = 144 |
| Contraintes | 720 (C1) + 1 152 (C2) + 1 152 (C3) ≈ 3 000 |

Résolution attendue en moins d'une seconde, bien en dessous des limites de la licence d'évaluation de Gurobi.

## 4. Solution de base (proportionnelle)

Pour chaque (p, t), le site principal s(v) du village v partage son stock au prorata de la demande de ses villages :

```
x_base[v,p,t] = D[v,p,t] · min( 1 ; St[s(v),p,t] / Σ_{v' : s(v') = s(v)} D[v',p,t] )
```

## 5. KPI retournés (modèle et base)

| KPI                             | Unité       | Description |
| `satisfaction_min`              | %           | taux de satisfaction du village/produit le moins bien servi |
| `satisfaction_moyenne_ponderee` | %           | satisfaction moyenne pondérée par w[p] |
| `demande_non_servie`            | kg          | demande totale − quantité livrée |
| `cout_acheminement`             | DT          | Σ c[s,v] · x[s,v,p,t] |
| `ecart_satisfaction`            | points de % | écart entre le village le mieux et le moins bien servi |

Chaque KPI est retourné sous la forme `{nom, valeur, unite, description}`, comme le contrat commun.

## 6. Interface du module

```python
from modules import module_6 as m6

entrees = m6.charger_entrees(".", scenario="base")          # sorties amont, sinon fichiers factices
params = m6.params_scenario(json_du_scenario)               # format commun → paramètres M6
res = m6.run(entrees, params)                               # {status, resultats, kpi, graphiques, meta}
m6.ecrire_sorties(res, ".", "base")                         # outputs/base/module_6/allocation.csv
```

- `ENTREES` : pour chaque entrée, `source` (sortie amont), `factice` (repli) et `colonnes`.
- `PRODUCTEURS` : module producteur de chaque entrée (affiché par la page).
- `charger_entrees(racine, scenario, factices=False, remplacements=None)` : `factices=True` force les
  fichiers factices ; `remplacements` = DataFrames importés par l'utilisateur.
- `meta["sources"]` : fichier réellement lu pour chaque entrée.

En ligne de commande : `python -m modules.module_6` résout le scénario de base et écrit la sortie.

## 7. Scénarios (comparés à la solution de base)

Fichiers `scenarios/m6_*.json`, au format commun du projet
(`nom, description, portee, coefficients, modules.module_6`) :

| Fichier | Paramètres modifiés |
|---|---|
| `m6_penurie_severe.json` | `modules.module_6.facteur_stock = 0.7` |
| `m6_panne_site.json` | `coefficients.sites_fermes = ["S03"]` |
| `m6_hausse_demande.json` | `coefficients.demande = 1.1` |

`params_scenario()` lit aussi les scénarios communs des autres modules : `coefficients.demande` →
`facteur_demande`, `coefficients.sites_fermes` → `sites_fermes`. Si la demande vient déjà de
`outputs/<même scénario>/module_2/`, la page ne réapplique pas le coefficient de demande (M2 l'a déjà fait).

## 7 bis. Interface graphique et tests

- Page : `ui/pages/06_module_06_allocation.py` (template commun du guide IHM) :
  - choix du scénario, curseurs stock/demande, sites en panne, options avancées (γ, ε, z_min,
    limite de transport), import de CSV ;
  - « Résoudre » écrit `outputs/<scénario>/module_6/allocation.csv` (lu par M7) et ajoute une
    ligne à l'historique ;
  - KPI modèle vs base, graphiques (satisfaction par village, produit et mois, flux site → village),
    tableaux filtrables, export, comparaison de scénarios ;
  - « Enregistrer comme scénario » crée `scenarios/m6_<nom>.json`.
- Lancer l'application : `streamlit run app.py`, puis « Module 6 ».
- Tests : `python -m pytest tests/test_module_6.py tests/test_ui_module_6.py -v`
  (le test d'interface est ignoré si les composants UI communs ne sont pas présents).

## 8. Limites et hypothèses

- Le stock est considéré comme **disponible chaque période** : le report d'une période à l'autre est géré par M5, pas par M6.
- Résolution **séquentielle** : M6 subit les décisions de M2 et de M5.
- Les poids de priorité `w[p]`, γ et ε sont des **hypothèses** de prototype.
- Les coûts d'acheminement sont estimés à partir de distances à vol d'oiseau × 1,3 en attendant les distances routières.
- Les quantités peuvent être fractionnaires : elles sont interprétées comme des quantités moyennes en kg.
- Les contraintes de fraîcheur et de découpage en palettes ne sont pas modélisées.
