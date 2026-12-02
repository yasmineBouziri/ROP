"""Accueil : tableau de bord global (guide IHM §2). Ne lance aucune optimisation."""

import pandas as pd
import streamlit as st

from config.settings import OUTPUTS_DIR
from ui.components.badge_statut import badge_html
from ui.components.carte_kpi import carte_kpi, formater
from ui.components.entete_module import titre_bloc
from ui.components.navigation_principale import MODULES
from ui.theme import icone

st.markdown("### Tableau de bord")
st.caption("Vue d'ensemble des modules et des dernières exécutions. Les KPI proviennent des sorties "
           "enregistrées dans outputs/base/ ; aucune optimisation n'est lancée depuis cette page.")

# ----------------------------------------------------------------------------- KPI globaux
titre_bloc("Indicateurs globaux (scénario de référence)", "monitoring")
m1 = OUTPUTS_DIR / "base" / "module_1" / "comparaison_base.csv"
if m1.exists():
    k = pd.read_csv(m1).set_index("kpi")
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        carte_kpi("Coût annuel du réseau (M1)", formater(k.loc["cout_total", "optimise"], "DT"), "payments")
    with c2:
        carte_kpi("Économie vs dépôt central (M1)", formater(k.loc["gain_vs_base", "optimise"], "%"),
                  "savings")
    with c3:
        carte_kpi("Dépôts ouverts (M1)", formater(k.loc["nb_sites_ouverts", "optimise"]), "warehouse")
    with c4:
        carte_kpi("Demande non servie (M1)", formater(k.loc["demande_non_servie", "optimise"], "kg"),
                  "production_quantity_limits")
else:
    st.info("Aucun résultat enregistré pour le scénario de référence.", icon=":material/info:")

# ----------------------------------------------------------------------------- état des modules
titre_bloc("État des modules", "apps")
cols = st.columns(4)
for i, (num, (_, court, _, ic, nom, desc)) in enumerate(MODULES.items()):
    sorties = sorted((OUTPUTS_DIR / "base" / f"module_{num}").glob("*.csv"))
    code, lib = (("optimal", f"{len(sorties)} sortie(s) disponibles") if sorties
                 else ("a_venir", "Pas encore de résultat"))
    with cols[i % 4], st.container(border=True):
        st.markdown(f'<div class="dep" style="gap:10px">{icone(ic, taille=30)}<div><b>M{num} — {nom}</b>'
                    f'<small>{desc}</small></div></div>{badge_html(code, lib)}', unsafe_allow_html=True)

# ----------------------------------------------------------------------------- dernières exécutions
titre_bloc("Dernières exécutions (session en cours)", "history")
hist = st.session_state.get("historique", [])
if hist:
    st.dataframe(pd.DataFrame(hist[::-1][:10]), hide_index=True, width="stretch")
else:
    st.caption("Aucune optimisation lancée pendant cette session.")
