"""Point d'entrée Streamlit : streamlit run app.py

Navigation commune (guide IHM §2) : barre horizontale Accueil + M1…M8 et menu
« Outils » en haut à droite, sur toutes les pages. Une page de module absente
de ui/pages/ est remplacée par une page d'attente.
"""

from pathlib import Path

import streamlit as st

from ui.components.entete_module import entete_module
from ui.components.menu_outils import OUTILS
from ui.components.navigation_principale import ACCUEIL, MODULES, navigation_principale
from ui.theme import appliquer_theme

st.set_page_config(page_title="SOS Resource Manager", page_icon=":material/family_restroom:",
                   layout="wide", initial_sidebar_state="expanded")
appliquer_theme()

DOSSIER_PAGES = Path(__file__).parent / "ui" / "pages"


def page_a_venir(numero: int):
    _, _, _, ic, nom, desc = MODULES[numero]

    def afficher():
        entete_module(numero, nom, desc, ic, "a_venir")
        st.info(f"La page du module {numero} n'est pas encore intégrée. Son responsable l'ajoute dans "
                f"ui/pages/{MODULES[numero][0]} en suivant le template commun.",
                icon=":material/construction:")
    return afficher


pages = {}
fichier, titre, ic = ACCUEIL
pages[fichier] = st.Page(str(DOSSIER_PAGES / fichier), title=titre, icon=ic, url_path="accueil",
                         default=True)
for num, (fichier, titre, ic, *_r) in MODULES.items():
    chemin = DOSSIER_PAGES / fichier
    source = str(chemin) if chemin.exists() else page_a_venir(num)
    pages[fichier] = st.Page(source, title=titre, icon=ic, url_path=Path(fichier).stem[3:])
for fichier, titre, ic in OUTILS:
    pages[fichier] = st.Page(str(DOSSIER_PAGES / fichier), title=titre, icon=ic,
                             url_path=Path(fichier).stem[3:])

page = st.navigation(list(pages.values()), position="hidden")
actif = next(f for f, p in pages.items() if p.url_path == page.url_path)
navigation_principale(pages, actif)
page.run()

st.markdown(f'<div class="pied"><span>♡ SOS Villages d\'Enfants Tunisie &nbsp;|&nbsp; SOS Resource Manager'
            f'</span><span>Projet de recherche opérationnelle · données de prototype</span></div>',
            unsafe_allow_html=True)
