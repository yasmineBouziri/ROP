"""Page IHM du Module 4 — Achats (PLM).

Template commun du guide IHM (§4) : en-tête · 1. Scénario et hypothèses + Dépendances · Résoudre ·
2. Résultats (KPI, graphiques, tableaux, export) · 3. Comparaison des scénarios.
Aucune logique mathématique ici : la page appelle modules/module_4.py et affiche ce que run() renvoie.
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

from config.settings import PROJECT_ROOT, SCENARIOS_DIR
from modules import module_4 as m4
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

NUM = 4
MODULE = "module_4"
CLE_RES = "m4_resultat"
SANS_BARRE = {"displayModeBar": False}
LIBELLES_DEP = {
    "demande": "Demande (demande.csv)", "affectation": "Affectation (affectation.csv)",
    "menus": "Menus (menus.csv)", "produits": "Produits", "fournisseurs": "Fournisseurs",
    "prix": "Prix et paliers de remise", "capacites": "Capacités fournisseurs", "dons": "Dons en nature",
    "budget": "Budget mensuel",
}
PRODUCTEURS_DEP = {"demande": "M2 — Besoins", "affectation": "M1 — Réseau", "menus": "M3 — Menus",
                   "produits": "Données maîtres"}


# =============================================================================== scénarios
# Format commun (scenarios/*.json) : {"nom", "description", "portee": "commun" | "module_X",
#   "coefficients": {"demande", "cout_transport", "prix_denrees", "budget", "sites_fermes"},
#   "modules": {"module_X": {...}}}
COEFFICIENTS_NEUTRES = {"demande": 1.0, "cout_transport": 1.0, "prix_denrees": 1.0, "budget": 1.0, "sites_fermes": []}


def lister_scenarios() -> list[str]:
    """« base » puis les scénarios qui concernent ce module : portée commune ou propre au module,
    avec des coefficients communs ou une section modules.module_X."""
    noms = ["base"]
    for f in sorted(SCENARIOS_DIR.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if f.stem == "base" or d.get("portee", "commun") not in ("commun", MODULE):
            continue
        if "coefficients" in d or MODULE in d.get("modules", {}):
            noms.append(f.stem)
    return noms


def charger_scenario(nom: str) -> dict:
    chemin = SCENARIOS_DIR / f"{nom}.json"
    if not chemin.exists():
        return {"nom": "base", "description": "Scénario de référence : données par défaut.",
                "coefficients": dict(COEFFICIENTS_NEUTRES), "modules": {}}
    sc = json.loads(chemin.read_text(encoding="utf-8"))
    sc.setdefault("coefficients", {})
    sc.setdefault("modules", {})
    return sc


def enregistrer_scenario(libelle: str, description: str, coefficients: dict, propres: dict) -> str:
    """Écrit scenarios/<nom>.json au format commun ; refuse d'écraser un scénario existant."""
    nom = nom_fichier(libelle)
    fichier = SCENARIOS_DIR / f"{nom}.json"
    if not nom or fichier.exists():
        raise FileExistsError(f"Le scénario « {nom} » existe déjà." if nom else "Nom de scénario vide.")
    contenu = {"nom": nom, "description": description or libelle, "portee": MODULE,
               "coefficients": {**COEFFICIENTS_NEUTRES, **coefficients}, "modules": {MODULE: propres}}
    fichier.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return nom


def nom_fichier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


# =============================================================================== entrées
def lire_imports() -> dict:
    """Fichiers importés par l'utilisateur (clés m4_imp_<entree> de controles_import_csv)."""
    imports = {}
    for nom in m4.ENTREES:
        f = st.session_state.get(f"m4_imp_{nom}")
        if f is not None:
            f.seek(0)
            imports[nom] = pd.read_csv(f)
    return imports


def charger_dependances(scenario: str, imports: dict) -> tuple[dict | None, list[dict], str | None]:
    """État de chaque entrée : sortie réelle du module amont, fichier factice, import ou manquant."""
    deps = []
    for nom, spec in m4.ENTREES.items():
        reel = PROJECT_ROOT / spec["source"].format(scenario=scenario)
        factice = PROJECT_ROOT / spec["factice"] if "factice" in spec else None
        if nom in imports:
            manq = [c for c in spec["colonnes"] if c not in imports[nom].columns]
            deps.append({"nom": nom, "etat": "manquant" if manq else "ok",
                         "chemin": f"Colonnes manquantes : {manq}" if manq else "Fichier importé"})
        elif reel.exists():
            deps.append({"nom": nom, "etat": "ok", "chemin": str(reel.relative_to(PROJECT_ROOT))})
        elif factice is not None and factice.exists():
            deps.append({"nom": nom, "etat": "secours",
                         "chemin": f"Fichier fictif ({factice.name}) en attendant la sortie du module"})
        elif spec.get("facultatif"):
            deps.append({"nom": nom, "etat": "optionnel_absent", "chemin": "Facultatif"})
        else:
            deps.append({"nom": nom, "etat": "manquant",
                         "chemin": f"Attendu : {spec['source'].format(scenario=scenario)}"})
    try:
        return m4.charger_entrees(PROJECT_ROOT, scenario, remplacements=imports), deps, None
    except (FileNotFoundError, ValueError) as err:
        return None, deps, str(err)


