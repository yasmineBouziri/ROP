"""Test de fumée de la page Streamlit du Module 2 (streamlit.testing.AppTest).

Lancer depuis la racine du projet : python -m pytest tests/test_ui_module_2.py -v
« Résoudre » écrit outputs/base/module_2/ : le test sauvegarde puis restaure ces fichiers.
"""

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

if importlib.util.find_spec("streamlit") is None or not (RACINE / "ui" / "components" / "page_module.py").exists():
    pytest.skip("composants UI communs absents ou streamlit non installé", allow_module_level=True)
pytest.importorskip("gurobipy")

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGE = str(RACINE / "ui" / "pages" / "02_module_02_besoins.py")
SORTIES = RACINE / "outputs" / "base" / "module_2"


@pytest.fixture
def sorties_preservees(tmp_path):
    """Sauvegarde outputs/base/module_2 avant le test et le restaure après."""
    copie = tmp_path / "module_2"
    if SORTIES.exists():
        shutil.copytree(SORTIES, copie)
    yield
    if copie.exists():
        shutil.rmtree(SORTIES, ignore_errors=True)
        shutil.copytree(copie, SORTIES)


def _app() -> AppTest:
    at = AppTest.from_file(PAGE, default_timeout=120)
    at.run()
    return at


def test_page_s_affiche_sans_resoudre():
    at = _app()
    assert not at.exception
    assert any(b.label == "Résoudre" for b in at.button)
    assert "m2_execution" not in at.session_state


def test_resoudre_ecrit_demande_et_historique(sorties_preservees):
    at = _app()
    next(b for b in at.button if b.label == "Résoudre").click().run()
    assert not at.exception
    execution = at.session_state["m2_execution"]
    assert execution["resultat"]["status"] == "OPTIMAL"
    assert execution["fichier"] == "outputs/base/module_2/demande.csv"
    assert (SORTIES / "demande.csv").exists()
    assert any("Statut OPTIMAL" in s.value for s in at.success)
    assert at.session_state["historique"][-1]["module"] == "M2 Besoins"
