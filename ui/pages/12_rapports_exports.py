"""Outils · Rapports et exports : sorties enregistrées dans outputs/<scenario>/<module>/."""

import io
import zipfile

import pandas as pd
import streamlit as st

from config.settings import OUTPUTS_DIR

st.markdown("### Rapports et exports")
scenarios = sorted(d.name for d in OUTPUTS_DIR.iterdir() if d.is_dir()) if OUTPUTS_DIR.exists() else []
if not scenarios:
    st.info("Aucune sortie enregistrée pour l'instant.")
else:
    sc = st.selectbox("Scénario", scenarios, index=scenarios.index("base") if "base" in scenarios else 0)
    fichiers = sorted((OUTPUTS_DIR / sc).rglob("*.csv"))
    st.dataframe(pd.DataFrame([{"module": f.parent.name, "fichier": f.name} for f in fichiers]),
                 hide_index=True, width="stretch")
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        for f in fichiers:
            z.write(f, f.relative_to(OUTPUTS_DIR / sc))
    st.download_button("Télécharger toutes les sorties (ZIP)", tampon.getvalue(), f"sorties_{sc}.zip",
                       "application/zip", icon=":material/folder_zip:", disabled=not fichiers)
