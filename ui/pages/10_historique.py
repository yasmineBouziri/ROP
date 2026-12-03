"""Outils · Historique des optimisations lancées pendant la session."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.components.bloc_section import barre_titre_section, carte_contenu
from ui.components.entete_module import entete_module
from ui.components.messages import afficher_donnees_indisponibles
from ui.components.tableaux import afficher_tableau

historique = st.session_state.get("historique", [])

entete_module(
    0,
    "Historique des optimisations",
    "Journal des résolutions déclenchées explicitement pendant la session en cours.",
    "history",
    "pret" if historique else "a_venir",
    f"{len(historique)} exécution(s)" if historique else "Session vide",
)

barre_titre_section("Journal des résolutions", "receipt_long", espace_haut=False)
with carte_contenu("outil_hist"):
    if not historique:
        afficher_donnees_indisponibles(
            "Aucune optimisation n'a encore été lancée pendant cette session."
        )
    else:
        afficher_tableau(pd.DataFrame(historique[::-1]))
