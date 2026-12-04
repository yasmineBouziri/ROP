"""Module M8 — Gestion du personnel et des investissements (PLNE).

Ce module résout deux problèmes d'optimisation distincts avec Gurobi :
- Partie A : Affectation du personnel aux tournées issues de M7 (PLNE
  lexicographique strict à 3 niveaux avec solution partielle, besoins
  individualisés, compétences, disponibilités et tampon de transition de
  60 minutes par défaut entre deux tournées successives d'une même personne).
- Partie B : Sélection des projets d'investissement sous contrainte budgétaire
  (PLNE, problème du sac à dos), optimisée indépendamment de la Partie A.

Convention horaire pour le moment : `"trajet"`
(`heure_depart` = début, `heure_arrivee` = fin, sur une seule journée).
"""

from __future__ import annotations

import copy
import datetime as dt
import math
import re
import time
from typing import Any

import gurobipy as gp
from gurobipy import GRB
import pandas as pd

ENTREES = {
    "tournees": {
        "source": "outputs/module_7/tournees.csv",
        "secours": "data/module_8/tournees_m7_test.csv",
        "colonnes": [
            "tournee_id",
            "vehicule_id",
            "site_id",
            "ordre",
            "village_id",
            "heure_arrivee",
            "heure_depart",
            "quantite_kg",
        ],
    },
    "personnel": {
        "source": "data/module_8/personnel.csv",
        "colonnes": [
            "personne_id",
            "role",
            "competence",
            "heures_max",
            "cout_h",
            "dispo_debut_h",
            "dispo_fin_h",
        ],
    },
    "besoins": {
        "source": "data/module_8/besoins_tournees.csv",
        "colonnes": [
            "tournee_id",
            "role",
            "nombre_souhaite",
            "nombre_minimal",
            "competence_requise",
            "priorite_tournee",
        ],
    },
    "projets": {
        "source": "data/module_8/projets.csv",
        "colonnes": [
            "projet_id",
            "nom",
            "cout_dt",
            "gain_estime_dt",
        ],
    },
}

ROLES_VALIDES = {"chauffeur", "logisticien", "benevole"}
CONVENTION_HORAIRE_M7 = "m7"
CONVENTION_HORAIRE_DEFINITIVE = CONVENTION_HORAIRE_M7
CONVENTIONS_HORAIRES = {CONVENTION_HORAIRE_M7, "trajet"}
TAMPON_TRANSITION_DEFAUT_MIN = 60.0

COLONNES_PLANNING = ["personne_id", "tournee_id", "role", "creneau", "heures"]
COLONNES_INVESTISSEMENTS = ["projet_id", "retenu", "cout_dt", "gain_estime_dt"]
COLONNES_COUVERTURE = [
    "tournee_id",
    "role",
    "nombre_souhaite",
    "nombre_minimal",
    "nombre_affecte",
    "nombre_non_couvert",
    "taux_couverture",
    "etat_tournee",
    "competence_requise",
]
COLONNES_BESOINS_NON_COUVERTS = [
    "tournee_id",
    "role",
    "nombre_souhaite",
    "nombre_minimal",
    "nombre_affecte",
    "nombre_non_couvert",
    "etat_tournee",
    "competence_requise",
    "motif",
]

_HHMM_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


class ErreurValidationM8(ValueError):
    """Erreur explicite lors de la validation des entrées ou paramètres de M8."""


# ---------------------------------------------------------------------------
# Utilitaires numériques, horaires, compétences et statuts
# ---------------------------------------------------------------------------


def _verifier_nombre_fini(valeur: Any, nom_champ: str) -> float:
    """Convertit en float fini (rejette NaN, bool, inf, chaînes non numériques)."""
    if isinstance(valeur, bool) or pd.isna(valeur):
        raise ErreurValidationM8(f"Valeur manquante ou booléenne pour '{nom_champ}' : {valeur!r}")
    try:
        val = float(valeur)
    except (ValueError, TypeError) as exc:
        raise ErreurValidationM8(f"Valeur numérique invalide pour '{nom_champ}' : {valeur!r}") from exc
    if not math.isfinite(val):
        raise ErreurValidationM8(f"Valeur non finie pour '{nom_champ}' : {valeur!r}")
    return val


def _normaliser_id(valeur: Any, nom_colonne: str) -> str:
    """Valide et normalise un identifiant texte non vide."""
    if pd.isna(valeur):
        raise ErreurValidationM8(f"Identifiant manquant dans '{nom_colonne}'.")
    texte = str(valeur).strip()
    if not texte or texte.lower() == "nan":
        raise ErreurValidationM8(f"Identifiant vide dans '{nom_colonne}'.")
    return texte


def _parse_heure(valeur: Any) -> float:
    """Convertit et valide une heure ('HH:MM' ou numérique finie dans [0, 24[)."""
    if pd.isna(valeur) or isinstance(valeur, bool):
        raise ErreurValidationM8(f"Heure manquante ou invalide : {valeur!r}")

    if isinstance(valeur, (int, float)):
        val = float(valeur)
        if not math.isfinite(val) or val < 0.0 or val >= 24.0:
            raise ErreurValidationM8(
                f"Heure numérique hors limites [0, 24[ : {valeur!r}"
            )
        return val

    texte = str(valeur).strip()
    match = _HHMM_RE.match(texte)
    if not match:
        try:
            val = float(texte)
        except ValueError as exc:
            raise ErreurValidationM8(
                f"Format d'heure invalide {valeur!r} (attendu 'HH:MM')"
            ) from exc
        if not math.isfinite(val) or val < 0.0 or val >= 24.0:
            raise ErreurValidationM8(
                f"Heure numérique hors limites [0, 24[ : {valeur!r}"
            )
        return val

    heures = int(match.group(1))
    minutes = int(match.group(2))
    if not (0 <= heures <= 23 and 0 <= minutes <= 59):
        raise ErreurValidationM8(
            f"Heures ou minutes hors limites dans {valeur!r} (00:00 à 23:59)"
        )
    return heures + minutes / 60.0


def _format_heure(heures_dec: float) -> str:
    """Formate des heures décimales en 'HH:MM' (même journée)."""
    total_min = int(round(heures_dec * 60))
    h = total_min // 60
    m = total_min % 60
    return f"{h:02d}:{m:02d}"


def _format_creneau(debut_h: float, fin_h: float) -> str:
    """Formate un créneau continu [debut_h, fin_h]."""
    return f"{_format_heure(debut_h)}-{_format_heure(fin_h)}"


def _parse_competences(valeur: Any) -> set[str]:
    """Extrait un ensemble de compétences depuis une cellule texte."""
    if valeur is None or (isinstance(valeur, float) and pd.isna(valeur)):
        return set()
    texte = str(valeur).strip()
    if not texte or texte.lower() == "nan":
        return set()
    return {c.strip() for c in re.split(r"[;,|]", texte) if c.strip()}


def _parse_date(valeur: Any) -> dt.date:
    """Parse une date ISO YYYY-MM-DD (ou datetime/date)."""
    if pd.isna(valeur):
        raise ErreurValidationM8("Date manquante dans une colonne de date.")
    if isinstance(valeur, dt.datetime):
        return valeur.date()
    if isinstance(valeur, dt.date):
        return valeur
    try:
        return dt.date.fromisoformat(str(valeur).strip())
    except ValueError as exc:
        raise ErreurValidationM8(
            f"Format de date invalide {valeur!r} (attendu YYYY-MM-DD)"
        ) from exc


def _statut_gurobi(status_code: int) -> str:
    """Traduit un code de statut Gurobi en chaîne lisible."""
    mapping = {
        GRB.OPTIMAL: "OPTIMAL",
        GRB.INFEASIBLE: "INFEASIBLE",
        GRB.INF_OR_UNBD: "INF_OR_UNBD",
        GRB.UNBOUNDED: "UNBOUNDED",
        GRB.TIME_LIMIT: "TIME_LIMIT",
        GRB.SUBOPTIMAL: "SUBOPTIMAL",
    }
    return mapping.get(status_code, f"STATUS_{status_code}")


# ---------------------------------------------------------------------------
# Interprétation des horaires, conventions, passage à minuit et multi-jours
# ---------------------------------------------------------------------------


def inspecter_etapes_tournees(
    df_tournees: pd.DataFrame,
    convention_horaire: str = CONVENTION_HORAIRE_DEFINITIVE,
) -> pd.DataFrame:
    """Reconstruit la chronologie étape par étape de chaque tournée (même journée).

    - `"trajet"` (défaut) : `heure_depart` est le début, `heure_arrivee` est la fin
      (`heure_arrivee >= heure_depart`).
    - `"m7"` (format M7 natif) : `heure_arrivee` est l'arrivée au village et
      `heure_depart` le départ après service (`heure_depart >= heure_arrivee`).
    """
    if convention_horaire not in CONVENTIONS_HORAIRES:
        raise ErreurValidationM8(
            f"convention_horaire invalide {convention_horaire!r} : "
            f"conventions acceptées {sorted(CONVENTIONS_HORAIRES)}."
        )

    colonnes_sortie = [
        "tournee_id",
        "ordre",
        "vehicule_id",
        "site_id",
        "village_id",
        "heure_arrivee_brute",
        "heure_depart_brute",
        "debut_h",
        "fin_h",
        "duree_etape_h",
    ]
    if not isinstance(df_tournees, pd.DataFrame):
        raise ErreurValidationM8("L'entrée 'tournees' doit être un DataFrame Pandas.")
    if df_tournees.empty:
        return pd.DataFrame(columns=colonnes_sortie)

    colonnes_req = [
        "tournee_id",
        "vehicule_id",
        "site_id",
        "ordre",
        "village_id",
        "heure_arrivee",
        "heure_depart",
        "quantite_kg",
    ]
    manquantes = [c for c in colonnes_req if c not in df_tournees.columns]
    if manquantes:
        raise ErreurValidationM8(f"Colonnes manquantes dans tournees : {manquantes}")

    df = df_tournees.copy()
    if df[colonnes_req].isna().any().any():
        raise ErreurValidationM8(
            "Valeurs manquantes détectées dans les colonnes obligatoires de tournees."
        )

    for col_id in ("tournee_id", "vehicule_id", "site_id", "village_id"):
        df[col_id] = df[col_id].apply(lambda v: _normaliser_id(v, col_id))

    try:
        df["_ordre_num"] = pd.to_numeric(df["ordre"], errors="raise")
    except (ValueError, TypeError) as exc:
        raise ErreurValidationM8("La colonne 'ordre' de tournees doit être entière.") from exc
    if (df["_ordre_num"] < 0).any() or (df["_ordre_num"] % 1 != 0).any():
        raise ErreurValidationM8("La colonne 'ordre' doit contenir des entiers >= 0.")
    df["_ordre_num"] = df["_ordre_num"].astype(int)

    for q in df["quantite_kg"]:
        q_val = _verifier_nombre_fini(q, "quantite_kg")
        if q_val < 0:
            raise ErreurValidationM8(f"quantite_kg négative dans tournees : {q_val}")

    if df.duplicated(subset=["tournee_id", "_ordre_num"]).any():
        raise ErreurValidationM8(
            "Doublons détectés sur (tournee_id, ordre) après normalisation dans tournees."
        )

    if ("date_depart" in df.columns) != ("date_arrivee" in df.columns):
        raise ErreurValidationM8(
            "Les colonnes 'date_depart' et 'date_arrivee' doivent être toutes les deux "
            "présentes ou toutes les deux absentes."
        )
    if ("jour_offset_debut" in df.columns) != ("jour_offset_fin" in df.columns):
        raise ErreurValidationM8(
            "Les colonnes 'jour_offset_debut' et 'jour_offset_fin' doivent être toutes les deux "
            "présentes ou toutes les deux absentes."
        )

    has_date_pair = "date_depart" in df.columns and "date_arrivee" in df.columns
    has_single_date = "date" in df.columns
    has_jour_offset_pair = (
        "jour_offset_debut" in df.columns and "jour_offset_fin" in df.columns
    )
    has_jour_offset = "jour_offset" in df.columns

    lignes_etapes: list[dict[str, Any]] = []

    for tournee_id, grp in df.groupby("tournee_id", sort=True):
        if grp["site_id"].nunique() > 1:
            raise ErreurValidationM8(
                f"Plusieurs site_id distincts sur la tournée {tournee_id} : {grp['site_id'].unique().tolist()}"
            )
        if grp["vehicule_id"].nunique() > 1:
            raise ErreurValidationM8(
                f"Plusieurs vehicule_id distincts sur la tournée {tournee_id} : {grp['vehicule_id'].unique().tolist()}"
            )

        grp_sorted = grp.sort_values("_ordre_num").reset_index(drop=True)
        prev_end: float | None = None
        date_ref: dt.date | None = None
        jour_ref: int | None = None

        for _, row in grp_sorted.iterrows():
            h_arr = _parse_heure(row["heure_arrivee"])
            h_dep = _parse_heure(row["heure_depart"])
            if convention_horaire == CONVENTION_HORAIRE_M7:
                h_start, h_end = h_arr, h_dep
            else:
                h_start, h_end = h_dep, h_arr

            if h_end < h_start - 1e-9:
                raise ErreurValidationM8(
                    f"Horaire invalide sur tournée {tournee_id}, ordre {row['_ordre_num']} : "
                    f"fin ({_format_heure(h_end)}) antérieure au début ({_format_heure(h_start)}) "
                    f"(convention '{convention_horaire}', même journée obligatoire)."
                )

            if has_date_pair:
                d_start = _parse_date(row["date_depart"])
                d_end = _parse_date(row["date_arrivee"])
                if d_start != d_end:
                    raise ErreurValidationM8(
                        f"Une tournée ne peut pas durer plusieurs jours (tournée {tournee_id}, "
                        f"ordre {row['_ordre_num']} : {d_start} -> {d_end})."
                    )
                if date_ref is None:
                    date_ref = d_start
                elif d_start != date_ref:
                    raise ErreurValidationM8(
                        f"Toutes les étapes de la tournée {tournee_id} doivent avoir la même date "
                        f"({date_ref} vs {d_start})."
                    )
            elif has_single_date:
                d_row = _parse_date(row["date"])
                if date_ref is None:
                    date_ref = d_row
                elif d_row != date_ref:
                    raise ErreurValidationM8(
                        f"Toutes les étapes de la tournée {tournee_id} doivent avoir la même date "
                        f"({date_ref} vs {d_row})."
                    )
            elif has_jour_offset_pair:
                d_deb_v = _verifier_nombre_fini(row["jour_offset_debut"], "jour_offset_debut")
                d_fin_v = _verifier_nombre_fini(row["jour_offset_fin"], "jour_offset_fin")
                if d_deb_v < 0 or d_deb_v % 1 != 0 or d_fin_v < 0 or d_fin_v % 1 != 0:
                    raise ErreurValidationM8(
                        f"jour_offset_debut/fin doivent être entiers >= 0 sur {tournee_id}."
                    )
                if int(d_deb_v) != int(d_fin_v):
                    raise ErreurValidationM8(
                        f"Une tournée ne peut pas durer plusieurs jours (tournée {tournee_id} : "
                        f"jour_offset {int(d_deb_v)} -> {int(d_fin_v)})."
                    )
                if jour_ref is None:
                    jour_ref = int(d_deb_v)
                elif int(d_deb_v) != jour_ref:
                    raise ErreurValidationM8(
                        f"Toutes les étapes de la tournée {tournee_id} doivent appartenir au même jour."
                    )
            elif has_jour_offset:
                off_num = _verifier_nombre_fini(row["jour_offset"], "jour_offset")
                if off_num < 0 or off_num % 1 != 0:
                    raise ErreurValidationM8(
                        f"jour_offset doit être un entier >= 0 sur tournée {tournee_id}."
                    )
                if jour_ref is None:
                    jour_ref = int(off_num)
                elif int(off_num) != jour_ref:
                    raise ErreurValidationM8(
                        f"Une tournée ne peut pas durer plusieurs jours (tournée {tournee_id} : "
                        f"jour_offset {jour_ref} vs {int(off_num)})."
                    )

            if prev_end is not None and h_start < prev_end - 1e-9:
                raise ErreurValidationM8(
                    f"Chronologie incohérente sur tournée {tournee_id}, ordre {row['_ordre_num']} : "
                    f"début ({_format_heure(h_start)}) antérieur à la fin précédente ({_format_heure(prev_end)})."
                )

            prev_end = h_end
            lignes_etapes.append(
                {
                    "tournee_id": str(tournee_id),
                    "ordre": int(row["_ordre_num"]),
                    "vehicule_id": str(row["vehicule_id"]),
                    "site_id": str(row["site_id"]),
                    "village_id": str(row["village_id"]),
                    "heure_arrivee_brute": str(row["heure_arrivee"]),
                    "heure_depart_brute": str(row["heure_depart"]),
                    "debut_h": round(h_start, 4),
                    "fin_h": round(h_end, 4),
                    "duree_etape_h": round(h_end - h_start, 4),
                }
            )

    return pd.DataFrame(lignes_etapes, columns=colonnes_sortie)


