"""Page IHM du Module 5 — Gestion des stocks et dimensionnement des lots (PLM).

Template commun du guide IHM (§4) : en-tête · 1. Scénario et hypothèses + Dépendances · Résoudre ·
2. Résultats (KPI, graphiques, tableaux, export) · 3. Comparaison des scénarios.
Aucune logique mathématique ici : la page appelle modules/module_5.py et affiche ce que run() renvoie.
Aucune résolution automatique : le solveur n'est lancé que par le bouton « Résoudre ».
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from config.settings import SCENARIOS_DIR
from modules import module_5 as m5
from ui.components.badge_statut import code_depuis_solveur
from ui.components.bloc_section import carte_contenu, sous_titre
from ui.components.carte_kpi import barre_kpi_unifiee, ecart, formater
from ui.components.messages import (
    afficher_avertissements,
    afficher_donnees_indisponibles,
    afficher_erreur,
    afficher_succes,
    controles_import_csv,
)
from ui.components.navigation_principale import MODULES
from ui.components.page_module import rendre_page_module
from ui.components.tableaux import afficher_tableau
from ui.components.zone_export import zone_export
from ui.theme import C

NUM = 5
CLE_RES = "m5_resultat"
SANS_BARRE = {"displayModeBar": False}
LIBELLES_DEP = {
    "achats": "Achats (achats.csv)", "reseau": "Réseau (reseau.csv)", "affectation": "Affectation (affectation.csv)",
    "demande": "Demande (demande.csv)", "sites": "Sites candidats", "produits": "Produits",
    "stock_params": "Paramètres de stock", "stock_initial": "Stock initial", "dons": "Dons en nature",
}
COULEURS_FAMILLE = {"sec": C["bleu"], "froid": "#3FA7D6"}
POSTES = {"stockage": "Stockage", "lancement": "Lancement", "rupture": "Rupture", "perte": "Perte",
          "stock_secu": "Déficit de sécurité"}


# =============================================================================== scénarios
def nom_fichier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def enregistrer_scenario(libelle: str, description: str, p: dict) -> str:
    """Écrit scenarios/m5_<nom>.json au format commun ; refuse d'écraser un scénario existant."""
    nom = nom_fichier(f"m5 {libelle}")
    fichier = SCENARIOS_DIR / f"{nom}.json"
    if not libelle.strip() or fichier.exists():
        raise FileExistsError(f"Le scénario « {nom} » existe déjà." if libelle.strip() else "Nom de scénario vide.")
    contenu = {
        "nom": nom,
        "description": description or libelle,
        "portee": "module_5",
        "coefficients": {"demande": round(p["facteur_demande"], 4), "cout_transport": 1.0, "prix_denrees": 1.0,
                         "budget": 1.0, "sites_fermes": p["sites_fermes"]},
        "modules": {"module_5": {k: p[k] for k in (
            "facteur_capacite", "facteur_capacite_froid", "facteur_duree_vie", "facteur_cout_stockage",
            "penalite_secu", "rupture_autorisee")}},
    }
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    fichier.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return nom


# =============================================================================== entrées
def lire_imports() -> dict:
    """Fichiers importés par l'utilisateur (clés m5_imp_<entree> de controles_import_csv)."""
    imports = {}
    for nom in m5.ENTREES:
        f = st.session_state.get(f"m5_imp_{nom}")
        if f is not None:
            f.seek(0)
            imports[nom] = pd.read_csv(f)
    return imports


def charger_contexte(scenario: str, imports: dict) -> tuple[dict | None, str | None]:
    """Tables d'entrée (pour les listes de sites et de produits) ou message d'erreur."""
    try:
        tables, _ = m5.charger_entrees(imports, scenario)
        return tables, None
    except (FileNotFoundError, ValueError) as err:
        return None, str(err)


# =============================================================================== graphiques
def tracer(fig, cle: str, hauteur: int = 340) -> None:
    fig.update_layout(height=hauteur, legend_title_text="", margin=dict(t=10, b=10, l=10, r=10),
                      legend=dict(orientation="h", y=-0.22))
    st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key=cle)


def espace(px_: int = 14) -> None:
    st.markdown(f'<div style="height:{px_}px"></div>', unsafe_allow_html=True)


