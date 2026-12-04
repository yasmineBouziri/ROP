"""Page IHM du Module 8 — Planning du personnel et investissements.

Connectée directement au modèle mathématique `modules/module_8.py` (aucune
logique d'optimisation dupliquée) et construite sur le gabarit commun
`rendre_page_module` et le design system de `ui/`.
"""

from __future__ import annotations

import copy
import datetime as dt
import html
import importlib.util
import json
from pathlib import Path
import re
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from config.settings import (
    OUTPUTS_DIR,
    PROJECT_ROOT,
    SCENARIOS_DIR,
)
from modules.module_8 import (
    CONVENTION_HORAIRE_DEFINITIVE,
    CONVENTION_HORAIRE_M7,
    ENTREES,
    TAMPON_TRANSITION_DEFAUT_MIN,
    ErreurValidationM8,
    comparer_scenarios,
    est_format_m7,
    filtrer_tournees_m7_par_periode,
    generer_besoins_depuis_tournees,
    run as executer_modele_m8,
)

SCENARIO_DEFAUT_M8 = "base"
from ui.components import (
    afficher_avertissement,
    afficher_donnees_indisponibles,
    afficher_erreur,
    afficher_graphique,
    afficher_succes,
    afficher_tableau,
    barre_kpi_unifiee,
    carte_contenu,
    controles_import_csv,
    formater,
    liste_kpi,
    rendre_page_module,
    sous_titre,
    zone_export,
)
from ui.theme import C, icone

_BUDGET_DEFAUT_DT = 60000.0

_LIBELLES_ENTREES = {
    "tournees": "Tournées de distribution",
    "personnel": "Personnel disponible",
    "besoins": "Besoins des tournées",
    "projets": "Projets d'investissement",
}

_COULEURS_ROLES = {
    "chauffeur": C["bleu"],
    "logisticien": C["vert"],
    "benevole": C["jaune"],
}

_LIBELLES_ETATS_TOURNEES = {
    "couverte": "Couverte",
    "effectif_reduit": "Effectif réduit",
    "abandonnee": "Abandonnée",
}

_STYLES_SECTIONS_M8 = f"""
<style>
.m8-bandeau {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 16px;
    border-radius: 12px;
    margin: 6px 0 12px 0;
}}
.m8-bandeau-gauche {{
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
}}
.m8-bandeau-ico {{
    width: 34px;
    height: 34px;
    border-radius: 9px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}
.m8-bandeau-ico .ms {{
    font-size: 20px;
}}
.m8-bandeau-titre {{
    font-size: 1.02rem;
    font-weight: 800;
    line-height: 1.2;
}}
.m8-bandeau-desc {{
    font-size: 0.83rem;
    color: {C["gris"]};
    margin-top: 2px;
}}
.m8-bandeau-tag {{
    font-size: 0.76rem;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
    white-space: nowrap;
}}
.m8-bandeau-global {{
    background: #F4F6F9;
    border: 1px solid #D8E0EB;
    border-left: 5px solid #475569;
}}
.m8-bandeau-global .m8-bandeau-ico {{
    background: #E2E8F0;
    color: #334155;
}}
.m8-bandeau-global .m8-bandeau-titre {{
    color: #1E293B;
}}
.m8-bandeau-global .m8-bandeau-tag {{
    background: #E2E8F0;
    color: #334155;
}}
.m8-bandeau-a {{
    background: {C["bleu_clair"]};
    border: 1px solid {C["bleu_bord"]};
    border-left: 5px solid {C["bleu"]};
}}
.m8-bandeau-a .m8-bandeau-ico {{
    background: {C["bleu"]};
    color: #FFFFFF;
}}
.m8-bandeau-a .m8-bandeau-titre {{
    color: {C["bleu_fonce"]};
}}
.m8-bandeau-a .m8-bandeau-tag {{
    background: #FFFFFF;
    color: {C["bleu"]};
    border: 1px solid {C["bleu_bord"]};
}}
.m8-bandeau-b {{
    background: {C["vert_clair"]};
    border: 1px solid #B7E4C7;
    border-left: 5px solid {C["vert"]};
}}
.m8-bandeau-b .m8-bandeau-ico {{
    background: {C["vert"]};
    color: #FFFFFF;
}}
.m8-bandeau-b .m8-bandeau-titre {{
    color: #1B5E38;
}}
.m8-bandeau-b .m8-bandeau-tag {{
    background: #FFFFFF;
    color: #1B5E38;
    border: 1px solid #B7E4C7;
}}
.st-key-m8_zone_a {{
    border-left: 3px solid {C["bleu"]};
    padding-left: 14px;
    margin-top: 16px;
}}
.st-key-m8_zone_b {{
    border-left: 3px solid {C["vert"]};
    padding-left: 14px;
    margin-top: 18px;
}}
</style>
"""


