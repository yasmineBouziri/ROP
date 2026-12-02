"""Outils · Historique des optimisations lancées pendant la session."""

import pandas as pd
import streamlit as st

st.markdown("### Historique des optimisations")
hist = st.session_state.get("historique", [])
if hist:
    st.dataframe(pd.DataFrame(hist[::-1]), hide_index=True, width="stretch")
else:
    st.info("Aucune optimisation lancée pendant cette session.", icon=":material/history:")
