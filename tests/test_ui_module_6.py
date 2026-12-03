"""Test de fumée de la page Streamlit du Module 6 (streamlit.testing.AppTest).

Ignoré si les composants UI communs (branche main) ne sont pas encore présents.
Lancer depuis la racine du projet : python -m pytest tests/test_ui_module_6.py -v
« Résoudre » écrit outputs/base/module_6/ : le test sauvegarde puis restaure ce dossier.
"""

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

if importlib.util.find_spec("streamlit") is None or not (RACINE / "ui" / "components" / "page_module.py").exists():
    pytest.skip("composants UI communs absents (fusionner main) ou streamlit non installé", allow_module_level=True)
pytest.importorskip("gurobipy")

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGE = str(RACINE / "ui" / "pages" / "06_module_06_allocation.py")
SORTIES = RACINE / "outputs" / "base" / "module_6"


@pytest.fixture
def sorties_preservees(tmp_path):
    copie = tmp_path / "module_6"
    existait = SORTIES.exists()
    if existait:
        shutil.copytree(SORTIES, copie)
    yield
    shutil.rmtree(SORTIES, ignore_errors=True)
    if existait:
        shutil.copytree(copie, SORTIES)


def _app() -> AppTest:
    at = AppTest.from_file(PAGE, default_timeout=120)
    at.run()
    return at


def test_page_s_affiche_sans_resoudre():
    at = _app()
    assert not at.exception
    assert any(b.label == "Résoudre" for b in at.button)
    assert "m6_resultat" not in at.session_state


def test_resoudre_ecrit_allocation_et_historique(sorties_preservees):
    at = _app()
    next(b for b in at.button if b.label == "Résoudre").click().run()
    assert not at.exception
    etat = at.session_state["m6_resultat"]
    assert etat["res"]["status"] == "OPTIMAL"
    assert etat["fichier"] == "outputs/base/module_6/allocation.csv"
    assert (SORTIES / "allocation.csv").exists()
    assert any("Statut OPTIMAL" in s.value for s in at.success)
    assert at.session_state["historique"][-1]["module"] == "M6 Allocation"