# =============================================================================== page
def main() -> None:
    _, _, _, icone_mod, nom_mod, desc_mod = MODULES[NUM]
    scenarios = lister_scenarios()
    nom_sc_actif = st.session_state.get("m4_scen", "base")
    entrees, deps, erreur = charger_dependances(nom_sc_actif, lire_imports())
    pret = entrees is not None
    fictif = any(d["etat"] == "secours" for d in deps)
    demande_fictive = pret and m4.demande_fictive(entrees)
    noms_f = entrees["fournisseurs"].set_index("fournisseur_id")["nom"].to_dict() if pret else {}

    def lire_params() -> dict:
        """Paramètres de run() à partir des contrôles de la section 1."""
        s = st.session_state
        k = f"m4_{s.get('m4_scen', 'base')}_"
        return {
            "prix_denrees": 1 + s.get(k + "prix", 0) / 100,
            "budget": 1 + s.get(k + "budget", 0) / 100,
            "coef_demande": 1 + s.get(k + "demande", 0) / 100 if demande_fictive else 1.0,
            "coef_dons": 1 + s.get(k + "dons", 0) / 100,
            "fournisseurs_exclus": list(s.get(k + "exclus", [])),
            "time_limit": int(s.get(k + "tl", 60)),
        }

    # ---------------------------------------------------------------- 1. Scénario et hypothèses
    def render_parametres() -> None:
        c_sc, c_desc = st.columns([1, 2], vertical_alignment="bottom")
        nom_sc = c_sc.selectbox(
            "Scénario", scenarios, key="m4_scen",
            format_func=lambda s: "Scénario de référence" if s == "base" else s)
        sc = charger_scenario(nom_sc)
        c_desc.caption(sc.get("description", ""))
        p = m4.params_scenario(sc, demande_fictive)
        k = f"m4_{nom_sc}_"   # clés liées au scénario : changer de scénario recharge ses valeurs
        pct = lambda v: int(round(100 * (v - 1)))  # noqa: E731

        a, b, c = st.columns(3, gap="medium")
        a.slider("Prix des denrées (%)", -30, 50, pct(p["prix_denrees"]), 5, key=k + "prix",
                 help="Variation de tous les prix alimentaires des fournisseurs.")
        a.slider("Budget mensuel (%)", -50, 50, pct(p["budget"] * p.get("coef_budget", 1.0)), 5, key=k + "budget",
                 help="Variation du budget d'achat de chaque mois (contrainte C4).")
        b.slider("Demande (%)", -30, 50, pct(p.get("coef_demande", 1.0)), 5, key=k + "demande",
                 disabled=not demande_fictive,
                 help="Sert seulement tant que la demande est fictive : la demande de M2 inclut déjà le scénario.")
        b.slider("Dons en nature (%)", -100, 200, pct(p.get("coef_dons", 1.0)), 10, key=k + "dons")
        c.multiselect(
            "Fournisseurs indisponibles", list(noms_f),
            default=[f for f in p.get("fournisseurs_exclus", []) if f in noms_f], key=k + "exclus", placeholder="Aucun",
            format_func=lambda f: f"{f} {noms_f.get(f, '')}")
        c.number_input("Limite de temps solveur (s)", 5, 600, 60, 5, key=k + "tl")

        with st.expander("Import de données (remplace les fichiers par défaut)", icon=":material/upload_file:"):
            st.caption("Fichiers CSV UTF-8. Ils remplacent les fichiers par défaut pour cette session uniquement.")
            controles_import_csv(m4.ENTREES, cle_prefixe="m4_imp", nb_colonnes=3)

    def render_actions_gauche() -> None:
        with st.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input("Nom du scénario", placeholder="ex. budget serré", key="m4_sc_nom")
            desc = st.text_area("Description", height=70, key="m4_sc_desc")
            if st.button("Enregistrer", type="primary", disabled=not libelle, key="m4_sc_ok"):
                p = lire_params()
                coefficients = {"prix_denrees": round(p["prix_denrees"], 4), "budget": round(p["budget"], 4),
                                "demande": round(p["coef_demande"], 4)}
                propres = {"coef_dons": round(p["coef_dons"], 4)} if p["coef_dons"] != 1.0 else {}
                if p["fournisseurs_exclus"]:
                    propres["fournisseurs_exclus"] = p["fournisseurs_exclus"]
                try:
                    nom = enregistrer_scenario(f"m4 {libelle}", desc, coefficients, propres)
                    st.success(f"Scénario « {nom} » enregistré dans scenarios/.")
                except FileExistsError as err:
                    st.error(str(err))

    def on_resoudre() -> None:
        nom_sc = st.session_state.get("m4_scen", "base")
        with st.spinner("Résolution du programme linéaire mixte (Branch & Bound)…"):
            res = m4.run(entrees, lire_params())
        if res["resultats"]:
            m4.sauvegarder_sorties(res, PROJECT_ROOT, nom_sc)   # achats.csv, lu par M5
        st.session_state[CLE_RES] = {"scenario": nom_sc, "res": res}
        st.session_state.setdefault("historique", []).append({
            "heure": datetime.now().strftime("%H:%M:%S"), "module": "M4 Achats", "scenario": nom_sc,
            "statut": res["status"], "objectif": res["meta"].get("objectif"),
            "temps_s": res["meta"].get("temps_resolution_s"),
        })

    # ---------------------------------------------------------------- 2. Résultats
    def render_resultats() -> None:
        etat = st.session_state.get(CLE_RES)
        if not etat:
            barre_kpi_unifiee([{"titre": t, "valeur": "—"} for t in
                               ("Coût des achats", "Économie vs base", "Remises obtenues", "Budget utilisé")])
            st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
            with carte_contenu("res_vide_m4"):
                afficher_donnees_indisponibles("Cliquez sur « Résoudre » pour calculer le plan d'achat optimal.")
            return

        res, nom_sc = etat["res"], etat["scenario"]
        meta = res["meta"]
        if not res["resultats"]:
            afficher_erreur(
                f"Statut {res['status']} (scénario « {nom_sc} ») : {meta.get('message', '')} "
                "Les contraintes en conflit sont listées ci-dessous (IIS de Gurobi).",
                details=meta.get("diagnostic") or None)
            return
        afficher_succes(f"Statut {res['status']} en {meta['temps_resolution_s']} s · {meta['nb_variables']} variables "
                        f"dont {meta['nb_binaires']} binaires (scénario « {nom_sc} »). "
                        f"achats.csv écrit dans outputs/{nom_sc}/module_4/.")
        afficher_avertissements(meta.get("avertissements"))

        k = {x["nom"]: x for x in res["kpi"]}
        cout, base = k["cout_total_achats"]["valeur"], k["cout_base"]["valeur"]
        barre_kpi_unifiee([
            {"titre": "Coût des achats", "valeur": formater(cout, "DT"),
             "complement": f"base : {formater(base, 'DT')}", "delta": ecart(cout, base),
             "aide": k["cout_total_achats"]["description"]},
            {"titre": "Remises obtenues", "valeur": formater(k["remises_obtenues"]["valeur"], "DT"),
             "aide": k["remises_obtenues"]["description"]},
            {"titre": "Budget utilisé", "valeur": formater(k["budget_utilise"]["valeur"], "%"),
             "complement": f"base hors budget : {k['mois_base_hors_budget']['valeur']} mois",
             "aide": k["budget_utilise"]["description"]},
            {"titre": "Fournisseurs actifs", "valeur": formater(k["nb_fournisseurs_actifs"]["valeur"]),
             "complement": f"dons : {formater(k['part_dons']['valeur'], '%')} de la demande"},
        ])

        g = res["graphiques"]

        def tracer(fig, cle: str, hauteur: int = 340) -> None:
            fig.update_layout(height=hauteur, legend_title_text="", margin=dict(t=10, b=10, l=10, r=10))
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key=cle)

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        g1, g2 = st.columns(2, gap="medium")
        with g1, carte_contenu("g_budget_m4"):
            sous_titre("Budget et dépense par mois", "account_balance_wallet")
            bs = g["budget_vs_depense"]["data"]
            fig = go.Figure()
            fig.add_bar(x=bs["periode"], y=bs["depense_dt"], name="Dépense optimisée", marker_color=C["bleu"])
            fig.add_scatter(x=bs["periode"], y=bs["depense_base_dt"], name="Solution de base", mode="lines+markers",
                            line=dict(color=C["jaune"], width=3))
            fig.add_scatter(x=bs["periode"], y=bs["budget_dt"], name="Budget", mode="lines",
                            line=dict(color=C["rouge"], dash="dash"))
            fig.update_xaxes(title="Mois", dtick=1)
            fig.update_yaxes(title="DT")
            fig.update_layout(legend=dict(orientation="h", y=-0.25))
            tracer(fig, "m4_budget")
        with g2, carte_contenu("g_rep_m4"):
            sous_titre("Part de chaque fournisseur dans les achats", "pie_chart")
            tracer(px.pie(g["repartition_fournisseurs"]["data"], names="nom", values="cout_dt", hole=0.4),
                   "m4_rep")

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        g3, g4 = st.columns(2, gap="medium")
        with g3, carte_contenu("g_mois_m4"):
            sous_titre("Dépense mensuelle par fournisseur", "bar_chart")
            dm = g["depense_mensuelle"]["data"].assign(fournisseur=lambda d: d["fournisseur_id"].map(noms_f))
            tracer(px.bar(dm, x="periode", y="cout_dt", color="fournisseur",
                          labels={"periode": "Mois", "cout_dt": "DT"}), "m4_mois")
        with g4, carte_contenu("g_cov_m4"):
            sous_titre("Demande couverte : dons + achats (kg sur l'horizon)", "inventory")
            cv = g["couverture"]["data"].melt(id_vars="produit_id", value_vars=["dons_kg", "achats_kg"],
                                             var_name="source", value_name="kg")
            cv["source"] = cv["source"].map({"dons_kg": "Dons", "achats_kg": "Achats"})
            tracer(px.bar(cv, x="produit_id", y="kg", color="source",
                          color_discrete_map={"Dons": C["vert"], "Achats": C["bleu"]},
                          labels={"produit_id": "Produit", "kg": "kg"}), "m4_cov")

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("tab_m4"):
            sous_titre("Détail du plan d'achat", "table_chart")
            r = res["resultats"]
            o1, o2, o3 = st.tabs(["Achats (achats.csv)", "Commandes par fournisseur et par mois", "Suivi du budget"])
            with o1:
                afficher_tableau(r["achats"])
            with o2:
                afficher_tableau(r["commandes"])
            with o3:
                afficher_tableau(r["budget_suivi"])

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("export_m4"):
            sous_titre("Export des résultats", "download")
            zone_export(res["resultats"], res["kpi"], nom_fichier=f"m4_achats_{nom_sc}")

    # ---------------------------------------------------------------- 3. Comparaison
    def sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not pret:
            return None
        lignes = []
        with st.spinner("Résolution des scénarios à comparer…"):
            for nom in [ref] + [a for a in autres if a != ref]:
                try:
                    ent = m4.charger_entrees(PROJECT_ROOT, nom)
                except (FileNotFoundError, ValueError):
                    ent = entrees
                out = m4.run(ent, m4.params_scenario(charger_scenario(nom), m4.demande_fictive(ent)))
                kv = {x["nom"]: x["valeur"] for x in out["kpi"]}
                lignes.append({
                    "scenario": nom, "statut": out["status"],
                    "cout_achats_dt": kv.get("cout_total_achats"),
                    "economie_vs_base_pct": kv.get("economie_vs_base"),
                    "remises_dt": kv.get("remises_obtenues"),
                    "budget_utilise_pct": kv.get("budget_utilise"),
                    "fournisseurs_actifs": kv.get("nb_fournisseurs_actifs"),
                })
        # valeurs formatées comme les cartes KPI (virgule décimale, « — » si infaisable)
        return pd.DataFrame(lignes).map(lambda v: v if isinstance(v, str) else ("—" if pd.isna(v) else formater(v)))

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
        message = ("Certaines sorties des modules amont (M1, M2, M3) n'existent pas encore : "
                   "M4 utilise des fichiers fictifs, signalés en orange ci-dessous.")
    else:
        message = "Toutes les entrées de M4 sont disponibles."

    rendre_page_module(
        NUM, nom_mod, desc_mod,
        icone_mod=icone_mod,
        integre=True,
        statut_code=statut,
        libelle_statut=libelle,
        message_etat=message,
        dependances=deps,
        libelles_dep=LIBELLES_DEP,
        producteurs_dep=PRODUCTEURS_DEP,
        render_parametres=render_parametres,
        render_actions_gauche=render_actions_gauche,
        render_resultats=render_resultats,
        scenarios_comp=scenarios,
        sur_comparer=sur_comparer,
        peut_resoudre=pret,
        on_resoudre=on_resoudre,
    )


main()
