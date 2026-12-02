"""Page IHM du module M4 — Achats et choix des fournisseurs (PLM).

Lancer seule :  streamlit run ui/pages/4_Achats.py
La page appelle modules/module_4.py (aucune logique mathématique ici) : import des données, hypothèses,
résolution, KPI, graphiques, comparaison de scénarios et export.
"""
import io
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))
from modules import module_4 as m4  # noqa: E402

try:
    st.set_page_config(page_title="M4 · Achats", page_icon="🛒", layout="wide")
except Exception:
    pass

VIOLET, ORANGE, BLEU = "#6A1B9A", "#F5A623", "#1565C0"


def lire_fichier(f) -> pd.DataFrame:
    return pd.read_excel(f) if f.name.lower().endswith((".xlsx", ".xls")) else pd.read_csv(f)


def scenarios_disponibles() -> dict:
    out = {"base": {"nom": "base", "description": "Données par défaut"}}
    for fj in sorted((RACINE / "scenarios").glob("*.json")):
        d = json.loads(fj.read_text(encoding="utf-8"))
        if "module_4" in d or "prix_denrees" in d or "budget" in d:
            out[fj.stem] = d
    return out


def export_excel(res: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame(res["kpi"]).to_excel(xw, sheet_name="kpi", index=False)
        for nom, df in res["resultats"].items():
            df.to_excel(xw, sheet_name=nom[:31], index=False)
    return buf.getvalue()


st.session_state.setdefault("m4_historique", {})

# ------------------------------------------------------------------------------------------- en-tête
st.markdown(f"## Module 4 · Achats et choix des fournisseurs "
            f"<span style='background:#F3E5F5;color:{VIOLET};padding:2px 10px;border-radius:8px;font-size:14px'>PLM</span>",
            unsafe_allow_html=True)
st.caption("Chez qui acheter, combien et quand, pour couvrir la demande (moins les dons) au moindre coût, avec remises "
           "par palier, coûts de commande, minimums, capacités, délais des produits frais et budget mensuel. "
           "Sortie : achats.csv, lue par M5.")

scns = scenarios_disponibles()
nom_scn = st.selectbox("Scénario", list(scns), format_func=lambda k: f"{k} — {scns[k].get('description', '')}"[:80])
scn = scns[nom_scn]
pm = scn.get("module_4", {})

# ------------------------------------------------------------------------------------------- 1. données
with st.expander("① Données (fichiers par défaut, sorties des autres modules ou fichiers importés)", expanded=False):
    remplacements = {}
    cols = st.columns(2)
    for i, (nom, spec) in enumerate(m4.ENTREES.items()):
        with cols[i % 2]:
            f = st.file_uploader(f"{nom} — {spec['description']}", type=["csv", "xlsx"], key=f"m4_up_{nom}",
                                 help="Colonnes attendues : " + ", ".join(spec["colonnes"]))
            if f is not None:
                remplacements[nom] = lire_fichier(f)
                st.success(f"{nom} : fichier importé ({len(remplacements[nom])} lignes)")
    try:
        entrees = m4.charger_entrees(RACINE, nom_scn, remplacements=remplacements)
    except (FileNotFoundError, ValueError) as e:
        st.error(str(e))
        st.stop()
    st.write("Fichiers utilisés :", entrees["_sources"])
    st.dataframe(entrees["fournisseurs"], width="stretch", hide_index=True)

# ------------------------------------------------------------------------------------------- 2. hypothèses
st.markdown("#### ② Choisir les hypothèses")
c1, c2, c3, c4 = st.columns(4)
with c1:
    coef_prix = st.slider("Prix des denrées (%)", -30, 50, int(round(100 * (scn.get("prix_denrees", 1.0) - 1))), 5)
    coef_budget = st.slider("Budget (%)", -50, 50, int(round(100 * (scn.get("budget", 1.0) * pm.get("coef_budget", 1.0) - 1))), 5)
with c2:
    coef_dem = st.slider("Demande (%)", -30, 50, int(round(100 * (pm.get("coef_demande", 1.0) - 1))), 5,
                         help="À utiliser seulement si M4 tourne seul : la demande de M2 inclut déjà le scénario.")
    coef_dons = st.slider("Dons en nature (%)", -100, 200, int(round(100 * (pm.get("coef_dons", 1.0) - 1))), 10)
with c3:
    report = st.toggle("Report du budget non dépensé", value=pm.get("report_budget", True))
    rupture = st.toggle("Autoriser une couverture partielle", value=pm.get("autoriser_rupture", True),
                        help="Désactivé : toute la demande doit être couverte, sinon le problème est infaisable.")
    delai = st.slider("Délai max produits frais (jours)", 0, 7, int(pm.get("delai_max_frais_j", 3)))
with c4:
    noms_f = entrees["fournisseurs"].set_index("fournisseur_id")["nom"].to_dict()
    exclus = st.multiselect("Fournisseurs indisponibles", list(noms_f), default=pm.get("fournisseurs_exclus", []),
                            format_func=lambda f: f"{f} {noms_f[f]}")
    divers = st.checkbox("Diversifier (part max par fournisseur)", value=pm.get("part_max_fournisseur") is not None)
    part = st.slider("Part max d'un fournisseur sur un produit (%)", 40, 100, int(100 * (pm.get("part_max_fournisseur") or 0.7)),
                     5, disabled=not divers)

with st.expander("Priorités en cas de budget insuffisant et réglages du solveur"):
    prio = pd.DataFrame(list(m4.PARAMS_DEFAUT["priorite_rupture"].items()), columns=["famille", "priorite"])
    st.caption("Coût d'1 kg non couvert = priorité x prix de référence. Plus la priorité est basse, "
               "plus la famille est rationnée en premier quand le budget manque.")
    prio = st.data_editor(prio, hide_index=True, width="stretch")
    s1, s2 = st.columns(2)
    time_limit = s1.number_input("Limite de temps (s)", 5, 600, 60, 5)
    mip_gap = s2.number_input("Écart d'optimalité toléré (mip_gap)", 0.0, 0.1, 1e-5, 1e-5, format="%.5f")

params = {
    "prix_denrees": 1 + coef_prix / 100, "coef_budget": 1 + coef_budget / 100, "coef_demande": 1 + coef_dem / 100,
    "coef_dons": 1 + coef_dons / 100, "report_budget": report, "autoriser_rupture": rupture,
    "delai_max_frais_j": delai, "fournisseurs_exclus": exclus,
    "part_max_fournisseur": part / 100 if divers else None,
    "priorite_rupture": dict(zip(prio["famille"], prio["priorite"].astype(float))),
    "time_limit": time_limit, "mip_gap": mip_gap,
}

b1, b2, _ = st.columns([1, 1, 3])
lancer = b1.button("Résoudre ce scénario", type="primary", width="stretch")
ecrire = b2.checkbox("Écrire les sorties dans outputs/", value=True)

if lancer:
    with st.spinner("Résolution du programme linéaire mixte…"):
        res = m4.run(entrees, params)
    st.session_state["m4_dernier"] = (nom_scn, res)
    if res["status"] in ("OPTIMAL", "TIME_LIMIT") and res["resultats"]:
        etiquette = nom_scn if nom_scn not in st.session_state["m4_historique"] else f"{nom_scn} ({len(st.session_state['m4_historique'])})"
        st.session_state["m4_historique"][etiquette] = {k["nom"]: k["valeur"] for k in res["kpi"]}
        if ecrire:
            st.toast(f"Sorties écrites dans {m4.sauvegarder_sorties(res, RACINE, nom_scn).relative_to(RACINE)}")

if "m4_dernier" not in st.session_state:
    st.info("Réglez les hypothèses puis cliquez sur « Résoudre ce scénario ».")
    st.stop()

nom_res, res = st.session_state["m4_dernier"]
if not res["resultats"]:
    st.error(f"Statut : {res['status']} — {res['meta'].get('message', '')}")
    if res["meta"].get("diagnostic"):
        st.write("Contraintes en conflit (IIS de Gurobi) :", res["meta"]["diagnostic"])
    st.stop()

# ------------------------------------------------------------------------------------------- 3. résultats
k = {x["nom"]: x["valeur"] for x in res["kpi"]}
meta = res["meta"]
st.markdown(f"#### ③ Résultats — scénario « {nom_res} » "
            f"<span style='background:#E8F5E9;color:#2E7D32;padding:2px 8px;border-radius:8px;font-size:13px'>"
            f"{res['status']} en {meta['temps_resolution_s']} s · écart {100 * meta['gap']:.3f} % · "
            f"{meta['nb_binaires']} binaires</span>", unsafe_allow_html=True)
for a in meta.get("avertissements", []):
    st.warning(a)
m1, m2, m3c, m4c, m5c = st.columns(5)
m1.metric("Coût total des achats", f"{k['cout_total_achats']:,.0f} DT".replace(",", " "),
          f"-{k['economie_vs_base']} % vs « toujours le moins cher »", delta_color="inverse")
m2.metric("Remises obtenues", f"{k['remises_obtenues']:,.0f} DT".replace(",", " "))
m3c.metric("Couverture de la demande", f"{k['taux_couverture']} %", f"{k['rupture_totale']:,.0f} kg non couverts".replace(",", " "),
           delta_color="off")
m4c.metric("Budget utilisé", f"{k['budget_utilise']} %", f"{k['mois_budget_sature']} mois saturés", delta_color="off")
m5c.metric("Commandes / fournisseurs", f"{k['nb_commandes']} / {k['nb_fournisseurs_actifs']}")
if k.get("depassement_budget_base", 0) > 0:
    st.caption(f"La solution de base dépasserait le budget de {k['depassement_budget_base']:,.0f} DT sur l'année.".replace(",", " "))

g = res["graphiques"]
c1, c2 = st.columns([3, 2])
with c1:
    dm = g["depense_mensuelle"]["data"].assign(fournisseur=lambda d: d["fournisseur_id"].map(noms_f))
    fig = px.bar(dm, x="periode", y="cout_dt", color="fournisseur", labels={"periode": "Mois", "cout_dt": "DT"},
                 title="Dépense mensuelle par fournisseur et budget du mois")
    bs = g["budget_vs_depense"]["data"]
    fig.add_trace(go.Scatter(x=bs["periode"], y=bs["budget_dt"], name="Budget du mois", mode="lines+markers",
                             line=dict(color="black", dash="dash")))
    st.plotly_chart(fig, width="stretch")
with c2:
    rep = g["repartition_fournisseurs"]["data"]
    st.plotly_chart(px.pie(rep, names="nom", values="cout_dt", hole=0.45, title="Répartition des achats (DT)"),
                    width="stretch")
c1, c2 = st.columns(2)
with c1:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=bs["periode"], y=bs["budget_cumule_dt"], name="Budget cumulé", line=dict(color="black", dash="dash")))
    fig.add_trace(go.Scatter(x=bs["periode"], y=bs["depense_cumulee_dt"], name="Dépense optimisée", line=dict(color=VIOLET)))
    fig.add_trace(go.Scatter(x=bs["periode"], y=bs["depense_base_dt"].cumsum(), name="Toujours le moins cher",
                             line=dict(color=ORANGE)))
    fig.update_layout(title="Budget et dépenses cumulés (DT)", xaxis_title="Mois")
    st.plotly_chart(fig, width="stretch")
