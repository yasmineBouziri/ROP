"""Génère les jeux de données par défaut du module M3 (menus) et la copie de test de produits.csv.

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

# ---------------------------------------------------------------- produits (copie de test)
produits = pd.DataFrame([
    ("P01", "Semoule de blé dur", "cereales", "kg", 0),
    ("P02", "Pâtes alimentaires", "cereales", "kg", 0),
    ("P03", "Pain", "cereales", "kg", 0),
    ("P04", "Pommes de terre", "legumes", "kg", 0),
    ("P05", "Lentilles", "legumineuses", "kg", 0),
    ("P06", "Pois chiches", "legumineuses", "kg", 0),
    ("P07", "Lait demi-écrémé", "laitiers", "kg", 1),
    ("P08", "Yaourt nature", "laitiers", "kg", 1),
    ("P09", "Oeufs", "proteines_animales", "kg", 0),
    ("P10", "Poulet", "proteines_animales", "kg", 1),
    ("P11", "Sardines", "proteines_animales", "kg", 1),
    ("P12", "Huile d'olive", "matieres_grasses", "kg", 0),
    ("P13", "Légumes frais", "legumes", "kg", 0),
    ("P14", "Fruits frais", "fruits", "kg", 0),
    ("P15", "Kit hygiène", "hygiene", "kg", 0),
], columns=["produit_id", "nom", "famille", "unite", "besoin_froid"])
produits.to_csv(MASTER / "produits.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- denrees (composition pour 100 g, prix DT/kg)
# colonnes : produit_id, nom, groupe, prix_kg, kcal, prot (g), lip (g), gluc (g), fibres (g), ca (mg), fe (mg), vitc (mg)
D = [
    ("P01", "Semoule de blé dur", "cereales_feculents", 1.10, 360, 12.0, 1.5, 72.0, 4.0, 20, 1.5, 0),
    ("P02", "Pâtes alimentaires", "cereales_feculents", 1.60, 355, 12.5, 1.5, 71.0, 3.0, 20, 1.3, 0),
    ("P03", "Pain", "cereales_feculents", 0.86, 270, 8.5, 1.3, 55.0, 3.5, 20, 1.0, 0),
    ("P04", "Pommes de terre", "cereales_feculents", 1.80, 80, 2.0, 0.1, 17.0, 1.8, 8, 0.4, 12),
    ("P05", "Lentilles", "legumineuses", 5.50, 330, 24.0, 1.5, 48.0, 11.0, 45, 6.5, 2),
    ("P06", "Pois chiches", "legumineuses", 6.20, 350, 19.0, 6.0, 47.0, 12.0, 100, 4.5, 2),
    ("P07", "Lait demi-écrémé", "laitiers", 1.35, 46, 3.3, 1.6, 4.8, 0.0, 120, 0.04, 1),
    ("P08", "Yaourt nature", "laitiers", 3.90, 60, 4.3, 1.8, 5.5, 0.0, 150, 0.1, 1),
    ("P09", "Oeufs", "proteines_animales", 6.80, 140, 12.5, 9.5, 0.5, 0.0, 55, 1.8, 0),
    ("P10", "Poulet", "proteines_animales", 9.00, 150, 20.0, 7.5, 0.0, 0.0, 12, 0.9, 0),
    ("P11", "Sardines", "proteines_animales", 6.00, 150, 20.0, 7.5, 0.0, 0.0, 85, 1.6, 0),
    ("P12", "Huile d'olive", "matieres_grasses", 15.00, 900, 0.0, 100.0, 0.0, 0.0, 1, 0.4, 0),
    ("P13", "Légumes frais", "legumes", 2.20, 25, 1.0, 0.2, 4.0, 1.8, 25, 0.4, 15),
    ("P14", "Fruits frais", "fruits", 3.20, 50, 0.7, 0.2, 11.0, 2.0, 25, 0.2, 30),
]
denrees = pd.DataFrame(D, columns=["produit_id", "nom", "groupe", "prix_kg", "kcal_100g", "prot_100g",
                                   "lip_100g", "gluc_100g", "fibres_100g", "ca_100g", "fe_100g", "vitc_100g"])
denrees.to_csv(M3 / "denrees.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- normes journalières par tranche d'âge
# nutriment : kcal (kcal), prot/lip/fibres (g), ca/fe/vitc (mg). max vide = pas de borne haute.
N = {
    "4-6":   {"kcal": (1350, 1650), "prot": (20, 60), "lip": (40, 65), "fibres": (14, None), "ca": (600, 2500), "fe": (7, 40), "vitc": (30, None)},
    "7-12":  {"kcal": (1800, 2200), "prot": (34, 90), "lip": (55, 85), "fibres": (20, None), "ca": (900, 2500), "fe": (9, 40), "vitc": (35, None)},
    "13-18": {"kcal": (2300, 2800), "prot": (50, 120), "lip": (70, 110), "fibres": (25, None), "ca": (1100, 2500), "fe": (12, 45), "vitc": (40, None)},
}
UNITES = {"kcal": "kcal", "prot": "g", "lip": "g", "fibres": "g", "ca": "mg", "fe": "mg", "vitc": "mg"}
rows = []
for t, d in N.items():
    for n, (mi, ma) in d.items():
        rows.append((t, n, mi, ma, UNITES[n]))
pd.DataFrame(rows, columns=["tranche_age", "nutriment", "min", "max", "unite"]).to_csv(
    M3 / "normes.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- bornes par denrée (acceptabilité, variété)
FACT = {"4-6": 0.7, "7-12": 1.0, "13-18": 1.3}   # portion relative à la tranche 7-12
MAX_BASE = {"P01": 0.12, "P02": 0.10, "P03": 0.20, "P04": 0.20, "P05": 0.06, "P06": 0.05, "P07": 0.50,
            "P08": 0.25, "P09": 0.06, "P10": 0.10, "P11": 0.08, "P12": 0.04, "P13": 0.40, "P14": 0.30}
MIN_BASE = {"P09": 0.017, "P10": 0.03, "P11": 0.02, "P12": 0.015}   # oeufs et poulet ~2 fois/semaine
rows = []
for t, f in FACT.items():
    for p, mx in MAX_BASE.items():
        rows.append((t, p, round(MIN_BASE.get(p, 0.0) * f, 4), round(mx * f, 4)))
pd.DataFrame(rows, columns=["tranche_age", "produit_id", "min_kg_jour", "max_kg_jour"]).to_csv(
    M3 / "limites_denrees.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- règles par groupe d'aliments (kg/enfant/jour)
G = {"legumes": (0.20, None), "fruits": (0.15, None), "laitiers": (0.30, None),
     "proteines_animales": (0.06, 0.20), "legumineuses": (0.02, None),
     "cereales_feculents": (None, 0.45), "matieres_grasses": (None, 0.045)}
rows = []
for t, f in FACT.items():
    for g, (mi, ma) in G.items():
        rows.append((t, g, None if mi is None else round(mi * f, 4), None if ma is None else round(ma * f, 4)))
pd.DataFrame(rows, columns=["tranche_age", "groupe", "min_kg_jour", "max_kg_jour"]).to_csv(
    M3 / "regles_groupes.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- saisonnalité des prix (coefficient multiplicatif)
SAISON = {
    "P13": {12: 1.25, 1: 1.25, 2: 1.20, 3: 1.05, 4: 1.0, 5: 0.95, 6: 0.85, 7: 0.80, 8: 0.80, 9: 0.90, 10: 1.0, 11: 1.10},
    "P14": {12: 0.90, 1: 0.90, 2: 0.95, 3: 1.0, 4: 1.15, 5: 1.10, 6: 0.90, 7: 0.85, 8: 0.85, 9: 1.0, 10: 1.10, 11: 1.0},
    "P04": {12: 1.10, 1: 1.15, 2: 1.15, 3: 1.05, 4: 0.95, 5: 0.90, 6: 0.90, 7: 0.95, 8: 1.0, 9: 1.0, 10: 1.05, 11: 1.05},
    "P11": {12: 1.20, 1: 1.20, 2: 1.15, 3: 1.05, 4: 0.95, 5: 0.90, 6: 0.85, 7: 0.85, 8: 0.90, 9: 1.0, 10: 1.05, 11: 1.15},
    "P10": {3: 1.15, 9: 1.05},                     # pic de demande (Ramadan supposé en période 3, rentrée en 9)
    "P07": {6: 1.05, 7: 1.08, 8: 1.08},             # lait plus cher l'été (production plus faible)
    "P08": {6: 1.05, 7: 1.08, 8: 1.08},
}
rows = []
for p in denrees["produit_id"]:
    for t in range(1, 13):
        rows.append((p, t, SAISON.get(p, {}).get(t, 1.0), 1))
pd.DataFrame(rows, columns=["produit_id", "periode", "coef_prix", "disponible"]).to_csv(
    M3 / "saisonnalite.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- menu actuel (solution de base)
MENU_BASE = {"P01": 0.12, "P02": 0.10, "P03": 0.20, "P04": 0.15, "P05": 0.02, "P06": 0.02, "P07": 0.25,
             "P08": 0.125, "P09": 0.05, "P10": 0.10, "P11": 0.0, "P12": 0.04, "P13": 0.25, "P14": 0.15}
rows = [(t, p, round(q * f, 4)) for t, f in FACT.items() for p, q in MENU_BASE.items()]
pd.DataFrame(rows, columns=["tranche_age", "produit_id", "kg_par_enfant_jour"]).to_csv(
    M3 / "menu_actuel.csv", index=False, encoding="utf-8")

print("Données M3 écrites dans", M3)
