# Module M1 — Réseau logistique (conception et reconfiguration)

**Type : PLNE** (variables binaires d'ouverture, de niveau et d'affectation + variables continues de flux).

## 1. Problème et justification

**Question métier :** quels dépôts ouvrir, **quand** et à **quelle taille**, et quel dépôt **principal** et quel dépôt **de secours** affecter à chaque village, pour servir la demande au moindre coût annuel, en tenant compte des pannes de sites et d'un budget d'investissement ?

**Solution de base :** un seul dépôt central (S01, Ben Arous) qui sert tous les villages, agrandi au plus petit niveau couvrant la demande de pointe ; pas de secours, donc la demande n'est pas servie quand ce dépôt est en panne.

**Pourquoi un PLNE :** ouvrir un site, choisir son niveau et affecter un village sont des décisions tout-ou-rien (binaires) ; les coûts fixes rendent le problème non convexe en continu. Les parts de demande servies restent continues.

**Liens avec les autres modules :**

| Sens | Module | Fichier | Usage |
|---|---|---|---|
| reçoit | M2 | `outputs/<sc>/module_2/demande.csv` | demande par village, produit, période (agrégée en sec / froid) |
| reçoit | M7 | `outputs/<sc>/module_7/couts_transport.csv` | coût réel par km de chaque site (boucle de retour M7 → M1) |
| fournit | M5, M6, M7 | `reseau.csv` | sites ouverts, niveau, capacité par période |
| fournit | M5, M6 | `affectation.csv` | dépôt principal et de secours de chaque village |
| fournit | M5 (option) | `flux.csv` | quel site sert quel village à chaque période (bascule sur le secours en cas de panne) |

## 2. Données

### Données maîtres (proposées par M1, `data/master/`, générées par `scripts/generer_donnees.py`)

| Fichier | Colonnes | Remarque |
|---|---|---|
| `villages.csv` | village_id, nom, gouvernorat, lat, lon, population, statut | V01–V04 : villages SOS réels (Gammarth, Akouda, Mahrès, Siliana) ; V05–V08 : foyers fictifs (`statut = fictif`). Effectifs = hypothèse, à remplacer par ceux de M2. |
| `sites_candidats.csv` | site_id, nom, ville, lat, lon, niveau, capacite_kg, capacite_froid_kg, cout_fixe_dt | `niveau` = niveau actuel (S01 existe au niveau 2, les autres sont à créer) ; capacités = débit mensuel au niveau 1 (kg/mois) ; `cout_fixe_dt` = coût fixe mensuel au niveau 1 (loyer, 2 magasiniers, énergie). |
| `produits.csv` | produit_id, nom, famille, unite, besoin_froid | mêmes 12 produits que M6 ; froid : lait, viande, œufs. |
| `periodes.csv` | periode, libelle, facteur_saisonnier | 12 mois de 2027 (Ramadan fév.–mars, rentrée sept.). |
| `distances.csv` | origine, destination, km, minutes | vol d'oiseau (haversine) × 1,3 ; 65 km/h. |

### Données propres au module (`data/module_1/`)

| Fichier | Colonnes | Rôle |
|---|---|---|
| `niveaux.csv` | niveau, libelle, facteur_capacite, facteur_cout_fixe, facteur_investissement | multiplicateurs **cumulés** (petit 1 / moyen 2 / grand 3,5 de capacité) : économies d'échelle |
| `investissements_sites.csv` | site_id, cout_ouverture_dt, niveau_max | coût d'aménagement au niveau 1 (rayonnages, chambre froide) |
| `indisponibilites.csv` | site_id, periode_debut, periode_fin, motif | pannes / maintenances connues (S01 en août) |
| `parametres.json` | — | valeurs par défaut des paramètres (ci-dessous) |
| `fictifs/demande.csv` | village_id, produit_id, periode, quantite_kg | demande factice utilisée tant que M2 n'a pas produit `demande.csv` |

### Paramètres modifiables (IHM ou scénario)

| Paramètre | Défaut | Rôle |
|---|---|---|
| `budget_investissement_dt` | 200 000 | budget d'investissement sur l'horizon |
| `cout_km_dt` | 0,9 | coût d'un km de camion (gasoil ≈ 2,2 DT/L × 20 L/100 km + entretien + chauffeur) |
| `capacite_vehicule_kg` | 3 000 | charge utile d'un camion |
| `frequence_min_livraisons` | 8 | livraisons par mois et par village (produits frais 2 fois/semaine) |
| `dmax_principal_km` / `dmax_secours_km` | 250 / 400 | distance maximale d'affectation |
| `duree_amortissement_mois` | 60 | amortissement des investissements (5 ans) |
| `penalite_non_servie_dt_kg` | 2,0 | surcoût d'un achat d'urgence local pour la demande non servie |
| `exiger_secours` | true | chaque village doit avoir un dépôt de secours |
| `nb_max_sites` | null | limite optionnelle du nombre de dépôts |
| `demande`, `cout_transport`, `budget` | 1,0 | coefficients de scénario |
| `sites_fermes` | [] | liste de sites fermés toute l'année, ou `{"S02": [3, 4]}` pour une panne temporaire |
| `time_limit`, `mip_gap` | 30 s, 0,001 | paramètres du solveur |

