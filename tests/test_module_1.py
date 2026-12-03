"""Tests du module M1 — exécution : pytest tests/test_module_1.py -v"""

import time

import pandas as pd
import pytest

from core.io import charger_entrees
from core.schemas import CONTRAT, verifier_sortie
from modules import module_1 as m1


# --------------------------------------------------------------------------
# Petit cas vérifiable à la main
# --------------------------------------------------------------------------
# 2 sites, 2 villages, 2 périodes, 1 niveau, demande sèche de 100 kg.
#   S01 existant (coût fixe 100 DT/période), S02 candidat (coût fixe 50 DT/période,
#   investissement 600 DT amorti sur 60 mois = 10 DT/période).
#   km : S01-V01 = 10, S02-V02 = 10, croisés = 100 ; 1 trajet/période, 1 DT/km.
#   Transport d'un village = 1 × 2 × km × 1 → proche 20 DT, loin 200 DT.
# Option « S01 seul »   : 2×100 + 2×(20 + 200)          = 640 DT (= solution de base)
# Option « S01 + S02 »  : 2×(100 + 50) + 2×10 + 2×(20+20) = 400 DT  <- optimum
def petit_cas(**surcharges):
    entrees = {
        "sites": pd.DataFrame({
            "site_id": ["S01", "S02"], "nom": ["A", "B"], "lat": [36.0, 35.0], "lon": [10.0, 10.0],
            "niveau": [1, 0], "capacite_kg": [1000, 1000], "capacite_froid_kg": [100, 100],
            "cout_fixe_dt": [100, 50]}),
        "villages": pd.DataFrame({"village_id": ["V01", "V02"], "nom": ["v1", "v2"],
                                  "lat": [36.1, 35.1], "lon": [10.0, 10.0]}),
        "produits": pd.DataFrame({"produit_id": ["P01"], "besoin_froid": [0]}),
        "periodes": pd.DataFrame({"periode": [1, 2], "libelle": ["m1", "m2"]}),
        "distances": pd.DataFrame({
            "origine": ["S01", "S01", "S02", "S02"], "destination": ["V01", "V02", "V01", "V02"],
            "km": [10, 100, 100, 10]}),
        "niveaux": pd.DataFrame({"niveau": [1], "libelle": ["petit"], "facteur_capacite": [1.0],
                                 "facteur_cout_fixe": [1.0], "facteur_investissement": [1.0]}),
        "investissements": pd.DataFrame({"site_id": ["S01", "S02"], "cout_ouverture_dt": [0, 600],
                                         "niveau_max": [1, 1]}),
        "indisponibilites": pd.DataFrame(columns=["site_id", "periode_debut", "periode_fin"]),
        "demande": pd.DataFrame({"village_id": ["V01", "V01", "V02", "V02"], "produit_id": ["P01"] * 4,
                                 "periode": [1, 2, 1, 2], "quantite_kg": [100.0] * 4}),
        "couts_m7": None,
    }
    params = {"cout_km_dt": 1.0, "frequence_min_livraisons": 1, "capacite_vehicule_kg": 1000,
              "duree_amortissement_mois": 60, "budget_investissement_dt": 1000,
              "dmax_principal_km": 500, "dmax_secours_km": 500, "exiger_secours": False,
              "penalite_non_servie_dt_kg": 100.0, "site_central_base": "S01",
              "demande": 1.0, "cout_transport": 1.0, "budget": 1.0, "sites_fermes": [],
              "nb_max_sites": None}
    params.update(surcharges)
    return entrees, params


def kpis(res):
    return {k["nom"]: k for k in res["kpi"]}


def test_cas_main_optimum():
    res = m1.run(*petit_cas())
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["objectif"] == pytest.approx(400.0)
    aff = res["resultats"]["affectation"].set_index("village_id")["site_principal"].to_dict()
    assert aff == {"V01": "S01", "V02": "S02"}
    assert kpis(res)["cout_total"]["valeur_base"] == pytest.approx(640.0)


def test_cas_main_budget_insuffisant_garde_s01_seul():
    # Budget 500 < 600 : S02 ne peut pas être ouvert -> 640 DT, comme la base.
    res = m1.run(*petit_cas(budget_investissement_dt=500))
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["objectif"] == pytest.approx(640.0)


def test_cas_main_panne_bascule_sur_secours():
    # S02 en panne en période 2 : V02 est servi par son secours S01 (transport 200 au lieu de 20).
    res = m1.run(*petit_cas(exiger_secours=True, sites_fermes={"S02": [2]}))
    assert res["status"] == "OPTIMAL"
    flux = res["resultats"]["flux"]
    v2p2 = flux[(flux.village_id == "V02") & (flux.periode == 2)]
    assert list(v2p2.site_id) == ["S01"] and list(v2p2.role) == ["secours"]
    reseau = res["resultats"]["reseau"].set_index(["site_id", "periode"])
    assert reseau.loc[("S02", 2), "ouvert"] == 0
    # 2×150 + 2×10 + (20+20) + (20+200) = 580
    assert res["meta"]["objectif"] == pytest.approx(580.0)


def test_cas_infaisable():
    # Un secours est exigé mais aucun site n'est à moins de 5 km.
    res = m1.run(*petit_cas(exiger_secours=True, dmax_secours_km=5))
    assert res["status"] == "INFEASIBLE"
    assert "C2_secours" in res["meta"]["contraintes_conflit"]


def test_retour_couts_m7():
    entrees, params = petit_cas()
    entrees["couts_m7"] = pd.DataFrame({"site_id": ["S01"], "distance_totale_km": [100.0],
                                        "cout_total_dt": [150.0]})
    res = m1.run(entrees, params)
    assert res["meta"]["cout_km_source"] == "M7"


# --------------------------------------------------------------------------
# Données par défaut
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def res_defaut():
    entrees = charger_entrees(m1.ENTREES, "base1")
    t0 = time.perf_counter()
    res = m1.run(entrees, {})
    return res, time.perf_counter() - t0


def test_defaut_temps_et_statut(res_defaut):
    res, duree = res_defaut
    assert res["status"] == "OPTIMAL"
    assert duree < 60


def test_defaut_contrat(res_defaut):
    res, _ = res_defaut
    for nom in ("reseau", "affectation"):
        assert verifier_sortie(f"module_1/{nom}.csv", res["resultats"][nom]) == []
    assert set(res) == {"status", "resultats", "kpi", "graphiques", "meta"}
    for k in res["kpi"]:
        assert {"nom", "valeur", "unite", "description"} <= set(k)
    assert set(CONTRAT["module_1/affectation.csv"]) <= set(res["resultats"]["affectation"].columns)


def test_defaut_bat_la_base(res_defaut):
    res, _ = res_defaut
    k = kpis(res)["cout_total"]
    assert k["valeur"] < k["valeur_base"]


def test_defaut_coherence(res_defaut):
    res, _ = res_defaut
    aff = res["resultats"]["affectation"]
    assert (aff.site_principal != aff.site_secours).all()
    reseau = res["resultats"]["reseau"]
    # Une capacité construite n'est jamais détruite
    for _, grp in reseau.groupby("site_id"):
        assert grp.sort_values("periode")["niveau_capacite"].is_monotonic_increasing
    # Charge ≤ capacité
    assert (reseau.charge_kg <= reseau.capacite_kg + 1e-3).all()
    assert (reseau.charge_froid_kg <= reseau.capacite_froid_kg + 1e-3).all()
