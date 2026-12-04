"""Page IHM du Module 7 — Tournées de véhicules (PLNE)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from config.settings import MASTER_FILES, SCENARIOS_DIR, get_module_output_dir
from modules.module_7 import (
    ENTREES,
    appliquer_scenario,
    resoudre_chemin_entree,
    run,
)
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
    """Retourne les scénarios compatibles avec M7 (portée commune ou module_7)."""
    if not SCENARIOS_DIR.exists():
        return ["base"]
    noms = []
    for p in sorted(SCENARIOS_DIR.glob("*.json")):
        try:
            brut = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(brut, dict):
            continue
        portee = str(brut.get("portee", "commun"))
        if portee in ("commun", "module_7", "m7") or "module_7" in brut.get("modules", {}):
            noms.append(p.stem)
    for ref in ("base7", "base"):
        if ref in noms:
            noms.remove(ref)
            noms.insert(0, ref)
    return noms or ["base"]


def _charger_json_scenario(nom: str) -> dict:
    chemin = SCENARIOS_DIR / f"{nom}.json"
    if chemin.exists():
        try:
            return json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def _charger_entrees_defaut(scenario: str = "base") -> tuple[dict[str, pd.DataFrame], list[dict]]:
    """Charge les entrées M7 (avec repli sur le fichier de secours et les imports CSV)."""
    entrees: dict[str, pd.DataFrame] = {}
    deps: list[dict] = []
    for nom, spec in ENTREES.items():
        fichier_imp = st.session_state.get(f"m7_imp_{nom}")
        if fichier_imp is not None:
            try:
                fichier_imp.seek(0)
                df = pd.read_csv(fichier_imp)
                manquantes = [c for c in spec["colonnes"] if c not in df.columns]
                if manquantes:
                    deps.append(
                        {"nom": nom, "etat": "manquant", "chemin": f"Colonnes manquantes : {manquantes}"}
                    )
                else:
                    df_ok = df[spec["colonnes"]].copy()
                    if nom == "allocation" and etat == "ok":
                        df_ok.attrs["mensuelle"] = True
                    entrees[nom] = df_ok
                    deps.append({"nom": nom, "etat": "ok", "chemin": "Fichier importé"})
            except Exception as exc:
                deps.append({"nom": nom, "etat": "manquant", "chemin": f"Erreur lecture : {exc}"})
            continue

        chemin, etat = resoudre_chemin_entree(nom, spec, scenario=scenario)
        if etat in ("ok", "secours") and chemin.exists():
            try:
                df = pd.read_csv(chemin)
                manquantes = [c for c in spec["colonnes"] if c not in df.columns]
                if manquantes:
                    deps.append(
                        {"nom": nom, "etat": "manquant", "chemin": f"Colonnes manquantes : {manquantes}"}
                    )
                else:
                    df_ok = df[spec["colonnes"]].copy()
                    if nom == "allocation" and etat == "ok":
                        df_ok.attrs["mensuelle"] = True
                    entrees[nom] = df_ok
                    deps.append(
                        {
                            "nom": nom,
                            "etat": etat,
                            "chemin": (
                                f"{chemin.name} (secours)"
                                if etat == "secours"
                                else str(chemin.name)
                            ),
                        }
                    )
            except Exception as exc:
                deps.append({"nom": nom, "etat": "manquant", "chemin": f"Erreur lecture : {exc}"})
        else:
            deps.append({"nom": nom, "etat": "manquant", "chemin": str(Path(spec["fichier"]).name)})
    return entrees, deps


def _sauvegarder_sorties_m7(scenario: str, resultats: dict[str, pd.DataFrame]) -> Path:
    """Écrit les CSV produits par M7 dans outputs/<scenario>/module_7/."""
    dossier = get_module_output_dir("base" if scenario in (None, "", "base7") else scenario, 7)
    dossier.mkdir(parents=True, exist_ok=True)
    for nom, df in resultats.items():
        if isinstance(df, pd.DataFrame):
            df.to_csv(dossier / f"{nom}.csv", index=False, encoding="utf-8")
    return dossier


def _construire_donnees_carte(
    df_carte: pd.DataFrame,
    periode: int,
    df_tournees: pd.DataFrame | None = None,
) -> dict:
    """Construit nœuds (dépôt + villages) et liaisons (aller, étapes, retour) d'une période."""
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

    # Détermine le dépôt associé à chaque tournée et ses coordonnées depuis sites_candidats.csv
    sites_par_tournee: dict[str, str] = {}
    if isinstance(df_tournees, pd.DataFrame) and not df_tournees.empty and "site_id" in df_tournees.columns:
        sites_par_tournee = (
            df_tournees.drop_duplicates("tournee_id")
            .set_index("tournee_id")["site_id"]
            .astype(str)
            .to_dict()
        )
    sites_coords: dict[str, dict] = {}
    if MASTER_FILES["sites"].exists():
        df_sites = pd.read_csv(MASTER_FILES["sites"])
        for row in df_sites.itertuples():
            sites_coords[str(row.site_id)] = {
                "id": str(row.site_id),
                "nom": str(getattr(row, "nom", row.site_id)),
                "lat": float(row.lat),
                "lon": float(row.lon),
                "niveau": int(getattr(row, "niveau", 1) or 1),
            }

    depots_ajoutes: set[str] = set()
    liens = []
    for tid, grp in sub.groupby("tournee_id"):
        grp = grp.sort_values("ordre").reset_index(drop=True)
        sid = sites_par_tournee.get(str(tid), "S01")
        depot = sites_coords.get(sid)
        if depot is not None and sid not in depots_ajoutes:
            noeuds.append(
                {
                    "id": depot["id"],
                    "nom": depot["nom"],
                    "lat": depot["lat"],
                    "lon": depot["lon"],
                    "type": "site",
                    "ouvert": True,
                    "niveau": depot["niveau"],
                }
            )
            depots_ajoutes.add(sid)

        if depot is not None and not grp.empty:
            premier = grp.iloc[0]
            liens.append(
                {
                    "site_id": sid,
                    "village_id": premier["village_id"],
                    "role": "principal",
                    "lat_s": depot["lat"],
                    "lon_s": depot["lon"],
                    "lat_v": float(premier["lat"]),
                    "lon_v": float(premier["lon"]),
                    "tooltip": f"{tid} ({premier['vehicule_id']}) : {sid} → {premier['village_id']}",
                }
            )

        for idx in range(len(grp) - 1):
            a, b = grp.iloc[idx], grp.iloc[idx + 1]
            liens.append(
                {
                    "site_id": a["village_id"],
                    "village_id": b["village_id"],
                    "role": "principal",
                    "lat_s": float(a["lat"]),
                    "lon_s": float(a["lon"]),
                    "lat_v": float(b["lat"]),
                    "lon_v": float(b["lon"]),
                    "tooltip": f"{tid} ({a['vehicule_id']}) : {a['village_id']} → {b['village_id']}",
                }
            )

        if depot is not None and not grp.empty:
            dernier = grp.iloc[-1]
            liens.append(
                {
                    "site_id": dernier["village_id"],
                    "village_id": sid,
                    "role": "retour",
                    "lat_s": float(dernier["lat"]),
                    "lon_s": float(dernier["lon"]),
                    "lat_v": depot["lat"],
                    "lon_v": depot["lon"],
                    "tooltip": f"{tid} ({dernier['vehicule_id']}) : {dernier['village_id']} → {sid} (retour)",
                }
            )
    return {"noeuds": noeuds, "liens": liens}


