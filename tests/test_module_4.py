"""Tests du module M4 (achats). Lancer depuis la racine :  python -m pytest tests/test_module_4.py -v"""
import time
from pathlib import Path

import pandas as pd
import pytest

from modules import module_4 as m4

RACINE = Path(__file__).resolve().parents[1]


def petit_cas(budget=10_000, delai_fa=1, famille="cereales", besoin_froid=0):
    """1 produit sec, 1 mois, 1 village, demande 1000 kg, aucun coût fixe ni minimum.
    FA : 2,00 DT/kg, ou 1,40 DT/kg dès 1200 kg (remise sur toutes les unités)
    FB : 1,80 DT/kg, pas de remise
    Base « toujours le moins cher » : FB, 1000 x 1,80 = 1800 DT.
    Optimum : acheter 1200 kg chez FA (surplus de 20 % <= 25 % autorisé pour un produit sec) = 1680 DT.
    """
    return {
        "demande": pd.DataFrame([("V1", "X", 1, 1000.0)], columns=["village_id", "produit_id", "periode", "quantite_kg"]),
        "affectation": pd.DataFrame([("V1", "S1")], columns=["village_id", "site_principal"]),
        "produits": pd.DataFrame([("X", "Produit X", famille, besoin_froid)], columns=["produit_id", "nom", "famille", "besoin_froid"]),
        "fournisseurs": pd.DataFrame([("FA", "A", 0, delai_fa, 0), ("FB", "B", 0, 1, 0)],
                                     columns=["fournisseur_id", "nom", "cout_commande", "delai_j", "min_commande_kg"]),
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
    assert a["fournisseur_id"].tolist() == ["FA"] and a["palier"].tolist() == [2]
    assert a["quantite_kg"].sum() == pytest.approx(1200.0, abs=1e-2)
    kpi = {k["nom"]: k["valeur"] for k in r["kpi"]}
    assert kpi["cout_base"] == pytest.approx(1800.0, abs=1e-4)
    assert kpi["economie_vs_base"] == pytest.approx(6.7, abs=0.05)


def test_produit_frais_fournisseur_trop_lent():
    # produit périssable : FA livre en 4 jours > 3 jours autorisés -> seul FB est possible (1800 DT)
    r = m4.run(petit_cas(delai_fa=4, famille="laitiers", besoin_froid=1), {})
    assert r["status"] == "OPTIMAL"
    assert set(r["resultats"]["achats"]["fournisseur_id"]) == {"FB"}
    assert r["meta"]["objectif"] == pytest.approx(1800.0, abs=1e-4)


def test_budget_insuffisant_rupture_ou_infaisable():
    # budget 1000 DT : avec rupture autorisée, on couvre ce qu'on peut ; sans rupture, c'est infaisable
    r = m4.run(petit_cas(budget=1000), {})
    assert r["status"] == "OPTIMAL"
    kpi = {k["nom"]: k["valeur"] for k in r["kpi"]}
    assert kpi["rupture_totale"] > 0 and kpi["budget_utilise"] == pytest.approx(100.0, abs=0.1)
    r = m4.run(petit_cas(budget=1000), {"autoriser_rupture": False})
    assert r["status"] == "INFEASIBLE"
    assert any(c.startswith("budget") or c.startswith("dem") for c in r["meta"]["diagnostic"])


def test_donnees_par_defaut_contrat_et_temps():
    t0 = time.time()
    r = m4.run(m4.charger_entrees(RACINE), {})
    assert time.time() - t0 < 60
    assert r["status"] == "OPTIMAL"
    a = r["resultats"]["achats"]
    for col in ["fournisseur_id", "site_id", "produit_id", "periode", "quantite_kg", "cout_dt"]:   # contrat
        assert col in a.columns
    assert (a["quantite_kg"] > 0).all() and (a["site_id"] != "NON_AFFECTE").all()
    cov = r["resultats"]["couverture"]
    assert ((cov["achats_kg"] + cov["dons_kg"] + cov["rupture_kg"]) >= cov["demande_kg"] - 0.05).all()
    kpi = {k["nom"]: k["valeur"] for k in r["kpi"]}
    assert kpi["economie_vs_base"] > 0                           # bat la solution de base


def test_fournisseur_exclu():
    r = m4.run(m4.charger_entrees(RACINE), {"fournisseurs_exclus": ["F01"]})
    assert r["status"] == "OPTIMAL"
    assert "F01" not in set(r["resultats"]["achats"]["fournisseur_id"])


def test_diversification_petit_cas():
    # aucun fournisseur ne peut dépasser 60 % du besoin : FA et FB sont tous deux utilisés
    r = m4.run(petit_cas(), {"part_max_fournisseur": 0.6})
    assert r["status"] == "OPTIMAL"
    assert set(r["resultats"]["achats"]["fournisseur_id"]) == {"FA", "FB"}