def _bandeau_section_html(
    variante: str,
    titre: str,
    description: str,
    ic: str,
    tag: str,
) -> None:
    """Affiche un bandeau visuel distinct pour Global (neutre), Partie A (bleu) ou Partie B (vert)."""
    st.markdown(
        f'<div class="m8-bandeau m8-bandeau-{html.escape(variante)}">'
        f'<div class="m8-bandeau-gauche">'
        f'<div class="m8-bandeau-ico">{icone(ic)}</div>'
        f'<div>'
        f'<div class="m8-bandeau-titre">{html.escape(titre)}</div>'
        f'<div class="m8-bandeau-desc">{html.escape(description)}</div>'
        f'</div>'
        f'</div>'
        f'<span class="m8-bandeau-tag">{html.escape(tag)}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _slug_scenario(nom: str) -> str:
    """Nettoie un nom de scénario pour l'enregistrement JSON."""
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", nom.strip().lower()).strip("_")


def _gurobi_disponible() -> bool:
    """Indique si le package gurobipy est importable dans l'environnement."""
    return importlib.util.find_spec("gurobipy") is not None


def _kpi_map(kpi_list: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Indexe la liste `res['kpi']` par nom d'indicateur."""
    return {str(item["nom"]): item for item in kpi_list if "nom" in item}


def _chemin_relatif(chemin: Path) -> str:
    """Retourne un chemin lisible relatif à la racine du projet si possible."""
    try:
        return str(chemin.relative_to(PROJECT_ROOT)).replace("\\", "/")
    except ValueError:
        return str(chemin).replace("\\", "/")


def _resoudre_source_entree(
    cle: str,
    spec: dict[str, Any],
    scenario_actif: str,
) -> tuple[Path | None, str, str]:
    """Détermine le fichier disque à charger pour une entrée M8."""
    if cle == "tournees":
        candidats = [
            (
                OUTPUTS_DIR / (_slug_scenario(scenario_actif) or SCENARIO_DEFAUT_M8) / "module_7" / "tournees.csv",
                "ok",
                f"Module M7 ({scenario_actif})",
            ),
            (
                OUTPUTS_DIR / "base7" / "module_7" / "tournees.csv",
                "ok",
                "Module M7 (base7)",
            ),
            (
                OUTPUTS_DIR / "base" / "module_7" / "tournees.csv",
                "ok",
                "Module M7 (base)",
            ),
            (
                PROJECT_ROOT / str(spec["source"]),
                "ok",
                "Module M7",
            ),
            (
                PROJECT_ROOT / str(spec["secours"]),
                "secours",
                "Jeu de test autonome M8",
            ),
        ]
        for chemin, etat, prod in candidats:
            if chemin.exists():
                return chemin, etat, prod
        return PROJECT_ROOT / str(spec["source"]), "manquant", "Module M7 ou jeu de test M8"

    chemin = PROJECT_ROOT / str(spec["source"])
    if chemin.exists():
        return chemin, "ok", "Données M8"
    return chemin, "manquant", "Données M8"


def _colonnes_obligatoires_entree(cle: str, spec: dict[str, Any]) -> list[str]:
    """Retourne les colonnes obligatoires vérifiées par le modèle M8."""
    if cle == "besoins":
        return ["tournee_id", "role", "nombre_souhaite", "nombre_minimal"]
    return list(spec.get("colonnes", []))


def charger_entrees_m8(
    scenario_actif: str = SCENARIO_DEFAUT_M8,
    uploads: dict[str, Any] | None = None,
    periode_m7: int | None = None,
) -> dict[str, Any]:
    """Charge les entrées CSV de M8 et inspecte précisément les dépendances."""
    uploads = uploads or {}
    entrees: dict[str, pd.DataFrame] = {}
    dependances: list[dict[str, str]] = []
    producteurs: dict[str, str] = {}
    erreurs: list[str] = []
    utilise_secours = False

    for cle, spec in ENTREES.items():
        cols_attendues = list(spec.get("colonnes", []))
        cols_obligatoires = _colonnes_obligatoires_entree(cle, spec)
        fichier_up = uploads.get(cle)

        df: pd.DataFrame | None = None
        etat = "manquant"
        chemin_aff = str(spec["source"])
        producteur = "Données M8"

        if fichier_up is not None:
            chemin_aff = f"Import CSV ({getattr(fichier_up, 'name', f'{cle}.csv')})"
            producteur = "Import utilisateur"
            try:
                if hasattr(fichier_up, "seek"):
                    fichier_up.seek(0)
                df = pd.read_csv(fichier_up)
                etat = "ok"
            except Exception as exc:
                erreurs.append(
                    f"Lecture impossible pour '{cle}' ({chemin_aff}) : {exc}. "
                    f"Colonnes attendues : {', '.join(cols_attendues)}."
                )
        else:
            chemin, etat_trouve, producteur = _resoudre_source_entree(
                cle, spec, scenario_actif
            )
            chemin_aff = _chemin_relatif(chemin) if chemin is not None else str(spec["source"])
            if etat_trouve == "manquant" or chemin is None or not chemin.exists():
                secours_info = (
                    f" ou {spec['secours']}" if spec.get("secours") else ""
                )
                erreurs.append(
                    f"Fichier manquant pour '{_LIBELLES_ENTREES[cle]}' : "
                    f"{spec['source']}{secours_info}. "
                    f"Colonnes attendues : {', '.join(cols_attendues)}."
                )
            else:
                try:
                    df = pd.read_csv(chemin)
                    etat = etat_trouve
                    if etat == "secours":
                        utilise_secours = True
                except Exception as exc:
                    erreurs.append(
                        f"Lecture impossible pour '{_LIBELLES_ENTREES[cle]}' ({chemin_aff}) : {exc}. "
                        f"Colonnes attendues : {', '.join(cols_attendues)}."
                    )

        if df is not None:
            manquantes = [c for c in cols_obligatoires if c not in df.columns]
            if manquantes:
                etat = "manquant"
                erreurs.append(
                    f"Colonnes manquantes dans {chemin_aff} ({_LIBELLES_ENTREES[cle]}) : "
                    f"{', '.join(manquantes)}. "
                    f"Colonnes attendues : {', '.join(cols_attendues)}."
                )
            else:
                entrees[cle] = df

        dependances.append({"nom": cle, "etat": etat, "chemin": chemin_aff})
        producteurs[cle] = producteur

    pret = len(erreurs) == 0 and len(entrees) == len(ENTREES)
    format_m7 = False
    periodes_m7: list[int] = []
    besoins_auto_m7 = False
    if pret and est_format_m7(entrees.get("tournees")):
        format_m7 = True
        df_t_filtree, periodes_m7 = filtrer_tournees_m7_par_periode(
            entrees["tournees"], periode_m7
        )
        entrees["tournees"] = df_t_filtree
        tids_t = set(df_t_filtree["tournee_id"].astype(str).str.strip())
        tids_b = set(entrees["besoins"]["tournee_id"].astype(str).str.strip())
        if tids_t != tids_b:
            entrees["besoins"] = generer_besoins_depuis_tournees(
                df_t_filtree, entrees["besoins"]
            )
            besoins_auto_m7 = True

    return {
        "entrees": entrees,
        "dependances": dependances,
        "producteurs": producteurs,
        "erreurs": erreurs,
        "utilise_secours": utilise_secours,
        "est_format_m7": format_m7,
        "periodes_m7": periodes_m7,
        "besoins_auto_m7": besoins_auto_m7,
        "convention_horaire": (
            CONVENTION_HORAIRE_M7 if format_m7 else CONVENTION_HORAIRE_DEFINITIVE
        ),
        "pret": pret,
    }


def charger_scenarios_enregistres_m8() -> dict[str, dict[str, Any]]:
    """Lit les scénarios JSON compatibles M8 présents dans `scenarios/`."""
    catalogue: dict[str, dict[str, Any]] = {}
    if not SCENARIOS_DIR.exists():
        return catalogue
    for chemin in sorted(SCENARIOS_DIR.glob("*.json")):
        try:
            contenu = json.loads(chemin.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(contenu, dict):
            continue
        portee = str(contenu.get("portee", "commun"))
        if (
            portee in ("module_8", "m8")
            or contenu.get("module") == 8
            or "module_8" in contenu.get("modules", {})
            or (portee == "commun" and isinstance(contenu.get("params"), dict))
        ):
            catalogue[chemin.stem] = contenu
    return catalogue


def enregistrer_scenario_m8(
    nom: str,
    description: str,
    params: dict[str, Any],
    modifications_entrees: dict[str, Any] | None = None,
) -> Path:
    """Enregistre un scénario JSON réutilisable pour M8 dans `scenarios/`."""
    slug = _slug_scenario(nom)
    if not slug:
        raise ValueError("Le nom du scénario ne peut pas être vide.")
    SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    chemin = SCENARIOS_DIR / f"{slug}.json"
    charge: dict[str, Any] = {
        "nom": slug,
        "module": 8,
        "portee": "module_8",
        "description": description.strip() or f"Scénario Module 8 ({slug})",
        "cree_le": dt.datetime.now().isoformat(timespec="seconds"),
        "params": params,
    }
    if modifications_entrees:
        charge["modifications"] = modifications_entrees
    chemin.write_text(json.dumps(charge, indent=2, ensure_ascii=False), encoding="utf-8")
    return chemin


def sauvegarder_sorties_m8(scenario: str, resultats: dict[str, pd.DataFrame]) -> Path:
    """Persiste les DataFrames de résultats dans `outputs/<scenario>/module_8/`."""
    nom_dossier = _slug_scenario(scenario) or SCENARIO_DEFAUT_M8
    dossier = OUTPUTS_DIR / ("base" if nom_dossier == "base8" else nom_dossier) / "module_8"
    dossier.mkdir(parents=True, exist_ok=True)
    for nom, df in resultats.items():
        if isinstance(df, pd.DataFrame):
            df.to_csv(dossier / f"{nom}.csv", index=False, encoding="utf-8")
    return dossier


def catalogue_scenarios_m8(
    scenarios_json: dict[str, dict[str, Any]] | None = None,
    df_personnel: pd.DataFrame | None = None,
) -> dict[str, dict[str, Any]]:
    """Construit le catalogue unifié à partir des fichiers JSON de `scenarios/`.

    La page M8 (sélection et comparaison) et la Bibliothèque des scénarios
    partagent ainsi exactement la même source de vérité sur disque.
    """
    del df_personnel  # conservé dans la signature pour compatibilité
    scenarios_json = scenarios_json or {}
    catalogue: dict[str, dict[str, Any]] = {}

    def _entree_depuis_json(nom: str, contenu: dict[str, Any]) -> dict[str, Any]:
        mods: dict[str, Any] = {}
        if isinstance(contenu.get("params"), dict):
            mods.update(contenu["params"])
        if isinstance(contenu.get("modules", {}).get("module_8"), dict):
            mods.update(contenu["modules"]["module_8"])
        if isinstance(contenu.get("modifications"), dict):
            mods.update(contenu["modifications"])
        return {
            "libelle": str(contenu.get("description") or nom),
            "modifications": mods,
        }

    if SCENARIO_DEFAUT_M8 in scenarios_json:
        catalogue[SCENARIO_DEFAUT_M8] = _entree_depuis_json(
            SCENARIO_DEFAUT_M8, scenarios_json[SCENARIO_DEFAUT_M8]
        )
    elif "base" in scenarios_json:
        catalogue[SCENARIO_DEFAUT_M8] = _entree_depuis_json(
            SCENARIO_DEFAUT_M8, scenarios_json["base"]
        )
    else:
        catalogue[SCENARIO_DEFAUT_M8] = {
            "libelle": "Configuration standard (60 000 DT · tampon 60 min)",
            "modifications": {},
        }

    for nom, contenu in scenarios_json.items():
        if nom in (SCENARIO_DEFAUT_M8, "base"):
            continue
        catalogue[nom] = _entree_depuis_json(nom, contenu)

    return catalogue


def preparer_entrees_scenario_m8(
    entrees_base: dict[str, pd.DataFrame],
    nom_scenario: str,
    catalogue: dict[str, dict[str, Any]],
) -> dict[str, pd.DataFrame]:
    """Applique en mémoire les modifications d'entrées d'un scénario avant `run()`.

    Ne modifie aucun fichier CSV sur disque et laisse les données intactes si le
    scénario ne comporte que des modifications de paramètres.
    """
    entrees_sc = {k: df.copy() for k, df in entrees_base.items()}
    mods = copy.deepcopy(catalogue.get(nom_scenario, {}).get("modifications", {}))

    if "facteur_souhaite" in mods and "besoins" in entrees_sc:
        fac = float(mods["facteur_souhaite"])
        entrees_sc["besoins"]["nombre_souhaite"] = (
            (entrees_sc["besoins"]["nombre_souhaite"] * fac)
            .round()
            .astype(int)
            .clip(lower=0)
        )
        entrees_sc["besoins"]["nombre_minimal"] = entrees_sc["besoins"][
            ["nombre_minimal", "nombre_souhaite"]
        ].min(axis=1)

    if "facteur_minimal" in mods and "besoins" in entrees_sc:
        fac_m = float(mods["facteur_minimal"])
        entrees_sc["besoins"]["nombre_minimal"] = (
            (entrees_sc["besoins"]["nombre_minimal"] * fac_m)
            .round()
            .astype(int)
            .clip(lower=0)
        )
        entrees_sc["besoins"]["nombre_souhaite"] = entrees_sc["besoins"][
            ["nombre_souhaite", "nombre_minimal"]
        ].max(axis=1)

    if "personnes_indisponibles" in mods and "personnel" in entrees_sc:
        indispos = {str(p).strip() for p in mods["personnes_indisponibles"]}
        entrees_sc["personnel"] = entrees_sc["personnel"][
            ~entrees_sc["personnel"]["personne_id"].astype(str).str.strip().isin(indispos)
        ].reset_index(drop=True)

    return entrees_sc


def _resume_hypotheses_entrees_scenario(
    nom_scenario: str,
    catalogue: dict[str, dict[str, Any]],
) -> str | None:
    """Décrit les éventuelles adaptations de données d'entrée appliquées par un scénario."""
    mods = catalogue.get(nom_scenario, {}).get("modifications", {})
    notes: list[str] = []
    if "facteur_souhaite" in mods:
        notes.append(f"besoins souhaités × {mods['facteur_souhaite']}")
    if "facteur_minimal" in mods:
        notes.append(f"besoins minimaux × {mods['facteur_minimal']}")
    if "personnes_indisponibles" in mods:
        notes.append(
            "personnes exclues : " + ", ".join(str(p) for p in mods["personnes_indisponibles"])
        )
    if not notes:
        return None
    return "Hypothèse de données du scénario : " + " · ".join(notes) + " (en mémoire)."


def statut_badge_depuis_resultat(res: dict[str, Any]) -> tuple[str, str]:
    """Traduit le dictionnaire retourné par `module_8.run()` en (code_badge, libellé)."""
    status = str(res.get("status", "")).upper()
    if status == "OPTIMAL":
        return "optimal", "Optimal · 100 % couvert"
    if status == "OPTIMAL_EFFECTIF_REDUIT":
        return "donnees_fictives", "Optimal · effectif réduit"
    if status == "OPTIMAL_PARTIEL":
        return "donnees_fictives", "Optimal · couverture partielle"
    if status == "OPTIMAL_AUCUNE_TOURNEE_COUVERTE":
        return "infaisable", "Aucune tournée couverte"
    if status == "TIME_LIMIT":
        return "limite_temps", "Limite de temps atteinte"
    if status == "SUBOPTIMAL":
        return "limite_temps", "Solution sous-optimale"
    if status.startswith("PARTIEL_"):
        return "limite_temps", f"Résultat partiel ({status})"
    if status in ("INFEASIBLE", "INF_OR_UNBD", "UNBOUNDED"):
        return "infaisable", f"Infaisable ({status})"
    if status == "ERREUR_EXECUTION":
        return "erreur", "Erreur d'exécution"
    return "erreur", status or "Erreur"


def selectionner_kpis_globaux(
    res: dict[str, Any],
    scenario_execute: str = SCENARIO_DEFAUT_M8,
) -> list[dict[str, Any]]:
    """Sélectionne 4 KPIs globaux synthétiques (vue générale neutre de M8)."""
    k = _kpi_map(res.get("kpi", []))
    meta = res.get("meta", {})
    pers_meta = meta.get("personnel", {})
    inv_meta = meta.get("investissements", {})

    def _val(nom: str, defaut: Any = None) -> Any:
        return k[nom]["valeur"] if nom in k else defaut

    _, lib_statut = statut_badge_depuis_resultat(res)
    temps_total = meta.get("temps_resolution_s", 0.0)
    t_a = pers_meta.get("temps_resolution_s")
    t_b = inv_meta.get("temps_resolution_s")
    comp_temps = (
        f"A : {t_a:.2f} s · B : {t_b:.2f} s"
        if t_a is not None and t_b is not None
        else f"Scénario : {scenario_execute}"
    )

    taux_couv = _val("taux_couverture_besoins")
    cout_mo = _val("cout_main_oeuvre")
    t_maint = _val("tournees_maintenues")
    t_aband = _val("tournees_abandonnees")
    t_tot = (
        int(t_maint) + int(t_aband)
        if t_maint is not None and t_aband is not None
        else None
    )
    comp_a = (
        f"{t_maint}/{t_tot} tournées · {formater(cout_mo, 'DT')}"
        if t_tot is not None
        else formater(cout_mo, "DT")
    )

    gain_inv = _val("gain_estime_investissements")
    b_util = _val("budget_utilise")
    b_disp = _val("budget_disponible")
    comp_b = (
        f"Engagé : {formater(b_util, 'DT')} / {formater(b_disp, 'DT')}"
        if b_util is not None and b_disp is not None
        else ""
    )

    return [
        {
            "titre": "Statut du module",
            "valeur": lib_statut,
            "complement": f"Scénario : {scenario_execute}",
            "aide": "État combiné des deux sous-modèles résolus indépendamment.",
        },
        {
            "titre": "Synthèse Personnel (A)",
            "valeur": formater(taux_couv, "%"),
            "complement": comp_a,
            "aide": "Performance globale de la Partie A : couverture des postes et coût salarial.",
        },
        {
            "titre": "Synthèse Investissements (B)",
            "valeur": formater(gain_inv, "DT"),
            "complement": comp_b,
            "aide": "Performance globale de la Partie B : gain estimé sous contrainte budgétaire.",
        },
        {
            "titre": "Temps de résolution",
            "valeur": f"{float(temps_total):.2f} s",
            "complement": comp_temps,
            "aide": "Durée cumulée de résolution des deux PLNE sous Gurobi.",
        },
    ]


def selectionner_kpis_partie_a(res: dict[str, Any]) -> list[dict[str, Any]]:
    """Sélectionne les KPIs dédiés au Problème A (Affectation du personnel)."""
    k = _kpi_map(res.get("kpi", []))

    def _val(nom: str, defaut: Any = None) -> Any:
        return k[nom]["valeur"] if nom in k else defaut

    taux_couv = _val("taux_couverture_besoins")
    postes_sat = _val("postes_souhaites_satisfaits")
    non_couv = _val("besoins_non_couverts_total")
    postes_min = _val("postes_minimaux_satisfaits")
    postes_souh = (
        int(postes_sat) + int(non_couv)
        if postes_sat is not None and non_couv is not None
        else None
    )
    comp_couv = (
        f"{postes_sat} / {postes_souh} souhaités · {postes_min} min"
        if postes_souh is not None
        else ""
    )

    t_aband = _val("tournees_abandonnees")
    t_maint = _val("tournees_maintenues")
    t_red = _val("tournees_reduites")
    comp_tours = ""
    if t_maint is not None:
        comp_tours = f"{t_maint} maintenue(s)"
        if t_red:
            comp_tours += f" · {t_red} réduite(s)"

    taux_util = _val("taux_utilisation_disponibilites")
    h_aff = _val("heures_totales_affectees")
    h_dispo = _val("heures_disponibles_horizon")
    comp_util = (
        f"{formater(h_aff, 'h')} / {formater(h_dispo, 'h')} dispo"
        if h_aff is not None and h_dispo is not None
        else ""
    )

    nb_pers = _val("nb_personnes_affectees")
    cout_mo = _val("cout_main_oeuvre")

    return [
        {
            "titre": "Couverture des besoins",
            "valeur": formater(taux_couv, "%"),
            "complement": comp_couv,
            "aide": "Part des postes souhaités couverts sur l'ensemble des tournées et rôles.",
        },
        {
            "titre": "Tournées sans affectation",
            "valeur": formater(t_aband, "tournée(s)"),
            "complement": comp_tours,
            "aide": "Tournées abandonnées faute d'atteindre le seuil minimal requis.",
        },
        {
            "titre": "Utilisation des disponibilités",
            "valeur": formater(taux_util, "%"),
            "complement": comp_util,
            "aide": "Heures affectées rapportées aux disponibilités réelles sur l'horizon.",
        },
        {
            "titre": "Personnel mobilisé",
            "valeur": formater(nb_pers, "pers."),
            "complement": f"Coût salarial : {formater(cout_mo, 'DT')}",
            "aide": "Nombre distinct de personnes affectées et coût de main-d'œuvre total.",
        },
    ]


def selectionner_kpis_partie_b(
    res: dict[str, Any],
    nb_projets_total: int,
) -> list[dict[str, Any]]:
    """Sélectionne les KPIs dédiés au Problème B (Sélection des investissements)."""
    k = _kpi_map(res.get("kpi", []))

    def _val(nom: str, defaut: Any = None) -> Any:
        return k[nom]["valeur"] if nom in k else defaut

    b_util = _val("budget_utilise")
    b_rest = _val("budget_restant")
    b_disp = _val("budget_disponible")
    pct_b = (
        round(100.0 * float(b_util) / float(b_disp), 1)
        if b_util is not None and b_disp not in (None, 0)
        else None
    )
    comp_util = (
        f"{formater(pct_b, '%')} de {formater(b_disp, 'DT')}"
        if pct_b is not None
        else f"Sur {formater(b_disp, 'DT')}"
    )

    nb_ret = _val("nb_projets_retenus")
    nb_non_ret = (
        max(0, int(nb_projets_total) - int(nb_ret))
        if nb_ret is not None
        else None
    )
    comp_ret = (
        f"{nb_non_ret} non retenu(s)"
        if nb_non_ret is not None
        else ""
    )

    gain_inv = _val("gain_estime_investissements")

    return [
        {
            "titre": "Budget utilisé",
            "valeur": formater(b_util, "DT"),
            "complement": comp_util,
            "aide": "Somme des coûts des projets d'investissement retenus.",
        },
        {
            "titre": "Budget restant",
            "valeur": formater(b_rest, "DT"),
            "complement": f"Plafond : {formater(b_disp, 'DT')}",
            "aide": "Marge budgétaire non consommée après sélection optimale.",
        },
        {
            "titre": "Investissements retenus",
            "valeur": f"{formater(nb_ret)} / {nb_projets_total}",
            "complement": comp_ret,
            "aide": "Part du portefeuille de projets sélectionnée sous budget.",
        },
        {
            "titre": "Gain estimé total",
            "valeur": formater(gain_inv, "DT"),
            "complement": "Estimation prévisionnelle",
            "aide": "Gain estimé cumulé des projets retenus (prévision non garantie).",
        },
    ]


def selectionner_kpis_principaux(
    res: dict[str, Any],
    nb_projets_total: int,
) -> list[dict[str, Any]]:
    """Retourne les KPIs décisionnels de synthèse (compatibilité)."""
    k = _kpi_map(res.get("kpi", []))

    def _val(nom: str, defaut: Any = None) -> Any:
        return k[nom]["valeur"] if nom in k else defaut

    taux_couv = _val("taux_couverture_besoins")
    postes_sat = _val("postes_souhaites_satisfaits")
    non_couv = _val("besoins_non_couverts_total")
    cout_mo = _val("cout_main_oeuvre")
    postes_souh = (
        int(postes_sat) + int(non_couv)
        if postes_sat is not None and non_couv is not None
        else None
    )
    comp_couv = (
        f"{postes_sat} / {postes_souh} postes · MO : {formater(cout_mo, 'DT')}"
        if postes_souh is not None
        else ""
    )

    t_aband = _val("tournees_abandonnees")
    t_maint = _val("tournees_maintenues")
    t_red = _val("tournees_reduites")
    comp_tours = ""
    if t_maint is not None:
        comp_tours = f"{t_maint} maintenue(s)"
        if t_red:
            comp_tours += f" · {t_red} réduite(s)"

    taux_util = _val("taux_utilisation_disponibilites")
    h_aff = _val("heures_totales_affectees")
    h_dispo = _val("heures_disponibles_horizon")
    nb_pers = _val("nb_personnes_affectees")
    comp_util = (
        f"{formater(h_aff, 'h')} / {formater(h_dispo, 'h')} · {nb_pers} pers."
        if h_aff is not None and h_dispo is not None
        else ""
    )

    b_util = _val("budget_utilise")
    b_rest = _val("budget_restant")
    b_dispo = _val("budget_disponible")
    comp_budget = (
        f"Restant : {formater(b_rest, 'DT')} / {formater(b_dispo, 'DT')}"
        if b_rest is not None and b_dispo is not None
        else ""
    )

    gain_inv = _val("gain_estime_investissements")
    nb_ret = _val("nb_projets_retenus")
    comp_gain = (
        f"{nb_ret} / {nb_projets_total} projet(s) retenu(s)"
        if nb_ret is not None
        else ""
    )

    return [
        {
            "titre": "Couverture des besoins",
            "valeur": formater(taux_couv, "%"),
            "complement": comp_couv,
            "aide": "Part des postes souhaités couverts sur les tournées.",
        },
        {
            "titre": "Tournées sans affectation",
            "valeur": formater(t_aband, "tournée(s)"),
            "complement": comp_tours,
            "aide": "Tournées abandonnées faute d'atteindre l'effectif minimal requis.",
        },
        {
            "titre": "Utilisation des heures",
            "valeur": formater(taux_util, "%"),
            "complement": comp_util,
            "aide": "Ratio entre heures affectées et disponibilités réelles sur l'horizon.",
        },
        {
            "titre": "Budget investi",
            "valeur": formater(b_util, "DT"),
            "complement": comp_budget,
            "aide": "Montant engagé sur les projets sélectionnés par rapport au budget.",
        },
        {
            "titre": "Gain estimé retenu",
            "valeur": formater(gain_inv, "DT"),
            "complement": comp_gain,
            "aide": "Bénéfice prévisionnel cumulé des investissements retenus.",
        },
    ]


def _formater_axe_heures(debut_h: float, fin_h: float) -> tuple[list[float], list[str]]:
    """Génère des graduations horaires lisibles 'HH:MM' pour le Gantt."""
    h_min = max(0, int(debut_h // 1))
    h_max = min(24, int(-(-fin_h // 1)) + 1)
    vals = [float(h) for h in range(h_min, h_max + 1)]
    labels = [f"{h:02d}:00" for h in range(h_min, h_max + 1)]
    return vals, labels


def construire_figure_gantt_m8(
    gantt_data: dict[str, pd.DataFrame],
    df_personnel: pd.DataFrame | None = None,
) -> go.Figure | None:
    """Construit la figure Plotly du planning Gantt à partir des données réelles du solveur."""
    df_trav = gantt_data.get("barres_travail")
    df_trans = gantt_data.get("transitions_reelles")
    if not isinstance(df_trav, pd.DataFrame) or df_trav.empty:
        return None

    noms_pers: dict[str, str] = {}
    if isinstance(df_personnel, pd.DataFrame) and {"personne_id", "nom"} <= set(df_personnel.columns):
        noms_pers = dict(
            zip(df_personnel["personne_id"].astype(str), df_personnel["nom"].astype(str))
        )

    def _lib_pers(pid: str) -> str:
        nom = noms_pers.get(pid)
        return f"{pid} · {nom}" if nom else pid

    fig = go.Figure()
    legendes_vues: set[str] = set()

    for _, r in df_trav.iterrows():
        role = str(r["role"])
        pid = str(r["personne_id"])
        aff_leg = role not in legendes_vues
        legendes_vues.add(role)
        fig.add_trace(
            go.Bar(
                x=[float(r["duree_h"])],
                y=[_lib_pers(pid)],
                base=[float(r["debut_h"])],
                orientation="h",
                name=role.capitalize(),
                legendgroup=role,
                showlegend=aff_leg,
                marker_color=_COULEURS_ROLES.get(role, C["bleu"]),
                text=f"{r['tournee_id']} ({r['site_id']})",
                textposition="inside",
                insidetextanchor="middle",
                hovertemplate=(
                    f"<b>{_lib_pers(pid)}</b><br>"
                    f"Tournée : {r['tournee_id']} (site {r['site_id']})<br>"
                    f"Rôle : {role}<br>"
                    f"Créneau : {r['creneau']} ({r['duree_h']:.2f} h)"
                    "<extra></extra>"
                ),
            )
        )

    if isinstance(df_trans, pd.DataFrame) and not df_trans.empty:
        for idx, t in df_trans.iterrows():
            pid = str(t["personne_id"])
            fig.add_trace(
                go.Bar(
                    x=[float(t["tampon_requis_min"]) / 60.0],
                    y=[_lib_pers(pid)],
                    base=[float(t["debut_h"])],
                    orientation="h",
                    name="Tampon de transition",
                    legendgroup="transition",
                    showlegend=(idx == 0),
                    marker=dict(
                        color="rgba(240, 138, 36, 0.35)",
                        line=dict(color=C["orange"], width=1),
                    ),
                    hovertemplate=(
                        f"<b>{_lib_pers(pid)}</b><br>"
                        f"Transition : {t['tournee_precedente']} → {t['tournee_suivante']}<br>"
                        f"Tampon requis : {t['tampon_requis_min']:.0f} min<br>"
                        f"Écart réel : {t['ecart_reel_min']:.0f} min"
                        "<extra></extra>"
                    ),
                )
            )

    tick_vals, tick_txt = _formater_axe_heures(
        float(df_trav["debut_h"].min()),
        float(df_trav["fin_h"].max()),
    )
    nb_pers = max(1, int(df_trav["personne_id"].nunique()))
    hauteur = max(320, 120 + nb_pers * 42)
    fig.update_layout(
        barmode="overlay",
        height=hauteur,
        xaxis_title="Horaire de la journée",
        yaxis_title="",
        xaxis=dict(tickvals=tick_vals, ticktext=tick_txt),
        yaxis=dict(autorange="reversed"),
        legend_title_text="",
    )
    return fig


def _enrichir_libelles_investissements(
    df_inv: pd.DataFrame,
    df_projets: pd.DataFrame | None,
) -> pd.DataFrame:
    """Ajoute les libellés d'affichage depuis `projets` sans altérer les valeurs numériques."""
    df = df_inv.copy()
    if isinstance(df_projets, pd.DataFrame) and {"projet_id", "nom"} <= set(df_projets.columns):
        cols = ["projet_id", "nom"]
        if "categorie" in df_projets.columns:
            cols.append("categorie")
        df = df.merge(df_projets[cols].drop_duplicates(), on="projet_id", how="left")
        df["libelle"] = df.apply(
            lambda r: f"{r['projet_id']} · {r['nom']}" if pd.notna(r.get("nom")) else str(r["projet_id"]),
            axis=1,
        )
    else:
        df["libelle"] = df["projet_id"].astype(str)
    return df


def construire_figure_scatter_investissements_m8(
    df_inv: pd.DataFrame,
    df_projets: pd.DataFrame | None = None,
) -> go.Figure | None:
    """Construit le scatter plot interactif Coût vs Gain estimé des projets.

    Utilise exclusivement les colonnes réelles retournées par le modèle
    (`projet_id`, `retenu`, `cout_dt`, `gain_estime_dt`) et le nom éventuel
    du projet dans `projets` pour le survol.
    """
    requis = {"projet_id", "retenu", "cout_dt", "gain_estime_dt"}
    if not isinstance(df_inv, pd.DataFrame) or df_inv.empty or not (requis <= set(df_inv.columns)):
        return None

    df = _enrichir_libelles_investissements(df_inv, df_projets)
    retenus_mask = df["retenu"] == 1

    fig = go.Figure()
    specs_series = (
        (True, "Retenu", C["vert"], "circle", 14, "#14532D"),
        (False, "Non retenu", "#94A3B8", "diamond", 12, "#475569"),
    )
    for est_retenu, label, couleur, symbole, taille, bord in specs_series:
        sub = df[retenus_mask if est_retenu else ~retenus_mask]
        if sub.empty:
            continue
        customdata = [
            [
                str(r["projet_id"]),
                str(r.get("nom", r["projet_id"])),
                label,
                formater(float(r["cout_dt"]), "DT"),
                formater(float(r["gain_estime_dt"]), "DT"),
            ]
            for _, r in sub.iterrows()
        ]
        fig.add_trace(
            go.Scatter(
                x=sub["cout_dt"],
                y=sub["gain_estime_dt"],
                mode="markers+text",
                name=label,
                text=sub["projet_id"],
                textposition="top center",
                textfont=dict(size=11, color=C["texte"]),
                marker=dict(
                    size=taille,
                    color=couleur,
                    symbol=symbole,
                    line=dict(color=bord, width=1.5),
                    opacity=0.92,
                ),
                customdata=customdata,
                hovertemplate=(
                    "<b>%{customdata[0]} · %{customdata[1]}</b><br>"
                    "Décision : %{customdata[2]}<br>"
                    "Coût : %{customdata[3]}<br>"
                    "Gain estimé : %{customdata[4]}"
                    "<extra></extra>"
                ),
            )
        )

    x_max = float(df["cout_dt"].max()) if not df.empty else 1.0
    y_max = float(df["gain_estime_dt"].max()) if not df.empty else 1.0
    fig.update_layout(
        height=390,
        margin=dict(l=16, r=20, t=54, b=42),
        xaxis=dict(title="Coût du projet (DT)", range=[-0.05 * x_max, x_max * 1.12]),
        yaxis=dict(title="Gain estimé (DT)", range=[min(0.0, float(df["gain_estime_dt"].min()) * 1.1), y_max * 1.15]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""),
        hovermode="closest",
    )
    return fig


def construire_figure_investissements_m8(
    df_inv: pd.DataFrame,
    df_projets: pd.DataFrame | None = None,
) -> go.Figure | None:
    """Construit la vue coûts vs gains des projets retenus et non retenus."""
    if not isinstance(df_inv, pd.DataFrame) or df_inv.empty:
        return None

    df = _enrichir_libelles_investissements(df_inv, df_projets)
    df = df.sort_values(["retenu", "gain_estime_dt"], ascending=[False, True]).reset_index(drop=True)
    retenus_mask = df["retenu"] == 1

    fig = go.Figure()
    for est_retenu, label, coul_gain, coul_cout in (
        (True, "Gain estimé (retenu)", C["vert"], "#1B5E38"),
        (False, "Gain estimé (non retenu)", "#CBD5E1", "#94A3B8"),
    ):
        sub = df[retenus_mask if est_retenu else ~retenus_mask]
        if sub.empty:
            continue
        statut_txt = "Retenu" if est_retenu else "Non retenu"
        fig.add_trace(
            go.Bar(
                y=sub["libelle"],
                x=sub["gain_estime_dt"],
                orientation="h",
                name=label,
                marker_color=coul_gain,
                hovertemplate=(
                    f"<b>%{{y}}</b> ({statut_txt})<br>"
                    "Gain estimé : %{x:,.0f} DT<extra></extra>"
                ),
            )
        )
        fig.add_trace(
            go.Bar(
                y=sub["libelle"],
                x=sub["cout_dt"],
                orientation="h",
                name=f"Coût ({'retenu' if est_retenu else 'non retenu'})",
                marker_color=coul_cout,
                hovertemplate=(
                    f"<b>%{{y}}</b> ({statut_txt})<br>"
                    "Coût : %{x:,.0f} DT<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        barmode="group",
        height=max(380, 125 + len(df) * 42),
        margin=dict(l=12, r=16, t=82, b=36),
        xaxis_title="Montant (DT)",
        yaxis_title="",
        legend=dict(orientation="h", yanchor="bottom", y=1.03, x=0, title_text=""),
    )
    return fig


def construire_figure_budget_m8(
    budget_utilise: float,
    budget_restant: float,
    budget_disponible: float,
) -> go.Figure:
    """Construit la barre de lecture du budget utilisé vs disponible (dominante verte)."""
    utilise = max(0.0, float(budget_utilise))
    restant = max(0.0, float(budget_restant))
    total = max(1.0, float(budget_disponible))
    txt_util = formater(utilise, "DT") if (utilise / total) >= 0.14 else ""
    txt_rest = formater(restant, "DT") if (restant / total) >= 0.14 else ""

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=["Enveloppe"],
            x=[utilise],
            orientation="h",
            name="Budget utilisé",
            marker_color=C["vert"],
            text=txt_util,
            textposition="inside",
            textangle=0,
            hovertemplate=f"Budget utilisé : {formater(utilise, 'DT')}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            y=["Enveloppe"],
            x=[restant],
            orientation="h",
            name="Budget restant",
            marker_color=C["vert_clair"],
            text=txt_rest,
            textposition="inside",
            textangle=0,
            hovertemplate=f"Budget restant : {formater(restant, 'DT')}<extra></extra>",
        )
    )
    fig.update_layout(
        barmode="stack",
        height=135,
        margin=dict(l=12, r=16, t=38, b=28),
        xaxis=dict(
            title=f"Enveloppe disponible : {formater(budget_disponible, 'DT')}",
            range=[0, total],
        ),
        yaxis=dict(showticklabels=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.04, x=0, title_text=""),
    )
    return fig


def _initialiser_etat_session() -> None:
    """Initialise les clés de session nécessaires à M8 sans lancer d'optimisation."""
    st.session_state.setdefault("m8_resultat", None)
    st.session_state.setdefault("m8_erreur", None)
    st.session_state.setdefault("m8_params_resolus", None)
    st.session_state.setdefault("m8_entrees_utilisees", None)
    st.session_state.setdefault("m8_scenario_charge", SCENARIO_DEFAUT_M8)
    st.session_state.setdefault("m8_scenario_resolu", None)
    st.session_state.setdefault("m8_scenarios_executes", {})
    st.session_state.setdefault("m8_budget_max", _BUDGET_DEFAUT_DT)
    st.session_state.setdefault("m8_tampon_min", float(TAMPON_TRANSITION_DEFAUT_MIN))
    st.session_state.setdefault("m8_activer_inter_sites", False)
    st.session_state.setdefault("m8_tampon_inter_sites", 90.0)
    st.session_state.setdefault("m8_activer_time_limit", False)
    st.session_state.setdefault("m8_time_limit", 30.0)
    st.session_state.setdefault("m8_activer_mip_gap", False)
    st.session_state.setdefault("m8_mip_gap", 0.0)


def _appliquer_scenario_dans_widgets(
    nom_scenario: str,
    catalogue: dict[str, dict[str, Any]],
) -> None:
    """Applique les paramètres d'un scénario sélectionné dans les widgets."""
    mods = catalogue.get(nom_scenario, {}).get("modifications", {})
    st.session_state["m8_budget_max"] = float(mods.get("budget_max", _BUDGET_DEFAUT_DT))
    st.session_state["m8_tampon_min"] = float(
        mods.get("tampon_transition_min", TAMPON_TRANSITION_DEFAUT_MIN)
    )
    if mods.get("tampon_inter_sites_min") is not None:
        st.session_state["m8_activer_inter_sites"] = True
        st.session_state["m8_tampon_inter_sites"] = float(mods["tampon_inter_sites_min"])
    else:
        st.session_state["m8_activer_inter_sites"] = False
    if mods.get("time_limit") is not None:
        st.session_state["m8_activer_time_limit"] = True
        st.session_state["m8_time_limit"] = float(mods["time_limit"])
    else:
        st.session_state["m8_activer_time_limit"] = False
    if mods.get("mip_gap") is not None:
        st.session_state["m8_activer_mip_gap"] = True
        st.session_state["m8_mip_gap"] = float(mods["mip_gap"])
    else:
        st.session_state["m8_activer_mip_gap"] = False


def _collecter_params_courants(
    convention_horaire: str = CONVENTION_HORAIRE_DEFINITIVE,
) -> dict[str, Any]:
    """Construit le dictionnaire `params` exactement attendu par `module_8.run()`."""
    params: dict[str, Any] = {
        "convention_horaire": convention_horaire,
        "budget_max": float(st.session_state.get("m8_budget_max", _BUDGET_DEFAUT_DT)),
        "tampon_transition_min": float(
            st.session_state.get("m8_tampon_min", TAMPON_TRANSITION_DEFAUT_MIN)
        ),
    }
    if st.session_state.get("m8_activer_inter_sites"):
        params["tampon_inter_sites_min"] = float(
            st.session_state.get("m8_tampon_inter_sites", 90.0)
        )
    if st.session_state.get("m8_activer_time_limit"):
        params["time_limit"] = float(st.session_state.get("m8_time_limit", 30.0))
    if st.session_state.get("m8_activer_mip_gap"):
        params["mip_gap"] = float(st.session_state.get("m8_mip_gap", 0.0))
    return params


def _afficher_details_secondaires(res: dict[str, Any]) -> None:
    """Affiche les métriques techniques et les passes lexicographiques du solveur."""
    meta = res.get("meta", {})
    pers_meta = meta.get("personnel", {})
    inv_meta = meta.get("investissements", {})
    comp_base = meta.get("comparaison_base", {})
    k = _kpi_map(res.get("kpi", []))

    with st.expander("Détails complémentaires et diagnostic du solveur", expanded=False):
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            lignes_a = [
                {
                    "icone": "payments",
                    "titre": "Coût salarial total (Partie A)",
                    "valeur": formater(k.get("cout_main_oeuvre", {}).get("valeur"), "DT"),
                },
                {
                    "icone": "schedule",
                    "titre": "Volume horaire affecté / disponible",
                    "valeur": (
                        f"{formater(k.get('heures_totales_affectees', {}).get('valeur'), 'h')} / "
                        f"{formater(k.get('heures_disponibles_horizon', {}).get('valeur'), 'h')}"
                    ),
                },
                {
                    "icone": "rule",
                    "titre": "Postes minimaux satisfaits / écart souhaité",
                    "valeur": (
                        f"{formater(k.get('postes_minimaux_satisfaits', {}).get('valeur'))} min · "
                        f"{formater(k.get('besoins_non_couverts_total', {}).get('valeur'))} écart souhaité"
                    ),
                },
            ]
            liste_kpi(lignes_a)
        with c2:
            lignes_b = [
                {
                    "icone": "verified",
                    "titre": "Statuts solveur (Partie A / Partie B)",
                    "valeur": (
                        f"{pers_meta.get('statut_solveur', '—')} / "
                        f"{inv_meta.get('statut_solveur', '—')}"
                    ),
                },
                {
                    "icone": "compare_arrows",
                    "titre": "Référence heuristique (coût MO / gain inv.)",
                    "valeur": (
                        f"{formater(comp_base.get('cout_base_dt'), 'DT')} / "
                        f"{formater(comp_base.get('gain_base_dt'), 'DT')}"
                    ),
                },
                {
                    "icone": "timer",
                    "titre": "Tampon appliqué",
                    "valeur": f"{meta.get('tampon_transition_min', TAMPON_TRANSITION_DEFAUT_MIN):.0f} min",
                },
            ]
            liste_kpi(lignes_b)

        if meta.get("etapes_lexico"):
            st.caption("Passes lexicographiques (Partie A) :")
            afficher_tableau(pd.DataFrame(meta["etapes_lexico"]))
        if meta.get("note_objectifs"):
            st.caption(str(meta["note_objectifs"]))


def _afficher_banniere_statut(res: dict[str, Any]) -> None:
    """Affiche un message explicite selon le statut réel retourné par `run()`."""
    status = str(res.get("status", "")).upper()
    meta = res.get("meta", {})
    type_res = str(meta.get("type_resultat", ""))
    temps = meta.get("temps_resolution_s", 0.0)

    if status == "OPTIMAL":
        afficher_succes(
            f"Optimisation terminée : solution prouvée optimale et 100 % des postes souhaités couverts ({temps:.2f} s)."
        )
    elif status == "OPTIMAL_EFFECTIF_REDUIT":
        afficher_avertissement(
            f"Optimalité mathématique prouvée ({temps:.2f} s), mais certaines tournées fonctionnent en effectif réduit."
        )
    elif status == "OPTIMAL_PARTIEL":
        afficher_avertissement(
            f"Optimalité mathématique prouvée ({temps:.2f} s), mais au moins une tournée est abandonnée faute d'effectif minimal."
        )
    elif status == "OPTIMAL_AUCUNE_TOURNEE_COUVERTE":
        afficher_erreur(
            "Aucune tournée n'a pu atteindre son effectif minimal requis avec le personnel disponible.",
            details=[
                f"Statut opérationnel : {meta.get('statut_operationnel', '—')}",
                f"Temps de résolution : {temps:.2f} s",
            ],
        )
    elif type_res == "SOLUTION_REALISABLE_NON_OPTIMALE":
        afficher_avertissement(
            f"Solution réalisable trouvée mais optimalité non prouvée ({status}, {temps:.2f} s)."
        )
    elif type_res == "RESULTAT_PARTIEL_ECHEC_SOUS_MODELE":
        afficher_avertissement(
            f"Résultat partiel ({status}) : un sous-modèle a produit une solution valide tandis que l'autre a échoué.",
        )
    else:
        afficher_erreur(
            f"Échec ou infaisabilité de l'optimisation ({status}).",
            details=[
                f"Partie A (Personnel) : {meta.get('personnel', {})}",
                f"Partie B (Investissements) : {meta.get('investissements', {})}",
            ],
        )


def _render_section_partie_a(
    res_courant: dict[str, Any],
    entrees_ref: dict[str, pd.DataFrame],
) -> None:
    """Rend la section visuellement distincte (dominante bleue) du Problème A."""
    graphiques = res_courant.get("graphiques", {})
    resultats = res_courant["resultats"]
    meta_a = res_courant.get("meta", {}).get("personnel", {})
    tag_a = f"Statut : {meta_a.get('statut_solveur', '—')}"

    with st.container(key="m8_zone_a"):
        _bandeau_section_html(
            "a",
            "Problème A — Affectation du personnel aux tournées",
            "Optimisation lexicographique (tournées maintenues, postes souhaités, coût salarial).",
            "groups",
            tag_a,
        )
        barre_kpi_unifiee(selectionner_kpis_partie_a(res_courant))
        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)

        with carte_contenu("m8_visu_a"):
            sous_titre("Planning et charge de travail (Partie A)", "calendar_month")
            tab_gantt, tab_charge = st.tabs(
                ["Planning chronologique (Gantt)", "Charge de travail du personnel"]
            )
            with tab_gantt:
                gantt_info = graphiques.get("planning_gantt", {})
                gantt_data = gantt_info.get("data", {}) if isinstance(gantt_info, dict) else {}
                fig_gantt = construire_figure_gantt_m8(
                    gantt_data,
                    entrees_ref.get("personnel"),
                )
                if fig_gantt is None:
                    afficher_donnees_indisponibles(
                        "Aucune affectation dans le planning à représenter sur le Gantt."
                    )
                else:
                    st.caption(
                        f"Tampon de transition appliqué : {res_courant['meta'].get('tampon_transition_min', 60):.0f} min "
                        "entre deux tournées successives d'une même personne."
                    )
                    st.plotly_chart(
                        fig_gantt,
                        width="stretch",
                        config={"displayModeBar": False},
                        key="m8_plotly_gantt",
                    )

            with tab_charge:
                charge_info = graphiques.get("charge_personnel")
                if isinstance(charge_info, dict) and isinstance(charge_info.get("data"), pd.DataFrame):
                    df_ch = charge_info["data"].rename(
                        columns={
                            "personne_id": "Personne",
                            "heures_affectees": "Heures affectées (h)",
                            "heures_max": "Plafond heures max (h)",
                        }
                    )
                    charge_info = {
                        **charge_info,
                        "data": df_ch,
                        "description": "Heures affectées vs plafond maximal par personne (h)",
                    }
                afficher_graphique(
                    "m8_charge_personnel",
                    charge_info,
                    hauteur=360,
                )

        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)

        with carte_contenu("m8_tables_a"):
            sous_titre("Tableaux détaillés — Personnel et tournées", "table_chart")
            t_plan, t_tours = st.tabs(["Planning du personnel", "Tournées et couverture"])

            with t_plan:
                afficher_tableau(
                    resultats.get("planning"),
                    colonnes_config={
                        "personne_id": "Personne",
                        "tournee_id": "Tournée",
                        "role": "Rôle",
                        "creneau": "Créneau",
                        "heures": st.column_config.NumberColumn("Heures", format="%.2f h"),
                    },
                    message_vide="Aucune affectation retenue dans le planning.",
                )

            with t_tours:
                df_etat = resultats.get("etat_tournees")
                if isinstance(df_etat, pd.DataFrame) and not df_etat.empty:
                    df_etat_aff = df_etat.drop(
                        columns=[c for c in ("debut_h", "fin_h") if c in df_etat.columns]
                    ).copy()
                    df_etat_aff["etat_tournee"] = df_etat_aff["etat_tournee"].map(
                        lambda x: _LIBELLES_ETATS_TOURNEES.get(str(x), str(x))
                    )
                else:
                    df_etat_aff = df_etat
                afficher_tableau(
                    df_etat_aff,
                    titre="État synthétique par tournée",
                    colonnes_config={
                        "tournee_id": "Tournée",
                        "site_id": "Site",
                        "vehicule_id": "Véhicule",
                        "creneau": "Créneau",
                        "duree_h": st.column_config.NumberColumn("Durée", format="%.2f h"),
                        "priorite_tournee": "Priorité",
                        "etat_tournee": "État",
                        "nb_souhaite_total": "Souhaité",
                        "nb_minimal_total": "Minimal",
                        "nb_affecte_total": "Affecté",
                        "taux_couverture": st.column_config.NumberColumn("Couverture", format="%.1f %%"),
                    },
                    message_vide="Aucune tournée à afficher.",
                )

                afficher_tableau(
                    resultats.get("couverture_besoins"),
                    titre="Détail de couverture par tournée et par rôle",
                    colonnes_config={
                        "tournee_id": "Tournée",
                        "role": "Rôle",
                        "nombre_souhaite": "Souhaité",
                        "nombre_minimal": "Minimal",
                        "nombre_affecte": "Affecté",
                        "nombre_non_couvert": "Non couvert",
                        "taux_couverture": st.column_config.NumberColumn("Couverture", format="%.1f %%"),
                        "etat_tournee": "État tournée",
                        "competence_requise": "Compétence requise",
                    },
                    message_vide="Aucun besoin déclaré.",
                )

                df_non_couv = resultats.get("besoins_non_couverts")
                if isinstance(df_non_couv, pd.DataFrame) and not df_non_couv.empty:
                    afficher_tableau(
                        df_non_couv,
                        titre="Besoins non couverts et motifs identifiés",
                        message_vide="Tous les besoins souhaités sont couverts.",
                    )


def _render_section_partie_b(
    res_courant: dict[str, Any],
    entrees_ref: dict[str, pd.DataFrame],
) -> None:
    """Rend la section visuellement distincte (dominante verte) du Problème B."""
    nb_projets = len(entrees_ref.get("projets", []))
    resultats = res_courant["resultats"]
    meta_b = res_courant.get("meta", {}).get("investissements", {})
    tag_b = f"Statut : {meta_b.get('statut_solveur', '—')}"
    k_map = _kpi_map(res_courant.get("kpi", []))

    with st.container(key="m8_zone_b"):
        _bandeau_section_html(
            "b",
            "Problème B — Sélection des investissements sous budget",
            "Maximisation du gain estimé des projets retenus sous contrainte d'enveloppe maximale.",
            "savings",
            tag_b,
        )
        barre_kpi_unifiee(selectionner_kpis_partie_b(res_courant, nb_projets))
        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)

        with carte_contenu("m8_visu_b"):
            sous_titre("Budget et analyse des projets (Partie B)", "scatter_plot")
            b_util = float(k_map.get("budget_utilise", {}).get("valeur") or 0.0)
            b_rest = float(k_map.get("budget_restant", {}).get("valeur") or 0.0)
            b_disp = float(k_map.get("budget_disponible", {}).get("valeur") or 0.0)
            pct_util = (100.0 * b_util / b_disp) if b_disp > 0 else 0.0
            st.caption(
                f"Budget utilisé : {formater(b_util, 'DT')} ({pct_util:.1f} %) · "
                f"Restant : {formater(b_rest, 'DT')} sur {formater(b_disp, 'DT')}"
            )
            fig_budget = construire_figure_budget_m8(b_util, b_rest, b_disp)
            st.plotly_chart(
                fig_budget,
                width="stretch",
                config={"displayModeBar": False},
                key="m8_plotly_budget",
            )

            df_inv = resultats.get("investissements")
            df_proj = entrees_ref.get("projets")
            tab_scatter, tab_barres = st.tabs(
                ["Analyse Coût / Gain (Scatter)", "Comparaison par projet (Barres)"]
            )
            with tab_scatter:
                fig_scatter = construire_figure_scatter_investissements_m8(df_inv, df_proj)
                if fig_scatter is None:
                    afficher_donnees_indisponibles(
                        "Données insuffisantes pour tracer le nuage de points des investissements."
                    )
                else:
                    st.caption(
                        "Chaque point représente un projet réel (coût en abscisse, gain estimé en ordonnée)."
                    )
                    st.plotly_chart(
                        fig_scatter,
                        width="stretch",
                        config={"displayModeBar": False},
                        key="m8_plotly_scatter_inv",
                    )

            with tab_barres:
                fig_inv = construire_figure_investissements_m8(df_inv, df_proj)
                if fig_inv is None:
                    afficher_donnees_indisponibles(
                        "Aucun résultat d'investissement disponible pour le graphique."
                    )
                else:
                    st.plotly_chart(
                        fig_inv,
                        width="stretch",
                        config={"displayModeBar": False},
                        key="m8_plotly_investissements",
                    )

        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)

        with carte_contenu("m8_tables_b"):
            sous_titre("Portefeuille des projets d'investissement", "table_chart")
            if isinstance(df_inv, pd.DataFrame) and not df_inv.empty:
                df_inv_aff = df_inv.copy()
                if isinstance(df_proj, pd.DataFrame) and {"projet_id", "nom"} <= set(df_proj.columns):
                    df_inv_aff = df_inv_aff.merge(
                        df_proj[["projet_id", "nom"]].drop_duplicates(),
                        on="projet_id",
                        how="left",
                    )[["projet_id", "nom", "retenu", "cout_dt", "gain_estime_dt"]]
                df_inv_aff["retenu"] = df_inv_aff["retenu"].map({1: "Retenu", 0: "Non retenu"})
            else:
                df_inv_aff = df_inv
            afficher_tableau(
                df_inv_aff,
                colonnes_config={
                    "projet_id": "Projet",
                    "nom": "Intitulé",
                    "retenu": "Décision",
                    "cout_dt": st.column_config.NumberColumn("Coût", format="%.0f DT"),
                    "gain_estime_dt": st.column_config.NumberColumn("Gain estimé", format="%.0f DT"),
                },
                message_vide="Aucun projet d'investissement évalué.",
            )


def afficher_page_module_8() -> None:
    """Rend la page complète du Module 8 sur le gabarit commun."""
    _initialiser_etat_session()
    st.markdown(_STYLES_SECTIONS_M8, unsafe_allow_html=True)

    scenarios_json = charger_scenarios_enregistres_m8()
    gurobi_ok = _gurobi_disponible()

    uploads_courants = {
        cle: st.session_state.get(f"m8_imp_{cle}") for cle in ENTREES
    }
    scenario_courant = str(st.session_state.get("m8_scenario_charge", SCENARIO_DEFAUT_M8))
    etat_donnees = charger_entrees_m8(
        scenario_actif=scenario_courant,
        uploads=uploads_courants,
        periode_m7=st.session_state.get("m8_periode_m7"),
    )
    convention_active = etat_donnees.get("convention_horaire", CONVENTION_HORAIRE_DEFINITIVE)
    catalogue_scenarios = catalogue_scenarios_m8(
        scenarios_json,
        etat_donnees["entrees"].get("personnel"),
    )
    if scenario_courant not in catalogue_scenarios:
        scenario_courant = SCENARIO_DEFAUT_M8
        st.session_state["m8_scenario_charge"] = SCENARIO_DEFAUT_M8

    peut_resoudre = bool(etat_donnees["pret"] and gurobi_ok)

    erreur_active = st.session_state.get("m8_erreur")
    res_actif = st.session_state.get("m8_resultat")

    if erreur_active:
        statut_code, libelle_statut = "erreur", "Erreur de résolution"
    elif res_actif is not None:
        statut_code, libelle_statut = statut_badge_depuis_resultat(res_actif)
    elif not gurobi_ok:
        statut_code, libelle_statut = "erreur", "Solveur Gurobi manquant"
    elif not etat_donnees["pret"]:
        statut_code, libelle_statut = "donnees_manquantes", "Données manquantes"
    elif etat_donnees["utilise_secours"]:
        statut_code, libelle_statut = "donnees_fictives", "Prêt · jeu de test M8"
    else:
        statut_code, libelle_statut = "pret", "Prêt à optimiser"

    message_etat = None
    if not gurobi_ok:
        message_etat = (
            "Le module gurobipy est absent de l'environnement Python. "
            "Installez Gurobi et sa licence pour lancer la résolution."
        )
    elif not etat_donnees["pret"]:
        message_etat = (
            "Des fichiers ou colonnes obligatoires manquent. "
            "Corrigez les sources ou importez un CSV ci-contre."
        )
    elif etat_donnees["utilise_secours"]:
        message_etat = (
            "Sorties M7 absentes : utilisation du jeu de test autonome "
            "data/module_8/tournees_m7_test.csv."
        )
    elif etat_donnees.get("est_format_m7"):
        message_etat = (
            "Tournées M7 détectées : adaptation automatique des horaires (convention m7) "
            "et des besoins par tournée."
        )

    def _render_parametres() -> None:
        options_sc = list(catalogue_scenarios.keys())
        col_sc, col_info = st.columns([1.3, 1.7], vertical_alignment="bottom", gap="medium")
        with col_sc:
            choix_sc = st.selectbox(
                "Scénario à résoudre",
                options_sc,
                index=options_sc.index(scenario_courant) if scenario_courant in options_sc else 0,
                format_func=lambda s: f"{s} — {catalogue_scenarios[s]['libelle']}"
                if s in catalogue_scenarios
                else s,
                key="m8_select_scenario",
            )
            if choix_sc != st.session_state.get("m8_scenario_charge"):
                st.session_state["m8_scenario_charge"] = choix_sc
                _appliquer_scenario_dans_widgets(choix_sc, catalogue_scenarios)
                st.rerun()

        with col_info:
            if etat_donnees["pret"]:
                ent_apercu = preparer_entrees_scenario_m8(
                    etat_donnees["entrees"],
                    scenario_courant,
                    catalogue_scenarios,
                )
                nb_t = ent_apercu["tournees"]["tournee_id"].nunique() if not ent_apercu["tournees"].empty else 0
                st.caption(
                    f"Données prêtes : {nb_t} tournée(s) · "
                    f"{len(ent_apercu['personnel'])} personne(s) · "
                    f"{len(ent_apercu['besoins'])} besoin(s) · "
                    f"{len(ent_apercu['projets'])} projet(s) · convention `{convention_active}`."
                )

        if etat_donnees.get("periodes_m7"):
            periodes_dispo = etat_donnees["periodes_m7"]
            if st.session_state.get("m8_periode_m7") not in periodes_dispo:
                st.session_state["m8_periode_m7"] = periodes_dispo[0]
            st.selectbox(
                "Période M7 à planifier (1 journée)",
                periodes_dispo,
                key="m8_periode_m7",
            )
            if etat_donnees.get("besoins_auto_m7"):
                st.caption(
                    "Besoins d'équipage complétés automatiquement pour les tournées M7 "
                    "(1 chauffeur, 1 logisticien, 1 bénévole optionnel par tournée)."
                )

        note_sc = _resume_hypotheses_entrees_scenario(scenario_courant, catalogue_scenarios)
        if note_sc:
            st.caption(note_sc)

        c1, c2 = st.columns(2, gap="medium")
        with c1:
            st.number_input(
                "Budget maximal d'investissement (DT)",
                min_value=0.0,
                step=1000.0,
                format="%.0f",
                key="m8_budget_max",
                help="Paramètre `budget_max` utilisé par la Partie B (sac à dos).",
            )
        with c2:
            st.number_input(
                "Tampon de transition entre tournées (min)",
                min_value=0.0,
                step=5.0,
                format="%.0f",
                key="m8_tampon_min",
                help="Paramètre `tampon_transition_min` (60 min par défaut entre deux tournées d'une même personne).",
            )

        with st.expander("Paramètres avancés du modèle", expanded=False):
            ca, cb, cc = st.columns(3, gap="medium")
            with ca:
                act_inter = st.checkbox(
                    "Tampon inter-sites spécifique",
                    key="m8_activer_inter_sites",
                )
                st.number_input(
                    "Tampon inter-sites (min)",
                    min_value=0.0,
                    step=5.0,
                    format="%.0f",
                    disabled=not act_inter,
                    key="m8_tampon_inter_sites",
                )
            with cb:
                act_tl = st.checkbox(
                    "Limiter le temps global",
                    key="m8_activer_time_limit",
                )
                st.number_input(
                    "Limite de temps (s)",
                    min_value=0.1,
                    step=5.0,
                    format="%.1f",
                    disabled=not act_tl,
                    key="m8_time_limit",
                )
            with cc:
                act_gap = st.checkbox(
                    "Tolérance MIPGap (coût)",
                    key="m8_activer_mip_gap",
                )
                st.number_input(
                    "MIPGap (passe 3)",
                    min_value=0.0,
                    max_value=0.5,
                    step=0.01,
                    format="%.3f",
                    disabled=not act_gap,
                    key="m8_mip_gap",
                )

        with st.expander("Importer des fichiers CSV personnalisés (optionnel)", expanded=False):
            st.caption(
                "Laissez vide pour utiliser les fichiers par défaut du dépôt."
            )
            controles_import_csv(ENTREES, cle_prefixe="m8_imp", nb_colonnes=2)

        if not gurobi_ok:
            afficher_erreur(
                "Dépendance solveur manquante : gurobipy n'est pas installé dans cet environnement."
            )
        if etat_donnees["erreurs"]:
            afficher_erreur(
                "Certaines données d'entrée sont manquantes ou incomplètes.",
                details=etat_donnees["erreurs"],
            )

    def _render_actions_gauche() -> None:
        params_courants = _collecter_params_courants(convention_active)
        mods_sc = catalogue_scenarios.get(scenario_courant, {}).get("modifications", {})
        mods_entrees = {
            k: v
            for k, v in mods_sc.items()
            if k in ("facteur_souhaite", "facteur_minimal", "personnes_indisponibles")
        }
        with st.popover("Enregistrer le scénario", icon=":material/save:"):
            nom_sc = st.text_input(
                "Nom du scénario",
                placeholder="ex: budget_reduit_40k",
                key="m8_nom_sauv_sc",
            )
            desc_sc = st.text_input(
                "Description",
                placeholder="Hypothèses du scénario",
                key="m8_desc_sauv_sc",
            )
            if st.button("Enregistrer", key="m8_btn_sauv_sc", width="stretch"):
                try:
                    chemin = enregistrer_scenario_m8(
                        nom_sc,
                        desc_sc,
                        params_courants,
                        mods_entrees or None,
                    )
                    st.session_state["m8_scenario_charge"] = chemin.stem
                    afficher_succes(f"Scénario enregistré : {_chemin_relatif(chemin)}")
                except ValueError as exc:
                    afficher_erreur(str(exc))

    def _on_resoudre() -> None:
        if not peut_resoudre:
            return
        params = _collecter_params_courants(convention_active)
        sc_actif = str(st.session_state.get("m8_scenario_charge", SCENARIO_DEFAUT_M8))
        entrees_copies = preparer_entrees_scenario_m8(
            etat_donnees["entrees"],
            sc_actif,
            catalogue_scenarios,
        )
        try:
            with st.spinner("Résolution du planning et des investissements (Gurobi)..."):
                res = executer_modele_m8(entrees_copies, params)
            st.session_state["m8_resultat"] = res
            st.session_state["m8_erreur"] = None
            st.session_state["m8_params_resolus"] = params
            st.session_state["m8_entrees_utilisees"] = entrees_copies
            st.session_state["m8_scenario_resolu"] = sc_actif

            executes = dict(st.session_state.get("m8_scenarios_executes", {}))
            executes[sc_actif] = {
                "params": params,
                "status": res.get("status", "—"),
            }
            st.session_state["m8_scenarios_executes"] = executes

            sauvegarder_sorties_m8(sc_actif, res["resultats"])
            historique = list(st.session_state.get("historique", []))
            k = _kpi_map(res.get("kpi", []))
            couv_v = k.get("taux_couverture_besoins", {}).get("valeur")
            cout_mo_v = k.get("cout_main_oeuvre", {}).get("valeur")
            gain_inv_v = k.get("gain_estime_investissements", {}).get("valeur")
            historique.append(
                {
                    "horodatage": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "module": "M8 Planning",
                    "scenario": sc_actif,
                    "statut": res.get("status", "—"),
                    "objectif": cout_mo_v,
                    "temps_s": res.get("meta", {}).get("temps_resolution_s"),
                    "resume": (
                        f"Couv. {couv_v} % · Gain inv. {gain_inv_v} DT"
                        if couv_v is not None and gain_inv_v is not None
                        else "—"
                    ),
                }
            )
            st.session_state["historique"] = historique
        except (ErreurValidationM8, Exception) as exc:
            st.session_state["m8_erreur"] = f"{type(exc).__name__} : {exc}"
            st.session_state["m8_resultat"] = None
        st.rerun()

    def _render_resultats() -> None:
        err_courante = st.session_state.get("m8_erreur")
        res_courant = st.session_state.get("m8_resultat")
        if err_courante:
            afficher_erreur(
                "La résolution a échoué lors de la validation ou de l'exécution du modèle.",
                details=[str(err_courante)],
            )
            return

        if res_courant is None:
            _bandeau_section_html(
                "global",
                "Vue globale — Module 8",
                "Synthèse conjointe des deux modèles indépendants (en attente de résolution).",
                "analytics",
                "Non résolu",
            )
            barre_kpi_unifiee(
                [
                    {"titre": "Statut du module", "valeur": "—"},
                    {"titre": "Synthèse Personnel (A)", "valeur": "—"},
                    {"titre": "Synthèse Investissements (B)", "valeur": "—"},
                    {"titre": "Temps de résolution", "valeur": "—"},
                ]
            )
            st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
            with carte_contenu("m8_res_vide"):
                afficher_donnees_indisponibles(
                    "Aucune optimisation lancée dans cette session. "
                    "Sélectionnez un scénario, vérifiez les paramètres puis cliquez sur « Résoudre »."
                )
            return

        params_courants = _collecter_params_courants(convention_active)
        params_resolus = st.session_state.get("m8_params_resolus")
        sc_resolu = str(st.session_state.get("m8_scenario_resolu") or scenario_courant)
        if (params_resolus is not None and params_resolus != params_courants) or sc_resolu != scenario_courant:
            afficher_avertissement(
                f"Les résultats affichés correspondent au scénario « {sc_resolu} ». "
                "Cliquez sur « Résoudre » pour recalculer avec la configuration actuelle."
            )

        _afficher_banniere_statut(res_courant)

        # ------------------------------------------------- A. KPIs globaux
        _bandeau_section_html(
            "global",
            "Vue globale — Module 8",
            "Synthèse générale de l'exécution (les deux problèmes A et B sont optimisés séparément).",
            "analytics",
            f"Scénario exécuté : {sc_resolu}",
        )
        barre_kpi_unifiee(selectionner_kpis_globaux(res_courant, sc_resolu))
        _afficher_details_secondaires(res_courant)

        entrees_ref = st.session_state.get("m8_entrees_utilisees") or etat_donnees["entrees"]

        # ------------------------------------------------- B. Problème A (bleu)
        _render_section_partie_a(res_courant, entrees_ref)

        # ------------------------------------------------- C. Problème B (vert)
        _render_section_partie_b(res_courant, entrees_ref)

        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)

        # ------------------------------------------------- Export
        resultats = res_courant["resultats"]
        with carte_contenu("m8_export"):
            sous_titre("Export des résultats", "download")
            zone_export(
                resultats,
                kpis=res_courant.get("kpi"),
                nom_fichier=f"module_8_{_slug_scenario(sc_resolu) or SCENARIO_DEFAUT_M8}",
            )
            df_plan = resultats.get("planning")
            df_inv_exp = resultats.get("investissements")
            if isinstance(df_plan, pd.DataFrame) or isinstance(df_inv_exp, pd.DataFrame):
                c_p, c_i = st.columns(2)
                if isinstance(df_plan, pd.DataFrame):
                    c_p.download_button(
                        "Télécharger planning.csv",
                        data=df_plan.to_csv(index=False).encode("utf-8"),
                        file_name="planning.csv",
                        mime="text/csv",
                        icon=":material/calendar_month:",
                        width="stretch",
                        key="m8_dl_planning_csv",
                    )
                if isinstance(df_inv_exp, pd.DataFrame):
                    c_i.download_button(
                        "Télécharger investissements.csv",
                        data=df_inv_exp.to_csv(index=False).encode("utf-8"),
                        file_name="investissements.csv",
                        mime="text/csv",
                        icon=":material/savings:",
                        width="stretch",
                        key="m8_dl_investissements_csv",
                    )

    # ----------------------------------------------------- Comparaison (Section 3)
    scenarios_comp_dict = (
        {nom: cfg["modifications"] for nom, cfg in catalogue_scenarios.items()}
        if peut_resoudre
        else {}
    )
    params_base_comparaison = {
        "convention_horaire": convention_active,
        "budget_max": _BUDGET_DEFAUT_DT,
        "tampon_transition_min": float(TAMPON_TRANSITION_DEFAUT_MIN),
    }

    def _sur_comparer(ref: str, autres: list[str]) -> pd.DataFrame | None:
        if not peut_resoudre:
            return None
        noms = [ref] + [a for a in autres if a != ref]
        selection = {n: scenarios_comp_dict.get(n, {}) for n in noms if n in scenarios_comp_dict}
        if not selection:
            return None
        executes = st.session_state.get("m8_scenarios_executes", {})

        def _etat_session_sc(nom_sc: str) -> str:
            est_ref = nom_sc == ref
            est_exec = nom_sc in executes
            if est_ref and est_exec:
                return "Référence · exécuté"
            if est_ref:
                return "Référence"
            if est_exec:
                return "Exécuté en session"
            return "Comparé"

        try:
            with st.spinner("Comparaison des scénarios en cours..."):
                df_comp = comparer_scenarios(
                    selection,
                    etat_donnees["entrees"],
                    params_base_comparaison,
                )
            if df_comp.empty:
                return df_comp
            return pd.DataFrame(
                {
                    "scenario": df_comp["scenario"],
                    "Session": df_comp["scenario"].map(_etat_session_sc),
                    "Statut": df_comp["status"],
                    "Couverture": df_comp["taux_couverture_pct"].map(lambda v: formater(v, "%")),
                    "Maintenues": df_comp["tournees_maintenues"].astype(int),
                    "Abandonnées": df_comp["tournees_abandonnees"].astype(int),
                    "Coût MO": df_comp["cout_main_oeuvre_dt"].map(lambda v: formater(v, "DT")),
                    "Util. heures": df_comp["taux_utilisation_disponibilites_pct"].map(lambda v: formater(v, "%")),
                    "Budget utilisé": df_comp["budget_utilise_dt"].map(lambda v: formater(v, "DT")),
                    "Gain estimé": df_comp["gain_estime_investissements_dt"].map(lambda v: formater(v, "DT")),
                }
            )
        except (ErreurValidationM8, Exception) as exc:
            afficher_erreur(f"Impossible de comparer les scénarios : {exc}")
            return None

    rendre_page_module(
        8,
        "Planning et investissements",
        "Affectation du personnel aux tournées et sélection des investissements sous contrainte budgétaire.",
        icone_mod="groups",
        integre=True,
        statut_code=statut_code,
        libelle_statut=libelle_statut,
        message_etat=message_etat,
        dependances=etat_donnees["dependances"],
        libelles_dep=_LIBELLES_ENTREES,
        producteurs_dep=etat_donnees["producteurs"],
        render_parametres=_render_parametres,
        render_actions_gauche=_render_actions_gauche,
        render_resultats=_render_resultats,
        scenarios_comp=list(scenarios_comp_dict.keys()),
        sur_comparer=_sur_comparer,
        peut_resoudre=peut_resoudre,
        on_resoudre=_on_resoudre,
    )


def _dans_contexte_streamlit() -> bool:
    """Vérifie si le script s'exécute dans une session Streamlit active."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        return get_script_run_ctx() is not None
    except Exception:
        return False


if __name__ == "__main__" or _dans_contexte_streamlit():
    afficher_page_module_8()
