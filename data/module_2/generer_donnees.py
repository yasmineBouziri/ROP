"""Génère les fichiers factices d'entrée de M2, cohérents avec les données maîtres de l'équipe.

  data/module_2/menus_test.csv               factice, remplace menus.csv de M3 tant que M3 n'a rien produit
  data/module_2/norme_non_alim.csv           besoins hors alimentation, avec conversion en kg
  data/module_2/effectifs.csv                restreint aux villages du fichier maître (V01-V08)
  data/module_2/facteurs_saisonniers.csv     profil saisonnier « a priori » par famille (prior du PL)
  data/module_2/historique_consommation.csv  consommation observée 2023-2025 (sert à calibrer le PL)

Il lit data/master/produits.csv (12 produits, familles sec / frais / non_alim), data/master/periodes.csv,
data/master/jours_periode.csv et data/master/villages.csv s'il existe, afin que les identifiants
(produit_id, famille, village_id, tranche_age) soient cohérents avec les autres modules.

Hypothèses de test (ordres de grandeur plausibles, graine fixe 42) :
- Menus et normes non alimentaires : règles par mot-clé ci-dessous (à remplacer par la sortie de M3).
- Effectifs : ceux de effectifs.csv (4 tranches d'âge), limités aux villages V01-V08 du fichier maître.
- Historique « observé » = besoin théorique (menus x effectifs x jours) x intensité propre au village
  (0,85 à 1,15) x vrai profil saisonnier de la famille x tendance annuelle (2023 : 0,96 ; 2024 : 0,98 ;
  2025 : 1,00) x bruit N(1 ; 0,08).
- Vrais profils saisonniers (inconnus du modèle) : produits secs en hausse au Ramadan (février-mars)
  et à la rentrée ; produits frais en hausse l'été ; non alimentaires en forte hausse en septembre.
- Prior (facteurs_saisonniers.csv) : estimation d'expert volontairement approximative du vrai profil,
  que le PL corrige à partir de l'historique.

Usage :  python data/module_2/generer_donnees.py [--force]
         (--force écrase menus_test.csv et norme_non_alim.csv ; les autres fichiers sont toujours régénérés)
"""
from __future__ import annotations

import argparse
import random
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parent.parent.parent
DOSSIER = RACINE / "data/module_2"
SEED = 42
VILLAGES_DEFAUT = [f"V{i:02d}" for i in range(1, 9)]   # villages du fichier maître (M1)
ANNEES = {2023: 0.96, 2024: 0.98, 2025: 1.00}           # année -> tendance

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

# Vrai profil saisonnier par famille (janvier -> décembre), normalisé à moyenne 1 ensuite
VRAI_PROFIL = {
    "sec":      [1.00, 1.15, 1.20, 0.95, 1.00, 0.95, 0.85, 0.85, 1.10, 1.00, 0.95, 1.00],
    "frais":    [0.90, 0.95, 1.10, 1.00, 1.05, 1.10, 1.15, 1.10, 1.00, 0.95, 0.85, 0.85],
    "non_alim": [1.10, 0.90, 0.90, 0.90, 0.90, 0.85, 0.80, 0.90, 1.60, 1.05, 1.00, 1.10],
}
# Prior d'expert (approximatif) fourni au modèle
PRIOR = {
    "sec":      [1.00, 1.10, 1.15, 1.00, 1.05, 1.00, 0.95, 0.95, 1.10, 1.00, 1.00, 1.05],
    "frais":    [1.00, 1.00, 1.05, 1.00, 1.00, 1.05, 1.05, 1.05, 1.00, 1.00, 0.95, 0.95],
    "non_alim": [1.00, 1.00, 1.00, 1.00, 1.00, 1.00, 0.90, 0.90, 1.40, 1.00, 1.00, 1.00],
}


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


def generer_menus_normes(prod: pd.DataFrame, tranches: list[str]) -> dict[str, pd.DataFrame]:
    """Menus factices et normes non alimentaires (règles par mot-clé, graine fixe)."""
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
    return {
        "menus_test.csv": pd.DataFrame(menus, columns=["tranche_age", "produit_id", "kg_par_enfant_jour"]),
        "norme_non_alim.csv": pd.DataFrame(nonalim, columns=["produit_id", "tranche_age",
                                                              "qte_par_enfant_mois", "kg_par_unite"]),
    }


