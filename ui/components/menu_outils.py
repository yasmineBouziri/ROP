"""Menu transversal « Outils », en haut à droite de toutes les pages (guide IHM §2)."""

from __future__ import annotations

import streamlit as st

OUTILS = [
    # (fichier de page, libellé, icône)
    ("09_gestion_donnees.py", "Gestion des données", ":material/database:"),
    ("10_historique.py", "Historique des optimisations", ":material/history:"),
    ("11_bibliotheque_scenarios.py", "Bibliothèque des scénarios", ":material/layers:"),
    ("12_rapports_exports.py", "Rapports et exports", ":material/bar_chart:"),
]


def menu_outils(pages: dict) -> None:
    """``pages`` : {fichier: st.Page} construit par app.py."""
    with st.container(key="menu_outils"):
        with st.popover("Outils", icon=":material/apps:", width="stretch"):
            for fichier, libelle, ic in OUTILS:
                st.page_link(pages[fichier], label=libelle, icon=ic)
