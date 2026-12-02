"""Outils · Gestion des données : fichiers de données disponibles et aperçu."""

import pandas as pd
import streamlit as st

from config.settings import DATA_DIR, PROJECT_ROOT

st.markdown("### Gestion des données")
fichiers = sorted(DATA_DIR.rglob("*.csv"))
if not fichiers:
    st.warning("Aucun fichier de données dans data/.")
else:
    lignes = [{"dossier": str(f.parent.relative_to(DATA_DIR)), "fichier": f.name,
               "lignes": sum(1 for _ in open(f, encoding="utf-8")) - 1} for f in fichiers]
    st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
    choix = st.selectbox("Aperçu", fichiers, format_func=lambda f: str(f.relative_to(PROJECT_ROOT)))
    st.dataframe(pd.read_csv(choix), hide_index=True, width="stretch")