def _normaliser(profil: list[float]) -> list[float]:
    m = sum(profil) / len(profil)
    return [round(v / m, 4) for v in profil]


def generer_facteurs(familles: list[str]) -> pd.DataFrame:
    lignes = []
    for fam in familles:
        prior = _normaliser(PRIOR.get(fam, [1.0] * 12))
        lignes += [(t, fam, prior[t - 1]) for t in range(1, 13)]
    return pd.DataFrame(lignes, columns=["periode", "famille", "facteur"])


def generer_historique(base: pd.DataFrame, villages: list[str]) -> pd.DataFrame:
    """Consommation observée = besoin théorique x intensité x vrai profil x tendance x bruit."""
    rng = np.random.default_rng(SEED)
    intensite = {v: rng.uniform(0.85, 1.15) for v in villages}
    vrai = {fam: _normaliser(p) for fam, p in VRAI_PROFIL.items()}
    b = base[base["village_id"].isin(villages)].sort_values(["village_id", "produit_id", "periode"])
    lignes = []
    for annee, tendance in ANNEES.items():
        for r in b.itertuples():
            saison = vrai.get(r.famille, [1.0] * 12)[r.periode - 1]
            q = r.base_kg * intensite[r.village_id] * saison * tendance * rng.normal(1.0, 0.08)
            lignes.append((annee, r.village_id, r.produit_id, r.periode, round(max(q, 0.0), 3)))
    return pd.DataFrame(lignes, columns=["annee", "village_id", "produit_id", "periode", "quantite_kg"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="écrase menus_test.csv et norme_non_alim.csv")
    a = ap.parse_args()

    f_prod = RACINE / "data/master/produits.csv"
    f_eff = DOSSIER / "effectifs.csv"
    if not f_prod.exists() or not f_eff.exists():
        raise SystemExit("Il faut data/master/produits.csv et data/module_2/effectifs.csv")
    prod = pd.read_csv(f_prod, encoding="utf-8", dtype=str)

    # 1. effectifs limités aux villages du fichier maître
    eff = pd.read_csv(f_eff, encoding="utf-8", dtype={"village_id": str, "tranche_age": str})
    f_vil = RACINE / "data/master/villages.csv"
    villages = (sorted(pd.read_csv(f_vil, dtype=str)["village_id"]) if f_vil.exists() else VILLAGES_DEFAUT)
    retires = sorted(set(eff["village_id"]) - set(villages))
    eff = eff[eff["village_id"].isin(villages)]
    eff.to_csv(f_eff, index=False, encoding="utf-8")
    print(f"effectifs.csv : {len(eff)} lignes" + (f" (villages retirés : {retires})" if retires else ""))

    # 2. menus et normes (seulement si absents ou --force)
    tranches = sorted(eff["tranche_age"].str.strip().unique())
    for nom, df in generer_menus_normes(prod, tranches).items():
        dest = DOSSIER / nom
        if dest.exists() and not a.force:
            print(f"{nom} existe déjà (utiliser --force pour écraser)")
            continue
        df.to_csv(dest, index=False, encoding="utf-8")
        print(f"{nom} : {len(df)} lignes")

    # 3. prior saisonnier par famille des données maîtres
    familles = sorted(prod["famille"].str.strip().unique())
    facteurs = generer_facteurs(familles)
    facteurs.to_csv(DOSSIER / "facteurs_saisonniers.csv", index=False, encoding="utf-8")
    print(f"facteurs_saisonniers.csv : {len(facteurs)} lignes (familles {familles})")

    # 4. historique, à partir du besoin théorique calculé par M2 lui-même
    sys.path.insert(0, str(RACINE))
    from modules import module_2 as m2

    e = m2._valider(m2.charger_entrees("base", forcer_test=True))
    pers, jours = m2._periodes(e, m2.PARAMS_DEFAUT)
    base = m2._construire_base(e, pers, jours)
    hist = generer_historique(base, sorted(eff["village_id"].unique()))
    hist.to_csv(DOSSIER / "historique_consommation.csv", index=False, encoding="utf-8")
    print(f"historique_consommation.csv : {len(hist)} lignes ({sorted(ANNEES)})")


if __name__ == "__main__":
    main()