with c2:
    cv = g["couverture"]["data"].melt(id_vars="produit_id", value_vars=["dons_kg", "achats_kg", "rupture_kg"],
                                      var_name="origine", value_name="kg")
    cv["origine"] = cv["origine"].map({"dons_kg": "Dons", "achats_kg": "Achats", "rupture_kg": "Non couvert"})
    st.plotly_chart(px.bar(cv, x="produit_id", y="kg", color="origine", title="Couverture de la demande par produit (année)",
                           color_discrete_map={"Dons": "#43A047", "Achats": BLEU, "Non couvert": "#E53935"},
                           labels={"produit_id": "Produit"}), width="stretch")

t1, t2, t3 = st.tabs(["Commandes", "Achats par site (achats.csv)", "Couverture détaillée"])
t1.dataframe(res["resultats"]["commandes"], width="stretch", hide_index=True)
t2.dataframe(res["resultats"]["achats"], width="stretch", hide_index=True)
t3.dataframe(res["resultats"]["couverture"], width="stretch", hide_index=True)

d1, d2, _ = st.columns([1, 1, 3])
d1.download_button("Exporter achats.csv", res["resultats"]["achats"].to_csv(index=False).encode("utf-8"),
                   "achats.csv", "text/csv", width="stretch")
d2.download_button("Exporter en Excel", export_excel(res), "M4_achats_resultats.xlsx", width="stretch")

# ------------------------------------------------------------------------------------------- 4. comparaison
hist = st.session_state["m4_historique"]
if len(hist) >= 2:
    st.markdown("#### ④ Comparaison des scénarios résolus")
    comp = pd.DataFrame(hist).T[["cout_total_achats", "economie_vs_base", "taux_couverture", "rupture_totale",
                                  "budget_utilise", "nb_fournisseurs_actifs"]]
    comp.columns = ["Coût total (DT)", "Économie vs base (%)", "Couverture (%)", "Non couvert (kg)", "Budget utilisé (%)",
                    "Fournisseurs"]
    st.plotly_chart(px.bar(comp.reset_index(), x="Coût total (DT)", y="index", orientation="h", text_auto=",.0f",
                           labels={"index": ""}, color_discrete_sequence=[VIOLET]), width="stretch")
    st.dataframe(comp, width="stretch")
    if st.button("Vider la comparaison"):
        st.session_state["m4_historique"] = {}
        st.rerun()