**Taille de l'instance :** 5 sites × 3 niveaux × 12 périodes, 8 villages → 776 variables (224 binaires), 1 380 contraintes ; résolution en ≈ 0,15 s (compatible avec la licence Gurobi restreinte).

## 3. Modèle mathématique

### Ensembles
- $S$ sites candidats, $V$ villages, $T = \{1..12\}$ périodes, $K = \{\text{sec}, \text{froid}\}$ familles de stockage
- $L_s$ niveaux de capacité possibles du site $s$ ($\{1,2,3\}$, limité par `niveau_max`)
- $A^P \subseteq V \times S$ arcs principaux ($km_{sv} \le d^P$), $A^B$ arcs de secours ($km_{sv} \le d^B$), $A = A^P \cup A^B$

### Paramètres
| Symbole | Signification | Unité |
|---|---|---|
| $D_{vtk}$ | demande du village $v$ en $t$, famille $k$ (× coefficient demande) | kg |
| $\kappa_{slk}$ | capacité **ajoutée** par le niveau $l$ au site $s$ | kg/mois |
| $F_{sl}$ | coût fixe mensuel **ajouté** par le niveau $l$ | DT/mois |
| $O_{sl}$ | investissement **ajouté** par le niveau $l$ (0 pour les niveaux déjà existants) | DT |
| $\tau$ | durée d'amortissement | mois |
| $a_{st}$ | 1 si le site $s$ est disponible en $t$ (pannes, sites fermés) | — |
| $C_{svt} = N_{vt} \cdot 2 \cdot km_{sv} \cdot c^{km}_s$ | coût de transport mensuel si $s$ sert $v$ ; $N_{vt}=\max(f^{min}, \lceil D_{vt}/Q^{veh}\rceil)$ trajets | DT |
| $c^{km}_s$ | coût/km (paramètre × coefficient, ou mesuré par M7 : $\sum$ cout_total / $\sum$ distance_totale) | DT/km |
| $\pi$ | pénalité de demande non servie | DT/kg |
| $B$ | budget d'investissement (× coefficient budget) | DT |
| $n^0_s$ | niveau déjà construit au départ | — |

### Variables
- $g_{slt} \in \{0,1\}$ : le niveau $l$ est construit au site $s$ en période $t$
- $x_{vs} \in \{0,1\}$ : $s$ est le dépôt principal de $v$, $(v,s) \in A^P$
- $b_{vs} \in \{0,1\}$ : $s$ est le dépôt de secours de $v$, $(v,s) \in A^B$
- $q_{svt} \in [0,1]$ : part de la demande de $v$ servie par $s$ en $t$, $(v,s) \in A$
- $u_{vt} \in [0,1]$ : part de la demande de $v$ non servie en $t$

### Objectif
$$\min \; \underbrace{\sum_{s,l,t} \Big(F_{sl} + \frac{O_{sl}}{\tau}\Big) g_{slt}}_{\text{fonctionnement + amortissement}} + \underbrace{\sum_{(v,s)\in A,\,t} C_{svt}\, q_{svt}}_{\text{transport}} + \underbrace{\sum_{v,t} \pi \,(D_{vt,\text{sec}}+D_{vt,\text{froid}})\, u_{vt}}_{\text{non servi}}$$

L'investissement est imputé par amortissement mensuel : un dépôt construit en $t$ coûte $O/\tau$ par mois restant. Ouvrir tôt réduit le transport mais coûte plus d'amortissement — c'est l'arbitrage multi-période.

### Contraintes
| N° | Contrainte | Sens |
|---|---|---|
| C1 | $\sum_s x_{vs} = 1 \quad \forall v$ | un dépôt principal par village |
| C2 | $\sum_s b_{vs} = 1 \quad \forall v$ (si `exiger_secours`) | un dépôt de secours par village |
| C3 | $x_{vs} + b_{vs} \le 1$ | principal ≠ secours |
| C4 | $g_{slt} \le g_{s,l-1,t} \quad l \ge 2$ | niveaux emboîtés |
| C5 | $g_{sl,t-1} \le g_{slt}$ ; $g_{slt}=1$ si $l \le n^0_s$ | une capacité construite n'est pas détruite ; le site existant reste ouvert |
| C6 | $\sum_v D_{vtk}\, q_{svt} \le a_{st} \sum_l \kappa_{slk}\, g_{slt} \quad \forall s,t,k$ | capacité sèche et froide ; nulle en cas de panne |
| C7 | $\sum_s q_{svt} + u_{vt} = 1 \quad \forall v,t$ | la demande est servie ou comptée non servie |
| C8 | $q_{svt} \le x_{vs} + b_{vs}$ | seuls le principal et le secours livrent le village |
| C9 | $q_{svt} + u_{vt} \ge x_{vs} + g_{s1t} - 1 \quad \forall (v,s) \in A^P, t : a_{st}=1$ | si le principal est construit et disponible, le secours n'est pas sollicité |
| C10 | $x_{vs} \le g_{s1|T|}$, $b_{vs} \le g_{s1|T|}$ | principal et secours sont construits d'ici la fin de l'horizon |
| C11 | $\sum_{s,l} O_{sl}\, g_{sl|T|} \le B$ | budget d'investissement |
| C12 | $\sum_s g_{s1|T|} \le n^{max}$ (optionnel) | nombre maximal de dépôts |

