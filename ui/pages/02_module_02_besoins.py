"""Interface du Module 2 — Prévision et dimensionnement des besoins.

Template commun du guide IHM (§4) : en-tête · 1. Scénario et hypothèses + Dépendances · Résoudre ·
2. Résultats (KPI, graphiques, tableaux, export) · 3. Comparaison des scénarios.
« Résoudre » écrit outputs/<scénario>/module_2/demande.csv, lu par M4, M5 et M6.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime

import pandas as pd
import streamlit as st

from config.settings import PROJECT_ROOT, SCENARIOS_DIR
from modules import module_2 as m2
from ui.components.badge_statut import code_depuis_solveur
from ui.components.carte_kpi import barre_kpi_unifiee, ecart, formater
from ui.components.graphiques import afficher_graphique
from ui.components.messages import afficher_avertissements, afficher_succes, controles_import_csv
from ui.components.page_module import rendre_page_module
from ui.components.tableaux import afficher_tableau
from ui.components.zone_export import zone_export

FICHIER_SCENARIOS = PROJECT_ROOT / "data" / "module_2" / "scenarios_m2.json"
NOM_MODULE = "Prévision des besoins"
DESCRIPTION = "Estimer la demande de chaque village par produit et par mois."
LIBELLES_DEP = {
    "menus": "Menus (menus.csv)", "effectifs": "Effectifs des villages", "norme_non_alim": "Normes non alimentaires",
    "produits": "Produits", "periodes": "Périodes", "villages": "Villages", "jours": "Jours par période",
    "facteurs_saisonniers": "Profil saisonnier a priori", "historique": "Historique de consommation",
    "solveur": "Solveur Gurobi",
}
PRODUCTEURS_DEP = {"menus": "M3 — Menus", "produits": "Données maîtres", "periodes": "Données maîtres",
                   "villages": "Données maîtres", "jours": "Données maîtres"}


def _scenarios_partages() -> list[str]:
    """Scénarios de scenarios/*.json qui concernent M2 (portée commune ou module_2)."""
    noms = []
    for f in sorted(SCENARIOS_DIR.glob("*.json")) if SCENARIOS_DIR.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        propre = "module_2" in (d.get("modules") or {}) or "module_2" in d
        if f.stem != "base" and (d.get("portee", "commun") in ("commun", "module_2") or propre):
            noms.append(f.stem)
    return noms


def _nom_fichier(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def _enregistrer_scenario(libelle: str, description: str, params: dict) -> str:
    """Écrit scenarios/m2_<nom>.json au format commun ; refuse d'écraser un scénario existant."""
    nom = _nom_fichier(f"m2 {libelle}")
    fichier = SCENARIOS_DIR / f"{nom}.json"
    if not libelle.strip() or fichier.exists():
        raise FileExistsError(f"Le scénario « {nom} » existe déjà." if libelle.strip() else "Nom de scénario vide.")
    propres = {k: v for k, v in params.items() if k != "coef_demande" and v != m2.PARAMS_DEFAUT.get(k)}
    contenu = {
        "nom": nom, "description": description or libelle, "portee": "module_2",
        "coefficients": {"demande": round(float(params["coef_demande"]), 4), "cout_transport": 1.0,
                         "prix_denrees": 1.0, "budget": 1.0, "sites_fermes": []},
        "modules": {"module_2": propres},
    }
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    fichier.write_text(json.dumps(contenu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return nom


def _lire_imports() -> dict:
    """Fichiers importés par l'utilisateur (clés m2_imp_<entree> de controles_import_csv)."""
    imports = {}
    for nom in m2.ENTREES:
        f = st.session_state.get(f"m2_imp_{nom}")
        if f is not None:
            f.seek(0)
            imports[nom] = pd.read_csv(f, dtype={c: str for c in m2.ID_COLS})
    return imports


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


def _dependances(scenario: str, imports: dict | None = None) -> tuple[list[dict], bool]:
    dependances = []
    utilise_menus_demo = False
    imports = imports or {}
    for nom, spec in m2.ENTREES.items():
        if nom in imports:
            manq = [c for c in spec["colonnes"] if c not in imports[nom].columns]
            dependances.append({"nom": nom, "etat": "manquant" if manq else "ok",
                                "chemin": f"Colonnes manquantes : {manq}" if manq else "Fichier importé"})
            continue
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

    with st.expander("Import de données (remplace les fichiers par défaut)", icon=":material/upload_file:"):
        st.caption("Fichiers CSV UTF-8. Ils remplacent les fichiers par défaut pour cette session uniquement.")
        controles_import_csv(m2.ENTREES, cle_prefixe="m2_imp", nb_colonnes=3)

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

    meta = resultat["meta"]
    temps = meta.get("temps_resolution_s")
    mode = "calibration par PL sur l'historique" if meta.get("mode") == "calibration_lp" else "facteurs du fichier"
    afficher_succes(
        f"Statut {resultat['status']} en {formater(temps, 's')} ({mode}, scénario « {execution['scenario']} »)."
        + (f" {execution['fichier']} écrit." if execution.get("fichier") else ""))
    afficher_avertissements(meta.get("avertissements"))

    wape, wape_b = _kpi_valeur(resultat, "wape_modele_pct"), _kpi_valeur(resultat, "wape_base_pct")
    sous, sous_b = _kpi_valeur(resultat, "sous_estimation_modele_pct"), _kpi_valeur(resultat, "sous_estimation_base_pct")
    annee = meta.get("annee_test")
    cartes = [
        {"titre": "Demande annuelle", "valeur": formater(_kpi_valeur(resultat, "demande_annuelle_totale"), "kg")},
        {"titre": "Pic mensuel", "valeur": formater(_kpi_valeur(resultat, "demande_mensuelle_pic"), "kg"),
         "complement": f"pic / moyenne : {formater(_kpi_valeur(resultat, 'ratio_pic_moyenne'))}"},
    ]
    if wape is not None:
        cartes += [
            {"titre": "Erreur de prévision (WAPE)", "valeur": formater(wape, "%"),
             "complement": f"base : {formater(wape_b, '%')}" + (f" · année {annee}" if annee else ""),
             "delta": ecart(wape, wape_b), "aide": "Erreur absolue pondérée sur l'historique non utilisé pour calibrer."},
            {"titre": "Besoins sous-estimés", "valeur": formater(sous, "%"),
             "complement": f"base : {formater(sous_b, '%')}", "delta": ecart(sous, sous_b),
             "aide": "Part des besoins observés que la prévision n'aurait pas couverts."},
        ]
    cartes.append({"titre": "Temps de résolution", "valeur": formater(temps, "s")})
    barre_kpi_unifiee(cartes)
    st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)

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
        col_famille, col_village = st.columns(2)
        with col_famille:
            par_fam = resultat["graphiques"].get("demande_par_famille")
            if par_fam is not None:
                afficher_graphique("m2_demande_par_famille", {
                    "type": "bar_empile", "description": par_fam["description"],
                    "data": par_fam["data"].astype({"periode": str})[["periode", "famille", "quantite_kg"]]})
        with col_village:
            afficher_graphique("m2_demande_par_village", resultat["graphiques"].get("demande_par_village"))
        if "comparaison_erreur" in resultat["graphiques"]:
            afficher_graphique("m2_comparaison_erreur", resultat["graphiques"]["comparaison_erreur"], hauteur=300)

    with onglet_table:
        for nom, table in resultat["resultats"].items():
            st.markdown(f"**{nom.replace('_', ' ').capitalize()}**")
            afficher_tableau(table)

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
    noms_scenarios += [nom for nom in _scenarios_partages() if nom not in noms_scenarios]
    scenario = st.session_state.get("m2_scenario", "base")
    if scenario not in noms_scenarios:
        scenario = "base"

    imports = _lire_imports()
    dependances, menus_demo = _dependances(scenario, imports)
    entree_valide = True
    entrees = None
    try:
        entrees = m2.charger_entrees(scenario=scenario, surcharges=imports)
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
            with st.spinner("Calibration des facteurs saisonniers (programme linéaire)…"):
                resultat = m2.run(entrees, params)
        except _exceptions_calcul() as exc:
            st.session_state.pop("m2_execution", None)
            st.error(f"Résolution impossible : {exc}")
            return
        fichier = None
        if resultat.get("resultats"):
            # contrat d'échange : demande.csv, lue par M4, M5 et M6
            dossier = PROJECT_ROOT / "outputs" / scenario / "module_2"
            m2.ecrire_sorties(resultat, dossier)
            fichier = (dossier / "demande.csv").relative_to(PROJECT_ROOT).as_posix()
        st.session_state["m2_execution"] = {
            "scenario": scenario,
            "params": params.copy(),
            "resultat": resultat,
            "fichier": fichier,
        }
        st.session_state.setdefault("historique", []).append({
            "heure": datetime.now().strftime("%H:%M:%S"), "module": "M2 Besoins", "scenario": scenario,
            "statut": resultat["status"], "objectif": resultat["meta"].get("objectif"),
            "temps_s": resultat["meta"].get("temps_resolution_s"),
        })

    def actions_gauche() -> None:
        with st.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input("Nom du scénario", placeholder="ex. rentrée chargée", key="m2_sc_nom")
            desc = st.text_area("Description", height=70, key="m2_sc_desc")
            if st.button("Enregistrer", type="primary", disabled=not libelle, key="m2_sc_ok"):
                try:
                    nom = _enregistrer_scenario(libelle, desc, st.session_state["m2_params_courants"])
                    st.success(f"Scénario « {nom} » enregistré dans scenarios/.")
                except FileExistsError as exc:
                    st.error(str(exc))

    execution = st.session_state.get("m2_execution")
    if execution and execution["scenario"] == scenario:
        statut_code = code_depuis_solveur(execution["resultat"]["status"])
        libelle = execution["resultat"]["status"].capitalize()
    elif not peut_resoudre:
        statut_code, libelle = "donnees_manquantes", "Données indisponibles"
    elif menus_demo:
        statut_code, libelle = "donnees_fictives", "Prêt · données fictives"
    else:
        statut_code, libelle = "pret", "Prêt à résoudre"

    rendre_page_module(
        2,
        NOM_MODULE,
        DESCRIPTION,
        icone_mod="bar_chart",
        statut_code=statut_code,
        libelle_statut=libelle,
        message_etat=" ".join(messages),
        dependances=dependances,
        libelles_dep=LIBELLES_DEP,
        producteurs_dep=PRODUCTEURS_DEP,
        render_actions_gauche=actions_gauche,
        render_parametres=lambda: _rendre_parametres(scenarios, noms_scenarios),
        render_resultats=_rendre_resultats,
        render_comparaison=lambda: _rendre_comparaison(
            scenarios, noms_scenarios, entrees, peut_resoudre
        ),
        peut_resoudre=peut_resoudre and m2.gp is not None,
        on_resoudre=resoudre,
    )


afficher_page()
