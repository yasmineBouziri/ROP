# Module M8 — Planification du personnel et sélection des investissements (PLNE)

## 1. Objectif du module

Le module **M8** intervient en aval des tournées générées par **M7**. Il résout **séparément** deux problèmes d'optimisation en nombres entiers (**PLNE**) avec **Gurobi (`gurobipy`)** :

1. **Partie A — Affectation du personnel (`resoudre_affectation_personnel`)** : affecter les chauffeurs, logisticiens et bénévoles aux tournées produites par M7 selon une optimisation **lexicographique stricte à 3 niveaux**, en respectant rôles, compétences, disponibilités, plafonds horaires et temps de transition.
2. **Partie B — Sélection des investissements (`resoudre_investissements`)** : choisir les projets d'investissement à retenir sous contrainte de budget maximal (`budget_max` en DT) afin de maximiser le gain estimé total (problème du sac à dos).

Les affectations et les investissements calculés par le solveur constituent directement le résultat final du module (aucun workflow intermédiaire de validation manuelle).

---

## 2. Fonctionnement général et séparation des modèles

* `run(entrees, params)` commence par une validation centralisée stricte (`valider_donnees_m8`, levant `ErreurValidationM8` sur toute anomalie).
* La **Partie A** et la **Partie B** sont optimisées **indépendamment** : aucune fonction objectif artificielle globale du type `gain_investissements - cout_personnel` n'est optimisée.
* Le module respecte le contrat commun du projet :

```python
run(entrees: dict, params: dict) -> dict
# Retourne {"status", "resultats", "kpi", "graphiques", "meta"}
```

---

## 3. Données d'entrée et colonnes attendues (`ENTREES`)

| Clé | Source principale (`core/io.py`) | Source de secours autonome | Colonnes obligatoires |
|---|---|---|---|
| `tournees` | `outputs/module_7/tournees.csv` | `data/module_8/tournees_m7_test.csv` | `tournee_id, vehicule_id, site_id, ordre, village_id, heure_arrivee, heure_depart, quantite_kg` |
| `personnel` | `data/module_8/personnel.csv` | — | `personne_id, role, competence, heures_max, cout_h, dispo_debut_h, dispo_fin_h` |
| `besoins` | `data/module_8/besoins_tournees.csv` | — | `tournee_id, role, nombre_souhaite, nombre_minimal, competence_requise, priorite_tournee` |
| `projets` | `data/module_8/projets.csv` | — | `projet_id, nom, cout_dt, gain_estime_dt` |

Dans `personnel.csv`, `dispo_debut_h` et `dispo_fin_h` acceptent une plage unique ou plusieurs plages séparées par `;` (ou une colonne facultative `plages_dispo` au format `"07:00-11:00;13:00-18:00"`).

---

## 4. Convention temporelle pour le moment (`"trajet"`) et règle même journée

### Convention à confirmer avec M7
* **`convention_horaire = "trajet"`** : `heure_depart` correspond au début de la tournée/étape et `heure_arrivee` correspond à la fin (`durée = heure_arrivee - heure_depart`).

