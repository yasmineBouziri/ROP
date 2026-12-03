"""Outils · Rapports et exports : synthèse des sorties enregistrées dans outputs/."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import OUTPUTS_DIR
from ui.components.bloc_section import barre_titre_section, carte_contenu
from ui.components.entete_module import entete_module
from ui.components.messages import afficher_donnees_indisponibles
from ui.components.tableaux import afficher_tableau
from ui.components.zone_export import zone_export

scenarios = (
    sorted(
        d.name
        for d in OUTPUTS_DIR.iterdir()
        if d.is_dir() and any(d.rglob("*.csv"))
    )
    if OUTPUTS_DIR.exists()
    else []
)

entete_module(
    0,
    "Rapports et exports",
    "Consultation et téléchargement des sorties CSV générées dans outputs/<scénario>/.",
    "bar_chart",
    "pret" if scenarios else "donnees_manquantes",
    f"{len(scenarios)} scénario(s) exportables" if scenarios else "Aucune sortie",
)

barre_titre_section("Sorties disponibles pour export", "download", espace_haut=False)
with carte_contenu("outil_exports"):
    if not scenarios:
        afficher_donnees_indisponibles(
            "Aucune sortie CSV enregistrée dans outputs/. Lancez d'abord un module pour générer des résultats."
        )
    else:
        index_defaut = scenarios.index("base") if "base" in scenarios else 0
        scenario = st.selectbox("Scénario", scenarios, index=index_defaut)
        fichiers = sorted((OUTPUTS_DIR / scenario).rglob("*.csv"))
        lignes = [{"module": f.parent.name, "fichier": f.name} for f in fichiers]
        afficher_tableau(pd.DataFrame(lignes))
        tables = {f"{f.parent.name}_{f.stem}": pd.read_csv(f) for f in fichiers}
        zone_export(tables, nom_fichier=f"sorties_{scenario}")
