# Module 5 — Stocks et dimensionnement des lots

Fichier : `modules/module_5.py` · Page : `ui/pages/05_module_05_stocks.py` · Tests : `tests/test_module_5.py`, `tests/test_ui_module_5.py` · Données : `data/module_5/`

## 1. Question métier

Pour chaque site logistique ouvert, chaque produit et chaque mois : **quelle quantité faire entrer en stock et quand lancer une commande**, afin de servir la demande des villages SOS au moindre coût ? Le plan doit respecter :

- les achats déjà planifiés par M4 ;
- la capacité sèche et la capacité froide des sites, ainsi que leur ouverture (M1) ;
- la durée de vie des produits ;
- un stock de sécurité.

## 2. Type de modèle : PLM (programme linéaire mixte)

Les flux (quantités, stocks, ruptures, pertes) sont continus. En revanche, le **coût fixe de lancement** d'une commande exige une variable binaire « commande lancée ou non ». C'est un problème classique de *lot-sizing* multi-produits, avec capacité, et il se formule naturellement comme un PLM résolu par Gurobi.

## 3. Modèle mathématique

### Ensembles
- `S` : sites ouverts au moins une période ; `P` : produits ; `T = {1..12}` : mois.
- `F = {sec, froid}` ; `P_f` : produits de la famille `f` (`besoin_froid = 1` → froid).

### Paramètres
| Symbole | Signification | Unité | Source |
|---|---|---|---|
| `D[v,p,t]` | demande du village | kg | M2 `demande.csv` × `facteur_demande` |
| `o[s,t]` | site ouvert (0/1) | – | M1 `reseau.csv`, forcé à 0 pour `sites_fermes` |
| `d[s,p,t]` | demande du site après reroutage (voir ci-dessous) | kg | dérivé |
| `a[s,p,t]` | achats reçus (somme sur les fournisseurs) | kg | M4 `achats.csv` |
| `Cap[s,f,t]` | capacité × niveau × facteurs × `o[s,t]` | kg | `sites_candidats.csv`, `reseau.csv` |
| `I0[s,p]` | stock initial | kg | `stock_initial.csv` |
| `h_p` | coût de stockage × `facteur_cout_stockage` | DT/kg/mois | `stock_params.csv` |
| `K_p` | coût de lancement | DT/commande | `stock_params.csv` |
| `π_p` | pénalité de rupture | DT/kg | `stock_params.csv` |
| `cw_p` | coût de perte | DT/kg | `stock_params.csv` |
| `SS_p` | stock de sécurité | kg | `stock_params.csv` |
| `L_p` | durée de vie = ⌊durée × `facteur_duree_vie`⌋ | mois | `stock_params.csv` |
| `σ` | pénalité de déficit de sécurité | DT/kg/mois | paramètre `penalite_secu` |

Demande du site, avec reroutage vers le site de secours quand le site principal est fermé :

`d[s,p,t] = Σ_{v : principal(v)=s} o[s,t]·D[v,p,t] + Σ_{v : secours(v)=s} (1 − o[principal(v),t])·D[v,p,t]`

Grand M (resserré) : `M[s,p,t] = min( Σ_{τ≤t} a[s,p,τ] , Cap[s,f(p),t] )`.
Le terme `+ I0` de la formulation initiale est inutile, car la contrainte (3) borne déjà `x` par les achats cumulés. L'omettre donne un M plus serré.

### Variables (indices `[s,p,t]`)
`x ≥ 0` entrée en stock (kg) · `y ∈ {0,1}` commande lancée · `I ≥ 0` stock de fin de mois · `r ≥ 0` rupture · `w ≥ 0` perte (péremption, surplus) · `u ≥ 0` déficit de stock de sécurité.

### Objectif
`min Σ_{s,p,t} ( h_p·I + K_p·y + π_p·r + cw_p·w + σ·u )`

