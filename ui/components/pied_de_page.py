"""Pied de page commun discret (Guide IHM §11)."""

from __future__ import annotations

import datetime as dt
import html

import streamlit as st


def pied_de_page(
    date_heure: str | None = None,
    etat_verifie: bool = False,
) -> None:
    """Affiche le pied de page commun sans afficher de pastille verte non vérifiée."""
    horodatage = date_heure or dt.datetime.now().strftime("%d/%m/%Y à %H:%M")
    pastille = '<span class="pied-pastille" title="État vérifié"></span>' if etat_verifie else ""
    st.markdown(
        f'<div class="pied">'
        f'<span>SOS Villages d\'Enfants Tunisie &nbsp;|&nbsp; SOS Resource Manager</span>'
        f'<span class="pied-statut">Dernière mise à jour : {html.escape(horodatage)}{pastille}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
