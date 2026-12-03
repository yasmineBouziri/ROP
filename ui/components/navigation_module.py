"""Panneau de navigation interne d'un module intégré via st.columns (jamais st.sidebar)."""

from __future__ import annotations

import html

import streamlit as st

from ui.assets_config import afficher_illustration, chemin_illustration_module
from ui.theme import icone


def navigation_module(
    numero: int,
    nom: str,
    ic: str,
    sections: list[tuple[str, str, str]] | None = None,
    section_active: str = "optimisation",
) -> None:
    """Affiche le panneau gauche du module (~240 px sur grand écran) avec illustration."""
    items = sections or [
        ("Optimisation", "tune", "optimisation"),
        ("Résultats", "insights", "resultats"),
        ("Comparaison", "balance", "comparaison"),
    ]
    with st.container(key=f"sos_nav_module_{numero}"):
        liens = "".join(
            f'<a href="#{html.escape(ancre)}" target="_self" style="text-decoration:none">'
            f'<span class="nav-interne-lien{" nav-interne-lien-actif" if ancre == section_active else ""}">'
            f'{icone(i)}<span>{html.escape(libelle)}</span></span>'
            f'</a>'
            for libelle, i, ancre in items
        )
        st.markdown(
            f'<div class="nav-mod-head">'
            f'<div class="nav-mod-ico">{icone(ic)}</div>'
            f'<div>'
            f'<div class="nav-mod-title">Module {numero}</div>'
            f'<div class="nav-mod-sub">{html.escape(nom)}</div>'
            f'</div>'
            f'</div>'
            f'<div class="nav-mod-links">{liens}</div>',
            unsafe_allow_html=True,
        )
        afficher_illustration(
            chemin_illustration_module(numero),
            legende_fallback=f"Module {numero} — {nom}",
            icone_fallback=ic,
        )
