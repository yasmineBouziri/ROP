"""Page IHM du Module 3 — Menus et nutrition (PL).

Template commun du guide IHM (§4) : en-tête · 1. Scénario et hypothèses + Dépendances · Résoudre ·
2. Résultats (KPI, graphiques, tableau, export) · 3. Comparaison des scénarios.
Aucune logique mathématique ici : la page appelle modules/module_3.py et affiche ce que run() renvoie.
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
from modules import module_3 as m3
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

NUM = 3
MODULE = "module_3"
CLE_RES = "m3_resultat"
SANS_BARRE = {"displayModeBar": False}
ORDRE_TRANCHES = {"tranche_age": ["0-3", "4-6", "7-12", "13-17"]}
NOMS_NUT = {"kcal": "Énergie", "prot": "Protéines", "lip": "Lipides", "fibres": "Fibres",
            "ca": "Calcium", "fe": "Fer", "vitc": "Vitamine C"}
FRAIS = ["P07", "P08"]   # légumes, fruits (produits.csv)
LIBELLES_DEP = {
    "produits": "Produits", "denrees": "Denrées et nutriments", "normes": "Normes nutritionnelles",
    "limites_denrees": "Portions maximales", "saisonnalite": "Prix saisonniers",
    "menu_actuel": "Menu actuel",
}
PRODUCTEURS_DEP = {"produits": "Données maîtres"}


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
    """Fichiers importés par l'utilisateur (clés m3_imp_<entree> de controles_import_csv)."""
    imports = {}
    for nom in m3.ENTREES:
        f = st.session_state.get(f"m3_imp_{nom}")
        if f is not None:
            f.seek(0)
            imports[nom] = pd.read_csv(f)
    return imports


def charger_dependances(imports: dict) -> tuple[dict | None, list[dict], str | None]:
    """Vérifie chaque entrée déclarée et renvoie (entrees, dependances, erreur)."""
    deps = []
    for nom, spec in m3.ENTREES.items():
        chemin = PROJECT_ROOT / spec["source"]
        if nom in imports:
            manq = [c for c in spec["colonnes"] if c not in imports[nom].columns]
            deps.append({"nom": nom, "etat": "manquant" if manq else "ok",
                         "chemin": f"Colonnes manquantes : {manq}" if manq else "Fichier importé"})
        elif chemin.exists():
            deps.append({"nom": nom, "etat": "ok", "chemin": spec["source"]})
        else:
            deps.append({"nom": nom, "etat": "manquant", "chemin": f"Attendu : {spec['source']}"})
    try:
        return m3.charger_entrees(PROJECT_ROOT, remplacements=imports), deps, None
    except (FileNotFoundError, ValueError) as err:
        return None, deps, str(err)


