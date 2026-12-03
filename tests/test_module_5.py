"""Tests du Module 5 - Stocks et dimensionnement des lots.

Lancer depuis la racine du projet : python -m pytest tests/test_module_5.py -v
"""

import sys
import time
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import module_5 as m5  # noqa: E402


# ---------------------------------------------------------------------------
# Petite instance verifiable a la main : 1 site, 2 produits, 3 periodes
# ---------------------------------------------------------------------------
def petite_instance(achats_p02=(5, 0, 5), cap_froid=100.0):
    """S01 (cap. seche 100, froide `cap_froid`), village V01 -> S01.

    P01 (sec)  : demande 10/10/10, achats 30/0/0, I0 = 0, duree 12,
                 h = 1, K = 25, penalite rupture 100, perte 50, stock secu 5.
    P02 (froid): demande 5/5/5, achats `achats_p02`, I0 = 0, duree 0,
                 h = 2, K = 10, penalite rupture 8, perte 1, stock secu 0.
    sigma (penalite_secu) = 1.
    """
    return {
        "achats": pd.DataFrame({
            "fournisseur_id": ["F01"] + ["F02"] * 3,
            "site_id": ["S01"] * 4,
            "produit_id": ["P01", "P02", "P02", "P02"],
            "periode": [1, 1, 2, 3],
            "quantite_kg": [30.0, *map(float, achats_p02)],
            "cout_dt": [30.0, 5.0, 5.0, 5.0],
        }),
        "reseau": pd.DataFrame({"site_id": ["S01"] * 3, "periode": [1, 2, 3],
                                "niveau_capacite": [1.0] * 3, "ouvert": [1] * 3}),
        "affectation": pd.DataFrame({"village_id": ["V01"], "site_principal": ["S01"], "site_secours": ["S01"]}),
        "demande": pd.DataFrame({
            "village_id": ["V01"] * 6,
            "produit_id": ["P01"] * 3 + ["P02"] * 3,
            "periode": [1, 2, 3] * 2,
            "quantite_kg": [10.0] * 3 + [5.0] * 3,
        }),
        "sites": pd.DataFrame({"site_id": ["S01"], "capacite_kg": [100.0], "capacite_froid_kg": [cap_froid]}),
        "produits": pd.DataFrame({"produit_id": ["P01", "P02"], "nom": ["semoule", "lait frais"],
                                  "famille": ["cereales", "produits_laitiers"], "besoin_froid": [0, 1]}),
        "stock_params": pd.DataFrame({
            "produit_id": ["P01", "P02"], "duree_vie_periodes": [12, 0], "cout_stock_kg": [1.0, 2.0],
            "cout_lancement": [25.0, 10.0], "stock_secu_kg": [5.0, 0.0],
            "cout_perte_kg": [50.0, 1.0], "penalite_rupture_kg": [100.0, 8.0],
        }),
        "stock_initial": pd.DataFrame({"site_id": ["S01", "S01"], "produit_id": ["P01", "P02"],
                                       "stock_kg": [0.0, 0.0]}),
    }


PARAMS_PETITS = {"nb_periodes": 3, "penalite_secu": 1.0, "mip_gap": 0.0, "ecrire": False}


def _kpi(res):
    return {k["nom"]: k["valeur"] for k in res["kpi"]}


