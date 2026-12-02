"""Tests de M2 : cas vérifiable à la main, cas infaisable, scénarios comparés à la base.

Lancer :  pytest tests/test_module_2.py -v
Les tests construisent leurs propres données en mémoire (indépendants des CSV du projet),
sauf test_donnees_reelles qui est ignoré si les fichiers sont absents.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
pytest.importorskip("gurobipy")
from modules import module_2 as m2  # noqa: E402

PERIODES = list(range(1, 13))
SAISON = {t: 1.0 for t in PERIODES}
SAISON[3], SAISON[4] = 1.5, 0.5          # moyenne = 1 ; pic en période 3, creux en période 4


def entrees_min(historique=False, annees=(2022, 2023, 2024)):
    """1 village, 1 tranche d'âge (10 enfants), 1 produit à 0,5 kg/enfant/jour, 30 jours.

    Besoin théorique à la main : 10 x 0,5 x 30 = 150 kg par période, 1800 kg par an.
    """
    e = {
        "menus": pd.DataFrame({"tranche_age": ["6-12"], "produit_id": ["P01"],
                               "kg_par_enfant_jour": [0.5]}),
        "effectifs": pd.DataFrame({"village_id": ["V01"], "tranche_age": ["6-12"],
                                   "nb_enfants": [10]}),
        "norme_non_alim": pd.DataFrame({"produit_id": ["P01"], "tranche_age": ["6-12"],
                                        "qte_par_enfant_mois": [0.0]}),
        "produits": pd.DataFrame({"produit_id": ["P01"], "famille": ["cereales"]}),
        "periodes": pd.DataFrame({"periode": PERIODES}),
        "jours": pd.DataFrame({"periode": PERIODES, "jours": [30] * 12}),
    }
    if historique:
        e["historique"] = pd.DataFrame(
            [(y, "V01", "P01", t, 150.0 * SAISON[t]) for y in annees for t in PERIODES],
            columns=["annee", "village_id", "produit_id", "periode", "quantite_kg"])
    return e


def kpi(res):
    return {k["nom"]: k["valeur"] for k in res["kpi"]}


SANS_HIST = {"utiliser_historique": False, "marge_securite": 0.0}
CALIB = {"lambda_prior": 0.0, "marge_securite": 0.0, "tau": 0.5}


# ----------------------------------------------------------------------------- cas de base
def test_cas_main_sans_historique():
    res = m2.run(entrees_min(), SANS_HIST)
    d = res["resultats"]["demande"]
    assert res["status"] == "OPTIMAL"
    assert list(d.columns) == ["village_id", "produit_id", "periode", "quantite_kg"]
    assert len(d) == 12
    assert d["quantite_kg"].tolist() == pytest.approx([150.0] * 12)
    k = kpi(res)
    assert k["demande_annuelle_totale"] == pytest.approx(1800.0)
    assert k["ratio_pic_moyenne"] == pytest.approx(1.0)
    assert res["meta"]["temps_resolution_s"] < 60


def test_conversion_non_alimentaire_en_kg():
    e = entrees_min()
    # 2 unités par enfant et par mois, 0,1 kg l'unité : 10 x 2 x 0,1 = 2 kg de plus par période
    e["norme_non_alim"] = pd.DataFrame({"produit_id": ["P01"], "tranche_age": ["6-12"],
                                        "qte_par_enfant_mois": [2.0], "kg_par_unite": [0.1]})
    d = m2.run(e, SANS_HIST)["resultats"]["demande"]
    assert d["quantite_kg"].tolist() == pytest.approx([152.0] * 12)


# ----------------------------------------------------------------------------- calibration PL
def test_calibration_retrouve_la_saison():
    res = m2.run(entrees_min(historique=True), CALIB)
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["mode"] == "calibration_lp"
    d = res["resultats"]["demande"].set_index("periode")["quantite_kg"]
    assert d[3] == pytest.approx(225.0, abs=1e-2)     # 150 x 1,5
    assert d[4] == pytest.approx(75.0, abs=1e-2)      # 150 x 0,5
    assert d[1] == pytest.approx(150.0, abs=1e-2)


def test_facteurs_de_moyenne_un():
    f = m2.run(entrees_min(historique=True), {"tau": 0.8})["resultats"]["facteurs_saisonniers"]
    assert f.groupby("famille")["facteur"].mean().iloc[0] == pytest.approx(1.0)


def test_le_modele_bat_la_base():
    k = kpi(m2.run(entrees_min(historique=True), CALIB))
    assert k["wape_modele_pct"] == pytest.approx(0.0, abs=0.05)
    assert k["wape_base_pct"] == pytest.approx(100 * 150 / 1800, abs=0.1)   # 8,33 %
    assert k["wape_modele_pct"] < k["wape_base_pct"]
    assert k["sous_estimation_modele_pct"] <= k["sous_estimation_base_pct"]


def test_historique_incomplet_avertit():
    e = entrees_min(historique=True)
    h = e["historique"]
    e["historique"] = h[~((h["annee"] == 2022) & (h["periode"] == 5))]
    res = m2.run(e, CALIB)
    assert res["status"] == "OPTIMAL"
    assert any("absents" in a for a in res["meta"]["avertissements"])


# ----------------------------------------------------------------------------- infaisable
def test_cas_infaisable():
    # moyenne des facteurs = 1 sur 12 périodes impossible si f <= 0,5
    res = m2.run(entrees_min(historique=True), {"f_max": 0.5})
    assert res["status"] == "INFEASIBLE"
    assert res["resultats"] == {}


# ----------------------------------------------------------------------------- scénarios
def test_scenarios_compares_a_la_base():
    base = kpi(m2.run(entrees_min(), SANS_HIST))["demande_annuelle_totale"]
    cas = {
        "baisse_demande_20": ({"demande": 0.8}, 0.8),                    # clé de scénario partagée
        "croissance_10": ({"taux_croissance_effectifs": 0.10}, 1.1),
        "marge_10": ({"marge_securite": 0.10}, 1.1),
    }
    for nom, (over, ratio) in cas.items():
        tot = kpi(m2.run(entrees_min(), {**SANS_HIST, **over}))["demande_annuelle_totale"]
        assert tot == pytest.approx(base * ratio, rel=1e-6), nom


def test_scenario_tau_et_lissage():
    e = entrees_min(historique=True)
    for over in ({"tau": 0.8}, {"tau": 0.5}, {"delta_max": 0.3}):
        res = m2.run(e, over)
        assert res["status"] == "OPTIMAL", over


def test_cle_scenario_partage():
    assert m2.normaliser_params({"demande": 0.8})["coef_demande"] == 0.8


def test_charger_scenario_json(tmp_path):
    (tmp_path / "scenarios").mkdir()
    (tmp_path / "scenarios" / "baisse_demande.json").write_text(
        json.dumps({"nom": "x", "demande": 0.8, "cout_transport": 1.3}), encoding="utf-8")
    assert m2.charger_scenario("baisse_demande", tmp_path) == {"demande": 0.8}
    assert m2.charger_scenario("inexistant", tmp_path) == {}


def test_charger_scenario_format_commun(tmp_path):
    """Format de core/scenarios.py : coefficients + surcharges par module."""
    (tmp_path / "scenarios").mkdir()
    (tmp_path / "scenarios" / "s.json").write_text(json.dumps({
        "nom": "s", "coefficients": {"demande": 0.85, "cout_transport": 1.3},
        "modules": {"module_2": {"tau": 0.8}, "module_1": {"budget": 5}}}), encoding="utf-8")
    assert m2.charger_scenario("s", tmp_path) == {"demande": 0.85, "tau": 0.8}


def test_avertissements_de_coherence():
    e = entrees_min()
    e["effectifs"] = pd.concat([e["effectifs"], pd.DataFrame(
        {"village_id": ["V01"], "tranche_age": ["0-3"], "nb_enfants": [4]})])
    e["produits"] = pd.DataFrame({"produit_id": ["P01", "P02"], "famille": ["a", "b"]})
    e["facteurs_saisonniers"] = pd.DataFrame({"periode": [1], "famille": ["zzz"], "facteur": [1.0]})
    e["historique"] = pd.DataFrame({"annee": [2024], "village_id": ["V01"],
                                    "produit_id": ["P99"], "periode": [1], "quantite_kg": [1.0]})
    txt = " | ".join(m2.run(e, SANS_HIST)["meta"]["avertissements"])
    for attendu in ("sans menu", "sans aucune demande", "P99", "zzz"):
        assert attendu in txt, attendu


# ----------------------------------------------------------------------------- validation
def test_produit_inconnu():
    e = entrees_min()
    e["menus"] = pd.DataFrame({"tranche_age": ["6-12"], "produit_id": ["P99"],
                               "kg_par_enfant_jour": [0.5]})
    with pytest.raises(ValueError, match="produit_id absents"):
        m2.run(e, SANS_HIST)


def test_colonne_manquante():
    e = entrees_min()
    e["effectifs"] = e["effectifs"].drop(columns=["nb_enfants"])
    with pytest.raises(ValueError, match="colonnes manquantes"):
        m2.run(e, SANS_HIST)


def test_valeur_negative():
    e = entrees_min()
    e["effectifs"]["nb_enfants"] = -5
    with pytest.raises(ValueError, match="négative"):
        m2.run(e, SANS_HIST)


def test_periode_hors_1_12():
    e = entrees_min()
    e["periodes"] = pd.DataFrame({"periode": list(range(1, 14))})
    with pytest.raises(ValueError, match="1–12"):
        m2.run(e, SANS_HIST)


def test_parametre_invalide():
    with pytest.raises(ValueError):
        m2.normaliser_params({"tau": 1.5})


# ----------------------------------------------------------------------------- sorties
def test_ecriture_sorties(tmp_path):
    res = m2.run(entrees_min(historique=True), CALIB)
    m2.ecrire_sorties(res, tmp_path / "outputs" / "base" / "module_2")
    dossier = tmp_path / "outputs" / "base" / "module_2"
    assert (dossier / "demande.csv").exists()
    assert (dossier / "complements" / "facteurs_saisonniers.csv").exists()
    assert (dossier / "complements" / "kpi.csv").exists()
    lu = pd.read_csv(dossier / "demande.csv", dtype={"village_id": str, "produit_id": str})
    assert list(lu.columns) == ["village_id", "produit_id", "periode", "quantite_kg"]


def test_contrat_retour():
    res = m2.run(entrees_min(historique=True), CALIB)
    assert {"status", "resultats", "kpi", "graphiques", "meta"} <= set(res)
    assert all({"nom", "valeur", "unite", "description"} <= set(k) for k in res["kpi"])
    assert all({"type", "data", "description"} <= set(g) for g in res["graphiques"].values())
    assert "temps_resolution_s" in res["meta"] and "objectif" in res["meta"]


# ----------------------------------------------------------------------------- données réelles
FICHIERS_REELS = ["data/master/produits.csv", "data/master/periodes.csv",
                  "data/module_2/effectifs.csv", "data/module_2/norme_non_alim.csv",
                  "data/module_2/menus_test.csv"]


@pytest.mark.skipif(not all((RACINE / f).exists() for f in FICHIERS_REELS),
                    reason="fichiers de données du projet absents")
def test_donnees_reelles(tmp_path):
    e = m2.charger_entrees("base", forcer_test=True)
    res = m2.run(e, {})
    assert res["status"] in ("OPTIMAL", "TIME_LIMIT")
    d = res["resultats"]["demande"]
    assert d["periode"].between(1, 12).all()
    assert (d["quantite_kg"] >= 0).all()
    assert d["village_id"].map(type).eq(str).all()
    m2.ecrire_sorties(res, tmp_path)
    assert (tmp_path / "demande.csv").exists()