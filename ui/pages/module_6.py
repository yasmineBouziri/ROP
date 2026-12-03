"""Page Streamlit du module M6 - Allocation equitable entre villages.

Aucune logique de calcul ici : la page choisit les parametres, appelle
modules.module_6.run(entrees, params) et affiche le resultat.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

RACINE = Path(__file__).resolve().parents[2]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from modules.module_6 import ENTREES, PARAMS_DEFAUT, charger_entrees, ecrire_sorties, run  # noqa: E402

st.set_page_config(page_title="M6 - Allocation équitable", layout="wide")
st.title("M6 · Allocation équitable entre villages")
st.caption(
    "Quand le stock ne suffit pas, répartit ce qui est disponible entre les villages : "
    "d'abord le village le moins bien servi, puis l'usage du stock, puis le coût de transport."
)

# --------------------------------------------------------------------------- #
# Scenarios (fichiers JSON du dossier scenarios/)
# --------------------------------------------------------------------------- #
def lire_scenarios() -> dict:
    """Retourne {nom: params}. Ne garde que les cles connues de PARAMS_DEFAUT."""
    out = {"base": {}}
    for f in sorted((RACINE / "scenarios").glob("*.json")):
        try:
            brut = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        brut = brut.get("parametres", brut) if isinstance(brut, dict) else {}
        out[f.stem] = {k: v for k, v in brut.items() if k in PARAMS_DEFAUT}
    return out


@st.cache_data(show_spinner=False)
def charger_defaut(factices: bool) -> dict:
    return charger_entrees(RACINE, scenario="base", factices=factices)


scenarios = lire_scenarios()

# --------------------------------------------------------------------------- #
# Barre laterale : donnees et parametres
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.header("Données")
    source = st.radio(
        "Source des entrées",
        ["Fichiers de test (factices)", "Sorties des autres modules"],
        help="Les sorties réelles sont lues dans outputs/base/module_1, module_2 et module_5.",
    )
    with st.expander("Importer mes propres CSV"):
        envoyes = {}
        for nom, spec in ENTREES.items():
            f = st.file_uploader(nom, type="csv", key=f"up_{nom}", help="Colonnes : " + ", ".join(spec["colonnes"]))
            if f is not None:
                envoyes[nom] = f

    st.header("Scénario")
    choix = st.selectbox("Scénario prédéfini", list(scenarios))
    base_params = {**PARAMS_DEFAUT, **scenarios[choix]}

    facteur_stock = st.slider("Stock disponible (×)", 0.3, 1.5, float(base_params["facteur_stock"]), 0.05)
    facteur_demande = st.slider("Demande (×)", 0.5, 1.5, float(base_params["facteur_demande"]), 0.05)

    try:
        entrees_tmp = charger_defaut(source.startswith("Fichiers"))
        sites = sorted(entrees_tmp["reseau"]["site_id"].unique())
    except Exception:
        sites = []
    sites_fermes = st.multiselect(
        "Sites en panne", sites, default=[s for s in base_params["sites_fermes"] if s in sites]
    )

    with st.expander("Options avancées"):
        gamma = st.number_input("γ (usage du stock)", value=float(base_params["gamma"]), format="%.4f", min_value=0.0)
        epsilon = st.number_input("ε (coût)", value=float(base_params["epsilon"]), format="%.6f", min_value=0.0)
        z_min_on = st.checkbox("Imposer une satisfaction minimale", value=base_params["z_min"] is not None)
        z_min = st.slider("Satisfaction minimale", 0.0, 1.0, float(base_params["z_min"] or 0.5), 0.05) if z_min_on else None
        lim_on = st.checkbox("Limite de transport par site (M7)", value=base_params["limite_transport_kg"] is not None)
        limite = (
            st.number_input("kg max par site et par période", min_value=0.0,
                            value=float(base_params["limite_transport_kg"] or 10000.0), step=500.0)
            if lim_on else None
        )

    lancer = st.button("Résoudre", type="primary", use_container_width=True)

params = {
    **base_params,
    "facteur_stock": facteur_stock,
    "facteur_demande": facteur_demande,
    "sites_fermes": sites_fermes,
    "gamma": gamma,
    "epsilon": epsilon,
    "z_min": z_min,
    "limite_transport_kg": limite,
}

# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #
if lancer:
    try:
        entrees = dict(charger_defaut(source.startswith("Fichiers")))
        for nom, f in envoyes.items():
            colonnes_texte = {"village_id", "site_id", "produit_id", "site_principal", "site_secours"}
            entrees[nom] = pd.read_csv(f, dtype={c: str for c in colonnes_texte})
        with st.spinner("Résolution en cours…"):
            st.session_state["m6"] = {"res": run(entrees, params), "scenario": choix}
    except FileNotFoundError as e:
        st.error(f"Fichier introuvable : {e.filename}. Vérifiez la source des entrées ou importez vos CSV.")
        st.stop()
    except ValueError as e:
        st.error(f"Entrées invalides : {e}")
        st.stop()

if "m6" not in st.session_state:
    st.info("Choisissez un scénario dans la barre latérale, puis cliquez sur **Résoudre**.")
    st.stop()

res = st.session_state["m6"]["res"]
scenario = st.session_state["m6"]["scenario"]
meta = res["meta"]

# --------------------------------------------------------------------------- #
# Affichage
# --------------------------------------------------------------------------- #
if res["status"] == "INFEASIBLE":
    st.error(
        "Aucune allocation ne respecte la satisfaction minimale demandée avec ce stock. "
        "Baissez la satisfaction minimale ou augmentez le stock."
    )
    st.stop()
if res["status"] != "OPTIMAL":
    st.warning(f"Statut du solveur : {res['status']}. Les résultats peuvent être partiels.")
else:
    st.success(f"Solution optimale trouvée en {meta['temps_resolution_s']} s "
               f"({meta['nb_periodes']} périodes, {meta['nb_variables']} variables).")

comp = res["resultats"]["comparaison_kpi"]
st.subheader("Indicateurs : modèle contre répartition proportionnelle")
cols = st.columns(len(comp))
for col, r in zip(cols, comp.itertuples()):
    meilleur_si_haut = r.kpi.startswith("satisfaction")
    inverse = "normal" if meilleur_si_haut else "inverse"
    col.metric(
        r.kpi.replace("_", " "),
        f"{r.modele:,.1f} {r.unite}",
        f"{r.difference:+,.1f} vs base",
        delta_color=inverse,
    )
with st.expander("Définition des indicateurs et tableau complet"):
    st.dataframe(pd.DataFrame(res["kpi"]), hide_index=True, use_container_width=True)
    st.dataframe(comp, hide_index=True, use_container_width=True)
st.caption(
    "Le coût du modèle peut dépasser celui de la base : il utilise aussi les sites de secours "
    "pour servir davantage de demande."
)

g = res["graphiques"]
c1, c2 = st.columns(2)
with c1:
    st.markdown("**Satisfaction par village (%)**")
    st.bar_chart(g["satisfaction_par_village"]["data"].set_index("village_id"))
with c2:
    st.markdown("**Satisfaction par produit (%)**")
    st.bar_chart(g["satisfaction_par_produit"]["data"].set_index("produit_id"))
st.markdown("**Satisfaction par période (%)**")
st.line_chart(g["satisfaction_par_periode"]["data"].set_index("periode"))

st.markdown("**Quantités livrées de chaque site vers chaque village (kg)**")
flux = g["flux_sites_villages"]["data"].pivot_table(
    index="site_id", columns="village_id", values="quantite_kg", aggfunc="sum", fill_value=0
)
st.dataframe(flux.style.format("{:,.0f}").background_gradient(cmap="Blues", axis=None), use_container_width=True)

st.subheader("Allocation détaillée")
alloc = res["resultats"]["allocation"]
f1, f2, f3 = st.columns(3)
fv = f1.multiselect("Villages", sorted(alloc["village_id"].unique()))
fp = f2.multiselect("Produits", sorted(alloc["produit_id"].unique()))
ft = f3.multiselect("Périodes", sorted(alloc["periode"].unique()))
vue = alloc
if fv:
    vue = vue[vue["village_id"].isin(fv)]
if fp:
    vue = vue[vue["produit_id"].isin(fp)]
if ft:
    vue = vue[vue["periode"].isin(ft)]
st.dataframe(vue, hide_index=True, use_container_width=True)

# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #
st.subheader("Export")
d1, d2, d3 = st.columns(3)
d1.download_button("Télécharger allocation.csv", alloc.to_csv(index=False).encode("utf-8"),
                   "allocation.csv", "text/csv", use_container_width=True)
d2.download_button("Télécharger comparaison_kpi.csv", comp.to_csv(index=False).encode("utf-8"),
                   "comparaison_kpi.csv", "text/csv", use_container_width=True)
if d3.button("Écrire dans outputs/ pour M7", use_container_width=True):
    dossier = ecrire_sorties(res, RACINE, scenario=scenario)
    st.success(f"Fichiers écrits dans {dossier}")