### Contraintes (noms Gurobi entre parenthèses)
1. **Bilan** (`bilan`) : `I[s,p,t−1] + x[s,p,t] = (d[s,p,t] − r[s,p,t]) + w[s,p,t] + I[s,p,t]`, avec `I[s,p,0] = I0[s,p]`.
2. **Rupture bornée** (`rupture_max`) : `r ≤ d`.
3. **Disponibilité des achats** (`dispo_achats`) : `Σ_{τ≤t} x[s,p,τ] ≤ Σ_{τ≤t} a[s,p,τ]`.
4. **Lancement** (`lancement`) : `x ≤ M·y`.
5. **Capacité par famille** (`capacite`) : `Σ_{p∈P_f} ( I[s,p,t−1] + x[s,p,t] ) ≤ Cap[s,f,t]`.
6. **Durée de vie, approximation FIFO** (`peremption`) : `I[s,p,t] ≤ Σ_{τ=t+1}^{min(t+L_p, 12)} d[s,p,τ]`.
7. **Stock de sécurité (souple)** (`stock_secu`) : `I + u ≥ SS_p`.

Si `rupture_autorisee = False`, on fixe `r = 0` (borne supérieure nulle).

### Décomposition par site
Il n'y a aucun transfert entre sites : le modèle se sépare donc **exactement** en un sous-problème par site. En mode `decomposition="auto"`, le module tente d'abord le modèle global. Si la licence Gurobi est limitée en taille (licence pip restreinte : 2 000 variables et 2 000 contraintes), il résout chaque site séparément et additionne les objectifs et les bornes. L'optimum est identique. Le temps limite est un budget total partagé entre les sites.

## 4. Entrées

