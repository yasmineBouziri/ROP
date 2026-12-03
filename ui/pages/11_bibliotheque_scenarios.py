"""Outils · Bibliothèque des scénarios (fichiers JSON de scenarios/)."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from config.settings import SCENARIOS_DIR
from ui.components.bloc_section import barre_titre_section, carte_contenu
from ui.components.entete_module import entete_module
from ui.components.messages import afficher_donnees_indisponibles
from ui.components.tableaux import afficher_tableau

fichiers = sorted(SCENARIOS_DIR.glob("*.json")) if SCENARIOS_DIR.exists() else []

entete_module(
    0,
    "Bibliothèque des scénarios",
    "Catalogue des scénarios JSON disponibles dans scenarios/.",
    "layers",
    "pret" if fichiers else "donnees_manquantes",
    f"{len(fichiers)} scénario(s)" if fichiers else "Aucun scénario",
)

barre_titre_section("Scénarios enregistrés", "tune", espace_haut=False)
with carte_contenu("outil_scenarios"):
    if not fichiers:
        afficher_donnees_indisponibles(
            "Aucun scénario JSON n'est encore présent dans scenarios/ sur cette branche."
        )
    else:
        lignes = []
        contenus = {}
        for chemin in fichiers:
            contenu = json.loads(chemin.read_text(encoding="utf-8"))
            contenus[chemin.stem] = contenu
            lignes.append(
                {
                    "scenario": chemin.stem,
                    "portee": contenu.get("portee", "commun"),
                    "description": contenu.get("description", ""),
                }
            )
        afficher_tableau(pd.DataFrame(lignes))
        choix = st.selectbox("Inspecter un scénario", list(contenus))
        st.json(contenus[choix])
