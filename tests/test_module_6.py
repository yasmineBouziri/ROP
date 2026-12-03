"""Tests du module M6. Lancer depuis la racine du depot : pytest tests/test_module_6.py -v"""
import sys
from pathlib import Path

import pandas as pd
import pytest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

from modules.module_6 import charger_entrees, diagnostic_entrees, ecrire_sorties, params_scenario, run  # noqa: E402


def petit_cas(stock_s1=100.0, stock_s2=0.0, ouvert_s1=1):
    """2 villages A et B (demande 100 chacun), 1 produit, 1 periode.
    A : principal S1, secours S2. B : principal S2, secours S1."""
    return {
        "demande": pd.DataFrame(
            {"village_id": ["A", "B"], "produit_id": ["P01"] * 2, "periode": [1, 1], "quantite_kg": [100.0, 100.0]}
        ),
        "stocks": pd.DataFrame(
            {"site_id": ["S1", "S2"], "produit_id": ["P01"] * 2, "periode": [1, 1],
             "stock_debut_kg": [stock_s1, stock_s2], "entree_kg": [0.0, 0.0]}
        ),
        "reseau": pd.DataFrame({"site_id": ["S1", "S2"], "periode": [1, 1], "ouvert": [ouvert_s1, 1]}),
        "affectation": pd.DataFrame(
            {"village_id": ["A", "B"], "site_principal": ["S1", "S2"], "site_secours": ["S2", "S1"]}
        ),
        "priorites": pd.DataFrame({"produit_id": ["P01"], "poids": [1.0]}),
        "couts": pd.DataFrame(
            {"site_id": ["S1", "S1", "S2", "S2"], "village_id": ["A", "B", "A", "B"], "cout_kg": [0.1, 0.2, 0.2, 0.1]}
        ),
    }


def kpi(res, nom):
    return next(k["valeur"] for k in res["kpi"] if k["nom"] == nom)


# ---- 1. Cas vérifiable à la main -------------------------------------------
def test_cas_a_la_main_equite():
    """Stock total 100 kg pour 200 kg de demande, tout en S1.
    A optimum max-min : chaque village recoit 50 kg (50 %). La base donne 100 % a A et 0 % a B."""
    res = run(petit_cas(), {})
    assert res["status"] == "OPTIMAL"
    alloc = res["resultats"]["allocation"].set_index("village_id")["quantite_kg"]
    assert alloc["A"] == pytest.approx(50.0, abs=1e-3)
    assert alloc["B"] == pytest.approx(50.0, abs=1e-3)
    assert kpi(res, "satisfaction_min") == pytest.approx(50.0, abs=1e-3)
    base_min = res["resultats"]["comparaison_kpi"].set_index("kpi").loc["satisfaction_min", "base"]
    assert base_min == pytest.approx(0.0, abs=1e-6)


def test_cas_a_la_main_proportionnel_si_meme_site():
    """Si les deux villages dependent du meme site, modele et base coincident (50 % / 50 %)."""
    e = petit_cas()
    e["affectation"] = pd.DataFrame(
        {"village_id": ["A", "B"], "site_principal": ["S1", "S1"], "site_secours": ["S2", "S2"]}
    )
    res = run(e, {})
    comp = res["resultats"]["comparaison_kpi"].set_index("kpi")
    assert comp.loc["satisfaction_min", "modele"] == pytest.approx(50.0, abs=1e-3)
    assert comp.loc["satisfaction_min", "base"] == pytest.approx(50.0, abs=1e-3)


# ---- 2. Cas infaisable ------------------------------------------------------
def test_cas_infaisable_z_min_trop_eleve():
    """Stock 100 kg pour 200 kg de demande : imposer 90 % de satisfaction est impossible."""
    res = run(petit_cas(), {"z_min": 0.9})
    assert res["status"] == "INFEASIBLE"
    assert res["resultats"] == {}


def test_colonne_manquante_leve_une_erreur():
    e = petit_cas()
    e["demande"] = e["demande"].drop(columns=["quantite_kg"])
    with pytest.raises(ValueError, match="quantite_kg"):
        run(e, {})


# ---- 3. Contraintes respectées ---------------------------------------------
def test_site_ferme_ne_livre_rien():
    res = run(petit_cas(), {"sites_fermes": ["S1"]})
    assert res["status"] == "OPTIMAL"
    assert res["resultats"]["allocation"].empty  # S2 n'a pas de stock


def test_limite_transport():
    res = run(petit_cas(), {"limite_transport_kg": 30.0})
    assert res["resultats"]["allocation"]["quantite_kg"].sum() <= 30.0 + 1e-3


# ---- 4. Instance de test complète + scénarios -------------------------------
@pytest.fixture(scope="module")
def entrees():
    return charger_entrees(RACINE, factices=True)


TOL_KG = 1e-2  # tolerance : les quantites sont arrondies a 3 decimales dans allocation.csv


