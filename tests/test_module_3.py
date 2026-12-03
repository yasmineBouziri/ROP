"""Tests du module M3 (menus). Lancer depuis la racine :  python -m pytest tests/test_module_3.py -v"""
import time
from pathlib import Path

import pandas as pd
import pytest

from modules import module_3 as m3

RACINE = Path(__file__).resolve().parents[1]
NUT = list(m3.NUTRIMENTS.values())


def petit_cas(max_a=None, max_b=None):
    """2 denrées, 1 tranche, 1 mois, une seule norme : au moins 1000 kcal par jour.
    A : 1 DT/kg, 200 kcal/100 g (2000 kcal/kg) -> 0,0005 DT/kcal  (la moins chère par kcal)
    B : 3 DT/kg, 500 kcal/100 g (5000 kcal/kg) -> 0,0006 DT/kcal
    """
    den = pd.DataFrame([("A", "g1", 1.0, 200, 0, 0, 0, 0, 0, 0),
                        ("B", "g1", 3.0, 500, 0, 0, 0, 0, 0, 0)],
                       columns=["produit_id", "groupe", "prix_kg"] + NUT)
    return {
        "produits": pd.DataFrame({"produit_id": ["A", "B"], "nom": ["A", "B"]}),
        "denrees": den,
        "normes": pd.DataFrame([("T", "kcal", 1000, None)], columns=["tranche_age", "nutriment", "min", "max"]),
        "limites_denrees": pd.DataFrame([("T", "A", max_a), ("T", "B", max_b)],
                                        columns=["tranche_age", "produit_id", "max_kg_jour"]),
        "saisonnalite": pd.DataFrame([("A", 1, 1.0, 1), ("B", 1, 1.0, 1)],
                                     columns=["produit_id", "periode", "coef_prix", "disponible"]),
        "menu_actuel": pd.DataFrame([("T", "B", 0.2)], columns=["tranche_age", "produit_id", "kg_par_enfant_jour"]),
    }


def test_petit_cas_a_la_main():
    # sans limite : 0,5 kg de A (1000 kcal) pour 0,50 DT
    r = m3.run(petit_cas(), {})
    assert r["status"] == "OPTIMAL"
    assert r["meta"]["objectif"] == pytest.approx(0.50, abs=1e-6)
    # A limité à 0,3 kg : 600 kcal avec A, 400 kcal avec B = 0,08 kg -> 0,30 + 0,24 = 0,54 DT
    r = m3.run(petit_cas(max_a=0.3), {})
    menu = r["resultats"]["menus"].set_index("produit_id")["kg_par_enfant_jour"]
    assert menu["A"] == pytest.approx(0.30, abs=1e-6)
    assert menu["B"] == pytest.approx(0.08, abs=1e-6)
    assert r["meta"]["objectif"] == pytest.approx(0.54, abs=1e-6)


def test_cas_infaisable_norme_trop_haute():
    # portions max : 0,3 kg de A (600 kcal) + 0,1 kg de B (500 kcal) = 1100 kcal au plus.
    # Une norme relevée de 20 % (1200 kcal) est impossible à atteindre.
    r = m3.run(petit_cas(max_a=0.3, max_b=0.1), {"coef_normes": {"kcal": 1.2}})
    assert r["status"] == "INFEASIBLE"
    assert r["resultats"] == {}
    assert "min_kcal[T,1]" in r["meta"]["diagnostic"]


def test_donnees_par_defaut_contrat_et_normes():
    t0 = time.time()
    r = m3.run(m3.charger_entrees(RACINE), {})
    assert time.time() - t0 < 60
    assert r["status"] == "OPTIMAL"
    menus = r["resultats"]["menus"]
    assert list(menus.columns) == ["tranche_age", "produit_id", "kg_par_enfant_jour"]   # contrat d'échange
    assert (menus["kg_par_enfant_jour"] > 0).all()
    kpi = {k["nom"]: k for k in r["kpi"]}
    total = int(kpi["normes_respectees"]["unite"].split("/")[1])
    assert kpi["normes_respectees"]["valeur"] == total          # toutes les normes respectées
    assert kpi["economie_vs_base"]["valeur"] > 0                 # bat la solution de base
    for k in r["kpi"]:
        assert set(k) == {"nom", "valeur", "unite", "description"}


def test_fichier_importe_remplace_le_defaut():
    den = pd.read_csv(RACINE / "data/module_3/denrees.csv")
    den.loc[den.produit_id == "P01", "prix_kg"] *= 3          # riz 3 fois plus cher
    e = m3.charger_entrees(RACINE, remplacements={"denrees": den})
    r = m3.run(e, {})
    base = m3.run(m3.charger_entrees(RACINE), {})
    riz = lambda res: res["resultats"]["menus"].query("produit_id == 'P01'")["kg_par_enfant_jour"].sum()
    assert riz(r) < riz(base)                                    # le modèle remplace le riz devenu trop cher


def test_exclusion_denree():
    r = m3.run(m3.charger_entrees(RACINE), {"denrees_exclues": ["P02"]})
    assert r["status"] == "OPTIMAL"
    assert "P02" not in set(r["resultats"]["menus"]["produit_id"])
