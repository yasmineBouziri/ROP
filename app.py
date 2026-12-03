"""Point d'entrée Streamlit de la plateforme : streamlit run app.py

Organise l'en-tête général, la navigation horizontale (Accueil + M1..M8),
le menu Outils en haut à droite et le gabarit commun pour les modules non encore intégrés.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from config.settings import UI_DIR
from ui.components.menu_outils import OUTILS
from ui.components.navigation_principale import ACCUEIL, MODULES, navigation_principale
from ui.components.page_module import rendre_page_module
from ui.components.pied_de_page import pied_de_page
from ui.theme import appliquer_theme

st.set_page_config(
    page_title="SOS Resource Manager",
    page_icon=":material/family_restroom:",
    layout="wide",
    initial_sidebar_state="collapsed",
)
appliquer_theme()

DOSSIER_PAGES = UI_DIR / "pages"


def _page_module_en_attente(numero: int):
    """Affiche le gabarit commun d'un module non encore intégré sur main."""
    fichier, _, _, ic, nom, desc = MODULES[numero]

    def afficher() -> None:
        rendre_page_module(
            numero,
            nom,
            desc,
            icone_mod=ic,
            integre=False,
            chemin_fichier_module=fichier,
        )

    return afficher


def construire_pages() -> dict[str, st.Page]:
    """Enregistre Accueil, les modules M1..M8 et les 4 rubriques du menu Outils."""
    pages: dict[str, st.Page] = {}

    f_acc, titre_acc, ic_acc = ACCUEIL
    pages[f_acc] = st.Page(
        str(DOSSIER_PAGES / f_acc),
        title=titre_acc,
        icon=ic_acc,
        url_path="accueil",
        default=True,
    )

    for num, (fichier, titre, ic, *_reste) in MODULES.items():
        chemin = DOSSIER_PAGES / fichier
        source = str(chemin) if chemin.exists() else _page_module_en_attente(num)
        pages[fichier] = st.Page(
            source,
            title=titre,
            icon=ic,
            url_path=f"module_{num}",
        )

    for fichier, titre, ic in OUTILS:
        pages[fichier] = st.Page(
            str(DOSSIER_PAGES / fichier),
            title=titre,
            icon=ic,
            url_path=Path(fichier).stem[3:],
        )

    return pages


def main() -> None:
    pages = construire_pages()
    st.session_state["_pages_nav"] = pages
    page_courante = st.navigation(list(pages.values()), position="hidden")
    actif = next(f for f, p in pages.items() if p.url_path == page_courante.url_path)
    navigation_principale(pages, actif)
    page_courante.run()
    pied_de_page()


if __name__ == "__main__":
    main()
