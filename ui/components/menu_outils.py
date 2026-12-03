"""Menu transversal « Outils » placé en haut à droite sur toutes les pages (Guide IHM §2)."""

from __future__ import annotations

import streamlit as st

OUTILS = [
    # (fichier de page, libellé obligatoire, icône Material)
    ("09_gestion_donnees.py", "Gestion des données", ":material/database:"),
    ("10_historique.py", "Historique des optimisations", ":material/history:"),
    ("11_bibliotheque_scenarios.py", "Bibliothèque des scénarios", ":material/layers:"),
    ("12_rapports_exports.py", "Rapports et exports", ":material/bar_chart:"),
]

FICHIERS_OUTILS = {fichier for fichier, *_ in OUTILS}


def menu_outils(pages: dict, actif: str = "") -> None:
    """Affiche le menu déroulant Outils ; la clé liée à `actif` referme le popover après navigation."""
    est_actif = actif in FICHIERS_OUTILS
    cle_conteneur = "menu_outils_actif" if est_actif else "menu_outils"
    with st.container(key=cle_conteneur):
        with st.popover("Outils", icon=":material/apps:", width="stretch"):
            for fichier, libelle, ic in OUTILS:
                if fichier in pages:
                    st.page_link(pages[fichier], label=libelle, icon=ic)