### Règle définitive de durée sur une seule journée (`inspecter_etapes_tournees`)
* Une tournée ne peut **pas traverser minuit ni durer plusieurs jours** (aucun décalage automatique `+24 h`, aucune colonne `nb_jours`).
* Toute étape où `heure_arrivee < heure_depart` est rejetée explicitement avec l'identifiant de la tournée.
* Les étapes de chaque `tournee_id` sont triées par `ordre` croissant et doivent suivre une chronologie non décroissante.
* Si `date_depart` et `date_arrivee` sont fournies, les deux colonnes sont exigées et doivent correspondre au même jour (si une seule colonne est présente, les données sont rejetées).
* Toute durée totale nulle ou négative lève `ErreurValidationM8` (aucune durée invalide n'est remplacée silencieusement).

---

## 5. Formulation mathématique

### Partie A : Affectation du personnel (PLNE lexicographique)

* **Ensembles** :
  * $P$ : personnes disponibles ;
  * $K$ : tournées issues de M7 ;
  * $R_k$ : rôles requis sur la tournée $k$ (depuis `besoins_tournees.csv`) ;
  * $E \subseteq P \times K \times R$ : affectations éligibles (rôle identique, `competence_requise` possédée, disponibilité couvrant tout le créneau de $k$) ;
  * $C_{\text{incomp}} \subseteq K \times K$ : paires de tournées incompatibles (chevauchement horaire ou écart $< \text{tampon\_transition}$).
* **Paramètres** : $n^{\min}_{k,r} \le n^{\text{souh}}_{k,r}$, priorité $w_k > 0$, durée $d_k > 0$, coût horaire $c_p \ge 0$, plafond horaire $H_p > 0$.
* **Variables de décision** :
  * $x_{p,k,r} \in \{0, 1\}$ pour $(p,k,r) \in E$ : 1 si $p$ est affecté à $k$ pour le rôle $r$ ;
  * $u_k \in \{0, 1\}$ : 1 si la tournée $k$ est maintenue (`couverte` ou `effectif_reduit`), 0 si `abandonnee` ;
  * $a_{k,r} \in \mathbb{Z}_{\ge 0}$ : nombre de personnes affectées à $(k, r)$.
* **Contraintes** :
  1. Comptage : $a_{k,r} = \sum_{p : (p,k,r)\in E} x_{p,k,r} \quad \forall k, r$
  2. Maintien / abandon et bornes d'effectif : $n^{\min}_{k,r} \cdot u_k \le a_{k,r} \le n^{\text{souh}}_{k,r} \cdot u_k \quad \forall k, r$
  3. Unicité de rôle par tournée : $\sum_r x_{p,k,r} \le 1 \quad \forall p, k$
  4. Non-chevauchement et temps de transition entre tournées successives d'une même personne : $\sum_r x_{p,k_1,r} + \sum_r x_{p,k_2,r} \le 1 \quad \forall p, \forall (k_1, k_2) \in C_{\text{incomp}}$
  5. Plafond d'heures maximales : $\sum_{k,r} d_k \cdot x_{p,k,r} \le H_p \quad \forall p \in P$

#### Objectifs lexicographiques stricts (3 priorités)
1. **Priorité 1** (par palier de priorité $w$ décroissant) : $\max \sum_{k : w_k = w} u_k$.
2. **Priorité 2** : $\max \sum_{k,r} a_{k,r}$ (maximisation des postes souhaités satisfaits).
3. **Priorité 3** : $\min \sum_{(p,k,r)\in E} c_p \cdot d_k \cdot x_{p,k,r}$ (minimisation du coût salarial).

#### Gestion stricte des statuts Gurobi et du temps limite global
* **Règle de limite de temps globale (`regle_time_limit = "globale"`)** : lorsque `time_limit` est fourni à `run(entrees, params)`, il constitue une échéance commune à l'ensemble du Module 8. La Partie A s'exécute avec ce budget global et la Partie B reçoit uniquement le temps restant (`deadline - now`). Si l'échéance est dépassée avant ou pendant un sous-modèle, aucune nouvelle passe n'est lancée au-delà de la limite.
* Une valeur d'objectif n'est verrouillée par contrainte dure pour l'étape suivante **que si Gurobi retourne `GRB.OPTIMAL`**.
* En cas de `TIME_LIMIT`, `SUBOPTIMAL`, `INFEASIBLE` ou `ERREUR_EXECUTION`, aucun résultat n'est faussement déclaré optimal, et le sous-modèle en échec sans solution exploitable (`SolCount == 0`) retourne un DataFrame vide sans décision fictive tout en préservant les résultats valides de l'autre sous-modèle (`RESULTAT_PARTIEL_ECHEC_SOUS_MODELE`).
* Après résolution, `verifier_coherence_planning` contrôle indépendamment toutes les contraintes sur la solution obtenue.

### Partie B : Sélection des investissements (PLNE)

* **Variables** : $y_j \in \{0, 1\}$ pour chaque projet $j$.
* **Objectif** : $\max \sum_j \text{gain\_estime\_dt}_j \cdot y_j$.
* **Contrainte** : $\sum_j \text{cout\_dt}_j \cdot y_j \le \text{budget\_max}$.

---

## 6. Paramètres configurables (`params`)

| Paramètre | Description | Défaut |
|---|---|---|
| `convention_horaire` | Convention horaire  (`"trajet"` uniquement) | `"trajet"` |
| `tampon_transition_min` | Transition minimale (min) entre deux tournées successives d'une même personne | `60.0` *(1 heure)* |
| `tampon_inter_sites_min` | Transition minimale (min) lorsque `site_id` diffère | `None` |
| `tampons_sites` | Dict `{(site_a, site_b): minutes}` pour transitions spécifiques | `None` |
| `budget_max` | Budget maximal d'investissement (DT, $\ge 0$) | `60000.0` |
| `priorites_tournees` | Surcharge `{tournee_id: priorite}` | `None` |
| `competences_requises` | Surcharge `{role ou (tournee_id, role): competence}` | `None` |
| `competences_valides` | Catalogue optionnel de compétences autorisées | `None` |
| `time_limit`, `mip_gap` | Limite de temps globale (s) et tolérance MIPGap (passe 3) | `None` |

---

## 7. Format des sorties, KPI et graphiques

### Sorties (`resultats`)
* `planning` (`personne_id, tournee_id, role, creneau, heures`) — contrat commun ;
* `investissements` (`projet_id, retenu, cout_dt, gain_estime_dt`) — contrat commun ;
* `couverture_besoins`, `etat_tournees` (`couverte`, `effectif_reduit`, `abandonnee`) et `besoins_non_couverts` (avec `motif`).

### Statuts (`status` et `meta`)
* `OPTIMAL` : Partie A et Partie B prouvées optimales et 100 % des postes souhaités couverts.
* `OPTIMAL_EFFECTIF_REDUIT` / `OPTIMAL_PARTIEL` / `OPTIMAL_AUCUNE_TOURNEE_COUVERTE` : optimalité prouvée des deux modèles, mais couverture opérationnelle partielle.
* `TIME_LIMIT` / `SUBOPTIMAL` : solutions exploitables mais au moins un modèle n'est pas prouvé optimal (`SOLUTION_REALISABLE_NON_OPTIMALE`).
* `PARTIEL_<statut_A>_<statut_B>` : un sous-modèle possède une solution exploitable (conservée dans `resultats`) tandis que l'autre a échoué sans solution (`RESULTAT_PARTIEL_ECHEC_SOUS_MODELE`).
* `INFEASIBLE` / `ERREUR_EXECUTION` / `AUCUNE_SOLUTION_EXPLOITABLE` : aucune solution exploitable.
* Chaque sous-modèle expose son propre détail (`meta["personnel"]` et `meta["investissements"]`) avec `statut_solveur`, `etat_solution`, `solution_trouvee` et `optimalite_prouvee`.

### KPI retournés (`kpi`) à trancher plus tard
Incluent notamment : `tournees_maintenues`, `tournees_reduites`, `tournees_abandonnees`, `postes_souhaites_satisfaits`, `postes_minimaux_satisfaits`, `besoins_non_couverts_total`, `taux_couverture_besoins`, `nb_personnes_affectees`, `heures_totales_affectees`, `cout_main_oeuvre`, `heures_disponibles_horizon` (somme exacte de l'intersection des plages de disponibilité fusionnées de chaque personne avec les bornes exactes $[H_{\min}, H_{\max}]$ de l'horizon des tournées), `taux_utilisation_disponibilites` (`100 * heures_totales_affectees / heures_disponibles_horizon`, valant `0.0` sans erreur si `heures_disponibles_horizon == 0`), `budget_disponible`, `budget_utilise`, `budget_restant`, `gain_estime_investissements`, `nb_projets_retenus`.

### Graphiques (`graphiques`)
* `charge_personnel`, `couverture_tournees`, `investissements_projets` : DataFrames compatibles Plotly et les composants de `ui/components/` (`graphiques.py`, `tableaux.py`).
* `planning_gantt` (`preparer_donnees_gantt`) : barres de travail par personne et **transitions réelles uniquement entre deux tournées successives d'une même personne** (sans tampon artificiel en fin de journée).

---

## 8. Installation, tests et notebook

### Installation
```bash
pip install -r requirements.txt
```

### Tests automatisés
Depuis le dossier `ROP/` :
```bash
python -m pytest -v tests/test_module_8.py tests/test_ui_module_8.py
```

### Interface Streamlit
Depuis le dossier `ROP/` :
```bash
streamlit run app.py
```
Puis ouvrir l'onglet « M8 Planning » (`ui/pages/08_module_08_planning.py`).

### Notebook d'audit et de visualisation Plotly
Depuis le dossier `ROP/` :
```bash
jupyter notebook notebooks/audit_visualisation_module_8.ipynb
```
*(Ou ouvrez directement `notebooks/audit_visualisation_module_8.ipynb` dans VS Code).*

---

## 9. Limites et hypothèses métier

* **Convention horaire et tampon de transition** : la convention `"trajet"` (même journée, pas de passage à minuit) et le tampon par défaut `tampon_transition_min = 60.0` minutes (entre deux tournées successives d'une même personne uniquement) sont des règles définitives appliquées dans tout le module.
* **Intégration M7 → M8** : `ENTREES["tournees"]["source"]` pointe vers `outputs/module_7/tournees.csv`, tandis que M7 écrit par défaut dans `outputs/<scenario>/module_7/tournees.csv` (ex. `outputs/base/module_7/tournees.csv`). En exécution autonome sans ce fichier, `core/io.py` bascule automatiquement sur `data/module_8/tournees_m7_test.csv` via le mécanisme `secours`. Dans l'interface (`ui/pages/08_module_08_planning.py`), il est également possible d'importer directement un fichier de tournées M7.
* **`besoins_tournees.csv`** : effectifs souhaités/minimaux initiaux configurables ; aucune règle arbitraire liant `quantite_kg` au nombre de personnes n'est fabriquée faute de norme de productivité validée.
* **Horizon des disponibilités** : l'horizon de planification $[H_{\min}, H_{\max}]$ est déduit des bornes extrêmes des tournées de M7 (sauf si `horizon_debut_h` et `horizon_fin_h` sont fournis dans `params`) ; les plages qui se chevauchent pour une même personne sont fusionnées pour éviter tout double comptage, et les personnes hors de $[H_{\min}, H_{\max}]$ comptent pour `0 h` disponibles sur l'horizon.
* **Gain d'investissement** : `gain_estime_dt` est une estimation prévisionnelle et non un bénéfice réel garanti.