def _preparer_tournees(
    df_tournees: pd.DataFrame,
    convention_horaire: str = CONVENTION_HORAIRE_DEFINITIVE,
) -> pd.DataFrame:
    """Agrège les étapes d'une tournée en un intervalle sur une seule journée."""
    etapes = inspecter_etapes_tournees(df_tournees, convention_horaire=convention_horaire)
    if etapes.empty:
        return pd.DataFrame(
            columns=[
                "tournee_id",
                "site_id",
                "vehicule_id",
                "debut_h",
                "fin_h",
                "duree_h",
                "creneau",
            ]
        )

    lignes = []
    for tid, grp in etapes.groupby("tournee_id", sort=True):
        debut_h = float(grp["debut_h"].min())
        fin_h = float(grp["fin_h"].max())
        duree_h = round(fin_h - debut_h, 4)
        if duree_h <= 0.0:
            raise ErreurValidationM8(
                f"Durée totale nulle ou négative ({duree_h} h) pour la tournée {tid} "
                f"avec convention '{convention_horaire}'."
            )
        lignes.append(
            {
                "tournee_id": str(tid),
                "site_id": str(grp["site_id"].iloc[0]),
                "vehicule_id": str(grp["vehicule_id"].iloc[0]),
                "debut_h": debut_h,
                "fin_h": fin_h,
                "duree_h": round(duree_h, 4),
                "creneau": _format_creneau(debut_h, fin_h),
            }
        )

    return pd.DataFrame(lignes).sort_values("debut_h").reset_index(drop=True)


def est_format_m7(df_tournees: pd.DataFrame | None) -> bool:
    """Détecte si un DataFrame `tournees` suit la convention horaire de M7.

    M7 écrit `heure_arrivee <= heure_depart` (arrivée chez le village puis départ
    après service), avec au moins une ligne où `heure_arrivee < heure_depart`.
    """
    if df_tournees is None or not isinstance(df_tournees, pd.DataFrame) or df_tournees.empty:
        return False
    if not {"heure_arrivee", "heure_depart"} <= set(df_tournees.columns):
        return False
    try:
        arr = [_parse_heure(v) for v in df_tournees["heure_arrivee"]]
        dep = [_parse_heure(v) for v in df_tournees["heure_depart"]]
    except ErreurValidationM8:
        return False
    return all(a <= d + 1e-9 for a, d in zip(arr, dep)) and any(
        a < d - 1e-9 for a, d in zip(arr, dep)
    )


def filtrer_tournees_m7_par_periode(
    df_tournees: pd.DataFrame,
    periode: int | None = None,
) -> tuple[pd.DataFrame, list[int]]:
    """Extrait les périodes M7 (`T01_...` -> 1) et filtre sur une journée/période."""
    if df_tournees.empty or "tournee_id" not in df_tournees.columns:
        return df_tournees, []
    tids = df_tournees["tournee_id"].astype(str).str.strip()
    periodes_trouvees: set[int] = set()
    periodes_par_ligne: list[int | None] = []
    for tid in tids:
        match = re.match(r"^T(\d+)_", tid)
        if match:
            p_num = int(match.group(1))
            periodes_trouvees.add(p_num)
            periodes_par_ligne.append(p_num)
        else:
            periodes_par_ligne.append(None)

    periodes_triees = sorted(periodes_trouvees)
    if not periodes_triees:
        return df_tournees, []

    p_cible = periode if periode in periodes_triees else periodes_triees[0]
    masque = [p == p_cible for p in periodes_par_ligne]
    return df_tournees.loc[masque].reset_index(drop=True), periodes_triees