def test_cas_calculable_a_la_main():
    """Optimum attendu = 120 DT.

    P01 : les 30 kg sont achetes en periode 1 (cumul achats = 30).
      - une seule commande en t=1 : K 25 + stockage (20 + 10) x 1 = 55
        + deficit de securite en t=3 (I3 = 0 < 5) : 5 x 1 = 5           -> 60
      - deux commandes (20 puis 10, ou 10 puis 20) : 50 + 10 + 10       -> 70
      - commande chaque mois : 75 + deficit 3 x 5 = 15                  -> 90
      => x = (30, 0, 0), I = (20, 10, 0), cout 60.
    P02 : duree de vie 0 => aucun stock porte ; achats 5 / 0 / 5.
      - t=1 : commander 5 (K 10) plutot que rompre 5 x 8 = 40
      - t=2 : plus rien de disponible (cumul achats 5 deja tire) => rupture 5 : 40
      - t=3 : commander 5 (K 10)
      => x = (5, 0, 5), r = (0, 5, 0), cout 60.
    Total = 60 + 60 = 120.

    Solution de base : P01 commande 10 chaque mois (75) + deficit 15 = 90 ;
    P02 identique a l'optimum (60). Total base = 150.
    """
    res = m5.run(petite_instance(), PARAMS_PETITS)
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["objectif"] == pytest.approx(120.0, abs=1e-6)

    st = res["resultats"]["stocks"].set_index(["produit_id", "periode"])
    assert list(st.loc["P01", "entree_kg"]) == [30.0, 0.0, 0.0]
    assert list(st.loc["P01", "stock_fin_kg"]) == [20.0, 10.0, 0.0]
    assert list(st.loc["P01", "commande"]) == [1, 0, 0]
    assert list(st.loc["P02", "entree_kg"]) == [5.0, 0.0, 5.0]
    assert list(st.loc["P02", "rupture_kg"]) == [0.0, 5.0, 0.0]
    assert list(st.loc["P02", "stock_fin_kg"]) == [0.0, 0.0, 0.0]
    assert list(st.loc["P02", "sortie_kg"]) == [5.0, 0.0, 5.0]

    k = _kpi(res)
    assert k["cout_total"] == pytest.approx(120.0)
    assert k["cout_lancement"] == pytest.approx(45.0)
    assert k["cout_stockage"] == pytest.approx(30.0)
    assert k["cout_rupture"] == pytest.approx(40.0)
    assert k["cout_stock_secu"] == pytest.approx(5.0)
    assert k["taux_service_pct"] == pytest.approx(100 * (1 - 5 / 45), abs=1e-3)
    assert k["cout_total_base"] == pytest.approx(150.0)
    assert k["gain_cout_total"] == pytest.approx(30.0)


def test_decomposition_par_site_identique():
    res = m5.run(petite_instance(), {**PARAMS_PETITS, "decomposition": "par_site"})
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["objectif"] == pytest.approx(120.0, abs=1e-6)


def test_cas_infaisable():
    """Ruptures interdites + capacite froide 2 kg < demande 5 kg => INFEASIBLE."""
    res = m5.run(petite_instance(achats_p02=(5, 5, 5), cap_froid=2.0),
                 {**PARAMS_PETITS, "rupture_autorisee": False})
    assert res["status"] == "INFEASIBLE"
    assert res["resultats"]["stocks"].empty
    assert list(res["resultats"]["stocks"].columns) == m5.COLONNES_STOCKS
    assert res["kpi"] == []
    assert res["meta"]["iis"], "l'IIS doit lister les contraintes en conflit"
    iis = res["meta"]["iis"]
    # Le grand M resserre (M = min(achats cumules, Cap)) porte deja la capacite :
    # selon l'IIS, le conflit passe par "capacite" ou par "lancement".
    assert any(n.startswith(("capacite[S01,froid", "lancement[S01,P02")) for n in iis)
    assert any(n.startswith("borne_sup(r[S01,P02") for n in iis)


def test_entrees_invalides():
    entrees = petite_instance()
    entrees["demande"] = entrees["demande"].drop(columns="quantite_kg")
    res = m5.run(entrees, PARAMS_PETITS)
    assert res["status"] == "ERREUR_ENTREES"
    assert "quantite_kg" in res["meta"]["erreur"]


def test_scenario_json_a_plat():
    p = m5.fusionner_params({"scenario_config": {"nom": "crise", "demande": {"facteur": 1.2},
                                                 "sites_fermes": ["S02"], "module_5": {"penalite_secu": 2}},
                             "time_limit": 30})
    assert p["facteur_demande"] == 1.2
    assert p["sites_fermes"] == ["S02"]
    assert p["penalite_secu"] == 2
    assert p["scenario"] == "crise"
    assert p["time_limit"] == 30


