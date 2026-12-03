"""Génère les données par défaut du module M4 (achats) et ses fichiers factices d'entrée.

Exécution (depuis la racine, après M3) :  python scripts/generer_donnees_m4.py
- data/module_4/ : fournisseurs, prix (paliers de remise), capacités, dons, budget
- data/module_4/factice/ : demande.csv (M2), affectation.csv (M1), menus.csv (M3) pour tester M4 seul
La demande factice est calculée à partir du menu de M3 x effectifs supposés x saison : aucun tirage aléatoire.
"""
from pathlib import Path
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
M4 = RACINE / "data" / "module_4"
FAC = M4 / "factice"
FAC.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- fichiers factices (entrées venant d'autres modules)
menus_src = RACINE / "outputs" / "base" / "module_3" / "menus.csv"
if not menus_src.exists():
    raise SystemExit("Lancer d'abord M3 : python -m modules.module_3")
menus = pd.read_csv(menus_src)
menus.to_csv(FAC / "menus.csv", index=False, encoding="utf-8")

# Hypothèses reprises des autres modules pour que les fichiers factices ressemblent aux vrais :
# - villages V01..V08 de data/master/villages.csv ; tranches d'âge et effectifs de data/module_2/effectifs.csv (M2) ;
# - besoins non alimentaires (P11, P12) proches de data/module_2/norme_non_alim.csv (M2) ;
# - sites S01..S03 comme dans la sortie affectation.csv de M1.
# Dès que M1 et M2 écrivent leurs sorties dans outputs/<scenario>/, M4 les lit à la place de ces fichiers.
VILLAGES = ["V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08"]
EFF = {"0-3":   [3, 7, 28, 9, 5, 8, 12, 16],
       "4-6":   [21, 33, 17, 10, 22, 10, 19, 30],
       "7-12":  [9, 59, 60, 10, 33, 15, 24, 27],
       "13-17": [16, 19, 24, 17, 26, 20, 12, 45]}
SAISON = {1: 1.0, 2: 1.0, 3: 1.12, 4: 1.0, 5: 1.08, 6: 1.0, 7: 1.02, 8: 1.0, 9: 1.08, 10: 1.05, 11: 1.0, 12: 1.04}
JOURS = 30
NON_ALIM_KG_ENFANT_MOIS = {"P11": {"0-3": 0.104, "4-6": 0.095, "7-12": 0.096, "13-17": 0.091},    # hygiène
                           "P12": {"7-12": 0.189, "13-17": 0.183}}                              # fournitures scolaires

rows = []
for i, v in enumerate(VILLAGES):
    for t, f in SAISON.items():
        besoin = {}
        for a, effs in EFF.items():
            for _, r in menus[menus.tranche_age == a].iterrows():
                besoin[r.produit_id] = besoin.get(r.produit_id, 0) + r.kg_par_enfant_jour * effs[i] * JOURS * f
            for p, norme in NON_ALIM_KG_ENFANT_MOIS.items():
                if a in norme:
                    rentree = 3.0 if (p == "P12" and t == 9) else 1.0
                    besoin[p] = besoin.get(p, 0) + norme[a] * effs[i] * rentree
        for p, q in besoin.items():
            if q > 0:
                rows.append((v, p, t, round(q, 2)))
demande = pd.DataFrame(rows, columns=["village_id", "produit_id", "periode", "quantite_kg"])
# Si M2 a déjà produit sa demande (calculée à partir de menus.csv de M3), le fichier factice en est la copie :
# les tests et la démo sans M2 donnent alors les mêmes résultats que la chaîne réelle M3 -> M2 -> M4.
DEMANDE_M2 = RACINE / "outputs" / "base" / "module_2" / "demande.csv"
if DEMANDE_M2.exists():
    demande = pd.read_csv(DEMANDE_M2)[["village_id", "produit_id", "periode", "quantite_kg"]]
demande.to_csv(FAC / "demande.csv", index=False, encoding="utf-8")

aff = {"V01": ("S01", "S03"), "V02": ("S02", "S01"), "V03": ("S03", "S01"), "V04": ("S01", "S03"),
       "V05": ("S01", "S02"), "V06": ("S01", "S03"), "V07": ("S02", "S03"), "V08": ("S03", "S01")}
affectation = pd.DataFrame([(v, s) for v, (s, _) in aff.items()], columns=["village_id", "site_principal"])
AFFECTATION_M1 = RACINE / "outputs" / "base" / "module_1" / "affectation.csv"
if AFFECTATION_M1.exists():
    affectation = pd.read_csv(AFFECTATION_M1)[["village_id", "site_principal"]]
affectation.to_csv(FAC / "affectation.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- fournisseurs
# Deux logiques s'opposent : des fournisseurs locaux moins chers « au catalogue » mais limités en capacité,
# et des grossistes / industriels plus chers au départ mais avec de fortes remises au volume.
fournisseurs = pd.DataFrame([
    ("F01", "Grossiste alimentaire (Tunis)", "grossiste"),
    ("F02", "Marché de gros (Bir El Kassâa)", "marche_gros"),
    ("F03", "Centrale laitière", "industriel"),
    ("F04", "Producteur avicole", "producteur"),
    ("F05", "Semoulerie industrielle", "industriel"),
    ("F06", "Supermarché de proximité", "detaillant"),
    ("F07", "Fournisseur hygiène", "specialiste"),
    ("F08", "Épicerie de gros locale", "grossiste_local"),
    ("F09", "Producteurs locaux (circuit court)", "producteur"),
    ("F10", "Coopérative laitière régionale", "cooperative"),
    ("F11", "Papeterie en gros", "specialiste"),
], columns=["fournisseur_id", "nom", "type"])
fournisseurs.to_csv(M4 / "fournisseurs.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- prix avec paliers (remise sur toutes les unités)
P = [
    # F01 grossiste : produits secs, remises au volume
    ("F01", "P01", 1, 0, 2.30), ("F01", "P01", 2, 1000, 2.15), ("F01", "P01", 3, 1800, 2.05),
    ("F01", "P02", 1, 0, 1.55), ("F01", "P02", 2, 1000, 1.42),
    ("F01", "P03", 1, 0, 1.08), ("F01", "P03", 2, 1500, 1.00),
    ("F01", "P04", 1, 0, 5.90), ("F01", "P04", 2, 400, 5.40),
    ("F01", "P06", 1, 0, 1.38), ("F01", "P06", 2, 100, 1.30),
    # F02 marché de gros : frais
    ("F02", "P07", 1, 0, 1.95), ("F02", "P07", 2, 3000, 1.80), ("F02", "P07", 3, 7000, 1.70),
    ("F02", "P08", 1, 0, 2.95), ("F02", "P08", 2, 200, 2.70),
    ("F02", "P09", 1, 0, 15.00),
    # F03 centrale laitière
    ("F03", "P05", 1, 0, 1.32), ("F03", "P05", 2, 5000, 1.24), ("F03", "P05", 3, 8000, 1.18),
    # F04 producteur avicole
    ("F04", "P09", 1, 0, 13.00), ("F04", "P09", 2, 20, 12.20),
    ("F04", "P10", 1, 0, 6.90), ("F04", "P10", 2, 300, 6.40),
    # F05 semoulerie
    ("F05", "P03", 1, 0, 1.05), ("F05", "P03", 2, 2000, 0.97),
    ("F05", "P02", 1, 0, 1.50), ("F05", "P02", 2, 1500, 1.40),
    # F06 supermarché : tout, plus cher, sans minimum
    ("F06", "P01", 1, 0, 2.70), ("F06", "P02", 1, 0, 1.85), ("F06", "P03", 1, 0, 1.25), ("F06", "P04", 1, 0, 6.80),
    ("F06", "P05", 1, 0, 1.45), ("F06", "P06", 1, 0, 1.55), ("F06", "P07", 1, 0, 2.30), ("F06", "P08", 1, 0, 3.40),
    ("F06", "P09", 1, 0, 16.00), ("F06", "P10", 1, 0, 7.80), ("F06", "P11", 1, 0, 8.50), ("F06", "P12", 1, 0, 10.50),
    # F07 hygiène
    ("F07", "P11", 1, 0, 6.90), ("F07", "P11", 2, 40, 6.10),
    # F08 épicerie de gros locale : bon prix catalogue, pas de remise, capacité limitée
    ("F08", "P01", 1, 0, 2.20), ("F08", "P04", 1, 0, 5.70), ("F08", "P06", 1, 0, 1.32),
    # F09 producteurs locaux
    ("F09", "P07", 1, 0, 1.85), ("F09", "P08", 1, 0, 2.85), ("F09", "P10", 1, 0, 6.60),
    # F10 coopérative laitière
    ("F10", "P05", 1, 0, 1.29),
    # F11 papeterie
    ("F11", "P12", 1, 0, 8.40), ("F11", "P12", 2, 100, 7.60),
]
pd.DataFrame(P, columns=["fournisseur_id", "produit_id", "palier", "qmin", "prix_unitaire"]).to_csv(
    M4 / "prix.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- capacités mensuelles (kg/mois)
CAP = {("F01", "P01"): 2000, ("F01", "P02"): 1500, ("F01", "P03"): 2000, ("F01", "P04"): 600, ("F01", "P06"): 200,
       ("F02", "P07"): 9000, ("F02", "P08"): 2000, ("F02", "P09"): 100, ("F03", "P05"): 9000,
       ("F04", "P09"): 100, ("F04", "P10"): 500, ("F05", "P03"): 2500, ("F05", "P02"): 2000,
       ("F07", "P11"): 100, ("F08", "P01"): 600, ("F08", "P04"): 150, ("F08", "P06"): 40,
       ("F09", "P07"): 2000, ("F09", "P08"): 300, ("F09", "P10"): 150, ("F10", "P05"): 3000, ("F11", "P12"): 300}
for p in ["P%02d" % i for i in range(1, 13)]:
    CAP[("F06", p)] = 6000          # supermarché : cher mais disponible, fournisseur de secours
pd.DataFrame([(f, p, c) for (f, p), c in CAP.items()], columns=["fournisseur_id", "produit_id", "capacite_kg_mois"]).to_csv(
    M4 / "capacites.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- dons en nature réguliers (kg)
DONS = [("P01", 2, 100), ("P01", 3, 150), ("P03", 3, 150), ("P04", 3, 40), ("P05", 3, 300), ("P06", 3, 40),
        ("P01", 9, 80), ("P11", 9, 20), ("P12", 9, 60), ("P08", 12, 100), ("P04", 12, 30)]
pd.DataFrame(DONS, columns=["produit_id", "periode", "quantite_kg"]).to_csv(M4 / "dons.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- budget mensuel
# Hypothèse : budget prévisionnel de chaque mois ≈ 8 % au-dessus du coût optimal calculé sur la demande de M2
# (chaîne réelle M3 -> M2 -> M4). Un fournisseur indisponible reste finançable ; une inflation de 10 % ne l'est plus.
BUDGET = [33400, 31100, 34900, 32400, 33900, 33400, 33900, 33900, 32800, 33400, 31400, 32700]
pd.DataFrame({"periode": range(1, 13), "budget_dt": BUDGET}).to_csv(M4 / "budget.csv", index=False, encoding="utf-8")

print("Données M4 écrites dans", M4)
