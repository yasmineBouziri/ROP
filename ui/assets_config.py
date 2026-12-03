"""Configuration centralisée des ressources graphiques (remplaçables dans assets/ui/).

Chaque visuel est stocké sous forme de fichier indépendant afin de pouvoir être
remplacé ou supprimé sans modifier la structure des composants UI.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from config.settings import PROJECT_ROOT

ASSETS_UI_DIR = PROJECT_ROOT / "assets" / "ui"
BACKGROUNDS_DIR = ASSETS_UI_DIR / "backgrounds"
ILLUSTRATIONS_DIR = ASSETS_UI_DIR / "illustrations"

BACKGROUND_PRINCIPAL = BACKGROUNDS_DIR / "background_principal.svg"
ILLUSTRATION_ACCUEIL = ILLUSTRATIONS_DIR / "accueil.png"
ILLUSTRATION_MODULE_DEFAUT = ILLUSTRATIONS_DIR / "logistique_defaut.png"

# Surcharges facultatives par module (ex. {7: ILLUSTRATIONS_DIR / "module_07.png"})
ILLUSTRATIONS_MODULES: dict[int, Path] = {}


def chemin_illustration_accueil() -> Path | None:
    """Retourne le chemin de l'illustration d'accueil si le fichier existe."""
    return ILLUSTRATION_ACCUEIL if ILLUSTRATION_ACCUEIL.exists() else None


def chemin_illustration_module(numero: int) -> Path | None:
    """Retourne l'illustration dédiée au module ou le visuel logistique par défaut."""
    specifique = ILLUSTRATIONS_MODULES.get(numero)
    if specifique and specifique.exists():
        return specifique
    if ILLUSTRATION_MODULE_DEFAUT.exists():
        return ILLUSTRATION_MODULE_DEFAUT
    return None


def lire_svg_background() -> str | None:
    """Lit le fichier SVG de fond s'il existe sur disque (fallback CSS si absent)."""
    if not BACKGROUND_PRINCIPAL.exists():
        return None
    try:
        return BACKGROUND_PRINCIPAL.read_text(encoding="utf-8")
    except OSError:
        return None


def afficher_illustration(
    chemin: Path | None,
    *,
    legende_fallback: str = "Illustration non disponible",
    icone_fallback: str = "local_shipping",
) -> None:
    """Affiche une image locale via st.image, avec fallback sobre si le fichier est absent."""
    if chemin is not None and chemin.exists():
        st.image(str(chemin), width="stretch")
        return
    st.markdown(
        f'<div class="sos-illus-fallback">'
        f'<span class="ms">{icone_fallback}</span>'
        f'<span>{legende_fallback}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