def test_scenario_json_format_commun():
    """Format commun de l'equipe : coefficients + modules.module_5 (prioritaire)."""
    sc = {"nom": "m5_test", "portee": "module_5",
          "coefficients": {"demande": 1.2, "cout_transport": 1.0, "prix_denrees": 1.0, "budget": 1.0,
                           "sites_fermes": ["S03"]},
          "modules": {"module_5": {"facteur_capacite_froid": 0.7, "rupture_autorisee": False}}}
    p = m5.fusionner_params({"scenario_config": sc})
    assert p["facteur_demande"] == 1.2 and p["_demande_du_scenario"]
    assert p["sites_fermes"] == ["S03"]
    assert p["facteur_capacite_froid"] == 0.7
    assert p["rupture_autorisee"] is False
    assert p["scenario"] == "m5_test"
    # un parametre explicite l'emporte sur le scenario
    assert m5.fusionner_params({"scenario_config": sc, "facteur_demande": 1.0})["facteur_demande"] == 1.0


def test_capacites_de_m1_dans_reseau():
    """Format de M1 : niveau_capacite est un niveau (0, 1, 2...) et reseau.csv donne les capacites du mois.
    Capacite froide 2 kg dans reseau (alors que le site candidat en a 100) + ruptures interdites
    => infaisable : la capacite de M1 est bien utilisee, le niveau n'est pas pris comme facteur."""
    entrees = petite_instance(achats_p02=(5, 5, 5))
    entrees["reseau"] = entrees["reseau"].assign(niveau_capacite=2, capacite_kg=100.0, capacite_froid_kg=2.0)
    res = m5.run(entrees, {**PARAMS_PETITS, "rupture_autorisee": False})
    assert res["status"] == "INFEASIBLE"
    # meme instance avec une capacite froide suffisante : realisable malgre niveau_capacite = 2
    entrees["reseau"]["capacite_froid_kg"] = 100.0
    res = m5.run(entrees, {**PARAMS_PETITS, "rupture_autorisee": False})
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["capacites_source"] == "reseau (M1)"


def test_dons_ajoutes_aux_disponibilites():
    """5 kg de dons de P02 en periode 2 comblent le trou d'achat : plus de rupture.
    P01 inchange (60) + P02 commande chaque mois (3 x 10 = 30) = 90."""
    entrees = petite_instance()
    entrees["dons"] = pd.DataFrame({"produit_id": ["P02"], "periode": [2], "quantite_kg": [5.0]})
    res = m5.run(entrees, PARAMS_PETITS)
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["objectif"] == pytest.approx(90.0, abs=1e-6)
    assert res["resultats"]["stocks"]["rupture_kg"].sum() == 0
    assert res["meta"]["dons_kg"] == 5.0


def test_village_sans_affectation_signale():
    entrees = petite_instance()
    extra = pd.DataFrame({"village_id": ["V99"], "produit_id": ["P01"], "periode": [1], "quantite_kg": [7.0]})
    entrees["demande"] = pd.concat([entrees["demande"], extra], ignore_index=True)
    res = m5.run(entrees, PARAMS_PETITS)
    assert res["meta"]["demande_non_couverte_kg"] == 7.0
    assert any("V99" in a for a in res["meta"]["avertissements"])


def test_diagnostic_entrees():
    etats = {d["nom"]: d for d in m5.diagnostic_entrees("base")}
    assert set(etats) == set(m5.ENTREES)
    assert all(d["etat"] in ("ok", "secours", "optionnel_absent") for d in etats.values())
    mauvais = petite_instance()["demande"].drop(columns="quantite_kg")
    etats = {d["nom"]: d for d in m5.diagnostic_entrees("base", {"demande": mauvais})}
    assert etats["demande"]["etat"] == "manquant"


def test_fichiers_scenarios_m5():
    """Les scenarios m5_*.json de scenarios/ sont lus et resolus sans erreur."""
    noms = [n for n in m5.lister_scenarios_json() if n.startswith("m5_")]
    assert len(noms) >= 4
    table = m5.comparer_scenarios(scenarios={n: m5.charger_scenario(n) for n in noms})
    assert set(table["status"]) <= {"OPTIMAL", "TIME_LIMIT", "INFEASIBLE"}
    statuts = dict(zip(table["scenario"], table["status"]))
    assert statuts["m5_chambre_froide_reduite"] == "OPTIMAL"