def generer_besoins_depuis_tournees(
    df_tournees: pd.DataFrame,
    df_besoins_existants: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Produit des besoins standards compatibles pour les tournées M7 non listées.

    Conserve les besoins existants pour tout `tournee_id` déjà présent et
    complète uniquement les tournées manquantes (ex. `T01_VEH01` issues de M7).
    """
    colonnes = [
        "tournee_id",
        "role",
        "nombre_souhaite",
        "nombre_minimal",
        "competence_requise",
        "priorite_tournee",
    ]
    if df_tournees.empty or "tournee_id" not in df_tournees.columns:
        return pd.DataFrame(columns=colonnes)

    tids_tournees = [
        _normaliser_id(v, "tournee_id")
        for v in df_tournees["tournee_id"].drop_duplicates().tolist()
    ]
    tids_set = set(tids_tournees)

    lignes_existantes = pd.DataFrame(columns=colonnes)
    tids_couverts: set[str] = set()
    if isinstance(df_besoins_existants, pd.DataFrame) and not df_besoins_existants.empty:
        tmp = df_besoins_existants.copy()
        tmp["tournee_id"] = tmp["tournee_id"].apply(lambda v: _normaliser_id(v, "tournee_id"))
        tmp = tmp[tmp["tournee_id"].isin(tids_set)].copy()
        if not tmp.empty:
            for c, defaut_c in (("competence_requise", ""), ("priorite_tournee", 1)):
                if c not in tmp.columns:
                    tmp[c] = defaut_c
            lignes_existantes = tmp[colonnes]
            tids_couverts = set(lignes_existantes["tournee_id"])

    modeles_roles = [
        ("chauffeur", 1, 1, "permis_poids_lourd", 1),
        ("logisticien", 1, 1, "gestion_stock", 1),
        ("benevole", 1, 0, "aide_livraison", 1),
    ]
    nouvelles: list[dict[str, Any]] = []
    for tid in tids_tournees:
        if tid in tids_couverts:
            continue
        for role, souh, mini, comp, prio in modeles_roles:
            nouvelles.append(
                {
                    "tournee_id": tid,
                    "role": role,
                    "nombre_souhaite": souh,
                    "nombre_minimal": mini,
                    "competence_requise": comp,
                    "priorite_tournee": prio,
                }
            )

    if not nouvelles:
        return lignes_existantes.reset_index(drop=True)
    df_nouv = pd.DataFrame(nouvelles, columns=colonnes)
    if lignes_existantes.empty:
        return df_nouv
    return pd.concat([lignes_existantes, df_nouv], ignore_index=True)


# ---------------------------------------------------------------------------
# Validation stricte et centralisée des entrées et paramètres
# ---------------------------------------------------------------------------


def _fusionner_plages(plages: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Fusionne les plages horaires qui se chevauchent ou se touchent."""
    if not plages:
        return []
    triees = sorted(plages, key=lambda x: (x[0], x[1]))
    fusionnees: list[tuple[float, float]] = [triees[0]]
    for deb, fin in triees[1:]:
        prev_deb, prev_fin = fusionnees[-1]
        if deb <= prev_fin + 1e-9:
            fusionnees[-1] = (prev_deb, max(prev_fin, fin))
        else:
            fusionnees.append((deb, fin))
    return fusionnees


def _parse_plages_dispo(row: pd.Series, has_plages_col: bool) -> list[tuple[float, float]]:
    """Extrait et valide une ou plusieurs plages horaires sur la même journée."""
    pid = row["personne_id"]
    if has_plages_col and pd.notna(row["plages_dispo"]):
        texte = str(row["plages_dispo"]).strip()
        if texte:
            if texte.lower() in ("aucune", "none"):
                return []
            plages_raw = []
            for bloc in re.split(r"[;|,]", texte):
                bloc = bloc.strip()
                if not bloc:
                    continue
                if "-" not in bloc:
                    raise ErreurValidationM8(
                        f"Plage de disponibilité invalide pour {pid} : {bloc!r} (attendu 'HH:MM-HH:MM')."
                    )
                deb_s, fin_s = bloc.split("-", 1)
                d_deb = _parse_heure(deb_s)
                d_fin = _parse_heure(fin_s)
                if d_fin <= d_deb + 1e-9:
                    raise ErreurValidationM8(
                        f"Disponibilité invalide (fin <= début) pour {pid} : {bloc!r}."
                    )
                plages_raw.append((d_deb, d_fin))
            return _fusionner_plages(plages_raw)

    debs_raw = [x.strip() for x in re.split(r"[;|,]", str(row["dispo_debut_h"])) if x.strip()]
    fins_raw = [x.strip() for x in re.split(r"[;|,]", str(row["dispo_fin_h"])) if x.strip()]
    if not debs_raw or len(debs_raw) != len(fins_raw):
        raise ErreurValidationM8(
            f"Nombre incohérent de bornes de disponibilité pour {pid}."
        )
    plages_raw = []
    for d_s, f_s in zip(debs_raw, fins_raw):
        d_deb = _parse_heure(d_s)
        d_fin = _parse_heure(f_s)
        if d_fin <= d_deb + 1e-9:
            raise ErreurValidationM8(
                f"Disponibilité invalide (fin <= début) pour {pid} ({d_s} -> {f_s})."
            )
        plages_raw.append((d_deb, d_fin))
    return _fusionner_plages(plages_raw)


def _valider_personnel(
    df_personnel: pd.DataFrame,
    roles_valides: set[str],
    competences_valides: set[str] | None,
) -> pd.DataFrame:
    """Valide le DataFrame personnel et pré-parse horaires, plages et compétences."""
    if not isinstance(df_personnel, pd.DataFrame):
        raise ErreurValidationM8("L'entrée 'personnel' doit être un DataFrame Pandas.")

    req = [
        "personne_id",
        "role",
        "competence",
        "heures_max",
        "cout_h",
        "dispo_debut_h",
        "dispo_fin_h",
    ]
    manquantes = [c for c in req if c not in df_personnel.columns]
    if manquantes:
        raise ErreurValidationM8(f"Colonnes manquantes dans personnel : {manquantes}")

    if df_personnel.empty:
        df = df_personnel.copy()
        df["_plages_dispo"] = pd.Series(dtype=object)
        df["_competences_set"] = pd.Series(dtype=object)
        return df

    has_plages_col = "plages_dispo" in df_personnel.columns
    req_non_null = [
        c for c in req if not (has_plages_col and c in ("dispo_debut_h", "dispo_fin_h"))
    ]
    if df_personnel[req_non_null].isna().any().any():
        raise ErreurValidationM8("Valeurs manquantes détectées dans personnel.")
    if not has_plages_col and df_personnel[["dispo_debut_h", "dispo_fin_h"]].isna().any().any():
        raise ErreurValidationM8("Valeurs manquantes dans dispo_debut_h/dispo_fin_h.")

    df = df_personnel.copy()
    df["personne_id"] = df["personne_id"].apply(lambda v: _normaliser_id(v, "personne_id"))
    df["role"] = df["role"].apply(lambda v: _normaliser_id(v, "role"))

    if df["personne_id"].duplicated().any():
        dups = df[df["personne_id"].duplicated()]["personne_id"].tolist()
        raise ErreurValidationM8(
            f"Identifiants dupliqués dans personnel après normalisation : {dups}"
        )

    roles_inconnus = set(df["role"]) - roles_valides
    if roles_inconnus:
        raise ErreurValidationM8(f"Rôles inconnus dans personnel : {sorted(roles_inconnus)}")

    heures_max_list = []
    cout_h_list = []
    plages_list = []
    comp_sets = []

    for _, row in df.iterrows():
        h_max = _verifier_nombre_fini(row["heures_max"], "heures_max")
        if h_max <= 0:
            raise ErreurValidationM8(
                f"heures_max doit être > 0 pour {row['personne_id']} : {h_max}"
            )
        c_h = _verifier_nombre_fini(row["cout_h"], "cout_h")
        if c_h < 0:
            raise ErreurValidationM8(
                f"cout_h négatif interdit pour {row['personne_id']} : {c_h}"
            )
        heures_max_list.append(h_max)
        cout_h_list.append(c_h)

        plages = _parse_plages_dispo(row, has_plages_col)
        plages_list.append(plages)

        comps = _parse_competences(row["competence"])
        if not comps:
            raise ErreurValidationM8(
                f"Compétence vide ou invalide pour {row['personne_id']}."
            )
        if competences_valides is not None:
            inconnues = comps - competences_valides
            if inconnues:
                raise ErreurValidationM8(
                    f"Compétences inconnues pour {row['personne_id']} : {sorted(inconnues)}"
                )
        comp_sets.append(comps)

    df["heures_max"] = heures_max_list
    df["cout_h"] = cout_h_list
    df["_plages_dispo"] = plages_list
    df["_competences_set"] = comp_sets
    return df


def _valider_besoins(
    df_besoins: pd.DataFrame,
    tournees_ids: set[str],
    roles_valides: set[str],
    competences_valides: set[str] | None,
) -> pd.DataFrame:
    """Valide les besoins individualisés par tournée et par rôle."""
    if not isinstance(df_besoins, pd.DataFrame):
        raise ErreurValidationM8("L'entrée 'besoins' doit être un DataFrame Pandas.")

    req = ["tournee_id", "role", "nombre_souhaite", "nombre_minimal"]
    manquantes = [c for c in req if c not in df_besoins.columns]
    if manquantes:
        raise ErreurValidationM8(
            f"Colonnes manquantes dans besoins_tournees : {manquantes}"
        )

    if df_besoins.empty:
        if tournees_ids:
            raise ErreurValidationM8(
                "besoins_tournees est vide alors que des tournées existent."
            )
        df = df_besoins.copy()
        df["competence_requise"] = pd.Series(dtype=str)
        df["priorite_tournee"] = pd.Series(dtype=float)
        return df

    if df_besoins[req].isna().any().any():
        raise ErreurValidationM8(
            "Valeurs manquantes dans les colonnes obligatoires de besoins_tournees."
        )

    df = df_besoins.copy()
    df["tournee_id"] = df["tournee_id"].apply(lambda v: _normaliser_id(v, "tournee_id"))
    df["role"] = df["role"].apply(lambda v: _normaliser_id(v, "role"))

    if df.duplicated(subset=["tournee_id", "role"]).any():
        dups = df[df.duplicated(subset=["tournee_id", "role"])][
            ["tournee_id", "role"]
        ].to_dict("records")
        raise ErreurValidationM8(
            f"Doublons (tournee_id, role) après normalisation dans besoins_tournees : {dups}"
        )

    roles_inconnus = set(df["role"]) - roles_valides
    if roles_inconnus:
        raise ErreurValidationM8(
            f"Rôles inconnus dans besoins_tournees : {sorted(roles_inconnus)}"
        )

    inconnues_t = set(df["tournee_id"]) - tournees_ids
    if inconnues_t:
        raise ErreurValidationM8(
            f"Tournées référencées dans besoins_tournees absentes de M7 : {sorted(inconnues_t)}"
        )

    sans_besoin = tournees_ids - set(df["tournee_id"])
    if sans_besoin:
        raise ErreurValidationM8(
            f"Tournées du fichier M7 sans aucun besoin déclaré : {sorted(sans_besoin)}"
        )

    for col in ("nombre_souhaite", "nombre_minimal"):
        vals_col = []
        for v in df[col]:
            num = _verifier_nombre_fini(v, col)
            if num < 0 or num % 1 != 0:
                raise ErreurValidationM8(
                    f"Colonne '{col}' doit contenir des entiers >= 0 (reçu {v!r})."
                )
            vals_col.append(int(num))
        df[col] = vals_col

    if (df["nombre_minimal"] > df["nombre_souhaite"]).any():
        bad = df[df["nombre_minimal"] > df["nombre_souhaite"]][
            ["tournee_id", "role", "nombre_minimal", "nombre_souhaite"]
        ].to_dict("records")
        raise ErreurValidationM8(
            f"nombre_minimal supérieur à nombre_souhaite : {bad}"
        )

    if "competence_requise" in df.columns:
        df["competence_requise"] = (
            df["competence_requise"].fillna("").astype(str).str.strip()
        )
    else:
        df["competence_requise"] = ""

    if competences_valides is not None:
        for req_c in df["competence_requise"]:
            if req_c and not (_parse_competences(req_c) <= competences_valides):
                raise ErreurValidationM8(
                    f"Compétence requise inconnue dans besoins_tournees : {req_c!r}"
                )

    if "priorite_tournee" in df.columns:
        if df["priorite_tournee"].isna().any():
            raise ErreurValidationM8("Valeurs manquantes dans priorite_tournee.")
        prios = []
        for v in df["priorite_tournee"]:
            pr = _verifier_nombre_fini(v, "priorite_tournee")
            if pr <= 0:
                raise ErreurValidationM8(
                    f"priorite_tournee doit être > 0 (reçu {pr})."
                )
            prios.append(pr)
        df["priorite_tournee"] = prios
        nb_prios = df.groupby("tournee_id")["priorite_tournee"].nunique()
        incoherentes = nb_prios[nb_prios > 1].index.tolist()
        if incoherentes:
            raise ErreurValidationM8(
                f"Priorités contradictoires pour la même tournée : {incoherentes}"
            )
    else:
        df["priorite_tournee"] = 1.0

    return df


def _valider_projets(df_projets: pd.DataFrame) -> pd.DataFrame:
    """Valide le DataFrame des projets d'investissement."""
    if not isinstance(df_projets, pd.DataFrame):
        raise ErreurValidationM8("L'entrée 'projets' doit être un DataFrame Pandas.")

    req = ["projet_id", "nom", "cout_dt", "gain_estime_dt"]
    manquantes = [c for c in req if c not in df_projets.columns]
    if manquantes:
        raise ErreurValidationM8(f"Colonnes manquantes dans projets : {manquantes}")

    if df_projets.empty:
        return df_projets.copy()

    if df_projets[req].isna().any().any():
        raise ErreurValidationM8("Valeurs manquantes détectées dans projets.")

    df = df_projets.copy()
    df["projet_id"] = df["projet_id"].apply(lambda v: _normaliser_id(v, "projet_id"))

    if df["projet_id"].duplicated().any():
        dups = df[df["projet_id"].duplicated()]["projet_id"].tolist()
        raise ErreurValidationM8(
            f"Identifiants dupliqués dans projets après normalisation : {dups}"
        )

    couts = []
    gains = []
    for _, row in df.iterrows():
        c = _verifier_nombre_fini(row["cout_dt"], "cout_dt")
        if c < 0:
            raise ErreurValidationM8(
                f"cout_dt négatif interdit pour {row['projet_id']} : {c}"
            )
        g = _verifier_nombre_fini(row["gain_estime_dt"], "gain_estime_dt")
        couts.append(c)
        gains.append(g)

    df["cout_dt"] = couts
    df["gain_estime_dt"] = gains
    return df


def _valider_parametres(params: dict[str, Any]) -> dict[str, Any]:
    """Valide et normalise tous les paramètres utilisateur du module."""
    p = dict(params)
    convention = str(p.get("convention_horaire", CONVENTION_HORAIRE_DEFINITIVE))
    if convention not in CONVENTIONS_HORAIRES:
        raise ErreurValidationM8(
            f"convention_horaire invalide {convention!r} : conventions acceptées "
            f"{sorted(CONVENTIONS_HORAIRES)}."
        )
    p["convention_horaire"] = convention

    tampon = _verifier_nombre_fini(
        p.get("tampon_transition_min", TAMPON_TRANSITION_DEFAUT_MIN),
        "tampon_transition_min",
    )
    if tampon < 0:
        raise ErreurValidationM8(
            f"tampon_transition_min ne peut pas être négatif : {tampon}"
        )
    p["tampon_transition_min"] = tampon

    if p.get("tampon_inter_sites_min") is not None:
        t_inter = _verifier_nombre_fini(
            p["tampon_inter_sites_min"], "tampon_inter_sites_min"
        )
        if t_inter < 0:
            raise ErreurValidationM8(
                f"tampon_inter_sites_min ne peut pas être négatif : {t_inter}"
            )
        p["tampon_inter_sites_min"] = t_inter

    if p.get("tampons_sites") is not None:
        ts_raw = p["tampons_sites"]
        if not isinstance(ts_raw, dict):
            raise ErreurValidationM8("tampons_sites doit être un dictionnaire {(site_a, site_b): minutes}.")
        ts_clean: dict[tuple[str, str], float] = {}
        for cle, val in ts_raw.items():
            if not (isinstance(cle, tuple) and len(cle) == 2):
                raise ErreurValidationM8(f"Clé invalide dans tampons_sites : {cle!r}")
            v_num = _verifier_nombre_fini(val, f"tampons_sites[{cle}]")
            if v_num < 0:
                raise ErreurValidationM8(
                    f"Tampon de transition négatif interdit dans tampons_sites[{cle}] : {v_num}"
                )
            ts_clean[(str(cle[0]).strip(), str(cle[1]).strip())] = v_num
        p["tampons_sites"] = ts_clean

    budget_max = _verifier_nombre_fini(p.get("budget_max", 60000.0), "budget_max")
    if budget_max < 0:
        raise ErreurValidationM8(
            f"budget_max ne peut pas être négatif : {budget_max}"
        )
    p["budget_max"] = budget_max

    if p.get("time_limit") is not None:
        tl = _verifier_nombre_fini(p["time_limit"], "time_limit")
        if tl <= 0:
            raise ErreurValidationM8(f"time_limit doit être > 0 : {tl}")
        p["time_limit"] = tl

    if p.get("mip_gap") is not None:
        mg = _verifier_nombre_fini(p["mip_gap"], "mip_gap")
        if mg < 0:
            raise ErreurValidationM8(f"mip_gap ne peut pas être négatif : {mg}")
        p["mip_gap"] = mg

    if (p.get("horizon_debut_h") is not None) != (p.get("horizon_fin_h") is not None):
        raise ErreurValidationM8(
            "horizon_debut_h et horizon_fin_h doivent être spécifiés ensemble."
        )
    if p.get("horizon_debut_h") is not None:
        h_deb = _parse_heure(p["horizon_debut_h"])
        h_fin = _parse_heure(p["horizon_fin_h"])
        if h_fin <= h_deb + 1e-9:
            raise ErreurValidationM8(
                f"Horizon invalide : horizon_fin_h ({h_fin}) <= horizon_debut_h ({h_deb})."
            )
        p["horizon_debut_h"] = h_deb
        p["horizon_fin_h"] = h_fin

    if p.get("priorites_tournees") is not None:
        for tid, pr in p["priorites_tournees"].items():
            pr_val = _verifier_nombre_fini(pr, f"priorites_tournees[{tid}]")
            if pr_val <= 0:
                raise ErreurValidationM8(
                    f"Priorité invalide <= 0 pour {tid} : {pr_val}"
                )

    return p


def valider_donnees_m8(
    entrees: dict[str, pd.DataFrame],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Valide l'ensemble des entrées et paramètres de M8 avant toute optimisation."""
    if not isinstance(entrees, dict):
        raise ErreurValidationM8("'entrees' doit être un dictionnaire.")

    cles_req = {"tournees", "personnel", "besoins", "projets"}
    manquantes = cles_req - set(entrees.keys())
    if manquantes:
        raise ErreurValidationM8(f"Entrées manquantes pour M8 : {sorted(manquantes)}")

    p_val = _valider_parametres(params or {})
    roles_valides = set(p_val.get("roles_valides", ROLES_VALIDES))
    comp_valides_raw = p_val.get("competences_valides")
    competences_valides = set(comp_valides_raw) if comp_valides_raw is not None else None

    tournees_agg = _preparer_tournees(
        entrees["tournees"], convention_horaire=p_val["convention_horaire"]
    )
    pers_val = _valider_personnel(
        entrees["personnel"], roles_valides, competences_valides
    )
    besoins_val = _valider_besoins(
        entrees["besoins"],
        set(tournees_agg["tournee_id"]),
        roles_valides,
        competences_valides,
    )
    if p_val.get("priorites_tournees") is not None:
        inconnues = set(str(k).strip() for k in p_val["priorites_tournees"]) - set(
            tournees_agg["tournee_id"]
        )
        if inconnues:
            raise ErreurValidationM8(
                f"Tournées inexistantes dans priorites_tournees : {sorted(inconnues)}"
            )

    projets_val = _valider_projets(entrees["projets"])

    return {
        "params": p_val,
        "tournees_agg": tournees_agg,
        "personnel": pers_val,
        "besoins": besoins_val,
        "projets": projets_val,
    }


# ---------------------------------------------------------------------------
# Disponibilités, transitions inter-sites et contrôle post-résolution
# ---------------------------------------------------------------------------


def _est_disponible(
    plages_dispo: list[tuple[float, float]],
    tour_deb: float,
    tour_fin: float,
) -> bool:
    """Vérifie qu'au moins une plage de disponibilité couvre tout [tour_deb, tour_fin]."""
    return any(
        d <= tour_deb + 1e-9 and tour_fin <= f + 1e-9
        for d, f in plages_dispo
    )


def _heures_dispo_sur_horizon(
    plages_dispo: list[tuple[float, float]],
    horizon_deb: float,
    horizon_fin: float,
) -> float:
    """Calcule la durée exacte disponible d'une personne dans [horizon_deb, horizon_fin]."""
    if horizon_fin <= horizon_deb + 1e-9:
        return 0.0
    total = 0.0
    for deb, fin in plages_dispo:
        inter = min(fin, horizon_fin) - max(deb, horizon_deb)
        if inter > 0.0:
            total += inter
    return total


def _calculer_tampon_h(
    site_1: str,
    site_2: str,
    tampon_defaut_min: float,
    tampons_sites: dict[tuple[str, str], float] | None = None,
    tampon_inter_sites_min: float | None = None,
) -> float:
    """Retourne le temps de transition requis (en heures) entre site_1 et site_2."""
    if tampons_sites:
        if (site_1, site_2) in tampons_sites:
            return float(tampons_sites[(site_1, site_2)]) / 60.0
        if (site_2, site_1) in tampons_sites:
            return float(tampons_sites[(site_2, site_1)]) / 60.0
    if site_1 != site_2 and tampon_inter_sites_min is not None:
        return float(tampon_inter_sites_min) / 60.0
    return float(tampon_defaut_min) / 60.0


def _tournes_incompatibles(
    t1: dict[str, Any],
    t2: dict[str, Any],
    tampon_defaut_min: float,
    tampons_sites: dict[tuple[str, str], float] | None = None,
    tampon_inter_sites_min: float | None = None,
) -> bool:
    """Vérifie si deux tournées se chevauchent ou violent le tampon de transition."""
    tamp_12 = _calculer_tampon_h(
        str(t1["site_id"]),
        str(t2["site_id"]),
        tampon_defaut_min,
        tampons_sites,
        tampon_inter_sites_min,
    )
    tamp_21 = _calculer_tampon_h(
        str(t2["site_id"]),
        str(t1["site_id"]),
        tampon_defaut_min,
        tampons_sites,
        tampon_inter_sites_min,
    )
    d1, f1 = float(t1["debut_h"]), float(t1["fin_h"])
    d2, f2 = float(t2["debut_h"]), float(t2["fin_h"])
    return (d1 < f2 + tamp_21 - 1e-9) and (d2 < f1 + tamp_12 - 1e-9)


def verifier_coherence_planning(
    df_planning: pd.DataFrame,
    tournees_agg: pd.DataFrame,
    pers: pd.DataFrame,
    besoins: pd.DataFrame,
    df_etat: pd.DataFrame,
    params: dict[str, Any],
) -> None:
    """Contrôle indépendant de toutes les contraintes métier sur la solution retournée."""
    t_map = {str(r["tournee_id"]): r for r in tournees_agg.to_dict("records")}
    p_map = pers.set_index("personne_id")
    b_map = {
        (str(r["tournee_id"]), str(r["role"])): r
        for r in besoins.to_dict("records")
    }
    etat_map = dict(zip(df_etat["tournee_id"], df_etat["etat_tournee"]))

    tampon_min = float(params.get("tampon_transition_min", TAMPON_TRANSITION_DEFAUT_MIN))
    tampons_sites = params.get("tampons_sites")
    tampon_inter = params.get("tampon_inter_sites_min")

    if not df_planning.empty:
        # 1. Pas d'affectation sur tournée abandonnée ni doublon personne-tournée
        if df_planning.duplicated(subset=["personne_id", "tournee_id"]).any():
            raise RuntimeError("Violation : double affectation d'une personne sur une même tournée.")

        for _, row in df_planning.iterrows():
            pid = str(row["personne_id"])
            tid = str(row["tournee_id"])
            role = str(row["role"])
            if pid not in p_map.index or tid not in t_map:
                raise RuntimeError(f"Violation : identifiant inconnu ({pid}, {tid}).")
            if etat_map.get(tid) == "abandonnee":
                raise RuntimeError(f"Violation : affectation résiduelle sur tournée abandonnée {tid}.")
            if role != str(p_map.loc[pid, "role"]):
                raise RuntimeError(f"Violation : rôle incompatible pour {pid} ({role}).")
            comp_req = _parse_competences(b_map[(tid, role)]["competence_requise"])
            if comp_req and not (comp_req <= p_map.loc[pid, "_competences_set"]):
                raise RuntimeError(f"Violation : compétence requise {comp_req} manquante pour {pid}.")
            t = t_map[tid]
            if not _est_disponible(
                p_map.loc[pid, "_plages_dispo"],
                float(t["debut_h"]),
                float(t["fin_h"]),
            ):
                raise RuntimeError(f"Violation : disponibilité non respectée pour {pid} sur {tid}.")

        # 2. Heures max et transitions entre tournées successives d'une même personne
        for pid, grp in df_planning.groupby("personne_id"):
            if grp["heures"].sum() > float(p_map.loc[pid, "heures_max"]) + 1e-6:
                raise RuntimeError(f"Violation : dépassement heures_max pour {pid}.")
            t_pers = [t_map[str(tid)] for tid in grp["tournee_id"]]
            for i in range(len(t_pers)):
                for j in range(i + 1, len(t_pers)):
                    if _tournes_incompatibles(
                        t_pers[i], t_pers[j], tampon_min, tampons_sites, tampon_inter
                    ):
                        raise RuntimeError(
                            f"Violation : chevauchement ou tampon non respecté pour {pid} "
                            f"({t_pers[i]['tournee_id']} vs {t_pers[j]['tournee_id']})."
                        )

    # 3. Respect des bornes [nombre_minimal, nombre_souhaite] ou 0 si abandonnée
    aff_cnt = (
        df_planning.groupby(["tournee_id", "role"]).size().to_dict()
        if not df_planning.empty
        else {}
    )
    for (tid, role), b in b_map.items():
        cnt = aff_cnt.get((tid, role), 0)
        if etat_map[tid] == "abandonnee":
            if cnt != 0:
                raise RuntimeError(f"Violation : tournée abandonnée {tid} conserve {cnt} affectation(s).")
        else:
            if not (int(b["nombre_minimal"]) <= cnt <= int(b["nombre_souhaite"])):
                raise RuntimeError(
                    f"Violation : effectif {cnt} hors bornes [{b['nombre_minimal']}, {b['nombre_souhaite']}] "
                    f"pour ({tid}, {role})."
                )


def _appliquer_surcharges_besoins(
    df_besoins: pd.DataFrame, params: dict[str, Any]
) -> pd.DataFrame:
    """Applique d'éventuelles surcharges paramétriques de priorités ou compétences."""
    df = df_besoins.copy()
    priorites_map = params.get("priorites_tournees")
    if priorites_map:
        for tid, prio in priorites_map.items():
            df.loc[df["tournee_id"] == str(tid).strip(), "priorite_tournee"] = float(prio)

    comp_map = params.get("competences_requises")
    if comp_map:
        for cle, comp in comp_map.items():
            if isinstance(cle, tuple) and len(cle) == 2:
                tid, role = str(cle[0]).strip(), str(cle[1]).strip()
                df.loc[
                    (df["tournee_id"] == tid) & (df["role"] == role),
                    "competence_requise",
                ] = str(comp).strip()
            else:
                df.loc[df["role"] == str(cle).strip(), "competence_requise"] = str(
                    comp
                ).strip()

    return df


def _construire_couverture_et_etats(
    tournees_agg: pd.DataFrame,
    df_besoins: pd.DataFrame,
    df_planning: pd.DataFrame,
    priorites_tournees: dict[str, float],
    eligibles_par_kr: dict[tuple[str, str], list[str]],
    pers_par_role: dict[str, list[str]],
    pers_comps: dict[str, set[str]],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, str]:
    """Calcule couverture_besoins, etat_tournees, besoins_non_couverts et statut opérationnel."""
    if tournees_agg.empty or df_besoins.empty:
        return (
            pd.DataFrame(columns=COLONNES_COUVERTURE),
            pd.DataFrame(
                columns=[
                    "tournee_id",
                    "site_id",
                    "vehicule_id",
                    "debut_h",
                    "fin_h",
                    "duree_h",
                    "creneau",
                    "priorite_tournee",
                    "etat_tournee",
                    "nb_souhaite_total",
                    "nb_minimal_total",
                    "nb_affecte_total",
                    "taux_couverture",
                ]
            ),
            pd.DataFrame(columns=COLONNES_BESOINS_NON_COUVERTS),
            "COMPLET",
        )

    affectes_map: dict[tuple[str, str], int] = {}
    if not df_planning.empty:
        grp = df_planning.groupby(["tournee_id", "role"]).size()
        for (tid, role), cnt in grp.items():
            affectes_map[(str(tid), str(role))] = int(cnt)

    etat_par_tournee: dict[str, str] = {}
    for tid, grp in df_besoins.groupby("tournee_id"):
        tid_s = str(tid)
        sous_min = False
        tout_souhaite = True
        total_aff = 0
        total_min = 0
        for _, row in grp.iterrows():
            aff = affectes_map.get((tid_s, str(row["role"])), 0)
            n_min = int(row["nombre_minimal"])
            n_souh = int(row["nombre_souhaite"])
            total_aff += aff
            total_min += n_min
            if aff < n_min:
                sous_min = True
            if aff < n_souh:
                tout_souhaite = False

        if sous_min or (total_min > 0 and total_aff == 0):
            etat_par_tournee[tid_s] = "abandonnee"
        elif tout_souhaite:
            etat_par_tournee[tid_s] = "couverte"
        else:
            etat_par_tournee[tid_s] = "effectif_reduit"

    lignes_couv = []
    lignes_non_couv = []

    for _, row in df_besoins.iterrows():
        tid = str(row["tournee_id"])
        role = str(row["role"])
        n_souh = int(row["nombre_souhaite"])
        n_min = int(row["nombre_minimal"])
        comp_req = str(row["competence_requise"])
        aff = affectes_map.get((tid, role), 0)
        non_couv = max(0, n_souh - aff)
        taux = round(100.0 * aff / n_souh, 2) if n_souh > 0 else 100.0
        etat = etat_par_tournee[tid]

        lignes_couv.append(
            {
                "tournee_id": tid,
                "role": role,
                "nombre_souhaite": n_souh,
                "nombre_minimal": n_min,
                "nombre_affecte": aff,
                "nombre_non_couvert": non_couv,
                "taux_couverture": taux,
                "etat_tournee": etat,
                "competence_requise": comp_req,
            }
        )

        if non_couv > 0:
            elig_cnt = len(eligibles_par_kr.get((tid, role), []))
            comp_req_set = _parse_competences(comp_req)
            if comp_req_set:
                pers_avec_comp = [
                    p
                    for p in pers_par_role.get(role, [])
                    if comp_req_set <= pers_comps.get(p, set())
                ]
                if len(pers_avec_comp) < n_min or (
                    len(pers_avec_comp) < n_souh and elig_cnt < n_souh
                ):
                    motif = "competence_manquante"
                elif elig_cnt < n_min or (elig_cnt < n_souh and etat != "abandonnee"):
                    motif = "disponibilite_insuffisante"
                elif etat == "abandonnee":
                    motif = "tournee_abandonnee"
                else:
                    motif = "effectif_insuffisant"
            elif elig_cnt < n_min or (elig_cnt < n_souh and etat != "abandonnee"):
                motif = "disponibilite_insuffisante"
            elif etat == "abandonnee":
                motif = "tournee_abandonnee"
            else:
                motif = "effectif_insuffisant"

            lignes_non_couv.append(
                {
                    "tournee_id": tid,
                    "role": role,
                    "nombre_souhaite": n_souh,
                    "nombre_minimal": n_min,
                    "nombre_affecte": aff,
                    "nombre_non_couvert": non_couv,
                    "etat_tournee": etat,
                    "competence_requise": comp_req,
                    "motif": motif,
                }
            )

    df_couv = pd.DataFrame(lignes_couv, columns=COLONNES_COUVERTURE)
    df_non_couv = pd.DataFrame(lignes_non_couv, columns=COLONNES_BESOINS_NON_COUVERTS)

    lignes_etat = []
    for _, t in tournees_agg.iterrows():
        tid = str(t["tournee_id"])
        sub = df_couv[df_couv["tournee_id"] == tid]
        souh_tot = int(sub["nombre_souhaite"].sum())
        min_tot = int(sub["nombre_minimal"].sum())
        aff_tot = int(sub["nombre_affecte"].sum())
        taux_t = round(100.0 * aff_tot / souh_tot, 2) if souh_tot > 0 else 100.0
        lignes_etat.append(
            {
                "tournee_id": tid,
                "site_id": t["site_id"],
                "vehicule_id": t["vehicule_id"],
                "debut_h": t["debut_h"],
                "fin_h": t["fin_h"],
                "duree_h": t["duree_h"],
                "creneau": t["creneau"],
                "priorite_tournee": priorites_tournees.get(tid, 1.0),
                "etat_tournee": etat_par_tournee[tid],
                "nb_souhaite_total": souh_tot,
                "nb_minimal_total": min_tot,
                "nb_affecte_total": aff_tot,
                "taux_couverture": taux_t,
            }
        )
    df_etat = pd.DataFrame(lignes_etat)

    etats = set(df_etat["etat_tournee"]) if not df_etat.empty else set()
    if not etats or etats == {"couverte"}:
        statut_op = "COMPLET"
    elif etats == {"abandonnee"}:
        statut_op = "AUCUNE_TOURNEE_COUVERTE"
    elif "abandonnee" in etats:
        statut_op = "PARTIEL"
    else:
        statut_op = "EFFECTIF_REDUIT"

    return df_couv, df_etat, df_non_couv, statut_op


def _solution_base_personnel(
    tournees_agg: pd.DataFrame,
    df_personnel: pd.DataFrame,
    df_besoins: pd.DataFrame,
    tampon_defaut_min: float,
    tampons_sites: dict[tuple[str, str], float] | None = None,
    tampon_inter_sites_min: float | None = None,
) -> dict[str, Any]:
    """Heuristique gloutonne (premier disponible) pour comparaison avec Gurobi."""
    heures_utilisees = {str(p): 0.0 for p in df_personnel["personne_id"]}
    tournees_prises: dict[str, list[dict[str, Any]]] = {
        str(p): [] for p in df_personnel["personne_id"]
    }
    cout_total = 0.0
    nb_postes_souhaites = (
        int(df_besoins["nombre_souhaite"].sum()) if not df_besoins.empty else 0
    )
    nb_postes_pourvus = 0

    t_dict = {str(r["tournee_id"]): r for r in tournees_agg.to_dict("records")}
    for _, b in df_besoins.iterrows():
        tid = str(b["tournee_id"])
        role = str(b["role"])
        souh = int(b["nombre_souhaite"])
        comp_req = _parse_competences(b["competence_requise"])
        t = t_dict[tid]
        dur = float(t["duree_h"])
        deb, fin = float(t["debut_h"]), float(t["fin_h"])

        pourvus = 0
        for _, p in df_personnel.iterrows():
            if pourvus >= souh:
                break
            pid = str(p["personne_id"])
            if str(p["role"]) != role:
                continue
            if comp_req and not (comp_req <= p["_competences_set"]):
                continue
            if not _est_disponible(p["_plages_dispo"], deb, fin):
                continue
            if heures_utilisees[pid] + dur > float(p["heures_max"]) + 1e-6:
                continue
            if any(
                _tournes_incompatibles(
                    t, t_ex, tampon_defaut_min, tampons_sites, tampon_inter_sites_min
                )
                for t_ex in tournees_prises[pid]
            ):
                continue
            heures_utilisees[pid] += dur
            tournees_prises[pid].append(t)
            cout_total += float(p["cout_h"]) * dur
            pourvus += 1
            nb_postes_pourvus += 1

    return {
        "cout_total_dt": round(cout_total, 2),
        "couverture_pct": round(
            100.0 * nb_postes_pourvus / max(1, nb_postes_souhaites), 2
        ),
    }


def _executer_passe_gurobi(
    model: gp.Model,
    deadline: float | None,
) -> tuple[str, bool]:
    """Exécute une passe Gurobi en respectant l'échéance globale.

    Retourne (statut_chaine, optimalite_prouvee).
    """
    if deadline is not None:
        restant = deadline - time.perf_counter()
        if restant <= 0.0:
            return "TIME_LIMIT", False
        model.setParam("TimeLimit", restant)

    model.optimize()
    st_code = model.Status
    st_str = _statut_gurobi(st_code)
    return st_str, (st_code == GRB.OPTIMAL)


def _classifier_etat_solution(
    statut_solveur: str,
    solution_trouvee: bool,
    erreur_exec: bool = False,
) -> str:
    """Classe explicitement l'état de résolution d'un sous-modèle."""
    if erreur_exec:
        return "ERREUR_EXECUTION"
    if statut_solveur == "OPTIMAL" and solution_trouvee:
        return "OPTIMAL"
    if statut_solveur in ("INFEASIBLE", "INF_OR_UNBD", "UNBOUNDED"):
        return "INFAISABLE"
    if solution_trouvee:
        return "SOLUTION_REALISABLE_NON_OPTIMALE"
    return "AUCUNE_SOLUTION_EXPLOITABLE"


def resoudre_affectation_personnel(
    df_tournees: pd.DataFrame,
    df_personnel: pd.DataFrame,
    df_besoins: pd.DataFrame,
    params: dict[str, Any] | None = None,
    _deadline: float | None = None,
) -> dict[str, Any]:
    """Partie A : affecte le personnel aux tournées (PLNE lexicographique 3 niveaux).

    Ordre lexicographique strict :
    1. Maintenir le maximum de tournées réalisables (par palier de priorité décroissant).
    2. Maximiser le nombre de postes souhaités satisfaits (`nombre_souhaite`).
    3. Minimiser le coût salarial total (DT).

    Seules les étapes prouvées optimales (`GRB.OPTIMAL`) sont verrouillées.
    Si une étape retourne `TIME_LIMIT` ou `SUBOPTIMAL`, aucune étape suivante
    n'est faussement étiquetée optimale.
    """
    p_val = _valider_parametres(params or {})
    convention = p_val["convention_horaire"]
    tampon_min = p_val["tampon_transition_min"]
    tampons_sites = p_val.get("tampons_sites")
    tampon_inter_sites_min = p_val.get("tampon_inter_sites_min")
    roles_valides = set(p_val.get("roles_valides", ROLES_VALIDES))
    comp_valides_raw = p_val.get("competences_valides")
    competences_valides = set(comp_valides_raw) if comp_valides_raw is not None else None

    tournees_agg = _preparer_tournees(df_tournees, convention_horaire=convention)
    pers = _valider_personnel(df_personnel, roles_valides, competences_valides)
    besoins = _valider_besoins(
        df_besoins, set(tournees_agg["tournee_id"]), roles_valides, competences_valides
    )
    besoins = _appliquer_surcharges_besoins(besoins, p_val)

    if tournees_agg.empty:
        couv_v, etat_v, non_couv_v, st_op = _construire_couverture_et_etats(
            tournees_agg,
            besoins,
            pd.DataFrame(columns=COLONNES_PLANNING),
            {},
            {},
            {},
            {},
        )
        return {
            "status": "OPTIMAL",
            "statut_solveur": "OPTIMAL",
            "etat_solution": "OPTIMAL",
            "statut_operationnel": st_op,
            "solution_trouvee": True,
            "optimalite_prouvee": True,
            "lexicographie_garantie": True,
            "etapes_lexico": [],
            "planning": pd.DataFrame(columns=COLONNES_PLANNING),
            "couverture_besoins": couv_v,
            "etat_tournees": etat_v,
            "besoins_non_couverts": non_couv_v,
            "cout_total_dt": 0.0,
            "temps_resolution_s": 0.0,
            "meta_lexico": {
                "tours_maintenues": 0,
                "postes_affectes": 0,
                "cout_total_dt": 0.0,
            },
            "base": {"cout_total_dt": 0.0, "couverture_pct": 100.0},
        }

    t0 = time.perf_counter()
    deadline = _deadline
    if deadline is None and p_val.get("time_limit") is not None:
        deadline = t0 + float(p_val["time_limit"])

    tournees_list = tournees_agg.to_dict("records")
    t_map = {str(r["tournee_id"]): r for r in tournees_list}
    priorites_tournees = {
        str(k): float(v)
        for k, v in besoins.groupby("tournee_id")["priorite_tournee"].first().items()
    }

    pers_par_role: dict[str, list[str]] = {}
    pers_comps: dict[str, set[str]] = {}
    for _, p in pers.iterrows():
        pid = str(p["personne_id"])
        r_p = str(p["role"])
        pers_par_role.setdefault(r_p, []).append(pid)
        pers_comps[pid] = p["_competences_set"]

    etapes_lexico: list[dict[str, Any]] = []
    toutes_etapes_optimales = True
    statut_solveur = "OPTIMAL"
    erreur_exec = False
    sol_trouvee = False
    lignes = []
    cout_total = 0.0
    eligibles_par_kr: dict[tuple[str, str], list[str]] = {}

    try:
        model = gp.Model("M8_PartieA_Affectation_Lexicographique")
        model.setParam("OutputFlag", 0)
        # Écart d'optimalité strictement nul sur les priorités opérationnelles 1 et 2
        model.setParam("MIPGap", 0.0)

        u: dict[str, gp.Var] = {
            str(t["tournee_id"]): model.addVar(vtype=GRB.BINARY, name=f"u_{t['tournee_id']}")
            for t in tournees_list
        }

        x: dict[tuple[str, str, str], gp.Var] = {}
        a: dict[tuple[str, str], gp.Var] = {}

        for _, b in besoins.iterrows():
            tid = str(b["tournee_id"])
            role = str(b["role"])
            n_souh = int(b["nombre_souhaite"])
            n_min = int(b["nombre_minimal"])
            comp_req = _parse_competences(b["competence_requise"])

            t = t_map[tid]
            deb, fin = float(t["debut_h"]), float(t["fin_h"])

            a[(tid, role)] = model.addVar(
                vtype=GRB.INTEGER, lb=0, ub=n_souh, name=f"a_{tid}_{role}"
            )

            elig_pids = []
            for _, p in pers.iterrows():
                pid = str(p["personne_id"])
                if str(p["role"]) != role:
                    continue
                if comp_req and not (comp_req <= p["_competences_set"]):
                    continue
                if not _est_disponible(p["_plages_dispo"], deb, fin):
                    continue
                x[(pid, tid, role)] = model.addVar(
                    vtype=GRB.BINARY, name=f"x_{pid}_{tid}_{role}"
                )
                elig_pids.append(pid)
            eligibles_par_kr[(tid, role)] = elig_pids

            vars_kr = [x[(pid, tid, role)] for pid in elig_pids]
            model.addConstr(
                a[(tid, role)] == gp.quicksum(vars_kr),
                name=f"comptage_{tid}_{role}",
            )
            model.addConstr(
                a[(tid, role)] >= n_min * u[tid],
                name=f"min_tour_{tid}_{role}",
            )
            model.addConstr(
                a[(tid, role)] <= n_souh * u[tid],
                name=f"max_tour_{tid}_{role}",
            )

        paires_incomp: list[tuple[str, str]] = []
        for i in range(len(tournees_list)):
            for j in range(i + 1, len(tournees_list)):
                t1, t2 = tournees_list[i], tournees_list[j]
                if _tournes_incompatibles(
                    t1, t2, tampon_min, tampons_sites, tampon_inter_sites_min
                ):
                    paires_incomp.append((str(t1["tournee_id"]), str(t2["tournee_id"])))

        for pid in pers["personne_id"].astype(str):
            for tid in t_map:
                vars_pt = [
                    var for (p_id, t_id, _), var in x.items() if p_id == pid and t_id == tid
                ]
                if len(vars_pt) > 1:
                    model.addConstr(gp.quicksum(vars_pt) <= 1, name=f"un_role_{pid}_{tid}")

            for t1_id, t2_id in paires_incomp:
                vars_p12 = [
                    var
                    for (p_id, t_id, _), var in x.items()
                    if p_id == pid and t_id in (t1_id, t2_id)
                ]
                if len(vars_p12) > 1:
                    model.addConstr(
                        gp.quicksum(vars_p12) <= 1,
                        name=f"transition_{pid}_{t1_id}_{t2_id}",
                    )

        durees_map = {str(r["tournee_id"]): float(r["duree_h"]) for r in tournees_list}
        for _, p in pers.iterrows():
            pid = str(p["personne_id"])
            vars_p = [
                durees_map[t_id] * var for (p_id, t_id, _), var in x.items() if p_id == pid
            ]
            if vars_p:
                model.addConstr(
                    gp.quicksum(vars_p) <= float(p["heures_max"]),
                    name=f"heures_max_{pid}",
                )

        paliers = sorted(set(priorites_tournees.values()), reverse=True)
        for palier in paliers:
            tours_palier = [
                tid for tid, pr in priorites_tournees.items() if abs(pr - palier) < 1e-9
            ]
            expr_p = gp.quicksum(u[tid] for tid in tours_palier)
            model.setObjective(expr_p, GRB.MAXIMIZE)
            st_str, est_opt = _executer_passe_gurobi(model, deadline)
            val_obj = round(float(model.ObjVal)) if model.SolCount > 0 else None
            etapes_lexico.append(
                {
                    "etape": f"priorite_1_palier_{palier}",
                    "statut": st_str,
                    "optimalite_prouvee": est_opt,
                    "valeur": val_obj,
                }
            )
            if not est_opt:
                toutes_etapes_optimales = False
                statut_solveur = st_str
                break
            model.addConstr(expr_p >= val_obj, name=f"fix_prio_{palier}")

        if toutes_etapes_optimales:
            expr_souh = gp.quicksum(a.values())
            model.setObjective(expr_souh, GRB.MAXIMIZE)
            st_str, est_opt = _executer_passe_gurobi(model, deadline)
            val_souh = round(float(model.ObjVal)) if model.SolCount > 0 else None
            etapes_lexico.append(
                {
                    "etape": "priorite_2_effectifs_souhaites",
                    "statut": st_str,
                    "optimalite_prouvee": est_opt,
                    "valeur": val_souh,
                }
            )
            if not est_opt:
                toutes_etapes_optimales = False
                statut_solveur = st_str
            else:
                model.addConstr(expr_souh >= val_souh, name="fix_souhaite")

        couts_map = {str(r["personne_id"]): float(r["cout_h"]) for _, r in pers.iterrows()}
        if toutes_etapes_optimales:
            if p_val.get("mip_gap") is not None:
                model.setParam("MIPGap", float(p_val["mip_gap"]))
            expr_cout = gp.quicksum(
                couts_map[pid] * durees_map[tid] * var
                for (pid, tid, _), var in x.items()
            )
            model.setObjective(expr_cout, GRB.MINIMIZE)
            st_str, est_opt = _executer_passe_gurobi(model, deadline)
            val_cout = round(float(model.ObjVal), 2) if model.SolCount > 0 else None
            etapes_lexico.append(
                {
                    "etape": "priorite_3_cout_personnel",
                    "statut": st_str,
                    "optimalite_prouvee": est_opt,
                    "valeur": val_cout,
                }
            )
            if not est_opt:
                toutes_etapes_optimales = False
                statut_solveur = st_str

        sol_trouvee = bool(model.SolCount > 0)
        if sol_trouvee:
            creneaux_map = {str(r["tournee_id"]): str(r["creneau"]) for r in tournees_list}
            for (pid, tid, role), var in x.items():
                if var.X > 0.5:
                    dur = durees_map[tid]
                    lignes.append(
                        {
                            "personne_id": pid,
                            "tournee_id": tid,
                            "role": role,
                            "creneau": creneaux_map[tid],
                            "heures": round(dur, 2),
                        }
                    )
                    cout_total += couts_map[pid] * dur
    except gp.GurobiError:
        toutes_etapes_optimales = False
        sol_trouvee = False
        statut_solveur = "ERREUR_EXECUTION"
        erreur_exec = True

    elapsed = round(time.perf_counter() - t0, 4)

    df_planning = pd.DataFrame(lignes, columns=COLONNES_PLANNING)
    if not df_planning.empty:
        df_planning = df_planning.sort_values(
            ["tournee_id", "role", "personne_id"]
        ).reset_index(drop=True)

    df_couv, df_etat, df_non_couv, statut_op = _construire_couverture_et_etats(
        tournees_agg,
        besoins,
        df_planning,
        priorites_tournees,
        eligibles_par_kr,
        pers_par_role,
        pers_comps,
    )

    if sol_trouvee:
        verifier_coherence_planning(
            df_planning, tournees_agg, pers, besoins, df_etat, p_val
        )

    etat_solution = _classifier_etat_solution(statut_solveur, sol_trouvee, erreur_exec)
    tours_maintenues = (
        int((df_etat["etat_tournee"] != "abandonnee").sum()) if not df_etat.empty else 0
    )
    postes_affectes = (
        int(df_couv["nombre_affecte"].sum()) if not df_couv.empty else 0
    )

    if toutes_etapes_optimales and sol_trouvee:
        status_global = (
            "OPTIMAL" if statut_op == "COMPLET" else f"OPTIMAL_{statut_op}"
        )
    else:
        status_global = statut_solveur

    base = _solution_base_personnel(
        tournees_agg,
        pers,
        besoins,
        tampon_min,
        tampons_sites,
        tampon_inter_sites_min,
    )
    return {
        "status": status_global,
        "statut_solveur": statut_solveur,
        "etat_solution": etat_solution,
        "statut_operationnel": statut_op,
        "solution_trouvee": sol_trouvee,
        "optimalite_prouvee": bool(toutes_etapes_optimales and sol_trouvee),
        "lexicographie_garantie": bool(toutes_etapes_optimales and sol_trouvee),
        "etapes_lexico": etapes_lexico,
        "planning": df_planning,
        "couverture_besoins": df_couv,
        "etat_tournees": df_etat,
        "besoins_non_couverts": df_non_couv,
        "cout_total_dt": round(cout_total, 2),
        "temps_resolution_s": elapsed,
        "meta_lexico": {
            "tours_maintenues": tours_maintenues,
            "postes_affectes": postes_affectes,
            "cout_total_dt": round(cout_total, 2),
        },
        "base": base,
    }


# ---------------------------------------------------------------------------
# Modèle d'investissement (Partie B — indépendant)
# ---------------------------------------------------------------------------


def _solution_base_investissements(
    df_projets: pd.DataFrame, budget_max: float
) -> dict[str, Any]:
    """Heuristique gloutonne (ordre du fichier) pour comparaison avec Gurobi."""
    budget_restant = float(budget_max)
    gain_total = 0.0
    for _, row in df_projets.iterrows():
        cout = float(row["cout_dt"])
        gain = float(row["gain_estime_dt"])
        if gain > 0 and cout <= budget_restant + 1e-6:
            budget_restant -= cout
            gain_total += gain
    return {"gain_total_dt": round(gain_total, 2)}


def resoudre_investissements(
    df_projets: pd.DataFrame,
    params: dict[str, Any] | None = None,
    _deadline: float | None = None,
) -> dict[str, Any]:
    """Partie B : sélectionne les projets d'investissement sous budget (PLNE)."""
    p_val = _valider_parametres(params or {})
    budget_max = p_val["budget_max"]
    projets = _valider_projets(df_projets)

    if projets.empty:
        return {
            "status": "OPTIMAL",
            "statut_solveur": "OPTIMAL",
            "etat_solution": "OPTIMAL",
            "solution_trouvee": True,
            "optimalite_prouvee": True,
            "investissements": pd.DataFrame(columns=COLONNES_INVESTISSEMENTS),
            "gain_total_dt": 0.0,
            "budget_utilise_dt": 0.0,
            "budget_restant_dt": round(budget_max, 2),
            "temps_resolution_s": 0.0,
            "base": {"gain_total_dt": 0.0},
        }

    t0 = time.perf_counter()
    deadline = _deadline
    if deadline is None and p_val.get("time_limit") is not None:
        deadline = t0 + float(p_val["time_limit"])

    statut_solveur = "OPTIMAL"
    est_opt = False
    sol_trouvee = False
    erreur_exec = False
    lignes = []
    gain_total = 0.0
    budget_utilise = 0.0

    try:
        model = gp.Model("M8_PartieB_Investissements")
        model.setParam("OutputFlag", 0)
        if p_val.get("mip_gap") is not None:
            model.setParam("MIPGap", p_val["mip_gap"])

        y: dict[str, gp.Var] = {}
        for _, row in projets.iterrows():
            jid = str(row["projet_id"])
            y[jid] = model.addVar(vtype=GRB.BINARY, name=f"y_{jid}")

        model.setObjective(
            gp.quicksum(
                float(row["gain_estime_dt"]) * y[str(row["projet_id"])]
                for _, row in projets.iterrows()
            ),
            GRB.MAXIMIZE,
        )

        model.addConstr(
            gp.quicksum(
                float(row["cout_dt"]) * y[str(row["projet_id"])]
                for _, row in projets.iterrows()
            )
            <= budget_max,
            name="budget_max",
        )

        statut_solveur, est_opt = _executer_passe_gurobi(model, deadline)
        sol_trouvee = bool(model.SolCount > 0)
        if sol_trouvee:
            for _, row in projets.iterrows():
                jid = str(row["projet_id"])
                cout = float(row["cout_dt"])
                gain = float(row["gain_estime_dt"])
                retenu = int(round(y[jid].X))
                if retenu == 1:
                    gain_total += gain
                    budget_utilise += cout
                lignes.append(
                    {
                        "projet_id": jid,
                        "retenu": retenu,
                        "cout_dt": cout,
                        "gain_estime_dt": gain,
                    }
                )
    except gp.GurobiError:
        statut_solveur = "ERREUR_EXECUTION"
        est_opt = False
        sol_trouvee = False
        erreur_exec = True

    elapsed = round(time.perf_counter() - t0, 4)

    # Aucune décision fictive si le solveur n'a trouvé aucune solution exploitable
    df_inv = pd.DataFrame(lignes, columns=COLONNES_INVESTISSEMENTS)
    if sol_trouvee and budget_utilise > budget_max + 1e-6:
        raise RuntimeError(
            f"Violation budget investissements : {budget_utilise} > {budget_max}"
        )

    etat_solution = _classifier_etat_solution(statut_solveur, sol_trouvee, erreur_exec)
    base = _solution_base_investissements(projets, budget_max)
    return {
        "status": statut_solveur,
        "statut_solveur": statut_solveur,
        "etat_solution": etat_solution,
        "solution_trouvee": sol_trouvee,
        "optimalite_prouvee": est_opt,
        "investissements": df_inv,
        "gain_total_dt": round(gain_total, 2),
        "budget_utilise_dt": round(budget_utilise, 2),
        "budget_restant_dt": round(budget_max - budget_utilise, 2),
        "temps_resolution_s": elapsed,
        "base": base,
    }


# ---------------------------------------------------------------------------
# Données Gantt (transitions réelles), KPI et Graphiques
# ---------------------------------------------------------------------------


def preparer_donnees_gantt(
    df_planning: pd.DataFrame,
    tournees_agg: pd.DataFrame,
    params: dict[str, Any] | None = None,
) -> dict[str, pd.DataFrame]:
    """Construit les segments de travail et les transitions réelles pour le Gantt.

    Un temps de transition n'est généré QUE lorsqu'une même personne enchaîne
    effectivement deux tournées successives (jamais après une dernière tournée).
    """
    p_val = _valider_parametres(params or {})
    tampon_min = p_val["tampon_transition_min"]
    tampons_sites = p_val.get("tampons_sites")
    tampon_inter = p_val.get("tampon_inter_sites_min")

    cols_travail = [
        "personne_id",
        "tournee_id",
        "role",
        "site_id",
        "debut_h",
        "fin_h",
        "duree_h",
        "creneau",
    ]
    cols_trans = [
        "personne_id",
        "tournee_precedente",
        "tournee_suivante",
        "site_precedent",
        "site_suivant",
        "debut_h",
        "fin_tampon_requis_h",
        "fin_attente_reelle_h",
        "tampon_requis_min",
        "ecart_reel_min",
    ]

    if df_planning.empty or tournees_agg.empty:
        return {
            "barres_travail": pd.DataFrame(columns=cols_travail),
            "transitions_reelles": pd.DataFrame(columns=cols_trans),
        }

    t_map = {str(r["tournee_id"]): r for r in tournees_agg.to_dict("records")}
    barres = []
    for _, row in df_planning.iterrows():
        t = t_map[str(row["tournee_id"])]
        barres.append(
            {
                "personne_id": str(row["personne_id"]),
                "tournee_id": str(row["tournee_id"]),
                "role": str(row["role"]),
                "site_id": str(t["site_id"]),
                "debut_h": float(t["debut_h"]),
                "fin_h": float(t["fin_h"]),
                "duree_h": float(t["duree_h"]),
                "creneau": str(row["creneau"]),
            }
        )
    df_travail = (
        pd.DataFrame(barres, columns=cols_travail)
        .sort_values(["personne_id", "debut_h"])
        .reset_index(drop=True)
    )

    transitions = []
    for pid, grp in df_travail.groupby("personne_id"):
        grp_s = grp.sort_values("debut_h").reset_index(drop=True)
        for i in range(len(grp_s) - 1):
            t1 = grp_s.iloc[i]
            t2 = grp_s.iloc[i + 1]
            tamp_h = _calculer_tampon_h(
                str(t1["site_id"]),
                str(t2["site_id"]),
                tampon_min,
                tampons_sites,
                tampon_inter,
            )
            ecart_h = float(t2["debut_h"]) - float(t1["fin_h"])
            transitions.append(
                {
                    "personne_id": str(pid),
                    "tournee_precedente": str(t1["tournee_id"]),
                    "tournee_suivante": str(t2["tournee_id"]),
                    "site_precedent": str(t1["site_id"]),
                    "site_suivant": str(t2["site_id"]),
                    "debut_h": float(t1["fin_h"]),
                    "fin_tampon_requis_h": round(float(t1["fin_h"]) + tamp_h, 4),
                    "fin_attente_reelle_h": float(t2["debut_h"]),
                    "tampon_requis_min": round(tamp_h * 60.0, 2),
                    "ecart_reel_min": round(ecart_h * 60.0, 2),
                }
            )

    df_trans = pd.DataFrame(transitions, columns=cols_trans)
    return {"barres_travail": df_travail, "transitions_reelles": df_trans}


def _construire_kpis_et_graphiques(
    tournees_agg: pd.DataFrame,
    df_personnel: pd.DataFrame,
    df_planning: pd.DataFrame,
    df_couv: pd.DataFrame,
    df_etat: pd.DataFrame,
    df_inv: pd.DataFrame,
    cout_total_dt: float,
    budget_max: float,
    budget_utilise_dt: float,
    gain_total_dt: float,
    params: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Construit la liste complète des KPI réels et les graphiques compatibles."""
    souh_tot = int(df_couv["nombre_souhaite"].sum()) if not df_couv.empty else 0
    min_tot = int(df_couv["nombre_minimal"].sum()) if not df_couv.empty else 0
    postes_souh_sat = int(df_couv["nombre_affecte"].sum()) if not df_couv.empty else 0
    postes_min_sat = (
        int(df_couv[["nombre_affecte", "nombre_minimal"]].min(axis=1).sum())
        if not df_couv.empty
        else 0
    )
    non_couv_tot = int(df_couv["nombre_non_couvert"].sum()) if not df_couv.empty else 0
    taux_couv = (
        round(100.0 * postes_souh_sat / souh_tot, 2) if souh_tot > 0 else 100.0
    )

    tours_maintenues = (
        int((df_etat["etat_tournee"] != "abandonnee").sum()) if not df_etat.empty else 0
    )
    tours_reduites = (
        int((df_etat["etat_tournee"] == "effectif_reduit").sum())
        if not df_etat.empty
        else 0
    )
    tours_abandonnees = (
        int((df_etat["etat_tournee"] == "abandonnee").sum()) if not df_etat.empty else 0
    )

    nb_pers_affectees = (
        int(df_planning["personne_id"].nunique()) if not df_planning.empty else 0
    )
    heures_affectees = (
        round(float(df_planning["heures"].sum()), 2) if not df_planning.empty else 0.0
    )

    # Disponibilités réelles exactes sur les limites de l'horizon [H_min, H_max]
    if params.get("horizon_debut_h") is not None and params.get("horizon_fin_h") is not None:
        h_deb_horizon = float(params["horizon_debut_h"])
        h_fin_horizon = float(params["horizon_fin_h"])
    elif not tournees_agg.empty:
        h_deb_horizon = float(tournees_agg["debut_h"].min())
        h_fin_horizon = float(tournees_agg["fin_h"].max())
    else:
        h_deb_horizon = 0.0
        h_fin_horizon = 0.0

    if not df_personnel.empty and h_fin_horizon > h_deb_horizon + 1e-9:
        dispos_pers = [
            _heures_dispo_sur_horizon(plages, h_deb_horizon, h_fin_horizon)
            for plages in df_personnel["_plages_dispo"]
        ]
        dispo_tot_reelle = round(float(sum(dispos_pers)), 2)
        nb_pers_dispo_nulle = sum(1 for d in dispos_pers if d <= 1e-9)
    else:
        dispo_tot_reelle = 0.0
        nb_pers_dispo_nulle = len(df_personnel) if not df_personnel.empty else 0

    taux_util_dispos = (
        round(100.0 * heures_affectees / dispo_tot_reelle, 2)
        if dispo_tot_reelle > 0.0
        else 0.0
    )

    nb_projets_retenus = int(df_inv["retenu"].sum()) if not df_inv.empty else 0
    budget_restant = round(float(budget_max) - float(budget_utilise_dt), 2)

    kpi = [
        {
            "nom": "tournees_maintenues",
            "valeur": tours_maintenues,
            "unite": "tournees",
            "description": "Nombre de tournées maintenues (couvertes ou à effectif réduit)",
        },
        {
            "nom": "tournees_reduites",
            "valeur": tours_reduites,
            "unite": "tournees",
            "description": "Tournées maintenues avec effectif réduit (>= minimal, < souhaité)",
        },
        {
            "nom": "tournees_abandonnees",
            "valeur": tours_abandonnees,
            "unite": "tournees",
            "description": "Nombre de tournées abandonnées faute de minimum opérationnel",
        },
        {
            "nom": "postes_souhaites_satisfaits",
            "valeur": postes_souh_sat,
            "unite": "postes",
            "description": f"Postes souhaités effectivement affectés (sur {souh_tot} souhaités)",
        },
        {
            "nom": "postes_minimaux_satisfaits",
            "valeur": postes_min_sat,
            "unite": "postes",
            "description": f"Postes minimaux satisfaits (sur {min_tot} minimaux requis)",
        },
        {
            "nom": "besoins_non_couverts_total",
            "valeur": non_couv_tot,
            "unite": "postes",
            "description": "Postes souhaités restant non couverts",
        },
        {
            "nom": "taux_couverture_besoins",
            "valeur": taux_couv,
            "unite": "%",
            "description": "Part des postes souhaités réellement couverts (besoins réels par tournée/rôle)",
        },
        {
            "nom": "nb_personnes_affectees",
            "valeur": nb_pers_affectees,
            "unite": "personnes",
            "description": "Nombre distinct de personnes mobilisées dans le planning",
        },
        {
            "nom": "heures_totales_affectees",
            "valeur": heures_affectees,
            "unite": "h",
            "description": "Volume horaire total des affectations",
        },
        {
            "nom": "cout_main_oeuvre",
            "valeur": round(cout_total_dt, 2),
            "unite": "DT",
            "description": "Coût salarial total des affectations retenues",
        },
        {
            "nom": "heures_disponibles_horizon",
            "valeur": dispo_tot_reelle,
            "unite": "h",
            "description": (
                f"Somme exacte des disponibilités sur [{_format_heure(h_deb_horizon)}, "
                f"{_format_heure(h_fin_horizon)}] ({nb_pers_dispo_nulle} personne(s) à 0 h exploitable)"
            ),
        },
        {
            "nom": "taux_utilisation_disponibilites",
            "valeur": taux_util_dispos,
            "unite": "%",
            "description": (
                f"Heures affectées / disponibilités réelles sur l'horizon "
                f"({dispo_tot_reelle:.1f} h disponibles)"
            ),
        },
        {
            "nom": "budget_disponible",
            "valeur": round(budget_max, 2),
            "unite": "DT",
            "description": "Budget maximal disponible pour les investissements",
        },
        {
            "nom": "budget_utilise",
            "valeur": round(budget_utilise_dt, 2),
            "unite": "DT",
            "description": "Coût total des projets d'investissement retenus",
        },
        {
            "nom": "budget_restant",
            "valeur": budget_restant,
            "unite": "DT",
            "description": "Budget d'investissement non consommé",
        },
        {
            "nom": "gain_estime_investissements",
            "valeur": round(gain_total_dt, 2),
            "unite": "DT",
            "description": "Gain estimé total des projets sélectionnés (prévision, non garanti)",
        },
        {
            "nom": "nb_projets_retenus",
            "valeur": nb_projets_retenus,
            "unite": "projets",
            "description": "Nombre de projets d'investissement retenus",
        },
    ]

    # DataFrames prêts pour Plotly / ui/components/affichage.py
    charge_pers = (
        df_personnel[["personne_id", "heures_max"]]
        .merge(
            df_planning.groupby("personne_id", as_index=False)["heures"].sum()
            if not df_planning.empty
            else pd.DataFrame(columns=["personne_id", "heures"]),
            on="personne_id",
            how="left",
        )
        .fillna({"heures": 0.0})
        .rename(columns={"heures": "heures_affectees"})
    )
    charge_pers = charge_pers[["personne_id", "heures_affectees", "heures_max"]]

    couv_df = (
        df_etat[["tournee_id", "nb_souhaite_total", "nb_minimal_total", "nb_affecte_total"]]
        if not df_etat.empty
        else pd.DataFrame(
            columns=["tournee_id", "nb_souhaite_total", "nb_minimal_total", "nb_affecte_total"]
        )
    )
    inv_graph_df = (
        df_inv[["projet_id", "cout_dt", "gain_estime_dt"]]
        if not df_inv.empty
        else pd.DataFrame(columns=["projet_id", "cout_dt", "gain_estime_dt"])
    )
    gantt_data = preparer_donnees_gantt(df_planning, tournees_agg, params)

    graphiques = {
        "charge_personnel": {
            "type": "bar",
            "data": charge_pers,
            "description": "Heures affectées vs plafond heures_max par personne",
        },
        "couverture_tournees": {
            "type": "bar",
            "data": couv_df,
            "description": "Effectifs souhaités, minimaux et affectés par tournée",
        },
        "investissements_projets": {
            "type": "bar",
            "data": inv_graph_df,
            "description": "Coût et gain estimé des projets d'investissement",
        },
        "planning_gantt": {
            "type": "gantt",
            "data": gantt_data,
            "description": "Planning chronologique par personne avec transitions réelles",
        },
    }
    return kpi, graphiques


def _combiner_statuts_globaux(
    res_a: dict[str, Any],
    res_b: dict[str, Any],
) -> tuple[str, str, str]:
    """Combine les statuts des deux sous-modèles sans masquer l'échec de l'un d'eux."""
    opt_a = bool(res_a["optimalite_prouvee"])
    opt_b = bool(res_b["optimalite_prouvee"])
    sol_a = bool(res_a["solution_trouvee"])
    sol_b = bool(res_b["solution_trouvee"])
    st_a = str(res_a["statut_solveur"])
    st_b = str(res_b["statut_solveur"])
    st_op_a = str(res_a["statut_operationnel"])

    # 1. Les deux modèles sont prouvés optimaux
    if opt_a and opt_b:
        status = "OPTIMAL" if st_op_a == "COMPLET" else f"OPTIMAL_{st_op_a}"
        return status, "OPTIMAL", "SOLUTION_OPTIMALE"

    # 2. Les deux ont une solution exploitable, mais au moins un n'est pas prouvé optimal
    if sol_a and sol_b:
        if "TIME_LIMIT" in (st_a, st_b):
            st = "TIME_LIMIT"
        elif "SUBOPTIMAL" in (st_a, st_b):
            st = "SUBOPTIMAL"
        else:
            st = st_a if st_a == st_b else f"{st_a}/{st_b}"
        return st, st, "SOLUTION_REALISABLE_NON_OPTIMALE"

    # 3. Un seul sous-modèle a une solution exploitable, l'autre a échoué / n'a pas de solution
    if sol_a != sol_b:
        st_comb = f"PARTIEL({st_a}|{st_b})"
        return f"PARTIEL_{st_a}_{st_b}", st_comb, "RESULTAT_PARTIEL_ECHEC_SOUS_MODELE"

    # 4. Aucun des deux sous-modèles n'a de solution exploitable
    if "ERREUR_EXECUTION" in (st_a, st_b):
        return "ERREUR_EXECUTION", f"{st_a}/{st_b}", "ERREUR_EXECUTION"
    if any(st in ("INFEASIBLE", "INF_OR_UNBD", "UNBOUNDED") for st in (st_a, st_b)):
        st_inf = st_a if st_a in ("INFEASIBLE", "INF_OR_UNBD", "UNBOUNDED") else st_b
        return st_inf, f"{st_a}/{st_b}", "PROBLEME_INFAISABLE"
    if "TIME_LIMIT" in (st_a, st_b):
        return "TIME_LIMIT", "TIME_LIMIT", "AUCUNE_SOLUTION_EXPLOITABLE"

    comb = st_a if st_a == st_b else f"{st_a}/{st_b}"
    return comb, comb, "AUCUNE_SOLUTION_EXPLOITABLE"


def run(
    entrees: dict[str, pd.DataFrame],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Point d'entrée standard du module M8 conforme au contrat commun.

    Règle de limite de temps : lorsque `time_limit` est fourni, il constitue une
    échéance globale partagée entre la Partie A (personnel) et la Partie B
    (investissements), cette dernière recevant uniquement le temps restant.
    """
    valides = valider_donnees_m8(entrees, params)
    p_val = valides["params"]

    t0_global = time.perf_counter()
    deadline = (
        t0_global + float(p_val["time_limit"])
        if p_val.get("time_limit") is not None
        else None
    )

    res_a = resoudre_affectation_personnel(
        entrees["tournees"],
        valides["personnel"],
        valides["besoins"],
        p_val,
        _deadline=deadline,
    )
    res_b = resoudre_investissements(
        valides["projets"],
        p_val,
        _deadline=deadline,
    )

    status, statut_solveur, type_resultat = _combiner_statuts_globaux(res_a, res_b)
    temps_total = round(res_a["temps_resolution_s"] + res_b["temps_resolution_s"], 4)
    budget_max = p_val["budget_max"]

    kpi, graphiques = _construire_kpis_et_graphiques(
        valides["tournees_agg"],
        valides["personnel"],
        res_a["planning"],
        res_a["couverture_besoins"],
        res_a["etat_tournees"],
        res_b["investissements"],
        res_a["cout_total_dt"],
        budget_max,
        res_b["budget_utilise_dt"],
        res_b["gain_total_dt"],
        p_val,
    )

    return {
        "status": status,
        "resultats": {
            "planning": res_a["planning"],
            "investissements": res_b["investissements"],
            "couverture_besoins": res_a["couverture_besoins"],
            "etat_tournees": res_a["etat_tournees"],
            "besoins_non_couverts": res_a["besoins_non_couverts"],
        },
        "kpi": kpi,
        "graphiques": graphiques,
        "meta": {
            "temps_resolution_s": temps_total,
            "regle_time_limit": "globale",
            "time_limit_s": p_val.get("time_limit"),
            "type_resultat": type_resultat,
            "statut_solveur": statut_solveur,
            "statut_operationnel": res_a["statut_operationnel"],
            "optimalite_prouvee": bool(
                res_a["optimalite_prouvee"] and res_b["optimalite_prouvee"]
            ),
            "lexicographie_garantie": bool(res_a["lexicographie_garantie"]),
            "etapes_lexico": res_a["etapes_lexico"],
            "personnel": {
                "statut_solveur": res_a["statut_solveur"],
                "etat_solution": res_a["etat_solution"],
                "solution_trouvee": res_a["solution_trouvee"],
                "optimalite_prouvee": res_a["optimalite_prouvee"],
                "temps_resolution_s": res_a["temps_resolution_s"],
            },
            "investissements": {
                "statut_solveur": res_b["statut_solveur"],
                "etat_solution": res_b["etat_solution"],
                "solution_trouvee": res_b["solution_trouvee"],
                "optimalite_prouvee": res_b["optimalite_prouvee"],
                "temps_resolution_s": res_b["temps_resolution_s"],
            },
            "mode_resolution": "deux_sous_modeles_independants",
            "note_objectifs": (
                "Partie A (PLNE lexicographique en 3 priorités) et Partie B "
                "(PLNE sac à dos) sont optimisées séparément ; aucun objectif "
                "global gain - coût n'est optimisé. Le gain d'investissement est estimé."
            ),
            "objectif": {
                "partie_a_tours_maintenues": res_a["meta_lexico"]["tours_maintenues"],
                "partie_a_postes_affectes": res_a["meta_lexico"]["postes_affectes"],
                "partie_a_cout_dt": res_a["cout_total_dt"],
                "partie_b_gain_estime_dt": res_b["gain_total_dt"],
            },
            "objectif_personnel_dt": res_a["cout_total_dt"],
            "objectif_investissements_dt": res_b["gain_total_dt"],
            "convention_horaire": p_val["convention_horaire"],
            "tampon_transition_min": p_val["tampon_transition_min"],
            "budget_disponible_dt": budget_max,
            "comparaison_base": {
                "cout_base_dt": res_a["base"]["cout_total_dt"],
                "couverture_base_pct": res_a["base"]["couverture_pct"],
                "gain_base_dt": res_b["base"]["gain_total_dt"],
            },
        },
    }


# ---------------------------------------------------------------------------
# Simulateur de scénarios sans modification des CSV de référence
# ---------------------------------------------------------------------------


def _kpi_dict(kpi_list: list[dict[str, Any]]) -> dict[str, Any]:
    return {item["nom"]: item["valeur"] for item in kpi_list}


def simuler_scenario(
    entrees_base: dict[str, pd.DataFrame],
    params_base: dict[str, Any] | None,
    modifications: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Exécute M8 sur une copie en mémoire des données sans toucher aux CSV."""
    params_sc = copy.deepcopy(params_base or {})
    entrees_sc = {k: v.copy() for k, v in entrees_base.items()}
    modifications = modifications or {}

    if "facteur_souhaite" in modifications:
        fac = _verifier_nombre_fini(modifications["facteur_souhaite"], "facteur_souhaite")
        entrees_sc["besoins"]["nombre_souhaite"] = (
            (entrees_sc["besoins"]["nombre_souhaite"] * fac)
            .round()
            .astype(int)
            .clip(lower=0)
        )
        entrees_sc["besoins"]["nombre_minimal"] = entrees_sc["besoins"][
            ["nombre_minimal", "nombre_souhaite"]
        ].min(axis=1)

    if "facteur_minimal" in modifications:
        fac_m = _verifier_nombre_fini(modifications["facteur_minimal"], "facteur_minimal")
        entrees_sc["besoins"]["nombre_minimal"] = (
            (entrees_sc["besoins"]["nombre_minimal"] * fac_m)
            .round()
            .astype(int)
            .clip(lower=0)
        )
        entrees_sc["besoins"]["nombre_souhaite"] = entrees_sc["besoins"][
            ["nombre_souhaite", "nombre_minimal"]
        ].max(axis=1)

    if "ajouts_souhaite" in modifications:
        for (tid, role), val in modifications["ajouts_souhaite"].items():
            mask = (entrees_sc["besoins"]["tournee_id"] == tid) & (
                entrees_sc["besoins"]["role"] == role
            )
            entrees_sc["besoins"].loc[mask, "nombre_souhaite"] = int(val)

    if "besoins_minimal_overrides" in modifications:
        for (tid, role), val in modifications["besoins_minimal_overrides"].items():
            mask = (entrees_sc["besoins"]["tournee_id"] == tid) & (
                entrees_sc["besoins"]["role"] == role
            )
            entrees_sc["besoins"].loc[mask, "nombre_minimal"] = int(val)

    if "personnes_indisponibles" in modifications:
        indispos = {str(p).strip() for p in modifications["personnes_indisponibles"]}
        entrees_sc["personnel"] = entrees_sc["personnel"][
            ~entrees_sc["personnel"]["personne_id"].astype(str).str.strip().isin(indispos)
        ].reset_index(drop=True)

    if "disponibilites_personnel" in modifications:
        for pid, (deb, fin) in modifications["disponibilites_personnel"].items():
            mask = (
                entrees_sc["personnel"]["personne_id"].astype(str).str.strip()
                == str(pid).strip()
            )
            entrees_sc["personnel"].loc[mask, "dispo_debut_h"] = deb
            entrees_sc["personnel"].loc[mask, "dispo_fin_h"] = fin

    if "heures_max_personnel" in modifications:
        for pid, hmax in modifications["heures_max_personnel"].items():
            mask = (
                entrees_sc["personnel"]["personne_id"].astype(str).str.strip()
                == str(pid).strip()
            )
            entrees_sc["personnel"].loc[mask, "heures_max"] = float(hmax)

    if "projets_exclus" in modifications:
        exclus = {str(j).strip() for j in modifications["projets_exclus"]}
        entrees_sc["projets"] = entrees_sc["projets"][
            ~entrees_sc["projets"]["projet_id"].astype(str).str.strip().isin(exclus)
        ].reset_index(drop=True)

    for cle_param in (
        "budget_max",
        "tampon_transition_min",
        "tampons_sites",
        "tampon_inter_sites_min",
        "convention_horaire",
        "priorites_tournees",
        "competences_requises",
        "time_limit",
        "mip_gap",
    ):
        if cle_param in modifications:
            params_sc[cle_param] = modifications[cle_param]

    return run(entrees_sc, params_sc)


def comparer_scenarios(
    scenarios: dict[str, dict[str, Any]],
    entrees_base: dict[str, pd.DataFrame],
    params_base: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Compare plusieurs scénarios via run() et retourne un tableau synthétique."""
    lignes = []
    for nom, mods in scenarios.items():
        res = simuler_scenario(entrees_base, params_base, mods)
        k = _kpi_dict(res["kpi"])
        m = res["meta"]
        lignes.append(
            {
                "scenario": nom,
                "status": res["status"],
                "statut_solveur": m["statut_solveur"],
                "statut_operationnel": m["statut_operationnel"],
                "optimalite_prouvee": m["optimalite_prouvee"],
                "cout_main_oeuvre_dt": k["cout_main_oeuvre"],
                "postes_souhaites_satisfaits": k["postes_souhaites_satisfaits"],
                "taux_couverture_pct": k["taux_couverture_besoins"],
                "tournees_maintenues": k["tournees_maintenues"],
                "tournees_reduites": k["tournees_reduites"],
                "tournees_abandonnees": k["tournees_abandonnees"],
                "nb_personnes_affectees": k["nb_personnes_affectees"],
                "heures_totales_affectees": k["heures_totales_affectees"],
                "taux_utilisation_disponibilites_pct": k["taux_utilisation_disponibilites"],
                "budget_utilise_dt": k["budget_utilise"],
                "budget_restant_dt": k["budget_restant"],
                "gain_estime_investissements_dt": k["gain_estime_investissements"],
                "temps_resolution_s": m["temps_resolution_s"],
            }
        )
    return pd.DataFrame(lignes)
