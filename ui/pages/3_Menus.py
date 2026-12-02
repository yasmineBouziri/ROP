"""Page IHM du module M3 — Menus et mélange nutritionnel (PL).

Lancer seule :  streamlit run ui/pages/3_Menus.py
La page appelle modules/module_3.py (aucune logique mathématique ici) : import des données, hypothèses,
résolution, KPI, graphiques, comparaison de scénarios et export.
"""
import io
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))
from modules import module_3 as m3  # noqa: E402

try:
    st.set_page_config(page_title="M3 · Menus", page_icon="🍲", layout="wide")
except Exception:   # déjà défini par app.py dans l'application multipage
    pass

BLEU, ORANGE = "#1565C0", "#F5A623"
NOMS_NUT = {"kcal": "Énergie", "prot": "Protéines", "lip": "Lipides", "fibres": "Fibres",
            "ca": "Calcium", "fe": "Fer", "vitc": "Vitamine C"}


def lire_fichier(f) -> pd.DataFrame:
    return pd.read_excel(f) if f.name.lower().endswith((".xlsx", ".xls")) else pd.read_csv(f)


def scenarios_disponibles() -> dict:
    out = {"base": {"nom": "base", "description": "Données par défaut"}}
    for fj in sorted((RACINE / "scenarios").glob("*.json")):
        d = json.loads(fj.read_text(encoding="utf-8"))
        if "module_3" in d or "prix_denrees" in d:
            out[fj.stem] = d
    return out


