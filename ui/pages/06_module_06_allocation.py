"""Page IHM du Module 6 — Allocation équitable des ressources entre villages (PL).

Template commun du guide IHM (§4) : en-tête · 1. Scénario et hypothèses + Dépendances · Résoudre ·
2. Résultats (KPI, graphiques, tableaux, export) · 3. Comparaison des scénarios.
Aucune logique de calcul ici : la page appelle modules/module_6.py et affiche ce que run() renvoie.
« Résoudre » écrit outputs/<scénario>/module_6/allocation.csv, lu par M7.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import PROJECT_ROOT, SCENARIOS_DIR
from modules import module_6 as m6
from ui.components.badge_statut import code_depuis_solveur
from ui.components.bloc_section import carte_contenu, sous_titre
from ui.components.carte_kpi import barre_kpi_unifiee, ecart, formater
from ui.components.messages import (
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

NUM = 6
CLE_RES = "m6_resultat"
SANS_BARRE = {"displayModeBar": False}
LIBELLES_DEP = {
    "demande": "Demande (demande.csv)", "stocks": "Stocks (stocks.csv)", "reseau": "Réseau (reseau.csv)",
    "affectation": "Affectation (affectation.csv)", "priorites": "Priorités des produits",
    "couts": "Coûts d'acheminement",
}
COLONNES_TEXTE = {"village_id", "site_id", "produit_id", "site_principal", "site_secours"}


# =============================================================================== scénarios
def lister_scenarios() -> list[str]:
    """« base » puis les scénarios de scenarios/ qui concernent M6 (portée commune ou module_6)."""
    noms = ["base"]
    for f in sorted(SCENARIOS_DIR.glob("*.json")) if SCENARIOS_DIR.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        propre = "module_6" in d or "module_6" in (d.get("modules") or {})
        if f.stem != "base" and (d.get("portee", "commun") in ("commun", "module_6") or propre):
            noms.append(f.stem)
    return noms


def charger_scenario(nom: str) -> dict:
    chemin = SCENARIOS_DIR / f"{nom}.json"
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return {"nom": "base", "description": "Scénario de référence : données par défaut."}


def nom_fichier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def enregistrer_scenario(libelle: str, description: str, p: dict) -> str:
    """Écrit scenarios/m6_<nom>.json au format commun ; refuse d'écraser un scénario existant."""
    nom = nom_fichier(f"m6 {libelle}")
    fichier = SCENARIOS_DIR / f"{nom}.json"
    if not libelle.strip() or fichier.exists():
        raise FileExistsError(f"Le scénario « {nom} » existe déjà." if libelle.strip() else "Nom de scénario vide.")
    propres = {k: p[k] for k in ("facteur_stock", "gamma", "epsilon", "z_min", "limite_transport_kg")
               if p[k] != m6.PARAMS_DEFAUT[k]}
    contenu = {
        "nom": nom, "description": description or libelle, "portee": "module_6",
        "coefficients": {"demande": round(float(p["facteur_demande"]), 4), "cout_transport": 1.0,
                         "prix_denrees": 1.0, "budget": 1.0, "sites_fermes": list(p["sites_fermes"])},
        "modules": {"module_6": propres},
    }
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    fichier.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return nom


# =============================================================================== entrées
def lire_imports() -> dict:
    """Fichiers importés par l'utilisateur (clés m6_imp_<entree> de controles_import_csv)."""
    imports = {}
    for nom in m6.ENTREES:
        f = st.session_state.get(f"m6_imp_{nom}")
        if f is not None:
            f.seek(0)
            imports[nom] = pd.read_csv(f, dtype={c: str for c in COLONNES_TEXTE})
    return imports


def tracer(fig, cle: str, hauteur: int = 330) -> None:
    fig.update_layout(height=hauteur, legend_title_text="", margin=dict(t=10, b=10, l=10, r=10),
                      legend=dict(orientation="h", y=-0.22))
    st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key=cle)


def espace(px_: int = 14) -> None:
    st.markdown(f'<div style="height:{px_}px"></div>', unsafe_allow_html=True)