# =============================================================================== page
def main() -> None:
    _, _, _, icone_mod, nom_mod, desc_mod = MODULES[NUM]
    scenarios = ["base"] + [s for s in m5.lister_scenarios_json() if s != "base"]
    nom_sc_actif = st.session_state.get("m5_scen", "base")
    imports = lire_imports()
    deps = m5.diagnostic_entrees(nom_sc_actif, imports)
    tables, erreur = charger_contexte(nom_sc_actif, imports)
    pret = tables is not None
    fictif = any(d["etat"] == "secours" for d in deps)

    noms_p = dict(zip(tables["produits"]["produit_id"], tables["produits"]["nom"])) if pret else {}
    sites_ouvrables = (sorted(tables["reseau"].loc[tables["reseau"]["ouvert"].astype(float) > 0, "site_id"].unique())
                       if pret else [])
    demande_m2 = pret and not any(d["nom"] == "demande" and d["etat"] == "secours" for d in deps) \
        and "demande" not in imports

    def lire_params() -> dict:
        """Paramètres de run() à partir des contrôles de la section 1."""
        s = st.session_state
        nom_sc = s.get("m5_scen", "base")
        k = f"m5_{nom_sc}_"
        sc = m5.charger_scenario(nom_sc)
        p = {
            "scenario": nom_sc,
            "scenario_config": sc,
            "facteur_demande": 1 + s.get(k + "demande", 0) / 100,
            "facteur_capacite": 1 + s.get(k + "capacite", 0) / 100,
            "facteur_capacite_froid": 1 + s.get(k + "froid", 0) / 100,
            "facteur_duree_vie": 1 + s.get(k + "duree", 0) / 100,
            "facteur_cout_stockage": 1 + s.get(k + "stockage", 0) / 100,
            "penalite_secu": float(s.get(k + "sigma", 1.0)),
            "sites_fermes": list(s.get(k + "fermes", [])),
            "rupture_autorisee": bool(s.get(k + "rupture", True)),
            "time_limit": int(s.get(k + "tl", 60)),
            "mip_gap": float(s.get(k + "gap", 1.0)) / 100,
            "ecrire": True,
        }
        # curseur de demande laissé à la valeur du scénario : run() décide s'il s'applique
        # (pas d'application si la demande de M2 pour ce scénario l'inclut déjà)
        if abs(p["facteur_demande"] - float(m5.params_scenario(sc).get("facteur_demande", 1.0))) < 1e-9:
            del p["facteur_demande"]
        return p

    # ---------------------------------------------------------------- 1. Scénario et hypothèses
    def render_parametres() -> None:
        c_sc, c_desc = st.columns([1, 2], vertical_alignment="bottom")
        nom_sc = c_sc.selectbox(
            "Scénario", scenarios, key="m5_scen",
            format_func=lambda s: "Scénario de référence" if s == "base" else s)
        sc = m5.charger_scenario(nom_sc)
        c_desc.caption(sc.get("description", ""))
        p = m5.fusionner_params({"scenario_config": sc})
        k = f"m5_{nom_sc}_"   # clés liées au scénario : changer de scénario recharge ses valeurs
        pct = lambda v: int(round(100 * (float(v) - 1)))  # noqa: E731

        a, b, c = st.columns(3, gap="medium")
        a.slider("Demande (%)", -30, 50, pct(p["facteur_demande"]), 5, key=k + "demande",
                 help="Variation de la demande des villages. Si la demande vient de M2, "
                      "elle inclut déjà le coefficient du scénario commun.")
        a.slider("Capacité des sites (%)", -50, 50, pct(p["facteur_capacite"]), 5, key=k + "capacite",
                 help="Variation des capacités sèche et froide (contrainte 5).")
        a.slider("Capacité froide (%)", -50, 50, pct(p["facteur_capacite_froid"]), 5, key=k + "froid",
                 help="Variation supplémentaire de la seule capacité froide (chambres froides).")
        b.slider("Durée de vie (%)", -75, 100, pct(p["facteur_duree_vie"]), 25, key=k + "duree",
                 help="Variation de la durée de conservation des produits (contrainte 6), arrondie au mois inférieur.")
        b.slider("Coût de stockage (%)", -50, 100, pct(p["facteur_cout_stockage"]), 10, key=k + "stockage")
        b.number_input("Pénalité stock de sécurité (DT/kg/mois)", 0.0, 20.0, float(p["penalite_secu"]), 0.5,
                       key=k + "sigma", help="σ : coût d'un kg manquant sous le stock de sécurité (contrainte 7).")
        c.multiselect(
            "Sites fermés", sites_ouvrables,
            default=[s for s in p["sites_fermes"] if s in sites_ouvrables], key=k + "fermes", placeholder="Aucun",
            help="Sites indisponibles sur tout l'horizon : leurs villages passent sur le site de secours.")
        c.checkbox("Ruptures autorisées", value=bool(p["rupture_autorisee"]), key=k + "rupture",
                   help="Si décoché, toute la demande doit être servie (r = 0) : le modèle peut devenir infaisable.")
        t1, t2 = c.columns(2)
        t1.number_input("Temps max (s)", 5, 600, int(p["time_limit"]), 5, key=k + "tl")
        t2.number_input("Gap MIP (%)", 0.0, 10.0, round(100 * float(p["mip_gap"]), 2), 0.5, key=k + "gap")

        with st.expander("Import de données (remplace les fichiers par défaut)", icon=":material/upload_file:"):
            st.caption("Fichiers CSV UTF-8. Ils remplacent les fichiers par défaut pour cette session uniquement.")
            controles_import_csv(m5.ENTREES, cle_prefixe="m5_imp", nb_colonnes=3)

    def render_actions_gauche() -> None:
        with st.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input("Nom du scénario", placeholder="ex. chambre froide en panne", key="m5_sc_nom")
            desc = st.text_area("Description", height=70, key="m5_sc_desc")
            if st.button("Enregistrer", type="primary", disabled=not libelle, key="m5_sc_ok"):
                try:
                    p = m5.fusionner_params(lire_params())
                    nom = enregistrer_scenario(libelle, desc, p)
                    st.success(f"Scénario « {nom} » enregistré dans scenarios/.")
                except FileExistsError as err:
                    st.error(str(err))

    def on_resoudre() -> None:
        p = lire_params()
        with st.spinner("Résolution du programme linéaire mixte (lot-sizing multi-sites)…"):
            res = m5.run(imports, p)
        st.session_state[CLE_RES] = {"scenario": p["scenario"], "res": res}
        st.session_state.setdefault("historique", []).append({
            "heure": datetime.now().strftime("%H:%M:%S"), "module": "M5 Stocks", "scenario": p["scenario"],
            "statut": res["status"], "objectif": res["meta"].get("objectif"),
            "temps_s": res["meta"].get("temps_resolution_s"),
        })

    # ---------------------------------------------------------------- 2. Résultats
    def render_resultats() -> None:
        etat = st.session_state.get(CLE_RES)
        if not etat:
            barre_kpi_unifiee([{"titre": t, "valeur": "—"} for t in
                               ("Coût total des stocks", "Taux de service", "Ruptures", "Pertes", "Commandes")])
            espace(12)
            with carte_contenu("res_vide_m5"):
                afficher_donnees_indisponibles("Cliquez sur « Résoudre » pour calculer le plan de stock optimal.")
            return

        res, nom_sc = etat["res"], etat["scenario"]
        meta = res["meta"]
        if res["resultats"]["stocks"].empty:
            if res["status"] == "ERREUR_ENTREES":
                afficher_erreur(f"Données d'entrée invalides : {meta.get('erreur', '')}")
            else:
                afficher_erreur(
                    f"Statut {res['status']} (scénario « {nom_sc} ») : aucun plan de stock ne respecte toutes "
                    "les contraintes. Les contraintes en conflit sont listées ci-dessous (IIS de Gurobi). "
                    "Essayez d'autoriser les ruptures ou d'augmenter la capacité.",
                    details=meta.get("iis") or None)
            return

        fichier = meta.get("fichier_sortie")
        afficher_succes(
            f"Statut {res['status']} en {meta['temps_resolution_s']} s · {meta['nb_variables']} variables "
            f"dont {meta['nb_binaires']} binaires · gap {100 * meta['gap']:.2f} % (scénario « {nom_sc} »)."
            + (f" {fichier} écrit." if fichier else ""))
        afficher_avertissements(meta.get("avertissements"))

        k = {x["nom"]: x for x in res["kpi"]}
        v = lambda n: k[n]["valeur"]  # noqa: E731
        barre_kpi_unifiee([
            {"titre": "Coût total des stocks", "valeur": formater(v("cout_total"), "DT"),
             "complement": f"base : {formater(v('cout_total_base'), 'DT')}",
             "delta": ecart(v("cout_total"), v("cout_total_base")), "aide": k["cout_total"]["description"]},
            {"titre": "Taux de service", "valeur": formater(v("taux_service_pct"), "%"),
             "complement": f"base : {formater(v('taux_service_pct_base'), '%')}",
             "aide": k["taux_service_pct"]["description"]},
            {"titre": "Ruptures", "valeur": formater(v("rupture_totale_kg"), "kg"),
             "delta": ecart(v("rupture_totale_kg"), v("rupture_totale_kg_base")),
             "aide": "Quantité non servie sur l'horizon."},
            {"titre": "Pertes (péremption)", "valeur": formater(v("perte_totale_kg"), "kg"),
             "delta": ecart(v("perte_totale_kg"), v("perte_totale_kg_base")),
             "aide": k["perte_totale_kg"]["description"]},
            {"titre": "Commandes lancées", "valeur": formater(v("nb_commandes")),
             "delta": ecart(v("nb_commandes"), v("nb_commandes_base")),
             "complement": f"occupation froid max : {formater(v('occupation_max_froid_pct'), '%')}"},
        ])

        g = res["graphiques"]
        stocks = res["resultats"]["stocks"]
        espace()
        g1, g2 = st.columns(2, gap="medium")
        with g1, carte_contenu("g_couts_m5"):
            sous_titre("Décomposition des coûts : optimisé vs solution de base", "payments")
            dc = g["couts_optimise_vs_base"]["data"].copy()
            dc["poste"] = dc["poste"].map(POSTES)
            dc["solution"] = dc["solution"].map({"optimise": "Optimisé", "base": "Solution de base"})
            tracer(px.bar(dc, x="poste", y="cout_dt", color="solution", barmode="group",
                          color_discrete_map={"Optimisé": C["bleu"], "Solution de base": C["jaune"]},
                          labels={"poste": "", "cout_dt": "DT"}), "m5_couts")
        with g2, carte_contenu("g_niveau_m5"):
            sous_titre("Stock de fin de mois par site et famille", "inventory_2")
            dn = g["stock_par_famille_site"]["data"].copy()
            dn["serie"] = dn["site_id"] + " · " + dn["famille"]
            fig = px.line(dn, x="periode", y="stock_fin_kg", color="serie", markers=True,
                          line_dash="famille", labels={"periode": "Mois", "stock_fin_kg": "kg"})
            fig.update_xaxes(dtick=1)
            tracer(fig, "m5_niveau")

        espace()
        g3, g4 = st.columns(2, gap="medium")
        with g3, carte_contenu("g_produit_m5"):
            sous_titre("Stock, entrées et demande d'un produit (tous sites)", "show_chart")
            sv = g["stock_vs_demande_produit"]["data"]
            prod = st.selectbox("Produit", sorted(sv["produit_id"].unique()), key="m5_g_prod",
                                format_func=lambda p: f"{p} {noms_p.get(p, '')}")
            dp = sv[sv["produit_id"] == prod]
            fig = go.Figure()
            fig.add_bar(x=dp["periode"], y=dp["entree_kg"], name="Entrées", marker_color=C["bleu_bord"])
            fig.add_scatter(x=dp["periode"], y=dp["demande_kg"], name="Demande", mode="lines+markers",
                            line=dict(color=C["jaune"], width=3))
            fig.add_scatter(x=dp["periode"], y=dp["stock_fin_kg"], name="Stock de fin", mode="lines+markers",
                            line=dict(color=C["bleu"], width=3))
            fig.update_xaxes(title="Mois", dtick=1)
            fig.update_yaxes(title="kg")
            tracer(fig, "m5_produit", 310)
        with g4, carte_contenu("g_occ_m5"):
            sous_titre("Occupation de la capacité (%) par site et par mois", "grid_on")
            oc = g["occupation_capacite"]["data"]
            fam = st.radio("Famille", ["sec", "froid"], horizontal=True, key="m5_g_fam",
                           format_func=lambda f: "Stockage sec" if f == "sec" else "Chambre froide")
            pv = oc[oc["famille"] == fam].pivot(index="site_id", columns="periode", values="occupation_pct")
            if pv.empty:
                afficher_donnees_indisponibles("Aucune capacité ouverte pour cette famille.")
            else:
                fig = px.imshow(pv, text_auto=".0f", aspect="auto", zmin=0, zmax=100,
                                color_continuous_scale=[C["bleu_clair"], C["bleu"], C["orange"]],
                                labels={"x": "Mois", "y": "Site", "color": "%"})
                fig.update_xaxes(dtick=1)
                tracer(fig, "m5_occ", 310)

        espace()
        with carte_contenu("g_rp_m5"):
            sous_titre("Ruptures et pertes par produit (kg) : optimisé vs base", "report")
            rp = g["ruptures_pertes_produit"]["data"].copy()
            rp["produit"] = rp["produit_id"] + " " + rp["nom"].fillna("")
            long = rp.melt(id_vars="produit", value_vars=["rupture_kg", "perte_kg", "rupture_base_kg", "perte_base_kg"],
                           var_name="serie", value_name="kg")
            long["serie"] = long["serie"].map({"rupture_kg": "Rupture (optimisé)", "perte_kg": "Perte (optimisé)",
                                               "rupture_base_kg": "Rupture (base)", "perte_base_kg": "Perte (base)"})
            tracer(px.bar(long, x="produit", y="kg", color="serie", barmode="group",
                          color_discrete_map={"Rupture (optimisé)": C["rouge"], "Perte (optimisé)": C["orange"],
                                              "Rupture (base)": "#E9A3A3", "Perte (base)": "#F7C894"},
                          labels={"produit": ""}), "m5_rp", 320)

        espace()
        with carte_contenu("tab_m5"):
            sous_titre("Détail du plan de stock", "table_chart")
            o1, o2, o3, o4 = st.tabs(["Stocks (stocks.csv)", "Plan de commandes", "Solution de base", "Indicateurs"])
            with o1:
                f1, f2 = st.columns(2)
                sites_f = f1.multiselect("Sites", sorted(stocks["site_id"].unique()), key="m5_f_sites",
                                         placeholder="Tous")
                prods_f = f2.multiselect("Produits", sorted(stocks["produit_id"].unique()), key="m5_f_prods",
                                         placeholder="Tous", format_func=lambda p: f"{p} {noms_p.get(p, '')}")
                vue = stocks
                if sites_f:
                    vue = vue[vue["site_id"].isin(sites_f)]
                if prods_f:
                    vue = vue[vue["produit_id"].isin(prods_f)]
                afficher_tableau(vue)
            with o2:
                cmd = stocks[stocks["commande"] == 1][["site_id", "produit_id", "periode", "entree_kg"]].copy()
                cmd.insert(2, "nom", cmd["produit_id"].map(noms_p))
                st.caption(f"{len(cmd)} commandes lancées. Quantité = entrée en stock du mois (kg).")
                afficher_tableau(cmd)
            with o3:
                st.caption("Politique naïve : chaque mois, commande égale à la demande moyenne du site.")
                afficher_tableau(res["resultats"]["stocks_base"])
            with o4:
                afficher_tableau(m5.tableau_kpi(res))

        espace()
        with carte_contenu("export_m5"):
            sous_titre("Export des résultats", "download")
            zone_export(res["resultats"], res["kpi"], nom_fichier=f"m5_stocks_{nom_sc}")

    # ---------------------------------------------------------------- 3. Comparaison
    def sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not pret:
            return None
        noms = [ref] + [a for a in autres if a != ref]
        configs = {n: {"scenario_config": m5.charger_scenario(n)} for n in noms}
        with st.spinner("Résolution des scénarios à comparer…"):
            table = m5.comparer_scenarios(imports or None, configs)
        table = table[["scenario", "status", "cout_total", "taux_service_pct", "rupture_totale_kg",
                       "perte_totale_kg", "nb_commandes", "occupation_max_froid_pct", "gain_cout_total_pct",
                       "temps_resolution_s"]].rename(columns={
            "status": "statut", "cout_total": "cout_total_dt", "gain_cout_total_pct": "gain_vs_base_pct"})
        # valeurs formatées comme les cartes KPI (virgule décimale, « — » si infaisable)
        return table.map(lambda x: x if isinstance(x, str) else ("—" if pd.isna(x) else formater(x)))

    # ---------------------------------------------------------------- statut de l'en-tête
    etat = st.session_state.get(CLE_RES)
    if etat:
        statut, libelle = code_depuis_solveur(etat["res"]["status"]), etat["res"]["status"].capitalize()
    elif not pret:
        statut, libelle = "donnees_manquantes", "Données manquantes"
    elif fictif:
        statut, libelle = "donnees_fictives", "Prêt · données fictives"
    else:
        statut, libelle = "pret", "Prêt à optimiser"

    if not pret:
        message = erreur
    elif fictif:
        message = ("Certaines sorties des modules amont (M1, M2, M4) n'existent pas encore : "
                   "M5 utilise des fichiers de test (data/module_5/test_inputs/), signalés en orange.")
    else:
        message = "Toutes les entrées de M5 sont disponibles."
    if pret and demande_m2:
        message += " La demande vient de M2 : le coefficient de demande d'un scénario commun y est déjà inclus."

    rendre_page_module(
        NUM, nom_mod, desc_mod,
        icone_mod=icone_mod,
        integre=True,
        statut_code=statut,
        libelle_statut=libelle,
        message_etat=message,
        dependances=deps,
        libelles_dep=LIBELLES_DEP,
        producteurs_dep=m5.PRODUCTEURS,
        render_parametres=render_parametres,
        render_actions_gauche=render_actions_gauche,
        render_resultats=render_resultats,
        scenarios_comp=scenarios,
        sur_comparer=sur_comparer,
        peut_resoudre=pret,
        on_resoudre=on_resoudre,
    )


main()
