"""Génère les fichiers factices d'entrée de M2 à partir de VOS fichiers existants.

  data/module_2/menus_test.csv       (factice, remplace menus.csv de M3 tant que M3 n'a rien produit)
  data/module_2/norme_non_alim.csv   (besoins hors alimentation, avec conversion en kg)

Il lit  data/master/produits.csv  et  data/module_2/effectifs.csv (ou effectif.csv)
afin que les identifiants (produit_id, tranche_age) soient cohérents avec vos données.

Les quantités sont des HYPOTHÈSES DE TEST (ordres de grandeur plausibles, graine fixe) :
à remplacer par les valeurs de M3 (menus) et par des sources citées (OMS/FAO, INS...).

Usage :  python data/module_2/generer_donnees_m2.py [--force]
"""
from __future__ import annotations

import argparse
import random
import re
import unicodedata
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parent.parent.parent
SEED = 42

# (mots-clés, kg par enfant et par jour) — le premier groupe qui correspond l'emporte
REGLES_ALIM = [
    (("legumineuse", "lentille", "pois", "feve"), 0.04),
    (("cereale", "pain", "pate", "riz", "semoule", "farine", "couscous"), 0.15),
    (("legume", "fruit"), 0.12),
    (("viande", "poisson", "volaille", "poulet", "oeuf"), 0.06),
    (("lait", "laitier", "fromage", "yaourt"), 0.20),
    (("huile", "graisse", "beurre"), 0.02),
    (("sucre", "confiture", "miel"), 0.015),
    (("epice", "sel", "condiment"), 0.003),
]
DEFAUT_ALIM = 0.05

# (mots-clés, quantité par enfant et par mois, kg par unité, âge min, âge max)
REGLES_NON_ALIM = [
    (("savon",), 2, 0.10, 0, 99),
    (("dentifrice",), 1, 0.075, 3, 99),
    (("lessive",), 0.8, 1.0, 0, 99),
    (("couche",), 30, 0.03, 0, 2),
    (("cahier",), 2, 0.15, 5, 99),
    (("stylo", "fourniture"), 1, 0.20, 5, 99),
    (("vetement",), 0.3, 0.5, 0, 99),
]
DEFAUT_NON_ALIM = (0.5, 0.2, 0, 99)
MOTS_NON_ALIM = ("hygiene", "savon", "sanitaire", "dentifrice", "lessive", "entretien",
                 "sante", "medic", "scolaire", "cahier", "stylo", "fourniture", "vetement",
                 "couche")


def _mots(texte: str) -> list[str]:
    t = unicodedata.normalize("NFD", str(texte)).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z]+", t)


def _correspond(mots, cles) -> bool:
    return any(w.startswith(k) for w in mots for k in cles)


def _age(tranche: str) -> float | None:
    m = re.search(r"\d+", str(tranche))
    return float(m.group()) if m else None


def _facteur_age(age) -> float:
    if age is None:
        return 1.0
    return 0.5 if age < 3 else 0.7 if age < 6 else 1.0 if age < 12 else 1.3


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="écrase les fichiers existants")
    a = ap.parse_args()

    f_prod = RACINE / "data/master/produits.csv"
    f_eff = next((f for f in (RACINE / "data/module_2/effectifs.csv",
                              RACINE / "data/module_2/effectif.csv") if f.exists()), None)
    if not f_prod.exists() or f_eff is None:
        raise SystemExit("Il faut data/master/produits.csv et data/module_2/effectifs.csv")

    prod = pd.read_csv(f_prod, encoding="utf-8", dtype=str)
    tranches = sorted(pd.read_csv(f_eff, encoding="utf-8", dtype=str)["tranche_age"]
                      .str.strip().unique())
    rng = random.Random(SEED)
    menus, nonalim = [], []

    for _, r in prod.iterrows():
        pid = str(r["produit_id"]).strip()
        mots = _mots(f"{r.get('nom', '')} {r.get('famille', '')}")
        if _correspond(mots, MOTS_NON_ALIM):
            regle = next((x for x in REGLES_NON_ALIM if _correspond(mots, x[0])), None)
            qte, kg_u, amin, amax = regle[1:] if regle else DEFAUT_NON_ALIM
            for t in tranches:
                age = _age(t)
                if age is not None and not (amin <= age <= amax):
                    continue
                nonalim.append((pid, t, round(qte * rng.uniform(0.9, 1.1), 3), kg_u))
        else:
            base = next((x[1] for x in REGLES_ALIM if _correspond(mots, x[0])), DEFAUT_ALIM)
            for t in tranches:
                kg = base * _facteur_age(_age(t)) * rng.uniform(0.9, 1.1)
                menus.append((t, pid, round(kg, 4)))

    sorties = {
        "menus_test.csv": pd.DataFrame(menus, columns=["tranche_age", "produit_id",
                                                       "kg_par_enfant_jour"]),
        "norme_non_alim.csv": pd.DataFrame(nonalim, columns=["produit_id", "tranche_age",
                                                              "qte_par_enfant_mois",
                                                              "kg_par_unite"]),
    }
    for nom, df in sorties.items():
        dest = RACINE / "data/module_2" / nom
        if dest.exists() and not a.force:
            print(f"{nom} existe déjà (utiliser --force pour écraser)")
            continue
        df.to_csv(dest, index=False, encoding="utf-8")
        print(f"{nom} : {len(df)} lignes")
    if not nonalim:
        print("Attention : aucun produit non alimentaire détecté dans produits.csv.")


if __name__ == "__main__":
    main()