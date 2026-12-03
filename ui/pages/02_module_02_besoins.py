"""Interface du Module 2 — Prévision et dimensionnement des besoins."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from config.settings import PROJECT_ROOT
from modules import module_2 as m2
from ui.components.carte_kpi import barre_kpi_unifiee, formater
from ui.components.graphiques import afficher_graphique
from ui.components.page_module import rendre_page_module
from ui.components.zone_export import zone_export

FICHIER_SCENARIOS = PROJECT_ROOT / "data" / "module_2" / "scenarios_m2.json"
NOM_MODULE = "Prévision des besoins"
DESCRIPTION = "Estimer la demande de chaque village par produit et par mois."


def _charger_scenarios() -> dict:
    if not FICHIER_SCENARIOS.exists():
        st.warning("Le fichier des scénarios M2 est absent ; seul le scénario de base est disponible.")
        return {}
    try:
        scenarios = json.loads(FICHIER_SCENARIOS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        st.error(f"Impossible de lire les scénarios M2 : {exc}")
        return {}
    if not isinstance(scenarios, dict):
        st.error("Le fichier des scénarios M2 doit contenir un objet JSON.")
        return {}
    return {str(nom): params for nom, params in scenarios.items() if isinstance(params, dict)}


def _etiquette_scenario(nom: str) -> str:
    if nom == "base":
        return "Base (référence)"
    return nom.replace("_", " ").capitalize()


def _exceptions_calcul() -> tuple[type[Exception], ...]:
    exceptions = (FileNotFoundError, ImportError, OSError, RuntimeError, ValueError)
    if m2.gp is not None:
        return (*exceptions, m2.gp.GurobiError)
    return exceptions


def _parametres_scenario(nom: str, scenarios: dict) -> dict:
    params = m2.charger_scenario(nom) if nom != "base" else {}
    params.update(scenarios.get(nom, {}))
    return m2.normaliser_params(params)


def _dependances(scenario: str) -> tuple[list[dict], bool]:
    dependances = []
    utilise_menus_demo = False
    for nom, spec in m2.ENTREES.items():
        chemin_reel = PROJECT_ROOT / spec["source"].format(scenario=scenario)
        chemin_test = PROJECT_ROOT / spec["source_test"]
        if chemin_reel.exists():
            etat, chemin = "ok", chemin_reel
        elif chemin_test.exists():
            etat, chemin = ("secours" if chemin_test != chemin_reel else "ok"), chemin_test
            if nom == "menus" and chemin_test != chemin_reel:
                utilise_menus_demo = True
        elif not spec["obligatoire"]:
            etat, chemin = "optionnel_absent", chemin_reel
        else:
            etat, chemin = "manquant", chemin_reel
        dependances.append(
            {
                "nom": nom,
                "etat": etat,
                "chemin": str(chemin.relative_to(PROJECT_ROOT)) if chemin.is_relative_to(PROJECT_ROOT) else str(chemin),
            }
        )

    dependances.append(
        {
            "nom": "solveur",
            "etat": "ok" if m2.gp is not None else "manquant",
            "chemin": "gurobipy",
        }
    )
    return dependances, utilise_menus_demo


def _rendre_parametres(scenarios: dict, noms_scenarios: list[str]) -> None:
    scenario = st.selectbox(
        "Scénario",
        noms_scenarios,
        format_func=_etiquette_scenario,
        key="m2_scenario",
        help="Choisissez une hypothèse prédéfinie ; les paramètres ci-dessous restent ajustables.",
    )
    defauts = _parametres_scenario(scenario, scenarios)
    suffixe = scenario

    st.markdown("**Hypothèses de demande**")
    col_demande, col_croissance, col_marge = st.columns(3)
    coef_demande = col_demande.slider(
        "Coefficient de demande",
        min_value=0.0,
        max_value=3.0,
        value=float(defauts["coef_demande"]),
        step=0.05,
        key=f"m2_coef_demande_{suffixe}",
        help="Multiplicateur global ; 0,8 correspond par exemple à une baisse de 20 %.",
    )
    croissance_pct = col_croissance.slider(
        "Croissance des effectifs",
        min_value=-90.0,
        max_value=200.0,
        value=float(defauts["taux_croissance_effectifs"]) * 100,
        step=5.0,
        key=f"m2_croissance_{suffixe}",
        format="%g%%",
        help="Taux appliqué à la demande liée aux effectifs.",
    )
    croissance = croissance_pct / 100
    marge = col_marge.slider(
        "Marge de sécurité",
        min_value=0.0,
        max_value=1.0,
        value=float(defauts["marge_securite"]),
        step=0.01,
        key=f"m2_marge_{suffixe}",
        format="%.0f%%",
    )

    st.markdown("**Historique et saisonnalité**")
    col_historique, col_holdout, col_intensite = st.columns(3)
    utilise_historique = col_historique.toggle(
        "Calibrer avec l'historique",
        value=bool(defauts["utiliser_historique"]),
        key=f"m2_historique_{suffixe}",
    )
    holdout = col_holdout.toggle(
        "Réserver la dernière année",
        value=bool(defauts["holdout"]),
        disabled=not utilise_historique,
        key=f"m2_holdout_{suffixe}",
        help="Évalue le modèle sur la dernière année, sans l'utiliser pour la calibration.",
    )
    calibrer_intensite = col_intensite.toggle(
        "Calibrer l'intensité par village",
        value=bool(defauts["calibrer_intensite_village"]),
        disabled=not utilise_historique,
        key=f"m2_intensite_{suffixe}",
    )
    col_tau, col_prior = st.columns(2)
    tau = col_tau.slider(
        "Quantile de prudence (τ)",
        min_value=0.05,
        max_value=0.95,
        value=float(defauts["tau"]),
        step=0.05,
        key=f"m2_tau_{suffixe}",
        help="Une valeur supérieure à 0,5 pénalise davantage la sous-estimation.",
    )
    lambda_prior = col_prior.slider(
        "Rappel vers le profil saisonnier",
        min_value=0.0,
        max_value=10.0,
        value=float(defauts["lambda_prior"]),
        step=0.1,
        key=f"m2_lambda_{suffixe}",
    )

    with st.expander("Paramètres avancés", expanded=False):
        col_min, col_max, col_delta = st.columns(3)
        f_min = col_min.number_input(
            "Facteur saisonnier minimum",
            min_value=0.0,
            max_value=10.0,
            value=float(defauts["f_min"]),
            step=0.1,
            key=f"m2_f_min_{suffixe}",
        )
        f_max = col_max.number_input(
            "Facteur saisonnier maximum",
            min_value=0.0,
            max_value=10.0,
            value=float(defauts["f_max"]),
            step=0.1,
            key=f"m2_f_max_{suffixe}",
        )
        lissage = col_delta.toggle(
            "Limiter les variations mensuelles",
            value=defauts["delta_max"] is not None,
            key=f"m2_lissage_{suffixe}",
        )
        delta_max = col_delta.number_input(
            "Variation maximale",
            min_value=0.0,
            max_value=6.0,
            value=float(defauts["delta_max"] if defauts["delta_max"] is not None else 0.3),
            step=0.1,
            disabled=not lissage,
            key=f"m2_delta_{suffixe}",
            help="Écart maximal autorisé entre deux périodes consécutives.",
        )
        col_jours, col_temps = st.columns(2)
        jours_defaut = col_jours.number_input(
            "Jours par période si absents",
            min_value=1,
            max_value=31,
            value=int(defauts["jours_defaut"]),
            step=1,
            key=f"m2_jours_{suffixe}",
        )
        time_limit = col_temps.number_input(
            "Temps limite du solveur (secondes)",
            min_value=1,
            max_value=3600,
            value=int(defauts["time_limit"]),
            step=1,
            key=f"m2_time_limit_{suffixe}",
        )

    if f_min > f_max:
        st.warning("Le facteur saisonnier minimum doit être inférieur ou égal au maximum.")

    st.session_state["m2_params_courants"] = {
        "coef_demande": coef_demande,
        "taux_croissance_effectifs": croissance,
        "marge_securite": marge,
        "utiliser_historique": utilise_historique,
        "holdout": holdout,
        "calibrer_intensite_village": calibrer_intensite,
        "tau": tau,
        "lambda_prior": lambda_prior,
        "f_min": f_min,
        "f_max": f_max,
        "delta_max": delta_max if lissage else None,
        "jours_defaut": jours_defaut,
        "time_limit": time_limit,
    }


def _kpi_valeur(resultat: dict, nom: str):
    return next((kpi["valeur"] for kpi in resultat.get("kpi", []) if kpi["nom"] == nom), None)


def _rendre_resultats() -> None:
    execution = st.session_state.get("m2_execution")
    scenario = st.session_state.get("m2_scenario", "base")
    params = st.session_state.get("m2_params_courants")
    if not execution:
        st.info("Aucun calcul lancé. Configurez les hypothèses, puis cliquez sur « Résoudre ».")
        return
    if execution["scenario"] != scenario or execution["params"] != params:
        st.info("Les hypothèses ont changé depuis le dernier calcul. Cliquez sur « Résoudre » pour actualiser les résultats.")
        return

    resultat = execution["resultat"]
    if resultat["status"] not in ("OPTIMAL", "TIME_LIMIT"):
        st.error(f"Le solveur n'a pas produit de solution : {resultat['status']}.")
        return

    if resultat["status"] == "TIME_LIMIT":
        st.warning("Le temps limite est atteint ; les résultats affichés sont la meilleure solution disponible.")

    temps = resultat["meta"].get("temps_resolution_s")
    barre_kpi_unifiee(
        [
            {"titre": "Demande annuelle", "valeur": formater(_kpi_valeur(resultat, "demande_annuelle_totale"), "kg")},
            {"titre": "Pic mensuel", "valeur": formater(_kpi_valeur(resultat, "demande_mensuelle_pic"), "kg")},
            {"titre": "Pic / moyenne", "valeur": formater(_kpi_valeur(resultat, "ratio_pic_moyenne"))},
            {"titre": "Temps de résolution", "valeur": formater(temps, "s")},
        ]
    )
    if resultat["meta"].get("avertissements"):
        for avertissement in resultat["meta"]["avertissements"]:
            st.warning(avertissement)

    onglet_graphes, onglet_table, onglet_export = st.tabs(
        ["Tendances", "Détail des résultats", "Exporter"]
    )
    with onglet_graphes:
        demande = resultat["graphiques"]["demande_mensuelle"]["data"]
        col_demande, col_facteurs = st.columns(2)
        with col_demande:
            afficher_graphique(
                "m2_demande_mensuelle",
                {
                    "type": "line",
                    "description": "Demande totale par période : modèle et base sans saisonnalité.",
                    "data": demande[["serie", "periode", "quantite_kg"]],
                },
            )
        with col_facteurs:
            facteurs = resultat["resultats"]["facteurs_saisonniers"].melt(
                id_vars=["famille", "periode"],
                value_vars=["facteur", "facteur_prior"],
                var_name="profil",
                value_name="valeur",
            )
            facteurs["serie"] = facteurs["famille"] + " · " + facteurs["profil"]
            afficher_graphique(
                "m2_facteurs_saisonniers",
                {
                    "type": "line",
                    "description": "Facteurs saisonniers calibrés et profils de référence.",
                    "data": facteurs[["serie", "periode", "valeur"]],
                },
            )
        afficher_graphique("m2_demande_par_village", resultat["graphiques"].get("demande_par_village"))

    with onglet_table:
        for nom, table in resultat["resultats"].items():
            st.markdown(f"**{nom.replace('_', ' ').capitalize()}**")
            st.dataframe(table, width="stretch", hide_index=True)

    with onglet_export:
        zone_export(resultat["resultats"], resultat["kpi"], nom_fichier="module_2_besoins")


def _rendre_comparaison(
    scenarios: dict,
    noms_scenarios: list[str],
    entrees: dict | None,
    peut_resoudre: bool,
) -> None:
    with st.expander("Comparer des scénarios prédéfinis", expanded=False):
        if entrees is None:
            st.info("La comparaison sera disponible lorsque les entrées obligatoires seront présentes.")
            return
        col_ref, col_autres = st.columns([1, 2])
        reference = col_ref.selectbox(
            "Scénario de référence",
            noms_scenarios,
            format_func=_etiquette_scenario,
            key="m2_comp_reference",
        )
        autres = col_autres.multiselect(
            "À comparer",
            [nom for nom in noms_scenarios if nom != reference],
            default=[nom for nom in noms_scenarios if nom != reference][:2],
            format_func=_etiquette_scenario,
            key=f"m2_comp_autres_{reference}",
        )
        if st.button(
            "Calculer la comparaison",
            icon=":material/bar_chart:",
            disabled=not peut_resoudre or not autres,
            key="m2_comp_lancer",
        ):
            lignes = []
            try:
                for nom in [reference, *autres]:
                    resultat = m2.run(entrees, _parametres_scenario(nom, scenarios))
                    lignes.append(
                        {
                            "scenario": _etiquette_scenario(nom),
                            "status": resultat["status"],
                            "demande_annuelle_kg": _kpi_valeur(resultat, "demande_annuelle_totale"),
                            "pic_mensuel_kg": _kpi_valeur(resultat, "demande_mensuelle_pic"),
                            "ratio_pic_moyenne": _kpi_valeur(resultat, "ratio_pic_moyenne"),
                            "temps_resolution_s": resultat["meta"]["temps_resolution_s"],
                        }
                    )
            except _exceptions_calcul() as exc:
                st.error(f"Comparaison impossible : {exc}")
            else:
                st.session_state["m2_comparaison"] = {
                    "scenario_entrees": st.session_state.get("m2_scenario", "base"),
                    "table": pd.DataFrame(lignes),
                }

        comparaison = st.session_state.get("m2_comparaison")
        if comparaison and comparaison["scenario_entrees"] == st.session_state.get("m2_scenario", "base"):
            st.dataframe(comparaison["table"], width="stretch", hide_index=True)


def afficher_page() -> None:
    scenarios = _charger_scenarios()
    noms_scenarios = ["base"] + [nom for nom in scenarios if nom != "reference"]
    scenario = st.session_state.get("m2_scenario", "base")
    if scenario not in noms_scenarios:
        scenario = "base"

    dependances, menus_demo = _dependances(scenario)
    entree_valide = True
    entrees = None
    try:
        entrees = m2.charger_entrees(scenario=scenario)
    except (OSError, UnicodeError, ValueError) as exc:
        entree_valide = False
        st.error(f"Impossible de charger les données du Module 2 : {exc}")

    prerequis_ok = all(dep["etat"] != "manquant" for dep in dependances)
    peut_resoudre = prerequis_ok and entree_valide and entrees is not None
    messages = []
    if menus_demo:
        messages.append("Les menus_test.csv sont des données de démonstration fictives.")
    if not entree_valide:
        messages.append("Corrigez les fichiers d'entrée avant de lancer le calcul.")
    elif not prerequis_ok:
        messages.append("Une dépendance obligatoire ou le solveur Gurobi est manquant.")
    else:
        messages.append("Données vérifiées ; aucun calcul ne démarre à l'ouverture.")

    def resoudre() -> None:
        params = st.session_state["m2_params_courants"]
        try:
            resultat = m2.run(entrees, params)
        except _exceptions_calcul() as exc:
            st.session_state.pop("m2_execution", None)
            st.error(f"Résolution impossible : {exc}")
            return
        st.session_state["m2_execution"] = {
            "scenario": scenario,
            "params": params.copy(),
            "resultat": resultat,
        }

    rendre_page_module(
        2,
        NOM_MODULE,
        DESCRIPTION,
        icone_mod="bar_chart",
        statut_code="pret" if peut_resoudre else "donnees_manquantes",
        libelle_statut="Prêt à résoudre" if peut_resoudre else "Données indisponibles",
        message_etat=" ".join(messages),
        dependances=dependances,
        render_parametres=lambda: _rendre_parametres(scenarios, noms_scenarios),
        render_resultats=_rendre_resultats,
        render_comparaison=lambda: _rendre_comparaison(
            scenarios, noms_scenarios, entrees, peut_resoudre
        ),
        peut_resoudre=peut_resoudre and m2.gp is not None,
        on_resoudre=resoudre,
    )


afficher_page()