def modele_vs_base(df: pd.DataFrame, cle: str, x_titre: str, cle_graph: str, ligne: bool = False) -> None:
    long = df.melt(id_vars=cle, value_vars=["modele", "base"], var_name="solution", value_name="satisfaction")
    long["solution"] = long["solution"].map({"modele": "Modèle (équité)", "base": "Base proportionnelle"})
    couleurs = {"Modèle (équité)": C["bleu"], "Base proportionnelle": C["jaune"]}
    if ligne:
        fig = px.line(long, x=cle, y="satisfaction", color="solution", markers=True, color_discrete_map=couleurs,
                      labels={cle: x_titre, "satisfaction": "%"})
        fig.update_xaxes(dtick=1)
    else:
        fig = px.bar(long, x=cle, y="satisfaction", color="solution", barmode="group", color_discrete_map=couleurs,
                     labels={cle: x_titre, "satisfaction": "%"})
    fig.update_yaxes(range=[0, 105])
    tracer(fig, cle_graph)


# =============================================================================== page
def main() -> None:
    _, _, _, icone_mod, nom_mod, desc_mod = MODULES[NUM]
    scenarios = lister_scenarios()
    nom_sc_actif = st.session_state.get("m6_scen", "base")
    imports = lire_imports()
    deps = m6.diagnostic_entrees(PROJECT_ROOT, nom_sc_actif, remplacements=imports)
    pret = all(d["etat"] != "manquant" for d in deps)
    fictif = any(d["etat"] == "secours" for d in deps)
    erreur = None
    sites = []
    if pret:
        try:
            ctx = m6.charger_entrees(PROJECT_ROOT, nom_sc_actif, remplacements=imports)
            sites = sorted(ctx["reseau"]["site_id"].astype(str).unique())
        except (FileNotFoundError, ValueError) as exc:
            pret, erreur = False, str(exc)
    # demande déjà produite par M2 pour ce scénario : son coefficient de demande y est déjà inclus
    dep_dem = next(d for d in deps if d["nom"] == "demande")
    demande_du_scenario = nom_sc_actif != "base" and dep_dem["chemin"].startswith(f"outputs/{nom_sc_actif}/")

    def lire_params() -> dict:
        s = st.session_state
        k = f"m6_{s.get('m6_scen', 'base')}_"
        return {
            "facteur_stock": float(s.get(k + "stock", 1.0)),
            "facteur_demande": float(s.get(k + "demande", 1.0)),
            "sites_fermes": list(s.get(k + "fermes", [])),
            "gamma": float(s.get(k + "gamma", m6.PARAMS_DEFAUT["gamma"])),
            "epsilon": float(s.get(k + "epsilon", m6.PARAMS_DEFAUT["epsilon"])),
            "z_min": float(s.get(k + "zmin", 0.5)) if s.get(k + "zmin_on") else None,
            "limite_transport_kg": float(s.get(k + "lim", 10000.0)) if s.get(k + "lim_on") else None,
            "time_limit": int(s.get(k + "tl", 60)),
        }

    # ---------------------------------------------------------------- 1. Scénario et hypothèses
    def render_parametres() -> None:
        c_sc, c_desc = st.columns([1, 2], vertical_alignment="bottom")
        nom_sc = c_sc.selectbox("Scénario", scenarios, key="m6_scen",
                                format_func=lambda s: "Scénario de référence" if s == "base" else s)
        sc = charger_scenario(nom_sc)
        c_desc.caption(sc.get("description", ""))
        p = {**m6.PARAMS_DEFAUT, **m6.params_scenario(sc)}
        if demande_du_scenario:
            p["facteur_demande"] = 1.0
        k = f"m6_{nom_sc}_"   # clés liées au scénario : changer de scénario recharge ses valeurs

        a, b, c = st.columns(3, gap="medium")
        a.slider("Stock disponible (×)", 0.3, 1.5, float(p["facteur_stock"]), 0.05, key=k + "stock",
                 help="Coefficient sur le stock disponible (stock de début + entrées de M5).")
        a.slider("Demande (×)", 0.5, 1.5, float(p["facteur_demande"]), 0.05, key=k + "demande",
                 help="Coefficient sur la demande de M2."
                      + (" La demande de M2 de ce scénario inclut déjà son coefficient." if demande_du_scenario else ""))
        b.multiselect("Sites en panne", sites, default=[s for s in p["sites_fermes"] if s in sites],
                      key=k + "fermes", placeholder="Aucun",
                      help="Sites indisponibles sur toutes les périodes : leurs villages sont servis par le site de secours.")
        b.number_input("Temps max (s)", 5, 600, int(p["time_limit"]), 5, key=k + "tl")
        with c.expander("Options avancées", icon=":material/tune:"):
            st.number_input("γ (usage du stock)", min_value=0.0, value=float(p["gamma"]), format="%.4f",
                            key=k + "gamma")
            st.number_input("ε (coût d'acheminement)", min_value=0.0, value=float(p["epsilon"]), format="%.6f",
                            key=k + "epsilon")
            on = st.checkbox("Imposer une satisfaction minimale", value=p["z_min"] is not None, key=k + "zmin_on")
            st.slider("Satisfaction minimale", 0.0, 1.0, float(p["z_min"] or 0.5), 0.05, key=k + "zmin",
                      disabled=not on, help="Peut rendre le modèle infaisable si le stock ne suffit pas.")
            lim = st.checkbox("Limite de transport par site (M7)", value=p["limite_transport_kg"] is not None,
                              key=k + "lim_on")
            st.number_input("kg max par site et par période", min_value=0.0, step=500.0,
                            value=float(p["limite_transport_kg"] or 10000.0), key=k + "lim", disabled=not lim)

        with st.expander("Import de données (remplace les fichiers par défaut)", icon=":material/upload_file:"):
            st.caption("Fichiers CSV UTF-8. Ils remplacent les fichiers par défaut pour cette session uniquement.")
            controles_import_csv(m6.ENTREES, cle_prefixe="m6_imp", nb_colonnes=3)

    def render_actions_gauche() -> None:
        with st.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input("Nom du scénario", placeholder="ex. pénurie hivernale", key="m6_sc_nom")
            desc = st.text_area("Description", height=70, key="m6_sc_desc")
            if st.button("Enregistrer", type="primary", disabled=not libelle, key="m6_sc_ok"):
                try:
                    nom = enregistrer_scenario(libelle, desc, {**m6.PARAMS_DEFAUT, **lire_params()})
                    st.success(f"Scénario « {nom} » enregistré dans scenarios/.")
                except FileExistsError as exc:
                    st.error(str(exc))

    def on_resoudre() -> None:
        nom_sc = st.session_state.get("m6_scen", "base")
        try:
            entrees = m6.charger_entrees(PROJECT_ROOT, nom_sc, remplacements=imports)
            with st.spinner("Résolution des 12 programmes linéaires (un par mois)…"):
                res = m6.run(entrees, lire_params())
        except (FileNotFoundError, ValueError) as exc:
            st.session_state[CLE_RES] = {"scenario": nom_sc, "erreur": str(exc)}
            return
        fichier = None
        if res["resultats"]:
            dossier = m6.ecrire_sorties(res, PROJECT_ROOT, nom_sc)   # allocation.csv, lu par M7
            fichier = (dossier / "allocation.csv").relative_to(PROJECT_ROOT).as_posix()
        st.session_state[CLE_RES] = {"scenario": nom_sc, "res": res, "fichier": fichier}
        st.session_state.setdefault("historique", []).append({
            "heure": datetime.now().strftime("%H:%M:%S"), "module": "M6 Allocation", "scenario": nom_sc,
            "statut": res["status"], "objectif": res["meta"].get("objectif"),
            "temps_s": res["meta"].get("temps_resolution_s"),
        })

    # ---------------------------------------------------------------- 2. Résultats
    def render_resultats() -> None:
        etat = st.session_state.get(CLE_RES)
        if not etat:
            barre_kpi_unifiee([{"titre": t, "valeur": "—"} for t in
                               ("Satisfaction minimale", "Village le moins servi", "Satisfaction moyenne",
                                "Demande non servie", "Écart entre villages")])
            espace(12)
            with carte_contenu("res_vide_m6"):
                afficher_donnees_indisponibles("Cliquez sur « Résoudre » pour calculer l'allocation équitable.")
            return
        if "erreur" in etat:
            afficher_erreur(f"Entrées invalides : {etat['erreur']}")
            return

        res, nom_sc = etat["res"], etat["scenario"]
        meta = res["meta"]
        if res["status"] == "INFEASIBLE":
            afficher_erreur(
                f"Statut INFEASIBLE (scénario « {nom_sc} ») : aucune allocation ne respecte la satisfaction "
                "minimale demandée avec ce stock. Baissez la satisfaction minimale ou augmentez le stock.")
            return
        if not res["resultats"]:
            afficher_erreur(f"Statut {res['status']} : le solveur n'a pas produit de solution.")
            return
        afficher_succes(
            f"Statut {res['status']} en {meta['temps_resolution_s']} s · {meta['nb_periodes']} périodes · "
            f"{meta['nb_variables']} variables (scénario « {nom_sc} »)."
            + (f" {etat['fichier']} écrit." if etat.get("fichier") else ""))

        comp = res["resultats"]["comparaison_kpi"].set_index("kpi")
        desc = {k["nom"]: k["description"] for k in res["kpi"]}

        def carte(nom: str, titre: str, unite: str, bon_si_baisse: bool) -> dict:
            mod, base = comp.loc[nom, "modele"], comp.loc[nom, "base"]
            return {"titre": titre, "valeur": formater(mod, unite), "complement": f"base : {formater(base, unite)}",
                    "delta": ecart(mod, base, bon_si_baisse=bon_si_baisse), "aide": desc.get(nom)}

        barre_kpi_unifiee([
            carte("satisfaction_min", "Satisfaction minimale", "%", False),
            carte("satisfaction_min_village", "Village le moins servi", "%", False),
            carte("satisfaction_moyenne_ponderee", "Satisfaction moyenne", "%", False),
            carte("demande_non_servie_kg", "Demande non servie", "kg", True),
            carte("ecart_satisfaction_villages", "Écart entre villages", "pts", True),
            carte("cout_acheminement_dt", "Coût d'acheminement", "DT", True),
        ])
        st.caption("Le coût du modèle peut dépasser celui de la base : il utilise aussi les sites de secours "
                   "pour servir davantage de demande.")

        g = res["graphiques"]
        espace()
        g1, g2 = st.columns(2, gap="medium")
        with g1, carte_contenu("g_village_m6"):
            sous_titre("Satisfaction par village : modèle vs base", "home")
            modele_vs_base(g["satisfaction_par_village"]["data"], "village_id", "Village", "m6_village")
        with g2, carte_contenu("g_produit_m6"):
            sous_titre("Satisfaction par produit : modèle vs base", "inventory_2")
            modele_vs_base(g["satisfaction_par_produit"]["data"], "produit_id", "Produit", "m6_produit")

        espace()
        g3, g4 = st.columns(2, gap="medium")
        with g3, carte_contenu("g_periode_m6"):
            sous_titre("Satisfaction par mois", "show_chart")
            modele_vs_base(g["satisfaction_par_periode"]["data"], "periode", "Mois", "m6_periode", ligne=True)
        with g4, carte_contenu("g_flux_m6"):
            sous_titre("Quantités livrées de chaque site vers chaque village (kg)", "local_shipping")
            flux = g["flux_sites_villages"]["data"].pivot_table(
                index="site_id", columns="village_id", values="quantite_kg", aggfunc="sum", fill_value=0)
            if flux.empty:
                afficher_donnees_indisponibles("Aucune livraison.")
            else:
                tracer(px.imshow(flux, text_auto=".0f", aspect="auto",
                                 color_continuous_scale=[C["bleu_clair"], C["bleu"]],
                                 labels={"x": "Village", "y": "Site", "color": "kg"}), "m6_flux")

        espace()
        with carte_contenu("tab_m6"):
            sous_titre("Détail de l'allocation", "table_chart")
            r = res["resultats"]
            o1, o2, o3 = st.tabs(["Allocation (allocation.csv)", "Base proportionnelle", "Indicateurs"])
            with o1:
                alloc = r["allocation"]
                f1, f2, f3 = st.columns(3)
                fv = f1.multiselect("Villages", sorted(alloc["village_id"].unique()), key="m6_f_v", placeholder="Tous")
                fp = f2.multiselect("Produits", sorted(alloc["produit_id"].unique()), key="m6_f_p", placeholder="Tous")
                ft = f3.multiselect("Mois", sorted(alloc["periode"].unique()), key="m6_f_t", placeholder="Tous")
                vue = alloc
                if fv:
                    vue = vue[vue["village_id"].isin(fv)]
                if fp:
                    vue = vue[vue["produit_id"].isin(fp)]
                if ft:
                    vue = vue[vue["periode"].isin(ft)]
                afficher_tableau(vue)
            with o2:
                st.caption("Base : chaque site principal répartit son stock au prorata de la demande de ses villages.")
                afficher_tableau(r["allocation_base"])
            with o3:
                afficher_tableau(r["comparaison_kpi"])

        espace()
        with carte_contenu("export_m6"):
            sous_titre("Export des résultats", "download")
            zone_export(res["resultats"], res["kpi"], nom_fichier=f"m6_allocation_{nom_sc}")

    # ---------------------------------------------------------------- 3. Comparaison
    def sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not pret:
            return None
        lignes = []
        with st.spinner("Résolution des scénarios à comparer…"):
            for nom in [ref] + [a for a in autres if a != ref]:
                try:
                    ent = m6.charger_entrees(PROJECT_ROOT, nom, remplacements=imports)
                    out = m6.run(ent, m6.params_scenario(charger_scenario(nom)))
                except (FileNotFoundError, ValueError) as exc:
                    lignes.append({"scenario": nom, "statut": f"ERREUR : {exc}"})
                    continue
                kv = {x["nom"]: x["valeur"] for x in out["kpi"]}
                lignes.append({
                    "scenario": nom, "statut": out["status"],
                    "satisfaction_min_pct": kv.get("satisfaction_min"),
                    "village_moins_servi_pct": kv.get("satisfaction_min_village"),
                    "satisfaction_moyenne_pct": kv.get("satisfaction_moyenne_ponderee"),
                    "demande_non_servie_kg": kv.get("demande_non_servie_kg"),
                    "ecart_villages_pts": kv.get("ecart_satisfaction_villages"),
                    "cout_acheminement_dt": kv.get("cout_acheminement_dt"),
                    "temps_s": out["meta"]["temps_resolution_s"],
                })
        table = pd.DataFrame(lignes)
        return table.map(lambda v: v if isinstance(v, str) else ("—" if pd.isna(v) else formater(v)))

    # ---------------------------------------------------------------- statut de l'en-tête
    etat = st.session_state.get(CLE_RES)
    if etat and "res" in etat:
        statut, libelle = code_depuis_solveur(etat["res"]["status"]), etat["res"]["status"].capitalize()
    elif not pret:
        statut, libelle = "donnees_manquantes", "Données manquantes"
    elif fictif:
        statut, libelle = "donnees_fictives", "Prêt · données fictives"
    else:
        statut, libelle = "pret", "Prêt à optimiser"

    if not pret:
        message = erreur or "Une entrée obligatoire est manquante (voir ci-dessous)."
    elif fictif:
        message = ("Certaines sorties des modules amont (M1, M2, M5) n'existent pas encore : M6 utilise "
                   "les fichiers factices de data/module_6/factices/, signalés en orange.")
    else:
        message = "Toutes les entrées de M6 sont disponibles."

    rendre_page_module(
        NUM, nom_mod, desc_mod,
        icone_mod=icone_mod,
        integre=True,
        statut_code=statut,
        libelle_statut=libelle,
        message_etat=message,
        dependances=deps,
        libelles_dep=LIBELLES_DEP,
        producteurs_dep=m6.PRODUCTEURS,
        render_parametres=render_parametres,
        render_actions_gauche=render_actions_gauche,
        render_resultats=render_resultats,
        scenarios_comp=scenarios,
        sur_comparer=sur_comparer,
        peut_resoudre=pret,
        on_resoudre=on_resoudre,
    )


main()
