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

# effectifs supposés par village et tranche d'âge (hypothèse ; le fichier officiel appartient à M2)
VILLAGES = ["V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08"]
EFF = {"4-6": [20, 15, 18, 22, 16, 14, 17, 19],
       "7-12": [45, 38, 42, 48, 36, 35, 40, 44],
       "13-18": [35, 28, 30, 38, 26, 25, 30, 32]}
SAISON = {1: 1.0, 2: 1.05, 3: 1.15, 4: 1.0, 5: 1.0, 6: 1.0, 7: 0.90, 8: 0.90, 9: 1.10, 10: 1.0, 11: 1.0, 12: 1.05}
JOURS = 30
KIT_HYGIENE_KG_ENFANT_MOIS = 0.25

rows = []
for i, v in enumerate(VILLAGES):
    for t, f in SAISON.items():
        besoin = {}
        for a, effs in EFF.items():
            for _, r in menus[menus.tranche_age == a].iterrows():
                besoin[r.produit_id] = besoin.get(r.produit_id, 0) + r.kg_par_enfant_jour * effs[i] * JOURS * f
        n_tot = sum(e[i] for e in EFF.values())
        besoin["P15"] = KIT_HYGIENE_KG_ENFANT_MOIS * n_tot * (1.4 if t == 9 else 1.0)   # rentrée scolaire
        for p, q in besoin.items():
            rows.append((v, p, t, round(q, 2)))
pd.DataFrame(rows, columns=["village_id", "produit_id", "periode", "quantite_kg"]).to_csv(
    FAC / "demande.csv", index=False, encoding="utf-8")