def export_excel(res: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame(res["kpi"]).to_excel(xw, sheet_name="kpi", index=False)
        for nom, df in res["resultats"].items():
            df.to_excel(xw, sheet_name=nom[:31], index=False)
    return buf.getvalue()


st.session_state.setdefault("m3_historique", {})

# ------------------------------------------------------------------------------------------- en-tête
st.markdown(f"## Module 3 · Menus et mélange nutritionnel "
            f"<span style='background:#E3F2FD;color:{BLEU};padding:2px 10px;border-radius:8px;font-size:14px'>PL</span>",
            unsafe_allow_html=True)
st.caption("Quel menu respecte les normes nutritionnelles de chaque tranche d'âge au meilleur prix, mois par mois ? "
           "Sortie : menus.csv (kg par enfant et par jour), lue par M2 et M4.")

# ------------------------------------------------------------------------------------------- 1. données
with st.expander("① Données (fichiers par défaut ou importés)", expanded=False):
    remplacements = {}
    cols = st.columns(2)
    for i, (nom, spec) in enumerate(m3.ENTREES.items()):
        with cols[i % 2]:
            f = st.file_uploader(f"{nom} — {spec['description']}", type=["csv", "xlsx"], key=f"m3_up_{nom}",
                                 help="Colonnes attendues : " + ", ".join(spec["colonnes"]))
            if f is not None:
                remplacements[nom] = lire_fichier(f)
                st.success(f"{nom} : fichier importé ({len(remplacements[nom])} lignes)")
    try:
        entrees = m3.charger_entrees(RACINE, remplacements=remplacements)
        st.dataframe(entrees["denrees"], width="stretch", hide_index=True)
    except (FileNotFoundError, ValueError) as e:
        st.error(str(e))
        st.stop()

# ------------------------------------------------------------------------------------------- 2. hypothèses
st.markdown("#### ② Choisir le scénario et les hypothèses")
scns = scenarios_disponibles()
c1, c2, c3, c4 = st.columns(4)
with c1:
    nom_scn = st.selectbox("Scénario", list(scns), format_func=lambda k: f"{k} — {scns[k].get('description', '')}"[:70])
scn = scns[nom_scn]
pm = scn.get("module_3", {})
with c2:
    coef_prix = st.slider("Prix des denrées (%)", -30, 50, int(round(100 * (scn.get("prix_denrees", 1.0) - 1))), 5)
    coef_frais = st.slider("Prix légumes, fruits, p. de terre (%)", -30, 80,
                           int(round(100 * (pm.get("coef_prix_produits", {}).get("P13", 1.0) - 1))), 5)
with c3:
    cn = pm.get("coef_normes", {})
    c_prot = st.slider("Norme protéines (%)", -20, 40, int(round(100 * (cn.get("prot", 1.0) - 1))), 5)
    c_fe = st.slider("Norme fer (%)", -20, 40, int(round(100 * (cn.get("fe", 1.0) - 1))), 5)
    c_ca = st.slider("Norme calcium (%)", -20, 120, int(round(100 * (cn.get("ca", 1.0) - 1))), 5)
with c4:
    noms = entrees["produits"].set_index("produit_id")["nom"].to_dict()
    exclues = st.multiselect("Denrées indisponibles", list(entrees["denrees"]["produit_id"]),
                             default=pm.get("denrees_exclues", []), format_func=lambda d: f"{d} {noms.get(d, '')}")
    time_limit = st.number_input("Limite de temps (s)", 5, 600, 60, 5)

params = {
    "prix_denrees": 1 + coef_prix / 100,
    "coef_prix_produits": {d: 1 + coef_frais / 100 for d in ["P13", "P14", "P04"]} if coef_frais else {},
    "coef_normes": {k: 1 + v / 100 for k, v in {"prot": c_prot, "fe": c_fe, "ca": c_ca}.items() if v},
    "denrees_exclues": exclues,
    "time_limit": time_limit,
}

b1, b2, _ = st.columns([1, 1, 3])
lancer = b1.button("Résoudre ce scénario", type="primary", width="stretch")
ecrire = b2.checkbox("Écrire les sorties dans outputs/", value=True)

if lancer:
    with st.spinner("Résolution du programme linéaire…"):
        res = m3.run(entrees, params)
    st.session_state["m3_dernier"] = (nom_scn, res)
    if res["status"] == "OPTIMAL":
        etiquette = nom_scn if nom_scn not in st.session_state["m3_historique"] else f"{nom_scn} ({len(st.session_state['m3_historique'])})"
        st.session_state["m3_historique"][etiquette] = {k["nom"]: k["valeur"] for k in res["kpi"]}
        if ecrire:
            st.toast(f"Sorties écrites dans {m3.sauvegarder_sorties(res, RACINE, nom_scn).relative_to(RACINE)}")

if "m3_dernier" not in st.session_state:
    st.info("Réglez les hypothèses puis cliquez sur « Résoudre ce scénario ».")
    st.stop()

nom_res, res = st.session_state["m3_dernier"]
if res["status"] != "OPTIMAL":
    st.error(f"Statut : {res['status']} — {res['meta'].get('message', '')}")
    if res["meta"].get("diagnostic"):
        st.write("Contraintes en conflit (IIS de Gurobi) :", res["meta"]["diagnostic"])
    st.stop()

# ------------------------------------------------------------------------------------------- 3. résultats
k = {x["nom"]: x for x in res["kpi"]}
st.markdown(f"#### ③ Résultats — scénario « {nom_res} » "
            f"<span style='background:#E8F5E9;color:#2E7D32;padding:2px 8px;border-radius:8px;font-size:13px'>"
            f"Solution optimale en {res['meta']['temps_resolution_s']} s · {res['meta']['nb_variables']} variables</span>",
            unsafe_allow_html=True)
m1, m2, m3c, m4c = st.columns(4)
m1.metric("Coût / enfant / jour", f"{k['cout_moyen_enfant_jour']['valeur']:.2f} DT",
          f"-{k['economie_vs_base']['valeur']} % vs menu actuel", delta_color="inverse")
m2.metric("Coût annuel / enfant", f"{k['cout_annuel_par_enfant']['valeur']:,.0f} DT".replace(",", " "))
m3c.metric("Normes respectées", f"{k['normes_respectees']['valeur']} {k['normes_respectees']['unite']}",
           f"menu actuel : {k['normes_non_respectees_base']['valeur']} non respectées", delta_color="off")
m4c.metric("Denrées utilisées", k["nb_denrees_utilisees"]["valeur"])

g = res["graphiques"]
c1, c2 = st.columns(2)
with c1:
    st.plotly_chart(px.bar(g["cout_par_tranche"]["data"], x="tranche_age", y="cout_dt_jour", color="menu", barmode="group",
                           color_discrete_map={"optimisé": BLEU, "actuel": ORANGE}, text_auto=".2f",
                           labels={"tranche_age": "Tranche d'âge", "cout_dt_jour": "DT / enfant / jour", "menu": ""},
                           title=g["cout_par_tranche"]["description"]), width="stretch")
with c2:
    st.plotly_chart(px.bar(g["composition_menu"]["data"], x="tranche_age", y="kg_par_enfant_jour", color="groupe",
                           labels={"tranche_age": "Tranche d'âge", "kg_par_enfant_jour": "kg / enfant / jour"},
                           title=g["composition_menu"]["description"]), width="stretch")
c1, c2 = st.columns(2)
with c1:
    cov = g["couverture_nutriments"]["data"].dropna(subset=["couverture_pct"]).copy()
    cov["nutriment"] = cov["nutriment"].map(NOMS_NUT)
    cov = cov.melt(id_vars=["tranche_age", "nutriment"], value_vars=["couverture_pct", "couverture_base_pct"],
                   var_name="menu", value_name="pct")
    cov["menu"] = cov["menu"].map({"couverture_pct": "optimisé", "couverture_base_pct": "actuel"})
    fig = px.bar(cov, x="nutriment", y="pct", color="menu", barmode="group", facet_col="tranche_age",
                 color_discrete_map={"optimisé": BLEU, "actuel": ORANGE},
                 labels={"pct": "% du minimum", "nutriment": ""}, title=g["couverture_nutriments"]["description"])
    fig.add_hline(y=100, line_dash="dash", line_color="red")
    st.plotly_chart(fig, width="stretch")
with c2:
    st.plotly_chart(px.line(g["cout_mensuel"]["data"], x="periode", y="cout_opt_dt_jour", color="tranche_age", markers=True,
                            labels={"periode": "Mois", "cout_opt_dt_jour": "DT / enfant / jour", "tranche_age": "Tranche"},
                            title=g["cout_mensuel"]["description"]), width="stretch")

pmg = g["prix_marginaux"]["data"]
pmg = pmg[pmg["prix_marginal_dt"] > 0].assign(nutriment=lambda d: d["nutriment"].map(NOMS_NUT))
if not pmg.empty:
    st.plotly_chart(px.bar(pmg, x="nutriment", y="prix_marginal_dt", color="tranche_age", barmode="group",
                           labels={"prix_marginal_dt": "DT par unité en plus (kcal, g ou mg)", "nutriment": ""},
                           title="Prix marginal des nutriments limitants (variables duales)"), width="stretch")
    st.caption("Lecture : un prix marginal > 0 signale une norme qui « coûte » ; relever ce minimum d'une unité "
               "augmente le coût du menu de ce montant. Les nutriments à 0 sont déjà largement couverts.")

menu = res["resultats"]["menus"].assign(denree=lambda d: d["produit_id"].map(noms))
st.markdown("##### Menu moyen retenu (kg par enfant et par jour)")
st.dataframe(menu.pivot_table(index=["produit_id", "denree"], columns="tranche_age", values="kg_par_enfant_jour",
                              fill_value=0).round(3), width="stretch")

d1, d2, _ = st.columns([1, 1, 3])
d1.download_button("Exporter menus.csv", res["resultats"]["menus"].to_csv(index=False).encode("utf-8"),
                   "menus.csv", "text/csv", width="stretch")
d2.download_button("Exporter en Excel", export_excel(res), "M3_menus_resultats.xlsx", width="stretch")

# ------------------------------------------------------------------------------------------- 4. comparaison
hist = st.session_state["m3_historique"]
if len(hist) >= 2:
    st.markdown("#### ④ Comparaison des scénarios résolus")
    comp = pd.DataFrame(hist).T[["cout_moyen_enfant_jour", "economie_vs_base", "normes_respectees", "nb_denrees_utilisees"]]
    comp.columns = ["Coût DT/enfant/jour", "Économie vs menu actuel (%)", "Normes respectées", "Denrées"]
    st.plotly_chart(px.bar(comp.reset_index(), x="Coût DT/enfant/jour", y="index", orientation="h", text_auto=".3f",
                           labels={"index": ""}, color_discrete_sequence=[BLEU]), width="stretch")
    st.dataframe(comp, width="stretch")
    if st.button("Vider la comparaison"):
        st.session_state["m3_historique"] = {}
        st.rerun()
