"""Test de fumee de la page Streamlit du Module 5 (streamlit.testing.AppTest).

Ignore si les composants UI communs (branche main) ne sont pas encore presents.
Lancer depuis la racine du projet : python -m pytest tests/test_ui_module_5.py -v
"""

import importlib.util
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

if importlib.util.find_spec("streamlit") is None or not (RACINE / "ui" / "components" / "page_module.py").exists():
    pytest.skip("composants UI communs absents (fusionner main) ou streamlit non installe", allow_module_level=True)

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGE = str(RACINE / "ui" / "pages" / "05_module_05_stocks.py")


def _app() -> AppTest:
    at = AppTest.from_file(PAGE, default_timeout=120)
    at.run()
    return at


def test_page_s_affiche_sans_resoudre():
    at = _app()
    assert not at.exception
    assert any("Résoudre" in b.label for b in at.button)
    # aucune resolution automatique a l'ouverture
    assert "m5_resultat" not in at.session_state


def test_resoudre_affiche_les_resultats():
    at = _app()
    bouton = next(b for b in at.button if b.label == "Résoudre")
    bouton.click().run()
    assert not at.exception
    res = at.session_state["m5_resultat"]["res"]
    assert res["status"] == "OPTIMAL"
    assert any("Statut OPTIMAL" in s.value for s in at.success)
    assert at.session_state["historique"][-1]["module"] == "M5 Stocks"


def test_scenario_infaisable_affiche_une_erreur():
    at = _app()
    at.selectbox(key="m5_scen").set_value("m5_ruptures_interdites").run()
    bouton = next(b for b in at.button if b.label == "Résoudre")
    bouton.click().run()
    assert not at.exception
    res = at.session_state["m5_resultat"]["res"]
    if res["status"] == "INFEASIBLE":
        assert at.error, "un statut infaisable doit afficher un message d'erreur"
