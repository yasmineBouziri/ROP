"""Outils · Bibliothèque des scénarios (fichiers scenarios/*.json)."""

import json

import pandas as pd
import streamlit as st

from config.settings import SCENARIOS_DIR

st.markdown("### Bibliothèque des scénarios")
lignes, contenus = [], {}
for f in sorted(SCENARIOS_DIR.glob("*.json")):
    d = json.loads(f.read_text(encoding="utf-8"))
    contenus[f.stem] = d
    lignes.append({"scenario": f.stem, "portee": d.get("portee", "commun"),
                   "description": d.get("description", "")})
if lignes:
    st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
    choix = st.selectbox("Détail", list(contenus))
    st.json(contenus[choix])
else:
    st.info("Aucun scénario dans scenarios/.")
