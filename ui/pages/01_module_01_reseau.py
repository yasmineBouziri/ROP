"""Page IHM du module M1 — Réseau logistique (socle commun main, Guide IHM §4).

Blocs : panneau de navigation gauche + en-tête · 1. Scénario et hypothèses ·
Dépendances · Résoudre · 2. Résultats (KPI, carte, graphiques, tableaux, export) ·
3. Comparaison des scénarios. Aucune logique mathématique ici : la page appelle
modules/module_1.py et n'affiche que ce que run() renvoie.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import MASTER_FILES
from core.io import charger_entrees, etat_entrees, sauvegarder_sorties
from core.scenarios import (
    charger_scenario,
    enregistrer_scenario,
    lister_scenarios,
    params_module,
)
from modules import module_1 as m1
from ui.components.badge_statut import code_depuis_solveur
from ui.components.bloc_section import carte_contenu, sous_titre
from ui.components.carte_kpi import barre_kpi_unifiee, ecart, formater, liste_kpi
from ui.components.graphiques import afficher_graphique, carte_reseau
from ui.components.messages import (
    afficher_avertissement,
    afficher_donnees_indisponibles,
    afficher_erreur,
    afficher_succes,
)
from ui.components.navigation_principale import MODULES
from ui.components.page_module import rendre_page_module
from ui.components.tableaux import afficher_tableau
from ui.components.zone_export import zone_export
from ui.theme import C, icone

NUM = 1
_, _, _, ICONE, NOM, DESCRIPTION = MODULES[NUM]
CLE_RES, CLE_COMP = "m1_resultat", "m1_comparaison"
CLE_SCEN = "m1_scen_actif"
CLE_PARAMS = "_m1_params_courants"
SANS_BARRE = {"displayModeBar": False}

# Producteur de chaque entrée, pour le bloc Dépendances
PRODUCTEURS = {"demande": "M2 — Besoins", "couts_m7": "M7 — Tournées"}
LIBELLES_ENTREES = {
    "sites": "Sites candidats",
    "villages": "Villages",
    "produits": "Produits",
    "periodes": "Périodes",
    "distances": "Distances",
    "niveaux": "Niveaux de capacité",
    "investissements": "Coûts d'ouverture",
    "indisponibilites": "Indisponibilités",
    "demande": "Demande (demande.csv)",
    "couts_m7": "Coûts de transport (couts_transport.csv)",
}


def _imports_actifs() -> dict:
    """Fichiers CSV importés en session pour chaque entrée de M1."""
    return {nom: st.session_state.get(f"m1_import_{nom}") for nom in m1.ENTREES}


def _etats_dependances(etats_bruts: list[dict], imports: dict) -> list[dict]:
    """Adapte l'état des dépendances lorsque l'utilisateur importe un CSV."""
    lignes = []
    for e in etats_bruts:
        copie = dict(e)
        if imports.get(e["nom"]):
            copie["etat"] = "ok"
            copie["chemin"] = "importé depuis l'IHM"
        lignes.append(copie)
    return lignes


def _style_comparaison(df: pd.DataFrame, ref_nom: str | None):
    def surligner_ref(row):
        if ref_nom and str(row.get("scenario", "")) == str(ref_nom):
            return [f"background-color: {C['ref_surligne']}; font-weight: 700;"] * len(row)
        return [""] * len(row)

    return df.style.apply(surligner_ref, axis=1).format(na_rep="—")


def main() -> None:
    defaut = m1.params_defaut()
    scenarios = lister_scenarios(NUM) or ["base1"]
    sites_ids = (
        list(pd.read_csv(MASTER_FILES["sites"])["site_id"])
        if MASTER_FILES["sites"].exists()
        else []
    )

    idx_base = scenarios.index("base1") if "base1" in scenarios else 0
    if st.session_state.get(CLE_SCEN) not in scenarios:
        st.session_state[CLE_SCEN] = scenarios[idx_base]
    nom_sc = st.session_state[CLE_SCEN]

    imports = _imports_actifs()
    etats_bruts = etat_entrees(m1.ENTREES, nom_sc)
    manquants = [e for e in etats_bruts if e["etat"] == "manquant" and not imports.get(e["nom"])]
    fictifs = [e for e in etats_bruts if e["etat"] == "secours" and not imports.get(e["nom"])]
    dependances_aff = _etats_dependances(etats_bruts, imports)

    if manquants:
        etat_code = "donnees_manquantes"
        message_etat = "Importez ou générez les fichiers manquants."
    elif fictifs:
        etat_code = "donnees_fictives"
        message_etat = "Certaines entrées sont des données fictives en attendant leur module producteur."
    else:
        etat_code = "pret"
        message_etat = "Toutes les données sont disponibles."

    # ---------------------------------------------------------------- 1. Paramètres
    def render_parametres() -> None:
        c_sc, c_desc = st.columns([1, 2], vertical_alignment="bottom")
        sc_choisi = c_sc.selectbox(
            "Scénario",
            scenarios,
            format_func=lambda s: "Scénario de référence" if s == "base1" else s,
            key=CLE_SCEN,
        )
        sc = charger_scenario(sc_choisi)
        c_desc.caption(sc.get("description", ""))
        p = {**defaut, **params_module(sc, NUM)}
        k = f"m1_{sc_choisi}_"  # clés liées au scénario : changer de scénario recharge ses valeurs

        a, b, c, d = st.columns(4)
        params = {
            "budget_investissement_dt": a.number_input(
                "Budget d'investissement (DT)",
                0,
                2_000_000,
                int(p["budget_investissement_dt"]),
                10_000,
                key=k + "budget_dt",
                help="Montant maximal décaissé pour ouvrir ou agrandir des dépôts.",
            ),
            "cout_km_dt": b.number_input(
                "Coût du km (DT/km)",
                0.1,
                5.0,
                float(p["cout_km_dt"]),
                0.05,
                key=k + "km",
                help="Remplacé par le coût réel de M7 quand couts_transport.csv existe.",
            ),
            "penalite_non_servie_dt_kg": c.number_input(
                "Pénalité non servie (DT/kg)",
                0.0,
                50.0,
                float(p["penalite_non_servie_dt_kg"]),
                0.5,
                key=k + "penalite",
                help="Coût d'un kg non livré (achat d'urgence). Plus il est élevé, "
                "plus le modèle ouvre de dépôts pour tout servir.",
            ),
            "frequence_min_livraisons": d.number_input(
                "Livraisons min. / mois",
                1,
                30,
                int(p["frequence_min_livraisons"]),
                key=k + "freq",
            ),
            "dmax_principal_km": a.number_input(
                "Distance max. principal (km)",
                10,
                1000,
                int(p["dmax_principal_km"]),
                10,
                key=k + "dmaxp",
            ),
            "dmax_secours_km": b.number_input(
                "Distance max. secours (km)",
                10,
                1000,
                int(p["dmax_secours_km"]),
                10,
                key=k + "dmaxs",
            ),
            "demande": c.number_input(
                "Coefficient demande",
                0.5,
                2.0,
                float(p["demande"]),
                0.05,
                key=k + "cdem",
                help="1,15 = demande +15 %.",
            ),
            "cout_transport": d.number_input(
                "Coefficient transport",
                0.5,
                3.0,
                float(p["cout_transport"]),
                0.05,
                key=k + "ctr",
            ),
        }

        e, f, g = st.columns([1.2, 1.6, 1], vertical_alignment="bottom")
        fermes_brut = p.get("sites_fermes") or []
        if isinstance(fermes_brut, dict):
            # panne temporaire définie dans le scénario : conservée telle quelle
            params["sites_fermes"] = fermes_brut
            e.caption(f"Pannes temporaires du scénario : {fermes_brut}")
        else:
            fermes = list(fermes_brut)
            params["sites_fermes"] = e.multiselect(
                "Sites fermés toute l'année",
                sites_ids,
                [s for s in fermes if s in sites_ids],
                key=k + "fermes",
            )
        nb_max = f.slider(
            "Nombre max. de dépôts (0 = libre)",
            0,
            max(len(sites_ids), 1),
            int(p["nb_max_sites"] or 0),
            key=k + "nbmax",
        )
        params["nb_max_sites"] = nb_max or None
        params["exiger_secours"] = g.checkbox(
            "Exiger un dépôt de secours",
            bool(p["exiger_secours"]),
            key=k + "secours",
        )

        with st.expander("Paramètres avancés et import de données", icon=":material/settings:"):
            a2, b2, c2 = st.columns(3)
            params["budget"] = a2.number_input(
                "Coefficient budget",
                0.0,
                3.0,
                float(p["budget"]),
                0.05,
                key=k + "cbud",
            )
            params["time_limit"] = b2.number_input(
                "Temps max. solveur (s)",
                1,
                600,
                int(p["time_limit"]),
                key=k + "tl",
            )
            params["mip_gap"] = c2.number_input(
                "Écart d'optimalité (mip_gap)",
                0.0,
                0.5,
                float(p["mip_gap"]),
                0.001,
                format="%.3f",
                key=k + "gap",
            )
            st.caption(
                "Les fichiers importés (CSV UTF-8) remplacent les fichiers par défaut "
                "pour cette résolution uniquement."
            )
            cols = st.columns(3)
            for i, (nom_e, decl) in enumerate(m1.ENTREES.items()):
                cols[i % 3].file_uploader(
                    LIBELLES_ENTREES[nom_e],
                    type="csv",
                    key=f"m1_import_{nom_e}",
                    help="Colonnes attendues : " + ", ".join(decl["colonnes"]),
                )

        st.session_state[CLE_PARAMS] = params

    # ---------------------------------------------------------------- Actions gauche
    def render_actions_gauche() -> None:
        with st.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input(
                "Nom du scénario",
                placeholder="ex. budget 150k sans Bizerte",
                key="m1_sc_nom",
            )
            desc = st.text_area("Description", height=70, key="m1_sc_desc")
            if st.button("Enregistrer", type="primary", disabled=not libelle, key="m1_sc_save"):
                params_courants = st.session_state.get(CLE_PARAMS, defaut)
                coef_cles = ("demande", "cout_transport", "budget", "sites_fermes")
                propres = {
                    cle: v
                    for cle, v in params_courants.items()
                    if cle not in coef_cles and v != defaut.get(cle)
                }
                try:
                    cree = enregistrer_scenario(
                        libelle,
                        desc,
                        {cle: params_courants[cle] for cle in coef_cles},
                        NUM,
                        propres,
                    )
                    afficher_succes(f"Scénario « {cree} » enregistré dans scenarios/.")
                except (FileExistsError, ValueError) as err:
                    afficher_erreur(str(err))

    # ---------------------------------------------------------------- Résolution
    def on_resoudre() -> None:
        sc_actif = st.session_state.get(CLE_SCEN, nom_sc)
        params_actifs = dict(st.session_state.get(CLE_PARAMS, defaut))
        imports_actifs = _imports_actifs()
        horodatage = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with st.spinner("Résolution avec Gurobi…"):
                entrees = charger_entrees(m1.ENTREES, sc_actif, imports_actifs)
                res = m1.run(entrees, params_actifs)
            if res["status"] in ("OPTIMAL", "TIME_LIMIT"):
                sauvegarder_sorties(res["resultats"], NUM, sc_actif)
            st.session_state[CLE_RES] = {
                "scenario": sc_actif,
                "params": params_actifs,
                "res": res,
                "heure": horodatage,
            }
            k_map = {x["nom"]: x["valeur"] for x in res.get("kpi", [])}
            nb_sites = k_map.get("nb_sites_ouverts")
            st.session_state.setdefault("historique", []).append(
                {
                    "horodatage": horodatage,
                    "module": "M1 Réseau",
                    "scenario": sc_actif,
                    "statut": res["status"],
                    "objectif": res["meta"].get("objectif"),
                    "temps_s": res["meta"].get("temps_resolution_s"),
                    "resume": f"{nb_sites} dépôt(s)" if nb_sites is not None else "—",
                }
            )
        except Exception as err:  # données invalides : message lisible plutôt qu'une trace
            st.session_state[CLE_RES] = {
                "scenario": sc_actif,
                "erreur": str(err),
                "heure": horodatage,
            }
        st.rerun()

    # ---------------------------------------------------------------- 2. Résultats
    def render_resultats() -> None:
        dernier_res = st.session_state.get(CLE_RES)
        if dernier_res is None:
            barre_kpi_unifiee(
                [
                    {"titre": "Coût total annuel", "valeur": "—"},
                    {"titre": "Investissement", "valeur": "—"},
                    {"titre": "Dépôts ouverts", "valeur": "—"},
                    {"titre": "Villages desservis", "valeur": "—"},
                ]
            )
            st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
            with carte_contenu("res_vide_m1"):
                afficher_donnees_indisponibles(
                    "Aucune résolution pour l'instant. Choisissez un scénario, ajustez les "
                    "hypothèses puis cliquez sur « Résoudre »."
                )
            return

        if "erreur" in dernier_res:
            afficher_erreur(f"La résolution n'a pas pu être lancée : {dernier_res['erreur']}")
            return

        if dernier_res["res"]["status"] not in ("OPTIMAL", "TIME_LIMIT"):
            meta = dernier_res["res"]["meta"]
            conflits = meta.get("contraintes_conflit") or []
            afficher_erreur(
                f"Le problème est infaisable pour le scénario « {dernier_res['scenario']} ». "
                "Essayez d'augmenter les distances maximales ou le budget, ou de rouvrir un site.",
                details=[str(c) for c in conflits] if conflits else None,
            )
            return

        res, meta = dernier_res["res"], dernier_res["res"]["meta"]
        kpis = {x["nom"]: x for x in res["kpi"]}
        resultats = res["resultats"]

        if dernier_res["scenario"] != nom_sc:
            afficher_avertissement(
                f"Résultats affichés : scénario « {dernier_res['scenario']} ». "
                f"Cliquez sur Résoudre pour calculer « {nom_sc} »."
            )
        if res["status"] == "TIME_LIMIT":
            afficher_avertissement(
                "Limite de temps atteinte : solution réalisable, optimalité non prouvée."
            )

        st.markdown(
            f'<div style="color:{C["gris"]};font-size:0.84rem;margin-bottom:8px">'
            f'{icone("schedule", taille=14)} {dernier_res["heure"]} · '
            f'scénario « {dernier_res["scenario"]} » · '
            f'{meta["temps_resolution_s"]} s · {meta["nb_variables"]} variables · '
            f'{meta["nb_contraintes"]} contraintes · demande : {meta["source_demande"]} · '
            f'coût du km : {meta["cout_km_source"]}</div>',
            unsafe_allow_html=True,
        )

        # --- KPI principaux (comparés au dépôt central unique)
        nb_sites_total = len(resultats["reseau"]["site_id"].unique())
        budget_eff = (
            dernier_res["params"]["budget_investissement_dt"]
            * dernier_res["params"].get("budget", 1.0)
        )
        affect = resultats["affectation"]
        n_aff = int(affect["site_principal"].notna().sum())
        n_sec = int((affect["site_secours"].fillna("") != "").sum())

        barre_kpi_unifiee(
            [
                {
                    "titre": "Coût total annuel",
                    "valeur": formater(kpis["cout_total"]["valeur"], "DT"),
                    "delta": ecart(
                        kpis["cout_total"]["valeur"],
                        kpis["cout_total"]["valeur_base"],
                    ),
                    "aide": "Écart avec la solution de base (un seul dépôt central).",
                },
                {
                    "titre": "Investissement",
                    "valeur": formater(kpis["investissement"]["valeur"], "DT"),
                    "complement": f"/ {formater(budget_eff)}",
                    "aide": kpis["investissement"]["description"],
                },
                {
                    "titre": "Dépôts ouverts",
                    "valeur": f"{kpis['nb_sites_ouverts']['valeur']} / {nb_sites_total}",
                    "aide": kpis["nb_sites_ouverts"]["description"],
                },
                {
                    "titre": "Villages desservis",
                    "valeur": f"{n_aff} / {len(affect)}",
                    "complement": f"· {n_sec} avec secours",
                    "aide": "Villages ayant un dépôt principal et nombre de villages avec secours.",
                },
            ]
        )
        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)

        # --- Carte | coûts | indicateurs clés
        g1, g2, g3 = st.columns([1.5, 1.25, 0.95], gap="medium")
        with g1, carte_contenu("carte_m1"):
            sous_titre("Carte du réseau", "map")
            carte_reseau(res["graphiques"]["carte_reseau"]["data"], hauteur=380)
        with g2, carte_contenu("couts_m1"):
            sous_titre("Coûts : réseau optimisé vs dépôt central", "bar_chart")
            postes = res["graphiques"]["couts_vs_base"]["data"].rename(
                columns={"optimise": "Réseau optimisé", "base": "Dépôt central seul"}
            )
            long = postes.melt(id_vars="poste", var_name="solution", value_name="DT")
            long["poste"] = long["poste"].replace(
                {
                    "Fonctionnement": "Fonction-<br>nement",
                    "Amortissement": "Amortis-<br>sement",
                    "Demande non servie": "Non servi",
                }
            )
            fig = px.bar(
                long,
                x="poste",
                y="DT",
                color="solution",
                barmode="group",
                color_discrete_map={
                    "Réseau optimisé": C["bleu"],
                    "Dépôt central seul": C["jaune"],
                },
            )
            fig.update_layout(
                height=380,
                xaxis_title=None,
                yaxis_title="DT / an",
                xaxis_tickangle=0,
                legend_title_text="",
            )
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key="m1_couts")
        with g3, carte_contenu("ind_m1"):
            sous_titre("Indicateurs clés", "monitoring")

            def ind(nom_k: str, titre_k: str, ic_k: str, unite: str | None = None, bon_si_baisse: bool = True):
                x = kpis[nom_k]
                return {
                    "titre": titre_k,
                    "icone": ic_k,
                    "aide": x["description"],
                    "valeur": formater(x["valeur"], unite or x["unite"]),
                    "delta": ecart(x["valeur"], x.get("valeur_base"), bon_si_baisse),
                }

            liste_kpi(
                [
                    ind("cout_transport", "Coût de transport", "local_shipping"),
                    ind("distance_moyenne", "Distance moyenne", "route"),
                    ind(
                        "taux_utilisation",
                        "Utilisation des capacités",
                        "speed",
                        bon_si_baisse=False,
                    ),
                    ind("demande_non_servie", "Demande non servie", "production_quantity_limits"),
                ]
            )
            st.caption("Écarts par rapport au dépôt central seul.")

        # --- Détails
        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        t_cap, t_aff, t_tab, t_exp = st.tabs(
            [
                ":material/stacked_bar_chart: Capacités et charge",
                ":material/alt_route: Affectations",
                ":material/table: Tableaux détaillés",
                ":material/download: Export",
            ]
        )
        with t_cap:
            reseau = resultats["reseau"]
            charge = (
                reseau[reseau.construit == 1]
                .assign(
                    charge=lambda d: d.charge_kg + d.charge_froid_kg,
                    capacite=lambda d: d.capacite_kg + d.capacite_froid_kg,
                )
                .groupby("site_id")[["charge", "capacite"]]
                .sum()
                .reset_index()
            )
            a3, b3 = st.columns(2, gap="medium")
            with a3, carte_contenu("cap_charge_m1"):
                st.caption("Charge annuelle par dépôt et capacité disponible (kg)")
                long = charge.rename(columns={"charge": "Charge", "capacite": "Capacité"}).melt(
                    id_vars="site_id", var_name="mesure", value_name="kg"
                )
                fig = px.bar(
                    long,
                    x="site_id",
                    y="kg",
                    color="mesure",
                    barmode="group",
                    text_auto=".3s",
                    color_discrete_map={"Charge": C["bleu"], "Capacité": C["gris_clair"]},
                )
                fig.update_layout(height=340, xaxis_title=None, legend_title_text="")
                st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key="m1_charge")
            with b3, carte_contenu("cap_niveaux_m1"):
                afficher_graphique("m1_niveaux", res["graphiques"]["niveaux"], hauteur=340)
            with carte_contenu("cap_util_m1"):
                afficher_graphique("m1_utilisation", res["graphiques"]["utilisation"], hauteur=320)

        with t_aff, carte_contenu("aff_m1"):
            afficher_tableau(
                affect,
                colonnes_config={
                    "village_id": "Village",
                    "site_principal": "Dépôt principal",
                    "site_secours": "Dépôt de secours",
                    "km_principal": st.column_config.NumberColumn("km principal", format="%.0f"),
                    "km_secours": st.column_config.NumberColumn("km secours", format="%.0f"),
                },
            )
            flux = resultats["flux"]
            secours_utilises = flux[flux.role == "secours"]
            if len(secours_utilises):
                st.caption(
                    "Périodes où un village est servi (en tout ou partie) par son dépôt de secours :"
                )
                afficher_tableau(secours_utilises)

        with t_tab, carte_contenu("tab_m1"):
            for nom_t, df in resultats.items():
                with st.expander(f"{nom_t}.csv · {len(df)} lignes", icon=":material/table_rows:"):
                    afficher_tableau(df)

        with t_exp, carte_contenu("exp_m1"):
            st.caption(
                f"Sorties enregistrées dans outputs/{dernier_res['scenario']}/module_1/ "
                "(reseau.csv et affectation.csv sont lus par M5, M6 et M7)."
            )
            zone_export(resultats, res["kpi"], f"m1_{dernier_res['scenario']}")

    # ---------------------------------------------------------------- 3. Comparaison
    def render_comparaison() -> None:
        with carte_contenu("comp_ctrl_m1"):
            c_ref, c_autres, c_btn = st.columns(
                [1, 2.2, 1.1], vertical_alignment="bottom", gap="medium"
            )
            ref = c_ref.selectbox(
                "Référence",
                scenarios,
                index=scenarios.index("base1") if "base1" in scenarios else 0,
                key="m1_comp_ref",
            )
            autres = c_autres.multiselect(
                "Comparer avec",
                [s for s in scenarios if s != ref],
                [s for s in scenarios if s != ref],
                key="m1_comp_autres",
            )
            with c_btn, st.container(key="btn_sec_comp_m1"):
                lancer_comp = st.button(
                    "Comparer les scénarios",
                    icon=":material/bar_chart:",
                    width="stretch",
                    disabled=not scenarios,
                )
            if lancer_comp:
                lignes = []
                barre = st.progress(0.0, "Résolution des scénarios…")
                choix = [ref] + [a for a in autres if a != ref]
                for i, s in enumerate(choix):
                    try:
                        r = m1.run(
                            charger_entrees(m1.ENTREES, s),
                            params_module(charger_scenario(s), NUM),
                        )
                        ligne = {"scenario": s, "statut": r["status"]}
                        ligne.update({x["nom"]: x["valeur"] for x in r["kpi"]})
                    except Exception as err:
                        ligne = {"scenario": s, "statut": f"ERREUR : {err}"}
                    lignes.append(ligne)
                    barre.progress((i + 1) / len(choix), f"{s} résolu")
                barre.empty()
                st.session_state[CLE_COMP] = {"ref": ref, "table": pd.DataFrame(lignes)}

        comp = st.session_state.get(CLE_COMP)
        if comp is None or comp["table"].empty:
            with carte_contenu("comp_vide_m1"):
                afficher_donnees_indisponibles("Choisissez des scénarios à comparer.")
            return

        t = comp["table"]
        if "cout_total" not in t:
            with carte_contenu("comp_err_m1"):
                afficher_tableau(t)
            return

        ref_cout = t.loc[t.scenario == comp["ref"], "cout_total"]
        if len(ref_cout):
            t = t.assign(
                ecart_vs_reference=lambda d: (100 * (d.cout_total / ref_cout.iloc[0] - 1)).round(1)
            )
        a4, b4 = st.columns([1.15, 1.15], gap="medium")
        with a4, carte_contenu("comp_fig_m1"):
            fig = px.bar(
                t,
                x="scenario",
                y=["cout_total", "investissement"],
                barmode="group",
                labels={"value": "DT", "variable": ""},
                color_discrete_sequence=[C["bleu"], C["jaune"]],
            )
            fig.update_layout(height=340, xaxis_title=None)
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key="m1_comp_fig")
        with b4, carte_contenu("comp_tab_m1"):
            cols_aff = [
                c_
                for c_ in (
                    "scenario",
                    "statut",
                    "cout_total",
                    "ecart_vs_reference",
                    "investissement",
                    "nb_sites_ouverts",
                    "demande_non_servie",
                    "gain_vs_base",
                )
                if c_ in t
            ]
            st.dataframe(
                _style_comparaison(t[cols_aff], comp["ref"]),
                width="stretch",
                hide_index=True,
                column_config={
                    "cout_total": st.column_config.NumberColumn("Coût total (DT)", format="%.0f"),
                    "ecart_vs_reference": st.column_config.NumberColumn(
                        "Écart vs réf. (%)", format="%+.1f"
                    ),
                    "investissement": st.column_config.NumberColumn(
                        "Investissement (DT)", format="%.0f"
                    ),
                    "nb_sites_ouverts": "Dépôts",
                    "demande_non_servie": st.column_config.NumberColumn(
                        "Non servi (kg)", format="%.0f"
                    ),
                    "gain_vs_base": st.column_config.NumberColumn(
                        "Gain vs dépôt central (%)", format="%.1f"
                    ),
                },
            )
        with st.expander("Tous les KPI"):
            afficher_tableau(t)

    # ---------------------------------------------------------------- Statut en-tête
    dernier = st.session_state.get(CLE_RES)
    if dernier is None:
        statut_entete = etat_code
    elif "erreur" in dernier:
        statut_entete = "erreur"
    else:
        statut_entete = code_depuis_solveur(dernier["res"]["status"])

    rendre_page_module(
        NUM,
        NOM,
        DESCRIPTION,
        icone_mod=ICONE,
        integre=True,
        statut_code=statut_entete,
        message_etat=message_etat,
        dependances=dependances_aff,
        libelles_dep=LIBELLES_ENTREES,
        producteurs_dep=PRODUCTEURS,
        render_parametres=render_parametres,
        render_actions_gauche=render_actions_gauche,
        render_resultats=render_resultats,
        render_comparaison=render_comparaison,
        peut_resoudre=not bool(manquants),
        on_resoudre=on_resoudre,
    )


main()
