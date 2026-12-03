"""Composants génériques d'affichage tabulaire (Guide IHM §5)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.components.messages import afficher_donnees_indisponibles


def afficher_tableau(
    df: pd.DataFrame | None,
    *,
    titre: str | None = None,
    colonnes_config: dict | None = None,
    message_vide: str = "Aucune ligne à afficher.",
) -> None:
    """Affiche un DataFrame avec mise en forme homogène et gestion du cas vide."""
    if titre:
        st.caption(titre)
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        afficher_donnees_indisponibles(message_vide)
        return
    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        column_config=colonnes_config or None,
    )
