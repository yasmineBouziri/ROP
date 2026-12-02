"""Page IHM du module M1 — Réseau logistique."""

import pandas as pd
import streamlit as st

from config.settings import MASTER_FILES
from core.io import charger_entrees, sauvegarder_sorties
from core.scenarios import charger_scenario, lister_scenarios, params_module
from modules import module_1 as m1
from ui.components.affichage import afficher_graphique, afficher_kpis, bouton_export

st.title("M1 — Réseau logistique")
st.caption("PLNE · Quels dépôts ouvrir, quand, à quelle taille, et quel dépôt principal / "
           "de secours pour chaque village ? Base de comparaison : un seul dépôt central.")

defaut = m1.params_defaut()
scenarios = lister_scenarios()

with st.sidebar:
    st.header("Scénario")
    nom_sc = st.selectbox("Scénario", scenarios, index=scenarios.index("base") if "base" in scenarios else 0)
    sc = charger_scenario(nom_sc)
    st.caption(sc.get("description", ""))
    p_sc = {**defaut, **params_module(sc, m1.MODULE_ID)}

    st.header("Hypothèses")
    params = {
        "budget_investissement_dt": st.number_input("Budget d'investissement (DT)", 0, 2_000_000,
                                                    int(p_sc["budget_investissement_dt"]), 10_000),
        "budget": st.slider("Coefficient budget", 0.0, 2.0, float(p_sc["budget"]), 0.05),
        "demande": st.slider("Coefficient demande", 0.5, 1.5, float(p_sc["demande"]), 0.05),
        "cout_transport": st.slider("Coefficient coût de transport", 0.5, 2.0,
                                    float(p_sc["cout_transport"]), 0.05),
        "cout_km_dt": st.number_input("Coût par km (DT)", 0.1, 5.0, float(p_sc["cout_km_dt"]), 0.05),
        "penalite_non_servie_dt_kg": st.number_input("Pénalité demande non servie (DT/kg)", 0.0, 20.0,
                                                     float(p_sc["penalite_non_servie_dt_kg"]), 0.5),
        "dmax_principal_km": st.number_input("Distance max. dépôt principal (km)", 10, 1000,
                                             int(p_sc["dmax_principal_km"]), 10),
        "dmax_secours_km": st.number_input("Distance max. dépôt de secours (km)", 10, 1000,
                                           int(p_sc["dmax_secours_km"]), 10),
        "frequence_min_livraisons": st.number_input("Livraisons min. par mois", 1, 30,
                                                    int(p_sc["frequence_min_livraisons"])),
        "exiger_secours": st.checkbox("Exiger un dépôt de secours", bool(p_sc["exiger_secours"])),
    }
    sites_ids = list(pd.read_csv(MASTER_FILES["sites"])["site_id"])
    fermes = p_sc.get("sites_fermes") or []
    params["sites_fermes"] = st.multiselect("Sites fermés toute l'année", sites_ids,
                                            [s for s in fermes if s in sites_ids] if isinstance(fermes, list)
                                            else list(fermes))
    nb_max = st.number_input("Nombre max. de sites (0 = libre)", 0, len(sites_ids), int(p_sc["nb_max_sites"] or 0))
    params["nb_max_sites"] = nb_max or None
    st.header("Solveur")
    params["time_limit"] = st.number_input("time_limit (s)", 1, 600, int(p_sc["time_limit"]))
    params["mip_gap"] = st.number_input("mip_gap", 0.0, 0.5, float(p_sc["mip_gap"]), 0.001, format="%.3f")

with st.expander("Importer des données (remplacent les fichiers par défaut)"):
    st.caption("CSV UTF-8 avec au moins les colonnes déclarées dans ENTREES.")
    imports = {}
    cols = st.columns(3)
    for i, (nom, decl) in enumerate(m1.ENTREES.items()):
        with cols[i % 3]:
            imports[nom] = st.file_uploader(f"{nom}", type="csv", key=f"imp_{nom}",
                                            help=", ".join(decl["colonnes"]))

if st.button("Résoudre", type="primary"):
    try:
        entrees = charger_entrees(m1.ENTREES, nom_sc, imports)
        with st.spinner("Résolution avec Gurobi…"):
            res = m1.run(entrees, params)
        st.session_state["m1"] = (nom_sc, res)
        if res["status"] in ("OPTIMAL", "TIME_LIMIT"):
            sauvegarder_sorties(res["resultats"], m1.MODULE_ID, nom_sc)
    except Exception as e:  # erreurs de données affichées à l'utilisateur
        st.error(f"Erreur : {e}")

if "m1" in st.session_state:
    nom, res = st.session_state["m1"]
    meta = res["meta"]
    if res["status"] not in ("OPTIMAL", "TIME_LIMIT"):
        st.error(f"Statut {res['status']} — contraintes en conflit : "
                 f"{', '.join(meta.get('contraintes_conflit', []))}")
    else:
        st.success(f"{res['status']} · scénario « {nom} » · {meta['temps_resolution_s']} s · "
                   f"{meta['nb_variables']} variables · {meta['nb_contraintes']} contraintes · "
                   f"demande : {meta['source_demande']} · coût/km : {meta['cout_km_source']}")
        afficher_kpis(res["kpi"])
        onglets = st.tabs(["Carte", "Coûts", "Capacités", "Tableaux"])
        with onglets[0]:
            afficher_graphique("carte", res["graphiques"]["carte_reseau"])
        with onglets[1]:
            afficher_graphique("couts", res["graphiques"]["couts_vs_base"])
        with onglets[2]:
            afficher_graphique("niveaux", res["graphiques"]["niveaux"])
            afficher_graphique("utilisation", res["graphiques"]["utilisation"])
        with onglets[3]:
            for k, df in res["resultats"].items():
                st.markdown(f"**{k}.csv**")
                st.dataframe(df, width="stretch", hide_index=True)
        bouton_export(res["resultats"], f"m1_{nom}.zip")

st.divider()
st.subheader("Comparaison des scénarios")
choix = st.multiselect("Scénarios à comparer", scenarios, scenarios)
if st.button("Comparer"):
    lignes = []
    for s in choix:
        r = m1.run(charger_entrees(m1.ENTREES, s), params_module(charger_scenario(s), m1.MODULE_ID))
        ligne = {"scenario": s, "statut": r["status"]}
        ligne.update({k["nom"]: k["valeur"] for k in r["kpi"]})
        lignes.append(ligne)
    st.session_state["m1_comp"] = pd.DataFrame(lignes)
if "m1_comp" in st.session_state:
    comp = st.session_state["m1_comp"]
    st.dataframe(comp, width="stretch", hide_index=True)
    import plotly.express as px
    if "cout_total" in comp:
        st.plotly_chart(px.bar(comp, x="scenario", y=["cout_total", "investissement"], barmode="group"),
                        width="stretch")