def main() -> None:
    _, _, _, icone_mod, nom_mod, desc_mod = MODULES[7]

    scenarios_dispo = _lister_scenarios()
    if st.session_state.get("m7_scen_actif") not in scenarios_dispo:
        st.session_state["m7_scen_actif"] = scenarios_dispo[0]
    scen_courant = st.session_state["m7_scen_actif"]

    entrees_base, deps = _charger_entrees_defaut(scen_courant)
    toutes_ok = len(entrees_base) == len(ENTREES)
    a_secours = any(d["etat"] == "secours" for d in deps)

    def render_parametres() -> None:
        c1, c2 = st.columns(2, gap="medium")
        scen_actif = c1.selectbox(
            "Scénario à exécuter",
            scenarios_dispo,
            key="m7_scen_actif",
        )
        c2.checkbox(
            "Activer les contraintes horaires (fenêtres + retour ≤ 20h)",
            value=True,
            key="m7_avec_temps",
        )
        desc_sc = _charger_json_scenario(scen_actif).get("description", "")
        if desc_sc:
            st.caption(desc_sc)

        c3, c4, c5 = st.columns(3, gap="medium")
        c3.number_input(
            "Multiplicateur coût km",
            min_value=0.1,
            max_value=5.0,
            value=1.0,
            step=0.1,
            key="m7_mult_cout",
        )
        c4.number_input(
            "Limite temps solveur (s)",
            min_value=5,
            max_value=300,
            value=60,
            step=5,
            key="m7_time_limit",
        )
        c5.number_input(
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

        with st.expander("Import de données (remplace les fichiers par défaut)", icon=":material/upload_file:"):
            st.caption("Fichiers CSV UTF-8. Ils remplacent les fichiers par défaut pour cette session.")
            controles_import_csv(
                {
                    "vehicules": ENTREES["vehicules"],
                    "fenetres": ENTREES["fenetres"],
                },
                cle_prefixe="m7_imp",
                nb_colonnes=2,
            )

    def on_resoudre() -> None:
        scen_nom = st.session_state.get("m7_scen_actif", scenarios_dispo[0])
        scen_cfg = dict(_charger_json_scenario(scen_nom))
        coefs = scen_cfg.get("coefficients", {}) if isinstance(scen_cfg.get("coefficients"), dict) else {}
        cout_base = scen_cfg.get("cout_transport", coefs.get("cout_transport", 1.0))
        scen_cfg["cout_transport"] = float(cout_base) * float(st.session_state.get("m7_mult_cout", 1.0))
        pannes_ui = st.session_state.get("m7_veh_panne", [])
        if pannes_ui:
            scen_cfg["vehicules_indisponibles"] = list(
                set(scen_cfg.get("vehicules_indisponibles", []) + pannes_ui)
            )

        entrees_scen, _ = _charger_entrees_defaut(scen_nom)
        entrees_run = appliquer_scenario(entrees_scen, scen_cfg)
        params = {
            "avec_temps": bool(st.session_state.get("m7_avec_temps", True)),
            "time_limit": int(st.session_state.get("m7_time_limit", 60)),
            "mip_gap": float(st.session_state.get("m7_mip_gap", 1.0)) / 100.0,
        }
        with st.spinner("Résolution Gurobi en cours sur les 12 périodes..."):
            sortie = run(entrees_run, params)
        dossier_sortie = None
        if sortie.get("resultats") and any(
            isinstance(df, pd.DataFrame) and not df.empty for df in sortie["resultats"].values()
        ):
            dossier_sortie = _sauvegarder_sorties_m7(scen_nom, sortie["resultats"])

        st.session_state["m7_resultat"] = sortie
        st.session_state["m7_scenario_execute"] = scen_nom
        st.session_state["m7_dossier_sortie"] = str(dossier_sortie) if dossier_sortie else None
        k_map = {k["nom"]: k["valeur"] for k in sortie.get("kpi", [])}
        nb_t = k_map.get("nb_tournees")
        st.session_state.setdefault("historique", []).append(
            {
                "horodatage": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
                "module": "M7 Tournées",
                "scenario": scen_nom,
                "statut": sortie.get("status", "INCONNU"),
                "objectif": sortie.get("meta", {}).get("objectif"),
                "temps_s": sortie.get("meta", {}).get("temps_resolution_s"),
                "resume": f"{int(nb_t)} tournée(s)" if nb_t is not None else "—",
            }
        )
        st.rerun()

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
        scen_exec = st.session_state.get("m7_scenario_execute", scenarios_dispo[0])
        if scen_exec != scen_courant:
            afficher_avertissement(
                f"Résultats affichés : scénario « {scen_exec} ». "
                f"Cliquez sur « Résoudre » pour calculer « {scen_courant} »."
            )
        if statut == "OPTIMAL":
            afficher_succes(
                f"Résolution optimale sur {meta.get('periodes_resolues', 0)}/12 périodes "
                f"en {meta.get('temps_resolution_s', 0)} s (scénario : {scen_exec}). "
                f"Fichiers enregistrés dans outputs/{scen_exec}/module_7/."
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
                    "aide": k.get("description", ""),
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
                        "aide": k.get("description", ""),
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
            donnees_carte = _construire_donnees_carte(
                df_carte, per_sel, df_tournees=resultats.get("tournees")
            )
            carte_reseau(
                donnees_carte,
                hauteur=380,
                cle=f"m7_carte_{scen_exec}_{per_sel}_{len(donnees_carte.get('liens', []))}",
            )
            df_t_all = resultats.get("tournees")
            if isinstance(df_t_all, pd.DataFrame) and not df_t_all.empty:
                sub_t = df_t_all[df_t_all["tournee_id"].astype(str).str.startswith(f"T{per_sel:02d}_")]
                if not sub_t.empty:
                    itineraires = []
                    for tid, grp_t in sub_t.sort_values(["tournee_id", "ordre"]).groupby("tournee_id"):
                        sid = str(grp_t["site_id"].iloc[0])
                        veh = str(grp_t["vehicule_id"].iloc[0])
                        etapes_txt = " → ".join(
                            f"{r.village_id} ({int(r.heure_arrivee):02d}h{int(round((r.heure_arrivee % 1) * 60)):02d})"
                            for r in grp_t.itertuples()
                        )
                        itineraires.append(
                            {
                                "Tournée": tid,
                                "Véhicule": veh,
                                "Nb arrêts": len(grp_t),
                                "Itinéraire complet": f"{sid} → {etapes_txt} → {sid}",
                            }
                        )
                    afficher_tableau(
                        pd.DataFrame(itineraires),
                        titre=f"Itinéraires ordonnés — Période {per_sel}",
                    )

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("tab_m7"):
            sous_titre("Détail des tournées et coûts", "table_chart")
            onglet1, onglet2, onglet3 = st.tabs(
                ["Tournées (tournees.csv)", "Résumé par tournée", "Coûts mensuels (couts_transport.csv)"]
            )
            with onglet1:
                afficher_tableau(resultats.get("tournees"))
            with onglet2:
                afficher_tableau(resultats.get("resume_tournees"))
            with onglet3:
                afficher_tableau(resultats.get("couts_transport"))

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        with carte_contenu("export_m7"):
            sous_titre("Export des résultats", "download")
            zone_export(resultats, kpis, nom_fichier=f"m7_tournees_{scen_exec}")

    def sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not toutes_ok:
            return None
        noms = [ref] + [a for a in autres if a != ref]
        lignes = []
        with st.spinner("Calcul de la comparaison des scénarios..."):
            for nom in noms:
                cfg = _charger_json_scenario(nom)
                entrees_s, _ = _charger_entrees_defaut(nom)
                out = run(appliquer_scenario(entrees_s, cfg), {"time_limit": 60})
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
    if sortie_actuelle:
        statut_ui = code_depuis_solveur(sortie_actuelle["status"])
        lib_ui = sortie_actuelle["status"]
    elif not toutes_ok:
        statut_ui, lib_ui = "donnees_manquantes", "Données manquantes"
    elif a_secours:
        statut_ui, lib_ui = "donnees_fictives", "Prêt · fichier de secours"
    else:
        statut_ui, lib_ui = "pret", "Prêt à optimiser"

    if not toutes_ok:
        msg_etat = "Certains fichiers d'entrée sont manquants."
    elif a_secours:
        msg_etat = "Sortie M6 absente : le fichier de secours allocation_secours.csv est utilisé."
    else:
        msg_etat = "Toutes les entrées M7 sont disponibles."

    rendre_page_module(
        7,
        nom_mod,
        desc_mod,
        icone_mod=icone_mod,
        integre=True,
        statut_code=statut_ui,
        libelle_statut=lib_ui,
        message_etat=msg_etat,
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
