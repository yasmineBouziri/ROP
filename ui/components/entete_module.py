"""En-tête sobre d'une page module ou outil, directement sur le flux (sans boîte superflue)."""

from __future__ import annotations

import html

import streamlit as st

from ui.components.badge_statut import badge_html


def entete_module(
    numero: int,
    nom: str,
    description: str,
    ic: str = "",
    statut: str = "a_venir",
    libelle_statut: str | None = None,
) -> None:
    """Affiche le titre « Module N — Nom », la description courte et le badge aligné à droite."""
    del ic  # conservé dans la signature pour compatibilité ascendante
    titre = f"Module {numero} — {html.escape(nom)}" if numero > 0 else html.escape(nom)
    st.markdown(
        f'<div class="page-entete">'
        f'<div class="page-entete-gauche">'
        f'<div class="page-titre">{titre}</div>'
        f'<div class="page-desc">{html.escape(description)}</div>'
        f'</div>'
        f'<div class="page-statut">{badge_html(statut, libelle_statut)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