aff = {"V01": "S01", "V02": "S01", "V06": "S01", "V08": "S01", "V03": "S02", "V05": "S02", "V04": "S03", "V07": "S03"}
pd.DataFrame([(v, s, "S01" if s != "S01" else "S02") for v, s in aff.items()],
             columns=["village_id", "site_principal", "site_secours"]).to_csv(FAC / "affectation.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- fournisseurs
# Deux logiques s'opposent : des fournisseurs locaux moins chers « au catalogue » mais limités en capacité,
# et des grossistes / industriels plus chers au départ mais avec de fortes remises au volume.
fournisseurs = pd.DataFrame([
    ("F01", "Grossiste alimentaire (Tunis)", "grossiste", 150, 4, 800),
    ("F02", "Marché de gros (Bir El Kassâa)", "marche_gros", 60, 1, 300),
    ("F03", "Centrale laitière", "industriel", 120, 2, 1000),
    ("F04", "Producteur avicole", "producteur", 50, 2, 150),
    ("F05", "Boulangerie conventionnée", "boulangerie", 10, 0, 30),
    ("F06", "Supermarché de proximité", "detaillant", 15, 1, 0),
    ("F07", "Fournisseur hygiène", "specialiste", 40, 7, 100),
    ("F08", "Épicerie de gros locale", "grossiste_local", 25, 2, 200),
    ("F09", "Producteurs locaux (circuit court)", "producteur", 20, 1, 100),
    ("F10", "Coopérative laitière régionale", "cooperative", 30, 1, 500),
], columns=["fournisseur_id", "nom", "type", "cout_commande", "delai_j", "min_commande_kg"])
fournisseurs.to_csv(M4 / "fournisseurs.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- prix avec paliers (remise sur toutes les unités)
P = [
    # F01 grossiste : produits secs, fortes remises au volume
    ("F01", "P01", 1, 0, 1.08), ("F01", "P01", 2, 2000, 0.98), ("F01", "P01", 3, 3000, 0.92),
    ("F01", "P02", 1, 0, 1.60), ("F01", "P02", 2, 1500, 1.45),
    ("F01", "P05", 1, 0, 5.60), ("F01", "P05", 2, 600, 5.10), ("F01", "P05", 3, 1000, 4.90),
    ("F01", "P06", 1, 0, 6.30), ("F01", "P06", 2, 250, 5.80),
    ("F01", "P12", 1, 0, 15.20), ("F01", "P12", 2, 500, 13.90), ("F01", "P12", 3, 900, 13.20),
    ("F01", "P15", 1, 0, 7.50),
    # F02 marché de gros : frais
    ("F02", "P04", 1, 0, 1.60), ("F02", "P04", 2, 1500, 1.45),
    ("F02", "P13", 1, 0, 2.05), ("F02", "P13", 2, 3000, 1.85), ("F02", "P13", 3, 4500, 1.75),
    ("F02", "P14", 1, 0, 3.10), ("F02", "P14", 2, 2500, 2.75),
    ("F02", "P11", 1, 0, 6.00),
    ("F02", "P09", 1, 0, 6.90),
    # F03 centrale laitière
    ("F03", "P07", 1, 0, 1.34), ("F03", "P07", 2, 6000, 1.25), ("F03", "P07", 3, 10000, 1.18),
    ("F03", "P08", 1, 0, 3.90), ("F03", "P08", 2, 700, 3.50),
    # F04 producteur avicole
    ("F04", "P10", 1, 0, 8.80), ("F04", "P10", 2, 500, 8.10),
    ("F04", "P09", 1, 0, 6.50), ("F04", "P09", 2, 300, 6.00),
    # F05 boulangerie
    ("F05", "P03", 1, 0, 0.86),
    # F06 supermarché : tout, plus cher, sans minimum
    ("F06", "P01", 1, 0, 1.25), ("F06", "P02", 1, 0, 1.85), ("F06", "P03", 1, 0, 0.95), ("F06", "P04", 1, 0, 1.95),
    ("F06", "P05", 1, 0, 6.20), ("F06", "P06", 1, 0, 7.00), ("F06", "P07", 1, 0, 1.40), ("F06", "P08", 1, 0, 4.30),
    ("F06", "P09", 1, 0, 7.40), ("F06", "P10", 1, 0, 9.60), ("F06", "P11", 1, 0, 7.20), ("F06", "P12", 1, 0, 16.50),
    ("F06", "P13", 1, 0, 2.40), ("F06", "P14", 1, 0, 3.50), ("F06", "P15", 1, 0, 8.50),
    # F07 hygiène
    ("F07", "P15", 1, 0, 6.90), ("F07", "P15", 2, 150, 6.10),
    # F08 épicerie de gros locale : bon prix catalogue, pas de remise, capacité limitée
    ("F08", "P01", 1, 0, 1.02), ("F08", "P05", 1, 0, 5.40), ("F08", "P06", 1, 0, 6.10), ("F08", "P12", 1, 0, 14.60),
    # F09 producteurs locaux
    ("F09", "P13", 1, 0, 1.95), ("F09", "P14", 1, 0, 2.95), ("F09", "P09", 1, 0, 6.30),
    # F10 coopérative laitière
    ("F10", "P07", 1, 0, 1.30), ("F10", "P08", 1, 0, 3.80),
]
pd.DataFrame(P, columns=["fournisseur_id", "produit_id", "palier", "qmin", "prix_unitaire"]).to_csv(
    M4 / "prix.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- capacités mensuelles (kg/mois)
CAP = {("F01", "P01"): 6000, ("F01", "P02"): 4000, ("F01", "P05"): 1500, ("F01", "P06"): 800, ("F01", "P12"): 1500,
       ("F01", "P15"): 500, ("F02", "P04"): 5000, ("F02", "P13"): 6000, ("F02", "P14"): 5000, ("F02", "P11"): 300,
       ("F02", "P09"): 300, ("F03", "P07"): 15000, ("F03", "P08"): 1500, ("F04", "P10"): 900, ("F04", "P09"): 500,
       ("F05", "P03"): 6000, ("F07", "P15"): 800,
       ("F08", "P01"): 1500, ("F08", "P05"): 400, ("F08", "P06"): 200, ("F08", "P12"): 400,
       ("F09", "P13"): 2000, ("F09", "P14"): 1500, ("F09", "P09"): 200,
       ("F10", "P07"): 5000, ("F10", "P08"): 400}
for p in ["P%02d" % i for i in range(1, 16)]:
    CAP[("F06", p)] = 2000 if p == "P07" else 500
pd.DataFrame([(f, p, c) for (f, p), c in CAP.items()], columns=["fournisseur_id", "produit_id", "capacite_kg_mois"]).to_csv(
    M4 / "capacites.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- dons en nature réguliers (kg)
DONS = [("P01", 2, 300), ("P01", 3, 500), ("P12", 3, 100), ("P07", 3, 500), ("P05", 3, 150),
        ("P01", 9, 200), ("P15", 9, 60), ("P14", 12, 300), ("P12", 12, 80)]
pd.DataFrame(DONS, columns=["produit_id", "periode", "quantite_kg"]).to_csv(M4 / "dons.csv", index=False, encoding="utf-8")

# ---------------------------------------------------------------- budget mensuel
# Hypothèse : budget prévisionnel = 68 700 DT x facteur saisonnier de la demande (≈ 0,8 % au-dessus du coût
# optimal annuel). Il est juste : en juillet-août la dépense optimale dépasse le budget du mois, le report du
# budget non dépensé des mois précédents est donc nécessaire.
pd.DataFrame({"periode": list(SAISON), "budget_dt": [round(68_700 * f, -1) for f in SAISON.values()]}).to_csv(
    M4 / "budget.csv", index=False, encoding="utf-8")

print("Données M4 écrites dans", M4)
