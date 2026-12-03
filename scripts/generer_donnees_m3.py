"""Génère les jeux de données par défaut du module M3 (menus) à partir du fichier maître produits.csv.

Exécution (depuis la racine du projet) :  python scripts/generer_donnees_m3.py
Les valeurs sont des ordres de grandeur documentés dans data/module_3/README_donnees.md.
Aucun tirage aléatoire : le script produit toujours les mêmes fichiers.
"""
from pathlib import Path
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
M3 = RACINE / "data" / "module_3"
MASTER = RACINE / "data" / "master"
M3.mkdir(parents=True, exist_ok=True)
MASTER.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- produits : fichier maître commun (lecture seule)
# data/master/produits.csv appartient aux données maîtres (cadrage : « pas de copie divergente »).
# M3 ne l'écrit pas : il en lit seulement les produits alimentaires (familles sec et frais).
produits = pd.read_csv(MASTER / "produits.csv")
ALIMENTAIRES = set(produits.loc[produits["famille"] != "non_alim", "produit_id"])

# ---------------------------------------------------------------- denrees (composition pour 100 g, prix DT/kg)
# colonnes : produit_id, nom, groupe, prix_kg, kcal, prot (g), lip (g), gluc (g), fibres (g), ca (mg), fe (mg), vitc (mg)
# Ordres de grandeur : tables de composition usuelles ; prix de détail tunisiens approximatifs.
D = [
    ("P01", "Riz", "cereales_feculents", 2.40, 350, 7.0, 0.6, 78.0, 1.3, 10, 0.8, 0),
    ("P02", "Pates", "cereales_feculents", 1.60, 355, 12.5, 1.5, 71.0, 3.0, 20, 1.3, 0),
    ("P03", "Semoule", "cereales_feculents", 1.10, 360, 12.0, 1.5, 72.0, 4.0, 20, 1.5, 0),
    ("P04", "Huile", "matieres_grasses", 6.00, 900, 0.0, 100.0, 0.0, 0.0, 1, 0.1, 0),
    ("P05", "Lait", "laitiers", 1.35, 46, 3.3, 1.6, 4.8, 0.0, 120, 0.04, 1),
    ("P06", "Sucre", "sucres", 1.40, 400, 0.0, 0.0, 100.0, 0.0, 1, 0.1, 0),
    ("P07", "Legumes", "legumes", 2.00, 30, 1.5, 0.2, 5.0, 2.5, 40, 1.0, 20),
    ("P08", "Fruits", "fruits", 3.00, 50, 0.7, 0.2, 11.0, 2.0, 25, 0.3, 30),
    ("P09", "Viande et volaille", "proteines_animales", 14.00, 170, 20.0, 10.0, 0.0, 0.0, 12, 2.0, 0),
    ("P10", "Oeufs", "proteines_animales", 7.00, 140, 12.5, 9.5, 0.5, 0.0, 55, 1.8, 0),
]
denrees = pd.DataFrame(D, columns=["produit_id", "nom", "groupe", "prix_kg", "kcal_100g", "prot_100g",
                                   "lip_100g", "gluc_100g", "fibres_100g", "ca_100g", "fe_100g", "vitc_100g"])
assert set(denrees["produit_id"]) <= ALIMENTAIRES, "denrees.csv doit utiliser les produit_id de produits.csv"
denrees.to_csv(M3 / "denrees.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- normes journalières par tranche d'âge
# nutriment : kcal (kcal), prot/lip/fibres (g), ca/fe/vitc (mg). max vide = pas de borne haute.
# Tranches d'âge : celles de data/module_2/effectifs.csv (M2 lit menus.csv par tranche).
N = {
    "0-3":   {"kcal": (1000, 1400), "prot": (13, 50), "lip": (35, 55), "fibres": (10, None), "ca": (500, 2500), "fe": (7, 40), "vitc": (15, None)},
    "4-6":   {"kcal": (1350, 1650), "prot": (20, 60), "lip": (40, 65), "fibres": (14, None), "ca": (600, 2500), "fe": (7, 40), "vitc": (30, None)},
    "7-12":  {"kcal": (1800, 2200), "prot": (34, 90), "lip": (55, 85), "fibres": (20, None), "ca": (900, 2500), "fe": (9, 40), "vitc": (35, None)},
    "13-17": {"kcal": (2300, 2800), "prot": (50, 120), "lip": (70, 110), "fibres": (25, None), "ca": (1100, 2500), "fe": (12, 45), "vitc": (40, None)},
}
UNITES = {"kcal": "kcal", "prot": "g", "lip": "g", "fibres": "g", "ca": "mg", "fe": "mg", "vitc": "mg"}
rows = []
for t, d in N.items():
    for n, (mi, ma) in d.items():
        rows.append((t, n, mi, ma, UNITES[n]))
pd.DataFrame(rows, columns=["tranche_age", "nutriment", "min", "max", "unite"]).to_csv(
    M3 / "normes.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- portion maximale par denrée (réalisme)
FACT = {"0-3": 0.7, "4-6": 0.7, "7-12": 1.0, "13-17": 1.3}   # portion relative à la tranche 7-12
MAX_BASE = {"P01": 0.12, "P02": 0.12, "P03": 0.15, "P04": 0.04, "P05": 0.60, "P06": 0.04, "P07": 0.40,
            "P08": 0.30, "P09": 0.12, "P10": 0.06}
rows = [(t, p, round(mx * f, 4)) for t, f in FACT.items() for p, mx in MAX_BASE.items()]
pd.DataFrame(rows, columns=["tranche_age", "produit_id", "max_kg_jour"]).to_csv(
    M3 / "limites_denrees.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- saisonnalité des prix (coefficient multiplicatif)
SAISON = {
    "P07": {12: 1.25, 1: 1.25, 2: 1.20, 3: 1.05, 4: 1.0, 5: 0.95, 6: 0.85, 7: 0.80, 8: 0.80, 9: 0.90, 10: 1.0, 11: 1.10},
    "P08": {12: 0.90, 1: 0.90, 2: 0.95, 3: 1.0, 4: 1.15, 5: 1.10, 6: 0.90, 7: 0.85, 8: 0.85, 9: 1.0, 10: 1.10, 11: 1.0},
    "P09": {3: 1.15, 9: 1.05},                     # pic de demande (Ramadan supposé en période 3, rentrée en 9)
    "P10": {3: 1.10},
    "P05": {6: 1.05, 7: 1.08, 8: 1.08},             # lait plus cher l'été (production plus faible)
}
rows = []
for p in denrees["produit_id"]:
    for t in range(1, 13):
        rows.append((p, t, SAISON.get(p, {}).get(t, 1.0), 1))
pd.DataFrame(rows, columns=["produit_id", "periode", "coef_prix", "disponible"]).to_csv(
    M3 / "saisonnalite.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- menu actuel (solution de base)
MENU_BASE = {"P01": 0.10, "P02": 0.10, "P03": 0.12, "P04": 0.04, "P05": 0.30, "P06": 0.04, "P07": 0.25,
             "P08": 0.15, "P09": 0.10, "P10": 0.05}
rows = [(t, p, round(q * f, 4)) for t, f in FACT.items() for p, q in MENU_BASE.items()]
pd.DataFrame(rows, columns=["tranche_age", "produit_id", "kg_par_enfant_jour"]).to_csv(
    M3 / "menu_actuel.csv", index=False, encoding="utf-8")

print("Données M3 écrites dans", M3)
