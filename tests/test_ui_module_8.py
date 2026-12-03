"""Tests d'intégration et IHM pour la page Module 8 (`ui/pages/08_module_08_planning.py`)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from unittest.mock import patch

import pandas as pd
import plotly.graph_objects as go
import pytest
from streamlit.testing.v1 import AppTest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import config.settings as settings  # noqa: E402
from modules.module_8 import ENTREES  # noqa: E402

PAGE_PATH = ROOT_DIR / "ui" / "pages" / "08_module_08_planning.py"


def _importer_page_m8():
    """Importe le module de la page M8 sans déclencher le rendu Streamlit."""
    spec = importlib.util.spec_from_file_location("page_module_08_test", PAGE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _creer_csv_complets(racine: Path, *, avec_m7: bool = False) -> None:
    """Crée une arborescence de test valide sous `racine`."""
    data_m8 = racine / "data" / "module_8"
    data_m8.mkdir(parents=True, exist_ok=True)
    src_m8 = ROOT_DIR / "data" / "module_8"
    for nom in ("personnel.csv", "besoins_tournees.csv", "projets.csv", "tournees_m7_test.csv"):
        (data_m8 / nom).write_text((src_m8 / nom).read_text(encoding="utf-8"), encoding="utf-8")

    if avec_m7:
        out_m7 = racine / "outputs" / "module_7"
        out_m7.mkdir(parents=True, exist_ok=True)
        (out_m7 / "tournees.csv").write_text(
            (src_m8 / "tournees_m7_test.csv").read_text(encoding="utf-8"),
            encoding="utf-8",
        )


def _copier_scenarios_json(racine: Path) -> Path:
    """Copie les fichiers JSON de `scenarios/` dans `racine/scenarios`."""
    dest = racine / "scenarios"
    dest.mkdir(parents=True, exist_ok=True)
    src_sc = ROOT_DIR / "scenarios"
    for f in src_sc.glob("*.json"):
        (dest / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def test_ui_01_ouverture_page_sans_erreur_ni_calcul_auto(tmp_path, monkeypatch):
    """La page s'ouvre proprement sans erreur et ne lance jamais le solveur automatiquement."""
    monkeypatch.setattr(settings, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(settings, "SCENARIOS_DIR", tmp_path / "scenarios")

    with patch("modules.module_8.run") as mock_run:
        at = AppTest.from_file(str(PAGE_PATH), default_timeout=20)
        at.run()

    assert len(at.exception) == 0
    assert len(at.error) == 0
    assert at.session_state["m8_resultat"] is None
    assert mock_run.call_count == 0
    libelles_boutons = [b.label for b in at.button]
    assert libelles_boutons.count("Résoudre") == 1
    assert "Comparer les scénarios" in libelles_boutons

    # Modifier un paramètre et relancer ne doit pas déclencher l'optimisation automatiquement
    num_budget = [n for n in at.number_input if "Budget" in n.label][0]
    with patch("modules.module_8.run") as mock_run_rerun:
        num_budget.set_value(45000.0).run()
    assert len(at.exception) == 0
    assert at.session_state["m8_resultat"] is None
    assert mock_run_rerun.call_count == 0


def test_ui_02_dependances_disponibles_et_secours(tmp_path, monkeypatch):
    """Vérifie la détection des sources M7 vs secours autonome et des fichiers M8."""
    mod = _importer_page_m8()

    etat_depot = mod.charger_entrees_m8(scenario_actif="base8")
    assert etat_depot["pret"] is True
    assert etat_depot["erreurs"] == []
    deps_par_nom = {d["nom"]: d for d in etat_depot["dependances"]}
    assert set(deps_par_nom.keys()) == set(ENTREES.keys())
    assert deps_par_nom["personnel"]["etat"] == "ok"
    assert deps_par_nom["besoins"]["etat"] == "ok"
    assert deps_par_nom["projets"]["etat"] == "ok"

    _creer_csv_complets(tmp_path, avec_m7=True)
    monkeypatch.setattr(mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(mod, "OUTPUTS_DIR", tmp_path / "outputs")
    etat_m7 = mod.charger_entrees_m8(scenario_actif="base8")
    assert etat_m7["pret"] is True
    assert etat_m7["utilise_secours"] is False
    deps_m7 = {d["nom"]: d for d in etat_m7["dependances"]}
    assert deps_m7["tournees"]["etat"] == "ok"


def test_ui_03_dependances_manquantes_et_colonnes_attendues(tmp_path, monkeypatch):
    """Un fichier absent ou incomplet bloque la résolution et précise fichier + colonnes."""
    mod = _importer_page_m8()
    _creer_csv_complets(tmp_path, avec_m7=False)
    (tmp_path / "data" / "module_8" / "personnel.csv").unlink()
    df_proj = pd.read_csv(tmp_path / "data" / "module_8" / "projets.csv").drop(columns=["cout_dt"])
    df_proj.to_csv(tmp_path / "data" / "module_8" / "projets.csv", index=False)

    monkeypatch.setattr(mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(mod, "OUTPUTS_DIR", tmp_path / "outputs")

    etat = mod.charger_entrees_m8(scenario_actif="base8")
    assert etat["pret"] is False
    deps = {d["nom"]: d for d in etat["dependances"]}
    assert deps["personnel"]["etat"] == "manquant"
    assert deps["projets"]["etat"] == "manquant"
    texte_err = "\n".join(etat["erreurs"])
    assert "data/module_8/personnel.csv" in texte_err
    assert "personne_id" in texte_err
    assert "cout_dt" in texte_err

    monkeypatch.setattr(settings, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(settings, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(settings, "SCENARIOS_DIR", tmp_path / "scenarios")
    at = AppTest.from_file(str(PAGE_PATH), default_timeout=20)
    at.run()
    assert len(at.exception) == 0
    assert len(at.error) >= 1
    btn_res = [b for b in at.button if b.label == "Résoudre"][0]
    assert btn_res.disabled is True


def test_ui_04_05_06_resolution_kpis_separes_scatter_et_graphiques(tmp_path, monkeypatch):
    """Le clic sur Résoudre restitue KPIs globaux, sections A/B séparées, scatter et graphiques."""
    monkeypatch.setattr(settings, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(settings, "SCENARIOS_DIR", tmp_path / "scenarios")

    at = AppTest.from_file(str(PAGE_PATH), default_timeout=25)
    at.run()
    assert at.session_state["m8_resultat"] is None

    btn_res = [b for b in at.button if b.label == "Résoudre"][0]
    btn_res.click().run()

    assert len(at.exception) == 0
    assert len(at.error) == 0
    res = at.session_state["m8_resultat"]
    assert res is not None
    assert res["status"] == "OPTIMAL"
    assert len(at.success) >= 1
    assert len(at.dataframe) >= 4

    dossier_out = tmp_path / "outputs" / "base8" / "module_8"
    assert (dossier_out / "planning.csv").exists()
    assert (dossier_out / "investissements.csv").exists()

    # Conservation après un rerun Streamlit (modification de paramètre sans relancer Résoudre)
    num_budget = [n for n in at.number_input if "Budget" in n.label][0]
    num_budget.set_value(35000.0).run()
    assert len(at.exception) == 0
    assert at.session_state["m8_resultat"]["status"] == "OPTIMAL"
    assert any("Cliquez sur « Résoudre » pour recalculer" in w.value for w in at.warning)

    # Vérifie les 3 catégories de KPIs (Global, Problème A, Problème B)
    mod = _importer_page_m8()
    etat = mod.charger_entrees_m8(scenario_actif="base8")
    nb_projets = len(etat["entrees"]["projets"])

    kpis_glob = mod.selectionner_kpis_globaux(res, "base8")
    kpis_a = mod.selectionner_kpis_partie_a(res)
    kpis_b = mod.selectionner_kpis_partie_b(res, nb_projets)
    assert len(kpis_glob) == 4
    assert len(kpis_a) == 4
    assert len(kpis_b) == 4
    assert all(k.get("titre") and k.get("valeur") and k.get("aide") for k in kpis_glob + kpis_a + kpis_b)
    assert "100 %" in kpis_a[0]["valeur"]
    assert "DT" in kpis_b[0]["valeur"]

    # Vérifie le Gantt, le graphique barres investissements, le budget et le scatter plot
    fig_gantt = mod.construire_figure_gantt_m8(
        res["graphiques"]["planning_gantt"]["data"],
        etat["entrees"]["personnel"],
    )
    assert isinstance(fig_gantt, go.Figure)
    n_trav = len(res["graphiques"]["planning_gantt"]["data"]["barres_travail"])
    n_trans = len(res["graphiques"]["planning_gantt"]["data"]["transitions_reelles"])
    assert len(fig_gantt.data) == n_trav + n_trans

    fig_budget = mod.construire_figure_budget_m8(59000.0, 1000.0, 60000.0)
    assert isinstance(fig_budget, go.Figure)
    assert len(fig_budget.data) == 2

    fig_inv = mod.construire_figure_investissements_m8(
        res["resultats"]["investissements"],
        etat["entrees"]["projets"],
    )
    assert isinstance(fig_inv, go.Figure)
    assert len(fig_inv.data) >= 2

    df_inv = res["resultats"]["investissements"]
    fig_scatter = mod.construire_figure_scatter_investissements_m8(
        df_inv,
        etat["entrees"]["projets"],
    )
    assert isinstance(fig_scatter, go.Figure)
    noms_traces = {t.name for t in fig_scatter.data}
    assert "Retenu" in noms_traces
    assert "Non retenu" in noms_traces
    total_points = sum(len(t.x) for t in fig_scatter.data)
    assert total_points == len(df_inv)
    assert mod.construire_figure_scatter_investissements_m8(pd.DataFrame(), None) is None


def test_ui_07_statuts_erreurs_validation_et_gurobi_manquant(tmp_path, monkeypatch):
    """Vérifie le mapping des statuts et la gestion explicite des erreurs de validation / solveur."""
    mod = _importer_page_m8()

    assert mod.statut_badge_depuis_resultat({"status": "OPTIMAL"})[0] == "optimal"
    assert mod.statut_badge_depuis_resultat({"status": "OPTIMAL_EFFECTIF_REDUIT"}) == (
        "donnees_fictives",
        "Optimal · effectif réduit",
    )
    assert mod.statut_badge_depuis_resultat({"status": "TIME_LIMIT"})[0] == "limite_temps"
    assert mod.statut_badge_depuis_resultat({"status": "INFEASIBLE"})[0] == "infaisable"
    assert mod.statut_badge_depuis_resultat({"status": "PARTIEL_OPTIMAL_INFEASIBLE"})[0] == "limite_temps"
    assert mod.statut_badge_depuis_resultat({"status": "ERREUR_EXECUTION"})[0] == "erreur"

    _creer_csv_complets(tmp_path, avec_m7=False)
    df_t = pd.read_csv(tmp_path / "data" / "module_8" / "tournees_m7_test.csv")
    df_t.loc[0, "heure_depart"] = "25:00"
    df_t.to_csv(tmp_path / "data" / "module_8" / "tournees_m7_test.csv", index=False)

    monkeypatch.setattr(settings, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(settings, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(settings, "SCENARIOS_DIR", tmp_path / "scenarios")

    at = AppTest.from_file(str(PAGE_PATH), default_timeout=20)
    at.run()
    btn_res = [b for b in at.button if b.label == "Résoudre"][0]
    btn_res.click().run()
    assert len(at.exception) == 0
    assert at.session_state["m8_resultat"] is None
    assert at.session_state["m8_erreur"] is not None
    assert len(at.error) >= 1

    monkeypatch.setattr(mod, "SCENARIOS_DIR", tmp_path / "scenarios")
    chemin_sc = mod.enregistrer_scenario_m8("Test Budget", "Budget 42k", {"budget_max": 42000.0})
    assert chemin_sc.exists()
    catalogue = mod.charger_scenarios_enregistres_m8()
    assert "test_budget" in catalogue
    assert catalogue["test_budget"]["params"]["budget_max"] == 42000.0


def test_ui_08_coherence_selection_et_comparaison_scenarios(tmp_path, monkeypatch):
    """Les scénarios JSON de `scenarios/` alimentent à l'identique la sélection et la comparaison."""
    mod = _importer_page_m8()
    # Sans JSON dans scenarios/, seul 'base8' est proposé (pas de scénarios fantômes)
    assert list(mod.catalogue_scenarios_m8({}).keys()) == ["base8"]

    # Les fichiers JSON présents dans ROP/scenarios/ sont bien détectés
    sc_dir = _copier_scenarios_json(tmp_path)
    monkeypatch.setattr(settings, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(settings, "SCENARIOS_DIR", sc_dir)

    at = AppTest.from_file(str(PAGE_PATH), default_timeout=25)
    at.run()

    sel_sc = [s for s in at.selectbox if s.key == "m8_select_scenario"][0]
    sel_ref = [s for s in at.selectbox if s.key == "comp_ref_m8"][0]
    # Cohérence exacte entre la liste de sélection (Section 1), la comparaison (Section 3) et les scénarios M8
    ids_select = [opt.split(" — ", 1)[0] for opt in sel_sc.options]
    assert ids_select == list(sel_ref.options)
    monkeypatch.setattr(mod, "SCENARIOS_DIR", ROOT_DIR / "scenarios")
    assert set(ids_select) == set(mod.charger_scenarios_enregistres_m8().keys())
    assert "budget_reduit_60pct" in ids_select
    assert "besoins_renforces_150pct" in ids_select

    # Sélection du scénario budget_reduit_60pct -> applique budget_max=36000 sans auto-résolution
    opt_budget_red = next(o for o in sel_sc.options if o.startswith("budget_reduit_60pct"))
    sel_sc.set_value(opt_budget_red).run()
    assert len(at.exception) == 0
    assert at.session_state["m8_resultat"] is None
    assert at.session_state["m8_budget_max"] == pytest.approx(36000.0)

    # Résolution réelle de budget_reduit_60pct avec le bouton unique
    btn_res = [b for b in at.button if b.label == "Résoudre"][0]
    btn_res.click().run()
    assert len(at.exception) == 0
    res_sc = at.session_state["m8_resultat"]
    assert res_sc is not None
    assert at.session_state["m8_scenario_resolu"] == "budget_reduit_60pct"
    assert res_sc["meta"]["budget_disponible_dt"] == pytest.approx(36000.0)

    # Sélection et résolution d'un scénario modifiant les données en mémoire (besoins_renforces_150pct)
    sel_sc = [s for s in at.selectbox if s.key == "m8_select_scenario"][0]
    opt_besoins = next(o for o in sel_sc.options if o.startswith("besoins_renforces_150pct"))
    sel_sc.set_value(opt_besoins).run()
    assert at.session_state["m8_budget_max"] == pytest.approx(60000.0)
    btn_res = [b for b in at.button if b.label == "Résoudre"][0]
    btn_res.click().run()
    assert len(at.exception) == 0
    assert at.session_state["m8_scenario_resolu"] == "besoins_renforces_150pct"

    # Comparaison des scénarios : distingue Référence et scénarios exécutés en session
    btn_comp = [b for b in at.button if b.label == "Comparer les scénarios"][0]
    btn_comp.click().run()
    assert len(at.exception) == 0
    comp_state = at.session_state["comp_table_m8"]
    assert comp_state is not None
    df_comp = comp_state["table"]
    assert not df_comp.empty
    assert "Session" in df_comp.columns
    assert any("Référence" in str(v) for v in df_comp["Session"])
    assert any("Exécuté en session" in str(v) for v in df_comp["Session"])


def test_ui_09_adaptation_sortie_m7_et_filtrage_scenarios(tmp_path, monkeypatch):
    """L'IHM M8 adapte les sorties natives M7 et ignore les scénarios propres à M1/M7."""
    mod = _importer_page_m8()
    _creer_csv_complets(tmp_path, avec_m7=False)
    out_m7 = tmp_path / "outputs" / "base7" / "module_7"
    out_m7.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"tournee_id": "T01_VEH01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_arrivee": 7.42, "heure_depart": 7.92, "quantite_kg": 450.0},
            {"tournee_id": "T01_VEH01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 2, "village_id": "V05", "heure_arrivee": 8.98, "heure_depart": 9.48, "quantite_kg": 350.0},
            {"tournee_id": "T02_VEH01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V04", "heure_arrivee": 9.0, "heure_depart": 9.5, "quantite_kg": 300.0},
        ]
    ).to_csv(out_m7 / "tournees.csv", index=False)

    sc_dir = tmp_path / "scenarios"
    sc_dir.mkdir(parents=True, exist_ok=True)
    (sc_dir / "base8.json").write_text('{"nom":"base8","module":8,"portee":"module_8","params":{"budget_max":60000}}', encoding="utf-8")
    (sc_dir / "base1.json").write_text('{"nom":"base1","portee":"module_1","coefficients":{"demande":1.0}}', encoding="utf-8")
    (sc_dir / "base7.json").write_text('{"nom":"base7","portee":"module_7","demande":1.0}', encoding="utf-8")

    monkeypatch.setattr(mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(mod, "OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr(mod, "SCENARIOS_DIR", sc_dir)

    sc_m8 = mod.charger_scenarios_enregistres_m8()
    assert list(sc_m8.keys()) == ["base8"]

    etat = mod.charger_entrees_m8(scenario_actif="base8", periode_m7=1)
    assert etat["pret"] is True
    assert etat["est_format_m7"] is True
    assert etat["convention_horaire"] == "m7"
    assert etat["periodes_m7"] == [1, 2]
    assert etat["besoins_auto_m7"] is True
    assert list(etat["entrees"]["tournees"]["tournee_id"].unique()) == ["T01_VEH01"]