# =============================================================================== page
def main() -> None:
    _, _, _, icone_mod, nom_mod, desc_mod = MODULES[NUM]
    scenarios = lister_scenarios()
    entrees, deps, erreur = charger_dependances(lire_imports())
    pret = entrees is not None
    noms_produits = entrees["produits"].set_index("produit_id")["nom"].to_dict() if pret else {}

    def lire_params() -> dict:
        """Paramètres de run() à partir des contrôles de la section 1."""
        s = st.session_state
        k = f"m3_{s.get('m3_scen', 'base')}_"
        normes = {"prot": s.get(k + "prot", 0), "fe": s.get(k + "fe", 0), "ca": s.get(k + "ca", 0)}
        frais = s.get(k + "frais", 0)
        return {
            "prix_denrees": 1 + s.get(k + "prix", 0) / 100,
            "coef_prix_produits": {d: 1 + frais / 100 for d in FRAIS} if frais else {},
            "coef_normes": {n: 1 + v / 100 for n, v in normes.items() if v},
            "denrees_exclues": list(s.get(k + "exclues", [])),
            "time_limit": int(s.get(k + "tl", 60)),
        }

    # ---------------------------------------------------------------- 1. Scénario et hypothèses
    def render_parametres() -> None:
        c_sc, c_desc = st.columns([1, 2], vertical_alignment="bottom")
        nom_sc = c_sc.selectbox(
            "Scénario", scenarios, key="m3_scen",
            format_func=lambda s: "Scénario de référence" if s == "base" else s)
        sc = charger_scenario(nom_sc)
        c_desc.caption(sc.get("description", ""))
        p = m3.params_scenario(sc)
        k = f"m3_{nom_sc}_"   # clés liées au scénario : changer de scénario recharge ses valeurs
        pct = lambda v: int(round(100 * (v - 1)))  # noqa: E731

        a, b, c = st.columns(3, gap="medium")
        a.slider("Prix des denrées (%)", -30, 50, pct(p.get("prix_denrees", 1.0)), 5, key=k + "prix",
                 help="Variation de tous les prix d'achat par rapport aux prix de référence.")
        a.slider("Prix légumes et fruits (%)", -30, 80,
                 pct(p.get("coef_prix_produits", {}).get("P07", 1.0)), 5, key=k + "frais",
                 help="Hausse ciblée, par exemple en cas de sécheresse.")
        cn = p.get("coef_normes", {})
        b.slider("Norme protéines (%)", -20, 40, pct(cn.get("prot", 1.0)), 5, key=k + "prot",
                 help="Variation du minimum recommandé.")
        b.slider("Norme fer (%)", -20, 40, pct(cn.get("fe", 1.0)), 5, key=k + "fe")
        c.slider("Norme calcium (%)", -20, 120, pct(cn.get("ca", 1.0)), 5, key=k + "ca",
                 help="Au-delà d'environ +70 %, aucun menu ne peut respecter la norme (cas infaisable).")
        c.number_input("Limite de temps solveur (s)", 5, 600, 60, 5, key=k + "tl")
        st.multiselect(
            "Denrées indisponibles (rupture)", list(noms_produits) if pret else [],
            default=[d for d in p.get("denrees_exclues", []) if d in noms_produits], key=k + "exclues", placeholder="Aucune",
            format_func=lambda d: f"{d} {noms_produits.get(d, '')}")

        with st.expander("Import de données (remplace les fichiers par défaut)", icon=":material/upload_file:"):
            st.caption("Fichiers CSV UTF-8. Ils remplacent les fichiers par défaut pour cette session uniquement.")
            controles_import_csv(m3.ENTREES, cle_prefixe="m3_imp", nb_colonnes=3)

    def render_actions_gauche() -> None:
        with st.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input("Nom du scénario", placeholder="ex. sécheresse forte", key="m3_sc_nom")
            desc = st.text_area("Description", height=70, key="m3_sc_desc")
            if st.button("Enregistrer", type="primary", disabled=not libelle, key="m3_sc_ok"):
                p = lire_params()
                propres = {cle: p[cle] for cle in ("coef_prix_produits", "coef_normes", "denrees_exclues") if p[cle]}
                try:
                    nom = enregistrer_scenario(f"m3 {libelle}", desc, {"prix_denrees": round(p["prix_denrees"], 4)},
                                               propres)
                    st.success(f"Scénario « {nom} » enregistré dans scenarios/.")
                except FileExistsError as err:
                    st.error(str(err))

    def on_resoudre() -> None:
        nom_sc = st.session_state.get("m3_scen", "base")
        with st.spinner("Résolution du programme linéaire…"):
            res = m3.run(entrees, lire_params())
        if res["status"] == "OPTIMAL":
            m3.sauvegarder_sorties(res, PROJECT_ROOT, nom_sc)   # menus.csv, lu par M2 et M4
        st.session_state[CLE_RES] = {"scenario": nom_sc, "res": res}
        st.session_state.setdefault("historique", []).append({
            "heure": datetime.now().strftime("%H:%M:%S"), "module": "M3 Menus", "scenario": nom_sc,
            "statut": res["status"], "objectif": res["meta"].get("objectif"),
            "temps_s": res["meta"].get("temps_resolution_s"),
        })

    # ---------------------------------------------------------------- 2. Résultats
    def render_resultats() -> None:
        etat = st.session_state.get(CLE_RES)
        if not etat:
            barre_kpi_unifiee([{"titre": t, "valeur": "—"} for t in
                               ("Coût / enfant / jour", "Coût annuel / enfant", "Normes respectées",
                                "Denrées utilisées")])
            st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
            with carte_contenu("res_vide_m3"):
                afficher_donnees_indisponibles("Cliquez sur « Résoudre » pour calculer le menu optimal.")
            return

        res, nom_sc = etat["res"], etat["scenario"]
        meta = res["meta"]
        if res["status"] != "OPTIMAL":
            afficher_erreur(
                f"Statut {res['status']} (scénario « {nom_sc} ») : {meta.get('message', '')} "
                "Les contraintes en conflit sont listées ci-dessous (IIS de Gurobi).",
                details=meta.get("diagnostic") or None)
            return
        afficher_succes(f"Solution optimale en {meta['temps_resolution_s']} s · {meta['nb_variables']} variables "
                        f"(scénario « {nom_sc} »). menus.csv écrit dans outputs/{nom_sc}/module_3/.")

        k = {x["nom"]: x for x in res["kpi"]}
        cout, base = k["cout_moyen_enfant_jour"]["valeur"], k["cout_base_enfant_jour"]["valeur"]
        barre_kpi_unifiee([
            {"titre": "Coût / enfant / jour", "valeur": formater(cout, "DT"),
             "complement": f"menu actuel : {formater(base, 'DT')}", "delta": ecart(cout, base),
             "aide": k["cout_moyen_enfant_jour"]["description"]},
            {"titre": "Coût annuel / enfant", "valeur": formater(k["cout_annuel_par_enfant"]["valeur"], "DT")},
            {"titre": "Normes respectées",
             "valeur": f"{k['normes_respectees']['valeur']} {k['normes_respectees']['unite']}",
             "complement": f"menu actuel : {k['normes_non_respectees_base']['valeur']} non respectées"},
            {"titre": "Denrées utilisées", "valeur": formater(k["nb_denrees_utilisees"]["valeur"])},
        ])

        g = res["graphiques"]
        couleurs_menu = {"optimisé": C["bleu"], "actuel": C["jaune"]}

        def tracer(fig, cle: str, hauteur: int = 340) -> None:
            fig.update_layout(height=hauteur, legend_title_text="", margin=dict(t=10, b=10, l=10, r=10))
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key=cle)

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        g1, g2 = st.columns(2, gap="medium")
        with g1, carte_contenu("g_cout_m3"):
            sous_titre("Coût par tranche d'âge : optimisé vs actuel", "payments")
            tracer(px.bar(g["cout_par_tranche"]["data"], x="tranche_age", y="cout_dt_jour", color="menu",
                          barmode="group", text_auto=".2f", category_orders=ORDRE_TRANCHES, color_discrete_map=couleurs_menu,
                          labels={"tranche_age": "Tranche d'âge", "cout_dt_jour": "DT / enfant / jour"}),
                   "m3_cout")
        with g2, carte_contenu("g_compo_m3"):
            sous_titre("Composition du menu (kg / enfant / jour)", "restaurant")
            tracer(px.bar(g["composition_menu"]["data"], x="tranche_age", y="kg_par_enfant_jour", color="groupe", category_orders=ORDRE_TRANCHES,
                          labels={"tranche_age": "Tranche d'âge", "kg_par_enfant_jour": "kg / enfant / jour"}),
                   "m3_compo")

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("g_cov_m3"):
            sous_titre("Couverture des normes (100 % = minimum recommandé)", "health_and_safety")
            cov = g["couverture_nutriments"]["data"].dropna(subset=["couverture_pct"]).copy()
            cov["nutriment"] = cov["nutriment"].map(NOMS_NUT)
            cov = cov.melt(id_vars=["tranche_age", "nutriment"], value_vars=["couverture_pct", "couverture_base_pct"],
                           var_name="menu", value_name="pct")
            cov["menu"] = cov["menu"].map({"couverture_pct": "optimisé", "couverture_base_pct": "actuel"})
            fig = px.bar(cov, x="nutriment", y="pct", color="menu", barmode="group", facet_col="tranche_age",
                         category_orders=ORDRE_TRANCHES, color_discrete_map=couleurs_menu, labels={"pct": "% du minimum", "nutriment": ""})
            fig.for_each_annotation(lambda a: a.update(text=a.text.replace("tranche_age=", "")))
            fig.add_hline(y=100, line_dash="dash", line_color=C["rouge"])
            tracer(fig, "m3_cov", 360)

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        g3, g4 = st.columns(2, gap="medium")
        with g3, carte_contenu("g_mois_m3"):
            sous_titre("Coût selon le mois (prix saisonniers)", "calendar_month")
            tracer(px.line(g["cout_mensuel"]["data"], x="periode", y="cout_opt_dt_jour", color="tranche_age",
                           markers=True, labels={"periode": "Mois", "cout_opt_dt_jour": "DT / enfant / jour"}),
                   "m3_mois")
        with g4, carte_contenu("g_dual_m3"):
            sous_titre("Prix marginal des nutriments limitants (variables duales)", "functions")
            pmg = g["prix_marginaux"]["data"]
            pmg = pmg[pmg["prix_marginal_dt"] > 0].assign(nutriment=lambda d: d["nutriment"].map(NOMS_NUT))
            if pmg.empty:
                afficher_donnees_indisponibles("Aucune norme minimale ne coûte : toutes sont largement couvertes.")
            else:
                tracer(px.bar(pmg, x="nutriment", y="prix_marginal_dt", color="tranche_age", barmode="group",
                              labels={"prix_marginal_dt": "DT par unité en plus", "nutriment": ""}), "m3_dual")
                st.caption("Un prix marginal > 0 signale une norme qui « coûte » : relever ce minimum d'une unité "
                           "augmente le coût du menu de ce montant.")

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("tab_m3"):
            sous_titre("Menu moyen retenu (kg par enfant et par jour)", "table_chart")
            menu = res["resultats"]["menus"].assign(denree=lambda d: d["produit_id"].map(noms_produits))
            afficher_tableau(menu.pivot_table(index=["produit_id", "denree"], columns="tranche_age",
                                              values="kg_par_enfant_jour", fill_value=0).round(3).reset_index())

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("export_m3"):
            sous_titre("Export des résultats", "download")
            zone_export(res["resultats"], res["kpi"], nom_fichier=f"m3_menus_{nom_sc}")

    # ---------------------------------------------------------------- 3. Comparaison
    def sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not pret:
            return None
        lignes = []
        with st.spinner("Résolution des scénarios à comparer…"):
            for nom in [ref] + [a for a in autres if a != ref]:
                out = m3.run(entrees, m3.params_scenario(charger_scenario(nom)))
                kv = {x["nom"]: x["valeur"] for x in out["kpi"]}
                lignes.append({
                    "scenario": nom, "statut": out["status"],
                    "cout_dt_enfant_jour": kv.get("cout_moyen_enfant_jour"),
                    "economie_vs_menu_actuel_pct": kv.get("economie_vs_base"),
                    "cout_annuel_enfant_dt": kv.get("cout_annuel_par_enfant"),
                    "normes_respectees": kv.get("normes_respectees"),
                    "denrees_utilisees": kv.get("nb_denrees_utilisees"),
                })
        # valeurs formatées comme les cartes KPI (virgule décimale, « — » si infaisable)
        return pd.DataFrame(lignes).map(lambda v: v if isinstance(v, str) else ("—" if pd.isna(v) else formater(v)))

    # ---------------------------------------------------------------- statut de l'en-tête
    etat = st.session_state.get(CLE_RES)
    if etat:
        statut, libelle = code_depuis_solveur(etat["res"]["status"]), etat["res"]["status"].capitalize()
    else:
        statut, libelle = ("pret", "Prêt à optimiser") if pret else ("donnees_manquantes", "Données manquantes")

    rendre_page_module(
        NUM, nom_mod, desc_mod,
        icone_mod=icone_mod,
        integre=True,
        statut_code=statut,
        libelle_statut=libelle,
        message_etat=("Toutes les entrées de M3 sont disponibles. M3 n'attend aucun autre module ; "
                      "sa sortie menus.csv est lue par M2 et M4.") if pret else erreur,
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