def verifier_contraintes(res, entrees, facteur_stock=1.0, facteur_demande=1.0):
    alloc = res["resultats"]["allocation"]
    st = entrees["stocks"].assign(st=lambda d: (d["stock_debut_kg"] + d["entree_kg"]) * facteur_stock)
    sortie_site = alloc.groupby(["site_id", "produit_id", "periode"])["quantite_kg"].sum()
    st = st.set_index(["site_id", "produit_id", "periode"])["st"]
    assert (sortie_site <= st.reindex(sortie_site.index) + TOL_KG).all()  # C1
    dem = entrees["demande"].set_index(["village_id", "produit_id", "periode"])["quantite_kg"] * facteur_demande
    recu = alloc.groupby(["village_id", "produit_id", "periode"])["quantite_kg"].sum()
    assert (recu <= dem.reindex(recu.index) + TOL_KG).all()  # C2
    assert (alloc["quantite_kg"] >= 0).all()


def test_base_respecte_le_contrat_et_les_contraintes(entrees):
    res = run(entrees, {})
    assert res["status"] == "OPTIMAL"
    alloc = res["resultats"]["allocation"]
    assert list(alloc.columns) == ["site_id", "village_id", "produit_id", "periode", "quantite_kg"]
    assert {"nom", "valeur", "unite", "description"} <= set(res["kpi"][0])
    assert "temps_resolution_s" in res["meta"]
    verifier_contraintes(res, entrees)


def test_temps_de_resolution(entrees):
    res = run(entrees, {})
    assert res["meta"]["temps_resolution_s"] < 60


@pytest.mark.parametrize(
    "nom, params, fs, fd",
    [
        ("penurie_severe", {"facteur_stock": 0.7}, 0.7, 1.0),
        ("panne_site", {"sites_fermes": ["S03"]}, 1.0, 1.0),
        ("hausse_demande", {"facteur_demande": 1.1}, 1.0, 1.1),
    ],
)
def test_scenarios_battent_la_base_sur_equite(entrees, nom, params, fs, fd):
    res = run(entrees, params)
    assert res["status"] == "OPTIMAL"
    verifier_contraintes(res, entrees, fs, fd)
    comp = res["resultats"]["comparaison_kpi"].set_index("kpi")
    assert comp.loc["satisfaction_min_village", "modele"] >= comp.loc["satisfaction_min_village", "base"] - 1e-6
    assert comp.loc["ecart_satisfaction_villages", "modele"] <= comp.loc["ecart_satisfaction_villages", "base"] + 1e-6

# ---- 5. Integration avec les autres modules ----------------------------------
def test_repli_sur_les_fichiers_factices(tmp_path):
    """Sans sorties amont, chaque entree vient de data/module_6/factices (ou data/module_6)."""
    e = charger_entrees(RACINE, scenario="scenario_inexistant_xyz")
    for nom in ("priorites", "couts"):
        assert e["_sources"][nom].startswith("data/module_6/")
    assert all(nom in e for nom in ("demande", "stocks", "reseau", "affectation"))


def test_sortie_amont_prioritaire(tmp_path):
    """Une sortie reelle de M2 dans outputs/<scenario>/module_2/ est preferee au fichier factice."""
    import shutil
    racine = tmp_path
    shutil.copytree(RACINE / "data" / "module_6", racine / "data" / "module_6")
    (racine / "outputs" / "base" / "module_2").mkdir(parents=True)
    dem = pd.read_csv(RACINE / "data" / "module_6" / "factices" / "demande.csv")
    dem.to_csv(racine / "outputs" / "base" / "module_2" / "demande.csv", index=False)
    e = charger_entrees(racine)
    assert e["_sources"]["demande"] == "outputs/base/module_2/demande.csv"
    assert e["_sources"]["stocks"] == "data/module_6/factices/stocks.csv"
    etats = {d["nom"]: d["etat"] for d in diagnostic_entrees(racine)}
    assert etats["demande"] == "ok" and etats["stocks"] == "secours"


def test_params_scenario_formats():
    commun = {"coefficients": {"demande": 1.1, "sites_fermes": ["S03"], "cout_transport": 1.3},
              "modules": {"module_6": {"facteur_stock": 0.7}}}
    assert params_scenario(commun) == {"facteur_demande": 1.1, "sites_fermes": ["S03"], "facteur_stock": 0.7}
    plat = {"nom": "x", "demande": 0.9, "module_6": {"gamma": 0.05}}
    assert params_scenario(plat) == {"facteur_demande": 0.9, "gamma": 0.05}


def test_fichiers_scenarios_m6(entrees):
    import json
    for f in sorted((RACINE / "scenarios").glob("m6_*.json")):
        res = run(entrees, params_scenario(json.loads(f.read_text(encoding="utf-8"))))
        assert res["status"] == "OPTIMAL", f.name


def test_ecrire_sorties_dans_module_6(entrees, tmp_path):
    dossier = ecrire_sorties(run(entrees, {}), tmp_path, "base")
    assert dossier == tmp_path / "outputs" / "base" / "module_6"
    lu = pd.read_csv(dossier / "allocation.csv")
    assert list(lu.columns) == ["site_id", "village_id", "produit_id", "periode", "quantite_kg"]
