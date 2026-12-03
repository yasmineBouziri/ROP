"""Génère les données maîtres (proposition M1) et les données du module 1.

Exécution : python scripts/generer_donnees.py

Les valeurs sont des hypothèses de prototype documentées dans
README_module_1.md (section Données). La seule partie aléatoire est le bruit
de la demande factice, avec une graine fixe pour la reproductibilité.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from config.settings import MASTER_DATA_DIR, get_module_data_dir  # noqa: E402

GRAINE = 42
FACTEUR_ROUTE = 1.3      # distance routière ≈ vol d'oiseau × 1,3
VITESSE_KMH = 65.0       # vitesse moyenne camion (routes nationales)

# --------------------------------------------------------------------------
# Données maîtres
# --------------------------------------------------------------------------
VILLAGES = [
    # village_id, nom, gouvernorat, lat, lon, population, statut
    ("V01", "Village SOS Gammarth", "Tunis", 36.918, 10.287, 150, "reel"),
    ("V02", "Village SOS Akouda", "Sousse", 35.869, 10.565, 120, "reel"),
    ("V03", "Village SOS Mahres", "Sfax", 34.529, 10.500, 110, "reel"),
    ("V04", "Village SOS Siliana", "Siliana", 36.085, 9.370, 100, "reel"),
    ("V05", "Foyer Zaghouan", "Zaghouan", 36.402, 10.143, 80, "fictif"),
    ("V06", "Foyer Le Kef", "Le Kef", 36.174, 8.705, 90, "fictif"),
    ("V07", "Foyer Mahdia", "Mahdia", 35.504, 11.062, 85, "fictif"),
    ("V08", "Foyer Gafsa", "Gafsa", 34.425, 8.784, 95, "fictif"),
]

SITES = [
    # site_id, nom, ville, lat, lon, niveau (actuel), capacite_kg, capacite_froid_kg, cout_fixe_dt
    ("S01", "Entrepot central Ben Arous", "Ben Arous", 36.753, 10.219, 2, 12000, 4000, 4500),
    ("S02", "Depot Sousse", "Sousse", 35.825, 10.608, 0, 10000, 3500, 3200),
    ("S03", "Depot Sfax", "Sfax", 34.740, 10.760, 0, 10000, 3500, 3000),
    ("S04", "Depot Kairouan", "Kairouan", 35.678, 10.096, 0, 8000, 2500, 2500),
    ("S05", "Depot Bizerte", "Bizerte", 37.274, 9.873, 0, 8000, 2500, 2700),
]

PRODUITS = [
    # produit_id, nom, famille, unite, besoin_froid, kg_par_enfant_mois (pour la demande factice)
    ("P01", "Riz", "sec", "kg", 0, 1.5),
    ("P02", "Pates", "sec", "kg", 0, 2.0),
    ("P03", "Semoule", "sec", "kg", 0, 2.5),
    ("P04", "Huile", "sec", "kg", 0, 1.0),
    ("P05", "Lait", "frais", "kg", 1, 9.0),
    ("P06", "Sucre", "sec", "kg", 0, 1.0),
    ("P07", "Legumes", "frais", "kg", 0, 9.0),
    ("P08", "Fruits", "frais", "kg", 0, 6.0),
    ("P09", "Viande et volaille", "frais", "kg", 1, 3.0),
    ("P10", "Oeufs", "frais", "kg", 1, 1.5),
    ("P11", "Hygiene", "non_alim", "kg", 0, 1.0),
    ("P12", "Fournitures scolaires", "non_alim", "kg", 0, 0.5),
]

# Horizon janvier-décembre 2027 : Ramadan ≈ fév.-mars, Aïd al-Adha ≈ mai,
# été (camps de vacances) en légère baisse, rentrée scolaire en septembre.
PERIODES = [
    (1, "Janvier", 1.00), (2, "Fevrier", 1.10), (3, "Mars", 1.15),
    (4, "Avril", 1.00), (5, "Mai", 1.05), (6, "Juin", 1.00),
    (7, "Juillet", 0.95), (8, "Aout", 0.95), (9, "Septembre", 1.10),
    (10, "Octobre", 1.00), (11, "Novembre", 1.00), (12, "Decembre", 1.05),
]

# --------------------------------------------------------------------------
# Données propres au module 1
# --------------------------------------------------------------------------
NIVEAUX = [
    # niveau, libelle, facteur_capacite, facteur_cout_fixe, facteur_investissement (cumulés)
    (1, "petit", 1.0, 1.0, 1.0),
    (2, "moyen", 2.0, 1.6, 1.7),
    (3, "grand", 3.5, 2.3, 2.6),
]

INVESTISSEMENT = [
    # site_id, cout_ouverture_dt (niveau 1), niveau_max
    ("S01", 90000, 3),
    ("S02", 80000, 3),
    ("S03", 75000, 3),
    ("S04", 60000, 2),
    ("S05", 65000, 2),
]

INDISPONIBILITES = [
    # site_id, periode_debut, periode_fin, motif
    ("S01", 8, 8, "maintenance chambre froide"),
]


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def ecrire(df: pd.DataFrame, chemin: Path) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(chemin, index=False, encoding="utf-8")
    print(f"  {chemin.relative_to(RACINE)} ({len(df)} lignes)")


def main() -> None:
    rng = np.random.default_rng(GRAINE)
    m1 = get_module_data_dir(1)

    villages = pd.DataFrame(VILLAGES, columns=[
        "village_id", "nom", "gouvernorat", "lat", "lon", "population", "statut"])
    sites = pd.DataFrame(SITES, columns=[
        "site_id", "nom", "ville", "lat", "lon", "niveau",
        "capacite_kg", "capacite_froid_kg", "cout_fixe_dt"])
    produits = pd.DataFrame([p[:5] for p in PRODUITS], columns=[
        "produit_id", "nom", "famille", "unite", "besoin_froid"])
    periodes = pd.DataFrame(PERIODES, columns=["periode", "libelle", "facteur_saisonnier"])

    noeuds = [(v[0], v[3], v[4]) for v in VILLAGES] + [(s[0], s[3], s[4]) for s in SITES]
    lignes = []
    for o, lat1, lon1 in noeuds:
        for d, lat2, lon2 in noeuds:
            if o == d:
                continue
            km = round(haversine_km(lat1, lon1, lat2, lon2) * FACTEUR_ROUTE, 1)
            lignes.append((o, d, km, round(km / VITESSE_KMH * 60)))
    distances = pd.DataFrame(lignes, columns=["origine", "destination", "km", "minutes"])

    print("Données maîtres :")
    ecrire(villages, MASTER_DATA_DIR / "villages.csv")
    ecrire(sites, MASTER_DATA_DIR / "sites_candidats.csv")
    ecrire(produits, MASTER_DATA_DIR / "produits.csv")
    ecrire(periodes, MASTER_DATA_DIR / "periodes.csv")
    ecrire(distances, MASTER_DATA_DIR / "distances.csv")

    print("Module 1 :")
    ecrire(pd.DataFrame(NIVEAUX, columns=[
        "niveau", "libelle", "facteur_capacite", "facteur_cout_fixe",
        "facteur_investissement"]), m1 / "niveaux.csv")
    ecrire(pd.DataFrame(INVESTISSEMENT, columns=[
        "site_id", "cout_ouverture_dt", "niveau_max"]), m1 / "investissements_sites.csv")
    ecrire(pd.DataFrame(INDISPONIBILITES, columns=[
        "site_id", "periode_debut", "periode_fin", "motif"]), m1 / "indisponibilites.csv")

    # Demande factice (remplacée par outputs/<scenario>/module_2/demande.csv dès que M2 l'écrit)
    lignes = []
    for v in VILLAGES:
        for p in PRODUITS:
            for periode, _, facteur in PERIODES:
                bruit = rng.normal(1.0, 0.03)
                q = v[5] * p[5] * facteur * bruit
                lignes.append((v[0], p[0], periode, round(q, 1)))
    ecrire(pd.DataFrame(lignes, columns=["village_id", "produit_id", "periode", "quantite_kg"]),
           m1 / "fictifs" / "demande.csv")


if __name__ == "__main__":
    main()
