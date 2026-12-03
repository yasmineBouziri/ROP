"""Outils · Gestion des données : inventaire et aperçu des fichiers CSV du dossier data/."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config.settings import DATA_DIR, PROJECT_ROOT
from ui.components.bloc_section import barre_titre_section, carte_contenu
from ui.components.entete_module import entete_module
from ui.components.messages import afficher_donnees_indisponibles
from ui.components.tableaux import afficher_tableau

fichiers = sorted(DATA_DIR.rglob("*.csv")) if DATA_DIR.exists() else []

entete_module(
    0,
    "Gestion des données",
    "Consultation en lecture seule des fichiers CSV présents dans data/.",
    "database",
    "pret" if fichiers else "donnees_manquantes",
    f"{len(fichiers)} fichier(s) CSV" if fichiers else "Aucun fichier CSV",
)

barre_titre_section("Répertoire des données (data/)", "folder_open", espace_haut=False)
with carte_contenu("outil_donnees"):
    if not fichiers:
        afficher_donnees_indisponibles(
            "Aucun fichier CSV de données n'est encore présent dans data/ sur cette branche."
        )
    else:
        lignes = [
            {
                "dossier": str(f.parent.relative_to(DATA_DIR)),
                "fichier": f.name,
                "lignes": max(0, sum(1 for _ in open(f, encoding="utf-8")) - 1),
            }
            for f in fichiers
        ]
        afficher_tableau(pd.DataFrame(lignes))
        choix = st.selectbox(
            "Aperçu d'un fichier",
            fichiers,
            format_func=lambda f: str(f.relative_to(PROJECT_ROOT)),
        )
        afficher_tableau(pd.read_csv(choix))
