"""Generateur de donnees synthetiques pour le Module 5 (Stocks).

Produit, avec une graine fixe (SEED = 42) :

    data/module_5/stock_params.csv
    data/module_5/stock_initial.csv
    data/module_5/test_inputs/achats.csv            (imite la sortie de M4)
    data/module_5/test_inputs/reseau.csv            (imite la sortie de M1)
    data/module_5/test_inputs/affectation.csv       (imite la sortie de M1)
    data/module_5/test_inputs/demande.csv           (imite la sortie de M2)
    data/module_5/test_inputs/sites_candidats.csv   (en attendant data/master/)
    data/module_5/test_inputs/produits.csv          (en attendant data/master/)

Instance : 6 sites, 10 villages, 15 produits (9 secs, 6 froids), 12 mois.

Hypotheses (toutes synthetiques, ordres de grandeur plausibles pour la Tunisie) :
- Un village SOS compte 80 a 140 personnes (enfants + meres SOS + personnel loge).
- Consommation mensuelle par personne (kg) : voir PRODUITS ci-dessous
  (semoule 3, pates 2.5, legumes frais 10, lait frais 3, ...).
- Saisonnalite mensuelle : hausse en fevrier-mars (Ramadan / Aid) et en septembre
  (rentree), baisse en juillet-aout (camps d'ete). Bruit multiplicatif N(1, 0.05).
- Prix unitaires (DT/kg) : ordres de grandeur du marche tunisien.
- Cout de stockage h (DT/kg/mois) : sec = 0.03 + 1 % du prix ; froid = 0.15 + 1 % du prix
  (energie de la chambre froide).
- Cout de lancement K (DT/commande) : sec 60-100, froid 40-60 (transport + manutention).
- Penalite de rupture = 3 x prix + 5 DT/kg (un enfant prive de repas coute tres cher).
- Cout de perte = prix + 0.1 DT/kg (valeur perdue + elimination).
- Duree de vie (en mois) : secs 6-12, viande/poulet congeles 2-3, yaourt 1,
  lait frais et legumes frais 0 (consommes dans le mois).
- Stock de securite : 15 % de la demande mensuelle moyenne d'un site pour les
  produits secs, 5 % pour les froids de duree >= 2, 0 sinon.
- Reseau (M1) : tous les sites ouverts, sauf S06 ferme en juillet-aout (travaux) ;
  S02 passe au niveau de capacite 1.25 a partir de juillet (extension).
- Capacites : secs = 1.8 a 2.4 x pic mensuel de demande seche du site ;
  froid = 1.25 a 1.5 x pic mensuel de demande froide (demande reroutee incluse).
- Achats (M4) : produits secs achetes par lots couvrant 2 ou 3 mois (+0 a 5 %),
  produits froids achetes chaque mois (-3 a +5 %). Les achats couvrent la demande
  du site apres reroutage.
- Stock initial : secs 20-60 % d'un mois de demande, froids (duree >= 1)
  5-15 %, 0 pour les produits a duree 0.

Usage : python data/module_5/generate_test_data.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
NB_PERIODES = 12

ICI = Path(__file__).resolve().parent
TEST_INPUTS = ICI / "test_inputs"

# produit_id, nom, famille, besoin_froid, conso kg/pers/mois, prix DT/kg, duree de vie (mois)
PRODUITS = [
    ("P01", "semoule", "cereales", 0, 3.0, 0.9, 12),
    ("P02", "pates alimentaires", "cereales", 0, 2.5, 1.6, 12),
    ("P03", "riz", "cereales", 0, 1.0, 4.2, 12),
    ("P04", "huile vegetale", "matieres_grasses", 0, 1.5, 6.0, 12),
    ("P05", "sucre", "epicerie", 0, 1.5, 1.4, 12),
    ("P06", "lait uht", "produits_laitiers", 0, 4.0, 1.5, 6),
    ("P07", "concentre de tomate", "conserves", 0, 0.6, 7.0, 12),
    ("P08", "pois chiches", "legumineuses", 0, 0.6, 4.5, 12),
    ("P09", "farine", "cereales", 0, 1.2, 1.0, 6),
    ("P10", "lait frais pasteurise", "produits_laitiers", 1, 3.0, 1.4, 0),
    ("P11", "yaourt", "produits_laitiers", 1, 2.0, 5.0, 1),
    ("P12", "viande bovine congelee", "viandes", 1, 1.0, 38.0, 3),
    ("P13", "poulet congele", "viandes", 1, 2.0, 10.5, 2),
    ("P14", "legumes frais", "fruits_legumes", 1, 10.0, 2.0, 0),
    ("P15", "fromage", "produits_laitiers", 1, 0.4, 22.0, 2),
]

SITES = [
    ("S01", "depot tunis", "Tunis"),
    ("S02", "depot sousse", "Sousse"),
    ("S03", "depot sfax", "Sfax"),
    ("S04", "depot kairouan", "Kairouan"),
    ("S05", "depot gabes", "Gabes"),
    ("S06", "depot siliana", "Siliana"),
]

# village -> (site principal, site de secours)
AFFECTATION = {
    "V01": ("S01", "S02"),
    "V02": ("S01", "S06"),
    "V03": ("S02", "S01"),
    "V04": ("S02", "S04"),
    "V05": ("S03", "S02"),
    "V06": ("S03", "S05"),
    "V07": ("S04", "S02"),
    "V08": ("S05", "S03"),
    "V09": ("S05", "S03"),
    "V10": ("S06", "S01"),
}

# Saisonnalite mensuelle (janvier -> decembre)
SAISON = [1.00, 1.08, 1.05, 1.00, 1.00, 0.95, 0.85, 0.85, 1.05, 1.00, 1.00, 1.02]


def generer(dossier_module: Path = ICI, seed: int = SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    test_inputs = dossier_module / "test_inputs"
    test_inputs.mkdir(parents=True, exist_ok=True)
    T = range(1, NB_PERIODES + 1)

    produits = pd.DataFrame(
        [(p, n, f, b) for p, n, f, b, *_ in PRODUITS],
        columns=["produit_id", "nom", "famille", "besoin_froid"],
    )
    info = {p[0]: p for p in PRODUITS}
    secs = [p[0] for p in PRODUITS if p[3] == 0]
    froids = [p[0] for p in PRODUITS if p[3] == 1]

    # --- Demande par village (M2) ------------------------------------------------
    population = {v: int(rng.integers(80, 141)) for v in AFFECTATION}
    lignes = []
    for v in AFFECTATION:
        for pid, *_ in PRODUITS:
            conso = info[pid][4]
            for t in T:
                q = population[v] * conso * SAISON[t - 1] * rng.normal(1.0, 0.05)
                lignes.append((v, pid, t, round(max(q, 0.0), 1)))
    demande = pd.DataFrame(lignes, columns=["village_id", "produit_id", "periode", "quantite_kg"])

    # --- Reseau et affectation (M1) ---------------------------------------------
    reseau_l = []
    for s, *_ in SITES:
        for t in T:
            ouvert = 0 if (s == "S06" and t in (7, 8)) else 1
            niveau = 1.25 if (s == "S02" and t >= 7) else 1.0
            reseau_l.append((s, t, niveau, ouvert))
    reseau = pd.DataFrame(reseau_l, columns=["site_id", "periode", "niveau_capacite", "ouvert"])
    ouvert = {(s, t): o for s, t, _, o in reseau_l}
    affectation = pd.DataFrame(
        [(v, a, b) for v, (a, b) in AFFECTATION.items()],
        columns=["village_id", "site_principal", "site_secours"],
    )

    # --- Demande par site apres reroutage -----------------------------------------
    d: dict[tuple, float] = {}
    for v, pid, t, q in lignes:
        s1, s2 = AFFECTATION[v]
        s = s1 if ouvert[(s1, t)] else s2
        d[(s, pid, t)] = d.get((s, pid, t), 0.0) + q

    def dem(s, pid, t):
        return d.get((s, pid, t), 0.0)

    # --- Capacites (sites candidats) ---------------------------------------------
    sites_l = []
    for s, nom, ville in SITES:
        pic_sec = max(sum(dem(s, p, t) for p in secs) for t in T)
        pic_froid = max(sum(dem(s, p, t) for p in froids) for t in T)
        cap = round(pic_sec * rng.uniform(1.8, 2.4), -2)
        cap_f = round(pic_froid * rng.uniform(1.25, 1.5), -2)
        sites_l.append((s, nom, ville, cap, cap_f))
    sites = pd.DataFrame(sites_l, columns=["site_id", "nom", "ville", "capacite_kg", "capacite_froid_kg"])

    # --- Parametres de stock -------------------------------------------------------
    moy_site = {
        pid: np.mean([np.mean([dem(s, pid, t) for t in T]) for s, *_ in SITES]) for pid in info
    }
    params_l = []
    for pid, nom, fam, froid, conso, prix, duree in PRODUITS:
        if froid:
            h = 0.15 + 0.01 * prix
            k = float(rng.integers(40, 61))
            ss = round(0.05 * moy_site[pid] / 5) * 5 if duree >= 2 else 0
        else:
            h = 0.03 + 0.01 * prix
            k = float(rng.integers(60, 101))
            ss = round(0.15 * moy_site[pid] / 5) * 5
        params_l.append((pid, duree, round(h, 3), k, float(ss), round(prix + 0.1, 2), round(3 * prix + 5, 2)))
    stock_params = pd.DataFrame(
        params_l,
        columns=["produit_id", "duree_vie_periodes", "cout_stock_kg", "cout_lancement",
                 "stock_secu_kg", "cout_perte_kg", "penalite_rupture_kg"],
    )

    # --- Stock initial ---------------------------------------------------------------
    init_l = []
    for s, *_ in SITES:
        for pid in info:
            duree, froid = info[pid][6], info[pid][3]
            if froid and duree == 0:
                q = 0.0
            elif froid:
                q = dem(s, pid, 1) * rng.uniform(0.05, 0.15)
            else:
                q = dem(s, pid, 1) * rng.uniform(0.2, 0.6)
            init_l.append((s, pid, round(q, 1)))
    stock_initial = pd.DataFrame(init_l, columns=["site_id", "produit_id", "stock_kg"])
    i0 = {(s, p): q for s, p, q in init_l}

    # --- Achats (M4) --------------------------------------------------------------------
    fournisseur = {
        "cereales": "F01", "matieres_grasses": "F02", "epicerie": "F02", "conserves": "F02",
        "legumineuses": "F01", "produits_laitiers": "F04", "viandes": "F05", "fruits_legumes": "F03",
    }
    achats_l = []
    for s, *_ in SITES:
        for pid, nom, fam, froid, conso, prix, duree in PRODUITS:
            if froid:
                plan = {t: dem(s, pid, t) * rng.uniform(0.97, 1.05) for t in T}
            else:
                cycle = int(rng.choice([2, 3]))
                plan = {}
                for t in range(1, NB_PERIODES + 1, cycle):
                    besoin = sum(dem(s, pid, u) for u in range(t, min(t + cycle, NB_PERIODES + 1)))
                    if t == 1:
                        besoin = max(besoin - i0[(s, pid)], 0.0)
                    plan[t] = besoin * rng.uniform(1.0, 1.05)
            for t, q in plan.items():
                if q > 0.05:
                    cout = q * prix * rng.uniform(0.97, 1.03)
                    achats_l.append((fournisseur[fam], s, pid, t, round(q, 1), round(cout, 2)))
    achats = pd.DataFrame(
        achats_l, columns=["fournisseur_id", "site_id", "produit_id", "periode", "quantite_kg", "cout_dt"]
    )

    fichiers = {
        dossier_module / "stock_params.csv": stock_params,
        dossier_module / "stock_initial.csv": stock_initial,
        test_inputs / "achats.csv": achats,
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
    tables = generer()
    for nom, df in tables.items():
        print(f"{nom:<16} {len(df):>5} lignes")
