"""Barres de titre indépendantes, cartes blanches simples et boutons d'action (Guide IHM §6)."""

from __future__ import annotations

from contextlib import contextmanager
import html

import streamlit as st

from ui.theme import icone


def barre_titre_section(
    texte: str,
    ic: str,
    ancre: str | None = None,
    *,
    espace_haut: bool = True,
) -> None:
    """Barre bleue indépendante (~42 px) placée au-dessus des cartes avec 14 px de marge basse."""
    if espace_haut:
        st.markdown('<div class="sos-section-space"></div>', unsafe_allow_html=True)
    id_attr = f' id="{html.escape(ancre)}"' if ancre else ""
    st.markdown(
        f'<div{id_attr} class="bloc-titre">{icone(ic)}<span>{html.escape(texte)}</span></div>',
        unsafe_allow_html=True,
    )


def titre_bloc(texte: str, ic: str, ancre: str | None = None) -> None:
    """Alias vers barre_titre_section pour compatibilité."""
    barre_titre_section(texte, ic, ancre=ancre, espace_haut=False)


@contextmanager
def carte_contenu(cle: str):
    """Carte blanche simple (1 seule couche max, padding 18-20 px, sans bandeau intégré)."""
    with st.container(key=f"sos_card_{cle}", border=True):
        yield


def sous_titre(texte: str, ic: str) -> None:
    """Sous-titre harmonisé à l'intérieur d'une carte."""
    st.markdown(
        f'<div class="sous-titre">{icone(ic)}<span>{html.escape(texte)}</span></div>',
        unsafe_allow_html=True,
    )


def bouton_resoudre(
    libelle: str = "Résoudre",
    cle: str = "bouton_resoudre",
    desactive: bool = False,
) -> bool:
    """Action principale jaune soleil, compacte et alignée à droite."""
    with st.container(key=cle):
        return st.button(
            libelle,
            type="primary",
            icon=":material/play_arrow:",
            disabled=desactive,
        )