**Éléments de complexité :** multi-périodes (ouverture/agrandissement datés), capacités multi-familles (sec/froid), budget, pannes, niveaux discrets, distances maximales, secours.

**Validité :** grâce à la variable $u$, la capacité et les pannes ne rendent jamais le modèle infaisable (au pire, la demande est non servie et pénalisée). Il ne peut devenir infaisable que par les choix d'affectation : C1/C2/C10/C11 incompatibles (ex. aucun site de secours à moins de $d^B$, ou budget insuffisant pour construire un principal à moins de $d^P$ de chaque village). Le problème est borné (toutes les variables sont bornées) ; s'il est réalisable, l'optimum existe. Dans ce cas, `run()` renvoie `INFEASIBLE` et la liste des contraintes du sous-système irréductible (IIS Gurobi).

## 4. Implémentation

- `modules/module_1.py` : `ENTREES`, `run(entrees, params)`, `solution_base()`, CLI.
- `core/io.py` : lecture des entrées déclarées (fichier par défaut → fichier factice si l'amont n'existe pas → import IHM), sauvegarde des sorties.
- Sorties dans `outputs/<scenario>/module_1/` :
  - `reseau.csv` : site_id, periode, **niveau_capacite, ouvert** (+ construit, disponible, capacite_kg, capacite_froid_kg, charge_kg, charge_froid_kg, taux_utilisation)
  - `affectation.csv` : village_id, **site_principal, site_secours** (+ km_principal, km_secours)
  - `flux.csv` : site_id, village_id, periode, part, quantite_kg, quantite_froid_kg, role
  - `comparaison_base.csv` : KPI optimisé vs base
- `ouvert = 1` ⇔ site construit **et** disponible ce mois-là (M6 ne doit pas allouer depuis un site en panne).

## 5. Résultats (données par défaut)

| Scénario | Coût total (DT) | Base (DT) | Gain | Sites | Investissement (DT) | Non servi (kg) |
|---|---|---|---|---|---|---|
| base | 341 640 | 429 647 | 20,5 % | 3 | 155 000 | 11 388 |
| hausse_cout_transport (+30 %) | 381 119 | 498 493 | 23,5 % | 3 | 155 000 | 11 388 |
| baisse_demande (−15 %) | 323 349 | 420 683 | 23,1 % | 3 | 155 000 | 7 300 |
| hausse_demande (+15 %) | 351 460 | 444 114 | 20,9 % | 3 | 155 000 | 15 930 |
| budget_reduit (−50 %) | 351 493 | 429 647 | 18,2 % | 2 | 75 000 | 38 795 |
| panne_site (S02 fermé) | 346 328 | 429 647 | 19,4 % | 3 | 177 000 | 18 651 |

Réseau de base : S01 Ben Arous (nord), S02 Sousse (Sahel) et S03 Sfax (sud) ; distance moyenne pondérée 92 km contre 174 km pour le dépôt unique. Quand le transport coûte plus cher, l'écart avec le dépôt unique se creuse. Avec un budget réduit de moitié, le modèle n'ouvre qu'un dépôt et accepte plus de demande non servie en pointe : la capacité devient le facteur limitant.

## 6. Exécution

```bash
# Création et activation de l'environnement virtuel
python -m venv .venv
source .venv/bin/activate                        # Linux / macOS
# .venv\Scripts\Activate.ps1                     # Windows PowerShell

pip install -r requirements.txt
python scripts/generer_donnees.py              # (re)génère data/master et data/module_1
python -m modules.module_1 --scenario base     # résout et écrit outputs/base/module_1/
python -m pytest tests/test_module_1.py -v     # tests (cas à la main, infaisable, temps, contrat)
streamlit run app.py                           # page « M1 Réseau » (ui/pages/01_module_01_reseau.py)
```

## 7. Limites et hypothèses

- **Résolution séquentielle :** M1 utilise la demande de M2 mais un coût de transport estimé par trajets directs aller-retour ; les tournées réelles (M7) mutualisent les villages. La boucle M7 → M1 corrige le coût/km par site.
- Les dépôts ne ferment pas une fois ouverts (pas de coût de fermeture modélisé).
- L'affectation principal/secours est fixe sur l'horizon (le contrat `affectation.csv` n'a pas de période) ; la reconfiguration passe par les ouvertures, agrandissements et bascules sur le secours (`flux.csv`).
- Capacités exprimées en débit mensuel (kg/mois), sans modéliser le stock (géré par M5).
- Coordonnées, effectifs, coûts et capacités sont des hypothèses de prototype documentées ci-dessus ; les villages V05–V08 sont fictifs.