# ---------------------------------------------------------------------------
# Instance de test complete (6 sites, 10 villages, 15 produits, 12 mois)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def resultat_complet():
    t0 = time.perf_counter()
    res = m5.run(None, {"ecrire": False})
    res["_duree_mur"] = time.perf_counter() - t0
    return res


def test_contrat_sortie(resultat_complet):
    res = resultat_complet
    assert set(res) >= {"status", "resultats", "kpi", "graphiques", "meta"}
    assert res["status"] in ("OPTIMAL", "TIME_LIMIT")
    st = res["resultats"]["stocks"]
    assert list(st.columns) == m5.COLONNES_STOCKS
    nb_produits = st["produit_id"].nunique()
    assert len(st) == len(res["meta"]["sites_ouverts"]) * nb_produits * 12
    for c in ("site_id", "produit_id"):
        assert st[c].map(type).eq(str).all()
    assert pd.api.types.is_integer_dtype(st["periode"])
    assert pd.api.types.is_integer_dtype(st["commande"])
    assert st["commande"].isin([0, 1]).all()
    for c in ("stock_debut_kg", "entree_kg", "sortie_kg", "stock_fin_kg", "rupture_kg", "perte_kg"):
        assert pd.api.types.is_float_dtype(st[c])
        assert (st[c] >= 0).all(), c
    ecart = st["stock_debut_kg"] + st["entree_kg"] - st["sortie_kg"] - st["stock_fin_kg"]
    assert ecart.abs().max() < 1e-6
    # continuite : stock_debut(t) = stock_fin(t-1)
    st = st.sort_values(["site_id", "produit_id", "periode"])
    prec = st.groupby(["site_id", "produit_id"])["stock_fin_kg"].shift()
    assert (st["stock_debut_kg"] - prec).dropna().abs().max() < 1e-9
    # entree uniquement si commande lancee
    assert (st.loc[st["entree_kg"] > 0, "commande"] == 1).all()

    for k in res["kpi"]:
        assert set(k) == {"nom", "valeur", "unite", "description"}
    for g in res["graphiques"].values():
        assert set(g) >= {"type", "data", "description"}
    for c in ("temps_resolution_s", "objectif", "gap", "nb_variables", "nb_binaires"):
        assert c in res["meta"]


def test_performance(resultat_complet):
    assert resultat_complet["_duree_mur"] < 60
    assert resultat_complet["meta"]["gap"] <= 0.01 + 1e-9


def test_optimise_meilleur_que_base(resultat_complet):
    k = _kpi(resultat_complet)
    assert k["cout_total"] <= k["cout_total_base"]


@pytest.fixture(scope="module")
def comparaison():
    return m5.comparer_scenarios().set_index("scenario")


def test_scenarios(comparaison):
    c = comparaison
    assert len(c) >= 4
    assert (c["status"] == "OPTIMAL").all()
    base = c.loc["base"]
    tol = base["cout_total"] * 0.01  # gap MIP de 1 %
    # demande +20 % (achats M4 inchanges) : plus de ruptures, service en baisse, cout en hausse
    d = c.loc["demande_plus_20"]
    assert d["rupture_totale_kg"] > base["rupture_totale_kg"]
    assert d["taux_service_pct"] < base["taux_service_pct"]
    assert d["cout_total"] > base["cout_total"]
    # fermeture d'un site : la demande est reroutee vers des sites sans achats correspondants
    ferme = c.loc[[i for i in c.index if i.startswith("site_")][0]]
    assert ferme["taux_service_pct"] < base["taux_service_pct"]
    assert ferme["cout_total"] > base["cout_total"]
    # capacite froide -30 % : ensemble realisable plus petit => cout >= base
    f = c.loc["froid_moins_30"]
    assert f["cout_total"] >= base["cout_total"] - tol
    assert f["taux_service_pct"] <= base["taux_service_pct"] + 1e-6
    assert f["occupation_max_froid_pct"] >= base["occupation_max_froid_pct"]
    # duree de vie divisee par 2 : contrainte plus forte => cout >= base
    dv = c.loc["duree_vie_divisee_2"]
    assert dv["cout_total"] >= base["cout_total"] - tol
