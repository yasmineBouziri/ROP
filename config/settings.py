
"""Configuration commune des chemins du projet."""

from pathlib import Path

# Racine du projet
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Dossiers principaux
DATA_DIR = PROJECT_ROOT / "data"
MASTER_DATA_DIR = DATA_DIR / "master"
MODULE_DATA_DIR = DATA_DIR / "module_{module_id}"

MODULES_DIR = PROJECT_ROOT / "modules"
SCENARIOS_DIR = PROJECT_ROOT / "scenarios"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
TESTS_DIR = PROJECT_ROOT / "tests"

# Interface
UI_DIR = PROJECT_ROOT / "ui"

# Fichiers de référence communs
MASTER_FILES = {
    "villages": MASTER_DATA_DIR / "villages.csv",
    "sites": MASTER_DATA_DIR / "sites_candidats.csv",
    "produits": MASTER_DATA_DIR / "produits.csv",
    "periodes": MASTER_DATA_DIR / "periodes.csv",
    "distances": MASTER_DATA_DIR / "distances.csv",
}


def get_module_data_dir(module_id: int) -> Path:
    """Retourne le dossier de données d'un module."""
    return DATA_DIR / f"module_{module_id}"


def get_module_output_dir(
    scenario_name: str,
    module_id: int,
) -> Path:
    """Retourne le dossier de résultats d'un module et d'un scénario."""
    return OUTPUTS_DIR / scenario_name / f"module_{module_id}"
