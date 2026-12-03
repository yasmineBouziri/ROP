"""Generateur de donnees synthetiques pour le Module 5 (Stocks).

Produit, avec une graine fixe (SEED = 42) :

    data/module_5/stock_params.csv                  parametres de stock par produit (propres a M5)
    data/module_5/stock_initial.csv                 stock au debut de l'horizon (propre a M5)
    data/module_5/test_inputs/achats.csv            imite la sortie de M4
    data/module_5/test_inputs/dons.csv              imite data/module_4/dons.csv (M4)
    data/module_5/test_inputs/reseau.csv            imite la sortie de M1
    data/module_5/test_inputs/affectation.csv       imite la sortie de M1
    data/module_5/test_inputs/demande.csv           imite la sortie de M2
    data/module_5/test_inputs/sites_candidats.csv   copie des donnees maitres (en attendant data/master/)
    data/module_5/test_inputs/produits.csv          copie des donnees maitres (en attendant data/master/)

Les identifiants sont ceux des donnees maitres de l'equipe (data/master/ sur la branche M1) :
12 produits P01-P12, 5 sites S01-S05, 8 villages V01-V08, 12 mois. Les fichiers
test_inputs/ suivent exactement les formats produits par M1, M2 et M4.

Hypotheses (synthetiques, ordres de grandeur plausibles pour la Tunisie) :
- Effectifs des villages : colonne population des donnees maitres (80 a 150 personnes).
- Consommation mensuelle par personne (kg) : voir CONSO ; fournitures scolaires x3 en septembre.
- Saisonnalite : facteur_saisonnier de data/master/periodes.csv (Ramadan, rentree) ; bruit N(1, 0.05).
- Reseau (imite la sortie de base de M1) : S01 ouvert au niveau 2 (capacites x2) toute l'annee,
  S02 ferme de janvier a mars puis ouvert au niveau 1, S03 ouvert au niveau 1, S04 et S05 fermes.
  Pendant la fermeture de S02, ses villages sont servis par leur site de secours.
- Prix unitaires (DT/kg) : voir PRIX. Cout de stockage h : 0.03 + 1 % du prix (sec),
  0.15 + 1 % du prix (froid, energie). Cout de lancement : 60-100 DT (sec longue conservation),
  40-60 DT (frais). Penalite de rupture = 3 x prix + 5 DT/kg. Cout de perte = prix + 0.1 DT/kg.
- Duree de vie (mois) : secs et non alimentaires 12, fruits et oeufs 1, viande congelee 2,
  lait frais et legumes 0 (consommes dans le mois).
- Stock de securite : 15 % de la demande mensuelle moyenne d'un site ouvert pour les produits
  de duree >= 6, 5 % pour la viande, 0 pour les produits a duree <= 1.
- Dons (imitent M4) : riz, semoule, huile, lait, sucre au Ramadan (mars), hygiene et fournitures
  a la rentree (septembre), fruits et huile en decembre.
- Achats (imitent M4) : demande du site moins sa part des dons ; produits de duree >= 6 achetes
  par lots couvrant 2 ou 3 mois (+0 a 5 %), autres produits chaque mois (-3 a +5 %).
- Stock initial : 20-60 % d'un mois de demande pour les produits de duree >= 6, 5-15 % pour
  ceux de duree 1-5, 0 sinon et 0 pour les sites fermes en janvier.

Usage : python data/module_5/generate_test_data.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
NB_PERIODES = 12

ICI = Path(__file__).resolve().parent

# --- Donnees maitres de l'equipe (copie de data/master/ sur la branche M1) ----------------
SITES = [  # site_id, nom, ville, lat, lon, niveau, capacite_kg, capacite_froid_kg, cout_fixe_dt
    ("S01", "Entrepot central Ben Arous", "Ben Arous", 36.753, 10.219, 2, 12000, 4000, 4500),
    ("S02", "Depot Sousse", "Sousse", 35.825, 10.608, 0, 10000, 3500, 3200),
    ("S03", "Depot Sfax", "Sfax", 34.74, 10.76, 0, 10000, 3500, 3000),
    ("S04", "Depot Kairouan", "Kairouan", 35.678, 10.096, 0, 8000, 2500, 2500),
    ("S05", "Depot Bizerte", "Bizerte", 37.274, 9.873, 0, 8000, 2500, 2700),
]
PRODUITS = [  # produit_id, nom, famille, unite, besoin_froid
    ("P01", "Riz", "sec", "kg", 0), ("P02", "Pates", "sec", "kg", 0),
    ("P03", "Semoule", "sec", "kg", 0), ("P04", "Huile", "sec", "kg", 0),
    ("P05", "Lait", "frais", "kg", 1), ("P06", "Sucre", "sec", "kg", 0),
    ("P07", "Legumes", "frais", "kg", 0), ("P08", "Fruits", "frais", "kg", 0),
    ("P09", "Viande et volaille", "frais", "kg", 1), ("P10", "Oeufs", "frais", "kg", 1),
    ("P11", "Hygiene", "non_alim", "kg", 0), ("P12", "Fournitures scolaires", "non_alim", "kg", 0),
]
POPULATION = {"V01": 150, "V02": 120, "V03": 110, "V04": 100, "V05": 80, "V06": 90, "V07": 85, "V08": 95}
SAISON = [1.0, 1.1, 1.15, 1.0, 1.05, 1.0, 0.95, 0.95, 1.1, 1.0, 1.0, 1.05]

# --- Sortie de base de M1 (imitee) -------------------------------------------------------------
AFFECTATION = {  # village -> (site principal, site de secours)
    "V01": ("S01", "S03"), "V02": ("S02", "S01"), "V03": ("S03", "S01"), "V04": ("S01", "S03"),
    "V05": ("S01", "S02"), "V06": ("S01", "S03"), "V07": ("S02", "S03"), "V08": ("S03", "S01"),
}
FACTEUR_NIVEAU = {0: 0.0, 1: 1.0, 2: 2.0, 3: 3.5}   # data/module_1/niveaux.csv


def niveau_site(s: str, t: int) -> int:
    if s == "S01":
        return 2
    if s == "S02":
        return 0 if t <= 3 else 1
    if s == "S03":
        return 1
    return 0


# --- Parametres propres a M5 ----------------------------------------------------------------------
CONSO = {"P01": 1.5, "P02": 2.5, "P03": 3.0, "P04": 1.2, "P05": 5.0, "P06": 1.2,
         "P07": 9.0, "P08": 5.0, "P09": 2.5, "P10": 1.2, "P11": 0.8, "P12": 0.3}   # kg/personne/mois
PRIX = {"P01": 4.2, "P02": 1.6, "P03": 0.9, "P04": 6.0, "P05": 1.4, "P06": 1.4,
        "P07": 2.0, "P08": 3.5, "P09": 20.0, "P10": 6.5, "P11": 8.0, "P12": 10.0}  # DT/kg
DUREE = {"P01": 12, "P02": 12, "P03": 12, "P04": 12, "P05": 0, "P06": 12,
         "P07": 0, "P08": 1, "P09": 2, "P10": 1, "P11": 12, "P12": 12}            # mois
DONS = [("P01", 3, 150), ("P03", 3, 200), ("P04", 3, 60), ("P05", 3, 300), ("P06", 3, 80),
        ("P11", 9, 120), ("P12", 9, 150), ("P08", 12, 200), ("P04", 12, 50)]       # kg
FOURNISSEUR = {"P01": "F02", "P02": "F02", "P03": "F02", "P04": "F03", "P05": "F06", "P06": "F02",
               "P07": "F05", "P08": "F05", "P09": "F07", "P10": "F07", "P11": "F09", "P12": "F10"}


def generer(dossier_module: Path = ICI, seed: int = SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    test_inputs = dossier_module / "test_inputs"
    test_inputs.mkdir(parents=True, exist_ok=True)
    T = range(1, NB_PERIODES + 1)
    P = [p[0] for p in PRODUITS]
    froid = {p[0]: p[4] for p in PRODUITS}
    S = [s[0] for s in SITES]

    sites = pd.DataFrame(SITES, columns=["site_id", "nom", "ville", "lat", "lon", "niveau", "capacite_kg",
                                         "capacite_froid_kg", "cout_fixe_dt"])
    produits = pd.DataFrame(PRODUITS, columns=["produit_id", "nom", "famille", "unite", "besoin_froid"])
    base_cap = {s[0]: (s[6], s[7]) for s in SITES}

    # --- Reseau (M1) ---------------------------------------------------------------------------
    reseau_l = []
    for s in S:
        for t in T:
            n = niveau_site(s, t)
            f = FACTEUR_NIVEAU[n]
            reseau_l.append((s, t, n, int(n > 0), round(base_cap[s][0] * f, 1), round(base_cap[s][1] * f, 1)))
    reseau = pd.DataFrame(reseau_l, columns=["site_id", "periode", "niveau_capacite", "ouvert",
                                             "capacite_kg", "capacite_froid_kg"])
    ouvert = {(s, t): o for s, t, _, o, *_ in reseau_l}
    affectation = pd.DataFrame([(v, a, b) for v, (a, b) in AFFECTATION.items()],
                               columns=["village_id", "site_principal", "site_secours"])

    # --- Demande (M2) ---------------------------------------------------------------------------
    lignes = []
    for v, pop in POPULATION.items():
        for p in P:
            for t in T:
                rentree = 3.0 if (p == "P12" and t == 9) else 1.0
                q = pop * CONSO[p] * SAISON[t - 1] * rentree * rng.normal(1.0, 0.05)
                lignes.append((v, p, t, round(max(q, 0.0), 3)))
    demande = pd.DataFrame(lignes, columns=["village_id", "produit_id", "periode", "quantite_kg"])

    # Demande par site apres reroutage
    d: dict[tuple, float] = {}
    for v, p, t, q in lignes:
        s1, s2 = AFFECTATION[v]
        s = s1 if ouvert[(s1, t)] else s2
        d[(s, p, t)] = d.get((s, p, t), 0.0) + q

    def dem(s, p, t):
        return d.get((s, p, t), 0.0)

    S_ouverts = [s for s in S if any(ouvert[(s, t)] for t in T)]

    # --- Dons (M4) : repartis au prorata de la demande des sites ----------------------------------
    dons = pd.DataFrame(DONS, columns=["produit_id", "periode", "quantite_kg"])
    part_dons: dict[tuple, float] = {}
    for p, t, q in DONS:
        tot = sum(dem(s, p, t) for s in S_ouverts)
        for s in S_ouverts:
            if tot > 0:
                part_dons[(s, p, t)] = part_dons.get((s, p, t), 0.0) + q * dem(s, p, t) / tot

    # --- Parametres de stock ------------------------------------------------------------------------
    params_l = []
    for p in P:
        moy = np.mean([np.mean([dem(s, p, t) for t in T]) for s in S_ouverts])
        if froid[p]:
            h, k = 0.15 + 0.01 * PRIX[p], float(rng.integers(40, 61))
        elif DUREE[p] >= 6:
            h, k = 0.03 + 0.01 * PRIX[p], float(rng.integers(60, 101))
        else:
            h, k = 0.05 + 0.01 * PRIX[p], float(rng.integers(40, 61))
        ss = 0.15 * moy if DUREE[p] >= 6 else (0.05 * moy if DUREE[p] >= 2 else 0.0)
        params_l.append((p, DUREE[p], round(h, 3), k, float(round(ss / 5) * 5),
                         round(PRIX[p] + 0.1, 2), round(3 * PRIX[p] + 5, 2)))
    stock_params = pd.DataFrame(params_l, columns=[
        "produit_id", "duree_vie_periodes", "cout_stock_kg", "cout_lancement",
        "stock_secu_kg", "cout_perte_kg", "penalite_rupture_kg"])

    # --- Stock initial ------------------------------------------------------------------------------
    init_l = []
    for s in S:
        for p in P:
            if not ouvert[(s, 1)] or DUREE[p] == 0:
                q = 0.0
            elif DUREE[p] >= 6:
                q = dem(s, p, 1) * rng.uniform(0.2, 0.6)
            else:
                q = dem(s, p, 1) * rng.uniform(0.05, 0.15)
            init_l.append((s, p, round(q, 1)))
    stock_initial = pd.DataFrame(init_l, columns=["site_id", "produit_id", "stock_kg"])
    i0 = {(s, p): q for s, p, q in init_l}

    # --- Achats (M4) : demande nette des dons -------------------------------------------------------------
    def net(s, p, t):
        return max(0.0, dem(s, p, t) - part_dons.get((s, p, t), 0.0))

    achats_l = []
    for s in S_ouverts:
        for p in P:
            if DUREE[p] >= 6:
                cycle = int(rng.choice([2, 3]))
                plan, deja = {}, i0[(s, p)]
                for t in range(1, NB_PERIODES + 1, cycle):
                    besoin = sum(net(s, p, u) for u in range(t, min(t + cycle, NB_PERIODES + 1)))
                    besoin, deja = max(besoin - deja, 0.0), max(deja - besoin, 0.0)
                    plan[t] = besoin * rng.uniform(1.0, 1.05)
            else:
                plan = {t: net(s, p, t) * rng.uniform(0.97, 1.05) for t in T}
            for t, q in plan.items():
                if q > 0.05:
                    cout = q * PRIX[p] * rng.uniform(0.97, 1.03)
                    achats_l.append((FOURNISSEUR[p], s, p, t, round(q, 2), round(cout, 2)))
    achats = pd.DataFrame(achats_l, columns=["fournisseur_id", "site_id", "produit_id", "periode",
                                             "quantite_kg", "cout_dt"])

    fichiers = {
        dossier_module / "stock_params.csv": stock_params,
        dossier_module / "stock_initial.csv": stock_initial,
        test_inputs / "achats.csv": achats,
        test_inputs / "dons.csv": dons,
        test_inputs / "reseau.csv": reseau,
        test_inputs / "affectation.csv": affectation,
        test_inputs / "demande.csv": demande,
        test_inputs / "sites_candidats.csv": sites,
        test_inputs / "produits.csv": produits,
    }
    for chemin, df in fichiers.items():
        df.to_csv(chemin, index=False, encoding="utf-8")
    return {chemin.stem: df for chemin, df in fichiers.items()}


if __name__ == "__main__":
    for nom, df in generer().items():
        print(f"{nom:<16} {len(df):>5} lignes")
