"""Page IHM du Module 7 — Tournées de véhicules (PLNE)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from config.settings import SCENARIOS_DIR
from modules.module_7 import ENTREES, appliquer_scenario, run
from ui.components.badge_statut import code_depuis_solveur
from ui.components.bloc_section import carte_contenu, sous_titre
from ui.components.carte_kpi import barre_kpi_unifiee
from ui.components.graphiques import afficher_graphique, carte_reseau
from ui.components.messages import (
    afficher_avertissement,
    afficher_donnees_indisponibles,
    afficher_erreur,
    afficher_succes,
    controles_import_csv,
)
from ui.components.navigation_principale import MODULES
from ui.components.page_module import rendre_page_module
from ui.components.tableaux import afficher_tableau
from ui.components.zone_export import zone_export


def _lister_scenarios() -> list[str]:
    if not SCENARIOS_DIR.exists():
        return ["base"]
    noms = sorted(p.stem for p in SCENARIOS_DIR.glob("*.json"))
    if "base" in noms:
        noms.remove("base")
        noms.insert(0, "base")
    return noms or ["base"]


def _charger_json_scenario(nom: str) -> dict:
    chemin = SCENARIOS_DIR / f"{nom}.json"
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return {}


def _charger_entrees_defaut() -> tuple[dict[str, pd.DataFrame], list[dict]]:
    entrees: dict[str, pd.DataFrame] = {}
    deps: list[dict] = []
    for nom, spec in ENTREES.items():
        chemin = Path(spec["fichier"])
        if chemin.exists():
            try:
                df = pd.read_csv(chemin)
                manquantes = [c for c in spec["colonnes"] if c not in df.columns]
                if manquantes:
                    deps.append({"nom": nom, "etat": "manquant", "chemin": f"Colonnes manquantes : {manquantes}"})
                else:
                    entrees[nom] = df[spec["colonnes"]].copy()
                    deps.append({"nom": nom, "etat": "ok", "chemin": str(chemin.name)})
            except Exception as exc:
                deps.append({"nom": nom, "etat": "manquant", "chemin": f"Erreur lecture : {exc}"})
        else:
            deps.append({"nom": nom, "etat": "manquant", "chemin": str(chemin.name)})
    return entrees, deps


def _construire_donnees_carte(df_carte: pd.DataFrame, periode: int) -> dict:
    if df_carte is None or df_carte.empty:
        return {}
    prefixe = f"T{periode:02d}_"
    sub = df_carte[df_carte["tournee_id"].str.startswith(prefixe)].sort_values(["tournee_id", "ordre"])
    if sub.empty:
        sub = df_carte.sort_values(["tournee_id", "ordre"])

    villages_uniques = sub.drop_duplicates("village_id")
    noeuds = [
        {
            "id": r.village_id,
            "nom": r.nom,
            "lat": float(r.lat),
            "lon": float(r.lon),
            "type": "village",
        }
        for r in villages_uniques.itertuples()
    ]

    liens = []
    for _, grp in sub.groupby("tournee_id"):
        grp = grp.sort_values("ordre").reset_index(drop=True)
        for idx in range(len(grp) - 1):
            a, b = grp.iloc[idx], grp.iloc[idx + 1]
            liens.append(
                {
                    "site_id": a["vehicule_id"],
                    "village_id": b["village_id"],
                    "role": "principal",
                    "lat_s": float(a["lat"]),
                    "lon_s": float(a["lon"]),
                    "lat_v": float(b["lat"]),
                    "lon_v": float(b["lon"]),
                }
            )
    return {"noeuds": noeuds, "liens": liens}


def main() -> None:
    _, _, _, icone_mod, nom_mod, desc_mod = MODULES[7]

    entrees_base, deps = _charger_entrees_defaut()
    toutes_ok = len(entrees_base) == len(ENTREES)

    # Permettre l'import dynamique des fichiers CSV propres à M7 (vehicules, fenetres)
    imports = controles_import_csv(
        "m7",
        [
            {"nom": "vehicules", "label": "Importer vehicules.csv (optionnel)", "colonnes": ENTREES["vehicules"]["colonnes"]},
            {"nom": "fenetres", "label": "Importer fenetres.csv (optionnel)", "colonnes": ENTREES["fenetres"]["colonnes"]},
        ],
    )
    for k, df_imp in imports.items():
        if df_imp is not None:
            entrees_base[k] = df_imp[ENTREES[k]["colonnes"]].copy()
            for d in deps:
                if d["nom"] == k:
                    d["etat"] = "ok"
                    d["chemin"] = "Fichier importé"
    toutes_ok = len(entrees_base) == len(ENTREES)

    scenarios_dispo = _lister_scenarios()

    def render_parametres() -> None:
        c1, c2 = st.columns(2, gap="medium")
        scen_actif = c1.selectbox(
            "Scénario à exécuter",
            scenarios_dispo,
            index=0,
            key="m7_scen_actif",
        )
        avec_temps = c2.checkbox(
            "Activer les contraintes horaires (fenêtres + retour ≤ 19h)",
            value=True,
            key="m7_avec_temps",
        )

        c3, c4, c5 = st.columns(3, gap="medium")
        mult_cout = c3.number_input(
            "Multiplicateur coût km",
            min_value=0.1,
            max_value=5.0,
            value=1.0,
            step=0.1,
            key="m7_mult_cout",
        )
        time_limit = c4.number_input(
            "Limite temps solveur (s)",
            min_value=5,
            max_value=300,
            value=60,
            step=5,
            key="m7_time_limit",
        )
        mip_gap = c5.number_input(
            "Tolérance MIPGap (%)",
            min_value=0.0,
            max_value=10.0,
            value=1.0,
            step=0.5,
            key="m7_mip_gap",
        )

        veh_dispo = list(entrees_base["vehicules"]["vehicule_id"]) if "vehicules" in entrees_base else []
        st.multiselect(
            "Véhicules en panne / indisponibles",
            veh_dispo,
            default=[],
            key="m7_veh_panne",
        )

    def on_resoudre() -> None:
        scen_nom = st.session_state.get("m7_scen_actif", "base")
        scen_cfg = _charger_json_scenario(scen_nom)
        scen_cfg["cout_transport"] = scen_cfg.get("cout_transport", 1.0) * float(st.session_state.get("m7_mult_cout", 1.0))
        pannes_ui = st.session_state.get("m7_veh_panne", [])
        if pannes_ui:
            scen_cfg["vehicules_indisponibles"] = list(set(scen_cfg.get("vehicules_indisponibles", []) + pannes_ui))

        entrees_run = appliquer_scenario(entrees_base, scen_cfg)
        params = {
            "avec_temps": bool(st.session_state.get("m7_avec_temps", True)),
            "time_limit": int(st.session_state.get("m7_time_limit", 60)),
            "mip_gap": float(st.session_state.get("m7_mip_gap", 1.0)) / 100.0,
        }
        with st.spinner("Résolution Gurobi en cours sur les 12 périodes..."):
            sortie = run(entrees_run, params)
        st.session_state["m7_resultat"] = sortie
        st.session_state["m7_scenario_execute"] = scen_nom

    def render_resultats() -> None:
        sortie = st.session_state.get("m7_resultat")
        if not sortie:
            barre_kpi_unifiee(
                [
                    {"titre": "Coût total annuel", "valeur": "—"},
                    {"titre": "Économie vs base", "valeur": "—"},
                    {"titre": "Distance totale", "valeur": "—"},
                    {"titre": "Taux remplissage", "valeur": "—"},
                ]
            )
            st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
            with carte_contenu("res_vide_m7"):
                afficher_donnees_indisponibles("Cliquez sur « Résoudre » pour lancer l'optimisation des tournées.")
            return

        statut = sortie.get("status", "INCONNU")
        meta = sortie.get("meta", {})
        if statut == "OPTIMAL":
            afficher_succes(
                f"Résolution optimale sur {meta.get('periodes_resolues', 0)}/12 périodes "
                f"en {meta.get('temps_resolution_s', 0)} s (scénario : {st.session_state.get('m7_scenario_execute', 'base')})."
            )
        elif statut == "INFAISABLE":
            afficher_avertissement(
                f"Au moins une période est infaisable ({meta.get('periodes_resolues', 0)}/12 périodes résolues). "
                "Vérifiez la capacité de la flotte ou les fenêtres horaires."
            )
        else:
            afficher_erreur(f"Statut du solveur : {statut}")

        kpis = sortie.get("kpi", [])
        if kpis:
            cartes = [
                {
                    "titre": k["nom"].replace("_", " ").capitalize(),
                    "valeur": f"{k['valeur']} {k['unite']}".strip(),
                    "sous_titre": k.get("description", ""),
                }
                for k in kpis[:4]
            ]
            barre_kpi_unifiee(cartes)
            if len(kpis) > 4:
                st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)
                cartes_2 = [
                    {
                        "titre": k["nom"].replace("_", " ").capitalize(),
                        "valeur": f"{k['valeur']} {k['unite']}".strip(),
                        "sous_titre": k.get("description", ""),
                    }
                    for k in kpis[4:]
                ]
                barre_kpi_unifiee(cartes_2)

        resultats = sortie.get("resultats", {})
        graphiques = sortie.get("graphiques", {})

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        g1, g2 = st.columns(2, gap="medium")
        with g1:
            with carte_contenu("g_cout_m7"):
                sous_titre("Coût mensuel : optimisé vs base", "bar_chart")
                afficher_graphique("m7_cout", graphiques.get("cout_par_periode"), hauteur=340)
        with g2:
            with carte_contenu("g_remp_m7"):
                sous_titre("Taux de remplissage moyen par véhicule", "local_shipping")
                afficher_graphique("m7_remp", graphiques.get("remplissage_par_vehicule"), hauteur=340)

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("carte_m7"):
            sous_titre("Carte des tournées par période", "map")
            df_carte = graphiques.get("carte_tournees", {}).get("data")
            per_sel = st.selectbox("Période à visualiser sur la carte", list(range(1, 13)), index=0, key="m7_per_carte")
            donnees_carte = _construire_donnees_carte(df_carte, per_sel)
            carte_reseau(donnees_carte, hauteur=380)

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("tab_m7"):
            sous_titre("Détail des tournées et coûts", "table_chart")
            onglet1, onglet2, onglet3 = st.tabs(["Tournées (tournees.csv)", "Résumé par tournée", "Coûts mensuels (couts_transport.csv)"])
            with onglet1:
                afficher_tableau(resultats.get("tournees"))
            with onglet2:
                afficher_tableau(resultats.get("resume_tournees"))
            with onglet3:
                afficher_tableau(resultats.get("couts_transport"))

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("export_m7"):
            sous_titre("Export des résultats", "download")
            zone_export(resultats, kpis, nom_fichier="m7_tournees_resultats")

    def sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not toutes_ok:
            return None
        noms = [ref] + [a for a in autres if a != ref]
        lignes = []
        with st.spinner("Calcul de la comparaison des scénarios..."):
            for nom in noms:
                cfg = _charger_json_scenario(nom)
                out = run(appliquer_scenario(entrees_base, cfg), {"time_limit": 60})
                km_map = {k["nom"]: k["valeur"] for k in out.get("kpi", [])}
                lignes.append(
                    {
                        "scenario": nom,
                        "statut": out.get("status"),
                        "periodes_resolues": f"{out.get('meta', {}).get('periodes_resolues', 0)}/12",
                        "cout_total_dt": km_map.get("cout_total"),
                        "cout_base_dt": km_map.get("cout_solution_base"),
                        "economie_pct": km_map.get("economie_vs_base"),
                        "distance_km": km_map.get("distance_totale"),
                        "nb_tournees": km_map.get("nb_tournees"),
                        "remplissage_pct": km_map.get("taux_remplissage_moyen"),
                    }
                )
        return pd.DataFrame(lignes)

    sortie_actuelle = st.session_state.get("m7_resultat")
    statut_ui = code_depuis_solveur(sortie_actuelle["status"]) if sortie_actuelle else ("pret" if toutes_ok else "donnees_manquantes")
    lib_ui = sortie_actuelle["status"] if sortie_actuelle else ("Prêt à optimiser" if toutes_ok else "Données manquantes")

    rendre_page_module(
        7,
        nom_mod,
        desc_mod,
        icone_mod=icone_mod,
        integre=True,
        statut_code=statut_ui,
        libelle_statut=lib_ui,
        message_etat="Toutes les entrées M7 sont disponibles." if toutes_ok else "Certains fichiers d'entrée sont manquants.",
        dependances=deps,
        libelles_dep={
            "allocation": "Allocation (M6)",
            "distances": "Distances routières",
            "villages": "Coordonnées villages",
            "vehicules": "Flotte de véhicules (M7)",
            "fenetres": "Fenêtres horaires (M7)",
            "parametres": "Paramètres dépôt (M7)",
        },
        producteurs_dep={
            "allocation": "Module 6",
            "distances": "Données maîtres",
            "villages": "Données maîtres",
            "vehicules": "Module 7",
            "fenetres": "Module 7",
            "parametres": "Module 7",
        },
        render_parametres=render_parametres,
        render_resultats=render_resultats,
        scenarios_comp=scenarios_dispo,
        sur_comparer=sur_comparer,
        peut_resoudre=toutes_ok,
        on_resoudre=on_resoudre,
    )


main()