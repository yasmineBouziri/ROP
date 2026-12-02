"""En-tête de module et titres de blocs communs (guide IHM §4)."""

from __future__ import annotations

import html

import streamlit as st

from ui.components.badge_statut import badge_html
from ui.theme import icone


def entete_module(numero: int, nom: str, description: str, ic: str, statut: str,
                  libelle_statut: str | None = None) -> None:
    st.markdown(
        f'<div class="mod-entete"><div class="mod-icone">{icone(ic)}</div>'
        f'<div><div class="mod-titre">Module {numero} — {html.escape(nom)}</div>'
        f'<div class="mod-desc">{html.escape(description)}</div></div>'
        f'<div class="mod-statut">{badge_html(statut, libelle_statut)}</div></div>',
        unsafe_allow_html=True)


def titre_bloc(texte: str, ic: str, ancre: str | None = None) -> None:
    """Bandeau bleu d'un bloc ; ``ancre`` sert à la navigation interne."""
    a = f'<a id="{ancre}"></a>' if ancre else ""
    st.markdown(f'{a}<div class="bloc-titre">{icone(ic)}{html.escape(texte)}</div>',
                unsafe_allow_html=True)


def sous_titre(texte: str, ic: str) -> None:
    st.markdown(f'<div class="sous-titre">{icone(ic)}{html.escape(texte)}</div>',
                unsafe_allow_html=True)


def navigation_interne(numero: int, nom: str, ic: str, sections: list[tuple[str, str, str]]) -> None:
    """Navigation secondaire dans la barre latérale : [(libellé, icône, ancre)]."""
    with st.sidebar:
        st.markdown(f'<div class="mod-entete" style="margin-top:0"><div class="mod-icone" '
                    f'style="width:48px;height:48px">{icone(ic, taille=30)}</div>'
                    f'<div><b>Module {numero}</b><br><span class="mod-desc">{html.escape(nom)}</span>'
                    f'</div></div>', unsafe_allow_html=True)
        st.markdown("".join(
            f'<a href="#{ancre}" target="_self" style="text-decoration:none">'
            f'<div class="dep" style="padding:8px 10px;font-weight:700">{icone(i)}{html.escape(lib)}</div></a>'
            for lib, i, ancre in sections), unsafe_allow_html=True)
