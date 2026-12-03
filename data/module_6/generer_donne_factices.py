"""Genere les fichiers d'entree FACTICES des autres modules, pour tester M6 seul.

Ces fichiers imitent le contrat d'echange (M1, M2, M5). Ils seront remplaces par
les vraies sorties des modules lors de l'integration.
Les valeurs sont des hypotheses de prototype (graine fixe : reproductible).

Usage (depuis la racine du depot) :
    python data/module_6/generer_donnees_factices.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

GRAINE = 42
SORTIE = Path(__file__).resolve().parent / "factices"

VILLAGES = ["V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08"]
SITES = ["S01", "S02", "S03", "S04", "S05"]
PRODUITS = [f"P{i:02d}" for i in range(1, 13)]
PERIODES = list(range(1, 13))

# Nombre d'enfants par village (hypothese)
ENFANTS = dict(zip(VILLAGES, [90, 70, 60, 55, 40, 50, 45, 35]))

# kg par enfant et par mois pour chaque produit (hypothese)
KG_ENFANT_MOIS = dict(zip(PRODUITS, [2.5, 2.0, 3.0, 1.2, 4.0, 1.0, 12.0, 8.0, 5.0, 2.5, 0.8, 0.6]))

# Facteur saisonnier alimentaire par mois (Ramadan en periode 4, fetes en periode 12)
SAISON = dict(zip(PERIODES, [1.0, 1.0, 1.05, 1.30, 1.10, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.15]))

# Affectation village -> (site principal, site de secours)
AFFECTATION = {
    "V01": ("S01", "S05"),
    "V02": ("S02", "S04"),
    "V03": ("S03", "S02"),
    "V04": ("S01", "S04"),
    "V05": ("S01", "S02"),
    "V06": ("S04", "S01"),
    "V07": ("S02", "S03"),
    "V08": ("S03", "S04"),
}

# Niveau de remplissage moyen de chaque site par rapport a la demande de ses villages
# (< 1 : penurie volontaire, de facon inegale entre les sites)
REMPLISSAGE_SITE = {"S01": 0.95, "S02": 0.60, "S03": 0.80, "S04": 0.70, "S05": 0.40}


def main():
    rng = np.random.default_rng(GRAINE)
    SORTIE.mkdir(parents=True, exist_ok=True)

    # demande.csv (M2)
    lignes = []
    for v in VILLAGES:
        for p in PRODUITS:
            for t in PERIODES:
                if p == "P12":  # fournitures scolaires : pic a la rentree (periode 9)
                    saison = 3.0 if t == 9 else 0.7
                elif p == "P11":  # hygiene : stable
                    saison = 1.0
                else:
                    saison = SAISON[t]
                q = ENFANTS[v] * KG_ENFANT_MOIS[p] * saison * rng.uniform(0.95, 1.05)
                lignes.append((v, p, t, round(q, 1)))
    demande = pd.DataFrame(lignes, columns=["village_id", "produit_id", "periode", "quantite_kg"])
    demande.to_csv(SORTIE / "demande.csv", index=False, encoding="utf-8")

    # affectation.csv (M1)
    aff = pd.DataFrame(
        [(v, a, b) for v, (a, b) in AFFECTATION.items()],
        columns=["village_id", "site_principal", "site_secours"],
    )
    aff.to_csv(SORTIE / "affectation.csv", index=False, encoding="utf-8")

    # reseau.csv (M1) : tous les sites ouverts
    reseau = pd.DataFrame(
        [(s, t, 2, 1) for s in SITES for t in PERIODES],
        columns=["site_id", "periode", "niveau_capacite", "ouvert"],
    )
    reseau.to_csv(SORTIE / "reseau.csv", index=False, encoding="utf-8")

    # stocks.csv (M5) : stock lie a la demande des villages dont le site est principal
    # (S05 n'est principal d'aucun village : on le dimensionne sur V01, dont il est le secours)
    dem_idx = demande.set_index(["village_id", "produit_id", "periode"])["quantite_kg"]
    lignes = []
    for s in SITES:
        villages_site = [v for v, (a, _) in AFFECTATION.items() if a == s] or ["V01"]
        for p in PRODUITS:
            for t in PERIODES:
                besoin = sum(dem_idx[(v, p, t)] for v in villages_site)
                dispo = besoin * REMPLISSAGE_SITE[s] * rng.uniform(0.85, 1.10)
                debut = round(dispo * 0.4, 1)
                entree = round(dispo * 0.6, 1)
                sortie = round((debut + entree) * 0.5, 1)  # decision de M5, non utilisee par M6
                lignes.append((s, p, t, debut, entree, sortie, round(debut + entree - sortie, 1)))
    stocks = pd.DataFrame(
        lignes,
        columns=["site_id", "produit_id", "periode", "stock_debut_kg", "entree_kg", "sortie_kg", "stock_fin_kg"],
    )
    stocks.to_csv(SORTIE / "stocks.csv", index=False, encoding="utf-8")

    print(f"Fichiers factices ecrits dans {SORTIE}")
    print(f"  demande : {len(demande)} lignes | stocks : {len(stocks)} lignes | reseau : {len(reseau)} lignes")


if __name__ == "__main__":
    main()