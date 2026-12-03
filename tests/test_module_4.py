"""Tests du module M4 (achats). Lancer depuis la racine :  python -m pytest tests/test_module_4.py -v"""
import time
from pathlib import Path

import pandas as pd
import pytest

from modules import module_4 as m4

RACINE = Path(__file__).resolve().parents[1]
# Les tests sur données par défaut lisent les fichiers factices de M4, pas outputs/ : leur résultat ne change pas
# quand un autre module relance sa résolution.
FACTICE = {nom: str(RACINE / "data/module_4/factice" / f"{nom}.csv") for nom in ("demande", "affectation", "menus")}


def entrees_par_defaut():
    return m4.charger_entrees(RACINE, remplacements=FACTICE)


def petit_cas(budget=10_000):
    """1 produit, 1 mois, 1 village, demande 1000 kg.
    FA : 2,00 DT/kg, ou 1,40 DT/kg dès 1200 kg (remise sur toutes les unités)
    FB : 1,80 DT/kg, pas de remise
    Base « toujours le moins cher » : FB, 1000 x 1,80 = 1800 DT.
    Optimum : acheter 1200 kg chez FA pour obtenir la remise = 1200 x 1,40 = 1680 DT.
    """
    return {
        "demande": pd.DataFrame([("V1", "X", 1, 1000.0)], columns=["village_id", "produit_id", "periode", "quantite_kg"]),
        "affectation": pd.DataFrame([("V1", "S1")], columns=["village_id", "site_principal"]),
        "produits": pd.DataFrame([("X", "Produit X", "cereales")], columns=["produit_id", "nom", "famille"]),
        "fournisseurs": pd.DataFrame([("FA", "A"), ("FB", "B")], columns=["fournisseur_id", "nom"]),
        "prix": pd.DataFrame([("FA", "X", 1, 0, 2.0), ("FA", "X", 2, 1200, 1.4), ("FB", "X", 1, 0, 1.8)],
                             columns=["fournisseur_id", "produit_id", "palier", "qmin", "prix_unitaire"]),
        "capacites": pd.DataFrame([("FA", "X", 5000), ("FB", "X", 5000)], columns=["fournisseur_id", "produit_id", "capacite_kg_mois"]),
        "dons": pd.DataFrame(columns=["produit_id", "periode", "quantite_kg"]),
        "budget": pd.DataFrame([(1, budget)], columns=["periode", "budget_dt"]),
    }


def test_petit_cas_a_la_main():
    r = m4.run(petit_cas(), {})
    assert r["status"] == "OPTIMAL"
    assert r["meta"]["objectif"] == pytest.approx(1680.0, abs=1e-4)
    a = r["resultats"]["achats"]
    assert a["fournisseur_id"].tolist() == ["FA"]
    assert a["quantite_kg"].sum() == pytest.approx(1200.0, abs=1e-2)
    kpi = {k["nom"]: k["valeur"] for k in r["kpi"]}
    assert kpi["cout_base"] == pytest.approx(1800.0, abs=1e-4)
    assert kpi["economie_vs_base"] == pytest.approx(6.7, abs=0.05)


def test_dons_reduisent_les_achats():
    # 400 kg donnés : il reste 600 kg à acheter ; le palier de FA (1200 kg) coûterait 1680 DT,
    # FB coûte 600 x 1,80 = 1080 DT -> le modèle choisit FB
    e = petit_cas()
    e["dons"] = pd.DataFrame([("X", 1, 400.0)], columns=["produit_id", "periode", "quantite_kg"])
    r = m4.run(e, {})
    assert r["meta"]["objectif"] == pytest.approx(1080.0, abs=1e-4)
    assert set(r["resultats"]["achats"]["fournisseur_id"]) == {"FB"}


def test_cas_infaisable_budget():
    # le moins cher coûte 1680 DT : un budget de 1000 DT est impossible
    r = m4.run(petit_cas(budget=1000), {})
    assert r["status"] == "INFEASIBLE"
    assert r["resultats"] == {}
    assert "budget[1]" in r["meta"]["diagnostic"]


def test_donnees_par_defaut_contrat_et_temps():
    t0 = time.time()
    r = m4.run(entrees_par_defaut(), {})
    assert time.time() - t0 < 60
    assert r["status"] == "OPTIMAL"
    a = r["resultats"]["achats"]
    for col in ["fournisseur_id", "site_id", "produit_id", "periode", "quantite_kg", "cout_dt"]:   # contrat
        assert col in a.columns
    assert (a["quantite_kg"] > 0).all() and (a["site_id"] != "NON_AFFECTE").all()
    cov = r["resultats"]["couverture"]
    assert ((cov["achats_kg"] + cov["dons_kg"]) >= cov["demande_kg"] - 0.05).all()   # C1 respectée
    b = r["resultats"]["budget_suivi"]
    assert (b["depense_dt"] <= b["budget_dt"] + 0.01).all()                         # C4 respectée
    kpi = {k["nom"]: k["valeur"] for k in r["kpi"]}
    assert kpi["economie_vs_base"] > 0                                               # bat la solution de base


def test_fournisseur_exclu():
    r = m4.run(entrees_par_defaut(), {"fournisseurs_exclus": ["F01"]})
    assert r["status"] == "OPTIMAL"
    assert "F01" not in set(r["resultats"]["achats"]["fournisseur_id"])