Le dictionnaire `ENTREES` déclare, pour chaque entrée, `source`, `secours` et `colonnes`. Seules les colonnes déclarées sont lues. On utilise la sortie amont si elle existe, sinon le fichier de `data/module_5/test_inputs/`. `run()` accepte aussi un DataFrame ou un chemin par entrée (import de fichier depuis l'interface).

| Nom | Source (repli) | Colonnes | Unités |
|---|---|---|---|
| achats | `outputs/<scenario>/module_4/achats.csv` | fournisseur_id, site_id, produit_id, periode, quantite_kg, cout_dt | kg, DT |
| reseau | `outputs/<scenario>/module_1/reseau.csv` | site_id, periode, niveau_capacite, ouvert (+ capacite_kg, capacite_froid_kg si fournies par M1) | niveau, 0/1, kg |
| affectation | `outputs/<scenario>/module_1/affectation.csv` | village_id, site_principal, site_secours | – |
| demande | `outputs/<scenario>/module_2/demande.csv` | village_id, produit_id, periode, quantite_kg | kg |
| sites | `data/master/sites_candidats.csv` | site_id, capacite_kg, capacite_froid_kg | kg |
| produits | `data/master/produits.csv` | produit_id, nom, famille, besoin_froid | – |
| stock_params | `data/module_5/stock_params.csv` | produit_id, duree_vie_periodes, cout_stock_kg, cout_lancement, stock_secu_kg, cout_perte_kg, penalite_rupture_kg | mois, DT/kg/mois, DT, kg, DT/kg |
| stock_initial | `data/module_5/stock_initial.csv` | site_id, produit_id, stock_kg | kg |
| dons *(facultatif)* | `data/module_4/dons.csv` | produit_id, periode, quantite_kg | kg |

Ordre de lecture des sorties amont : `outputs/<scenario>/...`, puis `outputs/base/...` (scénario propre à M5, où les modules amont n'ont pas été relancés), puis le fichier de test de `data/module_5/test_inputs/`. `diagnostic_entrees()` indique pour chaque entrée laquelle est utilisée.

**Capacités.** Quand `reseau.csv` contient `capacite_kg` et `capacite_froid_kg`, comme la sortie de M1, ces capacités du mois sont utilisées directement : le niveau y est déjà appliqué, et `niveau_capacite` est alors un niveau (0, 1, 2…), pas un facteur. Sinon, la capacité vaut celle de `sites_candidats.csv` × `niveau_capacite`, lu comme un facteur multiplicatif. Dans ce cas, les libellés sont convertis ainsi : `petit`/`faible` 0,5 ; `moyen` 0,75 ; `normal`/`grand`/`eleve` 1,0 ; `etendu` 1,25 ; `ferme` 0. Un libellé inconnu donne 1,0 et un avertissement.

**Dons.** M4 déduit les dons en nature (nationaux, par produit et par mois) de la demande avant d'acheter. M5 les ajoute donc aux quantités disponibles `a[s,p,t]`, réparties entre les sites ouverts au prorata de leur demande du mois.

**Villages hors affectation.** Une demande de village absent de `affectation.csv` est exclue du modèle. Elle est comptée dans `demande_non_couverte_kg`, avec un avertissement qui liste les villages concernés.

## 5. Sortie

`outputs/<scenario>/module_5/stocks.csv` (si `ecrire=True`) :

| Colonne | Contenu | Unité |
|---|---|---|
| site_id, produit_id, periode | clé | – |
| stock_debut_kg | `I[t−1]` | kg |
| entree_kg | `x` | kg |
| sortie_kg | `(d − r) + w` (consommation + pertes) | kg |
| stock_fin_kg | `I[t]` | kg |
| rupture_kg *(supplément)* | `r` | kg |
| perte_kg *(supplément)* | `w` | kg |
| commande *(supplément)* | `y` | 0/1 |

Les valeurs sont arrondies à 3 décimales et `stock_debut + entree − sortie = stock_fin` est toujours vérifié.

`run()` renvoie `{"status", "resultats", "kpi", "graphiques", "meta"}` :
- `resultats` contient `stocks`, plus `stocks_base` (la solution de référence).
- `kpi` contient le coût total et sa décomposition (stockage, lancement, rupture, perte, sécurité), le taux de service, la rupture et la perte totales, le nombre de commandes, et l'occupation moyenne et maximale par famille. Chaque KPI existe aussi en version `_base`, et les gains sont donnés en `gain_*`.
- `graphiques` contient : `stock_par_famille_site` (courbes), `stock_vs_demande_produit` (courbes), `couts_optimise_vs_base` (barres), `occupation_capacite` (carte de chaleur), `ruptures_pertes_produit` (barres).
- `meta` contient `temps_resolution_s`, `objectif`, `gap`, `nb_variables`, `nb_binaires`, `nb_contraintes`, `mode_resolution`, `sources`, `avertissements` et `demande_non_couverte_kg`. Si le modèle est infaisable, `meta` contient aussi `iis`, la liste des contraintes et bornes en conflit.

Si le modèle est infaisable, le statut vaut `INFEASIBLE` et les résultats sont vides, sans exception. Si une entrée est invalide, le statut vaut `ERREUR_ENTREES` et le message est dans `meta["erreur"]`.

## 6. Paramètres

| Clé | Défaut | Rôle |
|---|---|---|
| time_limit | 60 | temps limite total en secondes |
| mip_gap | 0.01 | écart d'optimalité relatif |
| scenario | "base" | dossier d'entrée et de sortie |
| rupture_autorisee | True | si False, impose r = 0 |
| facteur_demande | 1.0 | multiplie la demande |
| facteur_cout_stockage | 1.0 | multiplie h |
| facteur_capacite | 1.0 | multiplie les deux capacités |
| facteur_capacite_froid | 1.0 | multiplie en plus la capacité froide |
| facteur_duree_vie | 1.0 | multiplie L (arrondi à l'entier inférieur) |
| sites_fermes | [] | sites forcés fermés sur tout l'horizon |
| penalite_secu | 1.0 | σ (DT/kg/mois) |
| decomposition | "auto" | `auto`, `monolithique` ou `par_site` |
| ecrire | True | écrit stocks.csv |
| verbose | False | journal Gurobi |
| scenario_config | None | dict ou chemin JSON de scénario |

Ordre de priorité : valeurs par défaut < JSON de scénario < paramètres explicites. Deux formats de JSON sont acceptés :

- **format commun** : `{"nom", "description", "portee", "coefficients": {"demande", "sites_fermes", ...}, "modules": {"module_5": {...}}}` ;
- **format à plat** : `{"nom", "demande": 1.1, "sites_fermes": [...], "module_5": {...}}`.

Les clés reconnues sont les noms de paramètres ci-dessus et les alias `demande`, `capacite`, `capacite_froid`, `duree_vie` et `cout_stockage`. Leur valeur est un nombre ou `{"facteur": x}`. Le bloc propre au module l'emporte sur les coefficients communs.

Quand la demande vient déjà de M2 pour ce scénario (`outputs/<scenario>/module_2/demande.csv`), le coefficient `demande` du scénario y est déjà inclus. Il n'est donc pas réappliqué, et un avertissement le signale. M4 suit la même règle.

## 7. Exécution

```bash
# (re)générer les données de test (graine 42)
python data/module_5/generate_test_data.py

# exécution complète + tableau KPI + comparaison des scénarios
python -m modules.module_5

# depuis Python
python -c "from modules.module_5 import run, tableau_kpi; r = run(None, {'scenario': 'base'}); print(r['status']); print(tableau_kpi(r))"

# tests du modèle et de la page
python -m pytest tests/test_module_5.py tests/test_ui_module_5.py -v

# interface complète (page « M5 Stocks » dans la barre de navigation)
streamlit run app.py
```

## 7 bis. Interface (`ui/pages/05_module_05_stocks.py`)

La page suit le template commun du guide IHM et réutilise les composants de `ui/components/`, sans copie locale.

- **En-tête** : statut (prêt, données fictives, données manquantes, optimal, infaisable…).
- **1. Scénario et hypothèses** :
  - choix d'un scénario de `scenarios/` ;
  - curseurs pour la demande, les capacités, la capacité froide, la durée de vie et le coût de stockage ;
  - pénalité de sécurité σ, sites fermés, ruptures autorisées, temps limite et gap ;
  - import de CSV ;
  - « Enregistrer comme scénario », qui écrit `scenarios/m5_<nom>.json` au format commun.
- **Dépendances** : chaque entrée avec son état (sortie réelle, fichier de test, manquant) et son module producteur.
- **Résoudre** : lance `run()`, écrit `stocks.csv` et ajoute une ligne à l'historique de session. Rien n'est lancé à l'ouverture.
- **2. Résultats** :
  - les KPI comparés à la solution de base ;
  - les graphiques : coûts, stock par site et famille, stock / entrées / demande d'un produit, carte de chaleur d'occupation, ruptures et pertes ;
  - les tableaux : stocks, plan de commandes, solution de base, indicateurs ;
  - l'export en ZIP de CSV ou en Excel.
  - Si le modèle est infaisable, l'IIS est affiché dans « Détails du diagnostic ».
- **3. Comparaison des scénarios** : résout les scénarios choisis et les affiche dans un tableau comparatif.

## 8. Scénarios

`comparer_scenarios()` renvoie un DataFrame comparatif. Les scénarios par défaut sont :

- `base` ;
- `demande_plus_20` (`facteur_demande = 1.2`) ;
- `site_<S>_ferme`, où S est le site principal le plus chargé ;
- `froid_moins_30` (`facteur_capacite_froid = 0.7`) ;
- `duree_vie_divisee_2` (`facteur_duree_vie = 0.5`).

Les achats de M4 restant inchangés, une hausse de la demande ou la fermeture d'un site se traduit surtout par des ruptures.

Le dossier `scenarios/` contient aussi des fichiers propres à M5, au format commun (`portee: module_5`), proposés dans l'interface :

| Fichier | Contenu |
|---|---|
| `m5_hausse_demande_20.json` | demande × 1,2 |
| `m5_panne_site_s01.json` | S01 fermé toute l'année |
| `m5_chambre_froide_reduite.json` | capacité froide × 0,7 |
| `m5_duree_vie_reduite.json` | durée de vie × 0,5 |
| `m5_ruptures_interdites.json` | r = 0, souvent infaisable : illustre l'IIS |

## 9. Solution de base (référence sans solveur)

`solution_base()` simule une politique naïve. Chaque mois où le site est ouvert, elle commande une quantité fixe `x` égale à la demande moyenne du couple (site, produit), dans la limite des achats déjà reçus. Une commande est donc lancée presque chaque mois. Elle simule ensuite le bilan avec les mêmes règles que le modèle :

- le surplus au-delà de la capacité de la famille devient une perte ;
- le stock au-delà de la demande couverte par la durée de vie devient une perte ;
- le manque devient une rupture.

Ses coûts sont calculés avec les mêmes coefficients que l'optimisation.

## 10. Données de test

`data/module_5/generate_test_data.py` (graine 42) produit une instance qui utilise les identifiants des données maîtres de l'équipe :

- 12 produits P01–P12 (Riz, Pâtes, Semoule, Huile, Lait, Sucre, Légumes, Fruits, Viande et volaille, Œufs, Hygiène, Fournitures scolaires) ;
- 5 sites S01–S05 ;
- 8 villages V01–V08 ;
- 12 mois.

Les fichiers de `test_inputs/` ont exactement les formats de sortie de M1 (`reseau.csv` avec ses capacités, `affectation.csv`), de M2 (`demande.csv`) et de M4 (`achats.csv`, `dons.csv`). Le réseau imite la sortie de base de M1 :

- S01 au niveau 2 ;
- S02 fermé de janvier à mars, puis au niveau 1 ;
- S03 au niveau 1 ;
- S04 et S05 fermés.

Toutes les hypothèses (consommation, saisonnalité, prix, coûts, durées de vie, lots d'achat, dons) sont documentées en tête du script.

Les sorties réelles des modules amont et `data/master/` sont toujours prioritaires. Les fichiers de `test_inputs/` ne servent que tant qu'elles n'existent pas.

## 11. Limites

- **Approximation FIFO de la durée de vie** : la contrainte (6) borne le stock par la demande des `L_p` mois suivants, sans suivre l'âge réel des lots. Avec des périodes mensuelles, les produits à durée 0 (lait frais, légumes) ne peuvent pas être stockés d'un mois sur l'autre.
- **Effet de bord de l'horizon** : en t = 12, la contrainte (6) impose `I = 0`. Le déficit de stock de sécurité y est donc inévitable (coût constant `σ·SS_p` par site), et aucun stock n'est préparé pour le mois suivant.
- **Séquentiel M4 → M5** : les achats sont une donnée. M5 ne peut pas racheter si la demande augmente ou si un site ferme, donc ces scénarios produisent des ruptures qu'une ré-optimisation conjointe M4 + M5 éviterait. Les achats non tirés restent chez le fournisseur et ne coûtent rien à M5 (leur coût est déjà compté dans M4).
- La capacité (5) porte sur `I[t−1] + x[t]`, c'est-à-dire tout ce qui entre dans le mois est supposé présent en même temps. C'est prudent pour des périodes mensuelles.
- Il n'y a pas de transfert entre sites. Si le site principal et le site de secours sont tous deux fermés, la demande sort du modèle et est signalée dans `demande_non_couverte_kg`.
- Si le stock initial dépasse la capacité de la période 1 (par exemple quand la capacité est réduite), il est ramené à cette capacité et un avertissement est ajouté.
- **Cohérence des données amont** : M5 suppose que les achats de M4 ont été calculés sur la même demande que celle de M2. Si ce n'est pas le cas, par exemple si M4 a utilisé une demande factice, les écarts apparaissent comme des ruptures dans M5.
