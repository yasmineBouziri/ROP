"""Module 5 - Stocks et dimensionnement des lots (PLM / MIP, gurobipy).

Question metier : pour chaque site ouvert, chaque produit et chaque mois, quelle
quantite faut-il faire entrer en stock (et quand lancer une commande) pour servir
la demande des villages au moindre cout, en respectant les achats deja planifies
par M4, la capacite seche / froide des sites (M1) et la duree de vie des produits ?

Point d'entree commun : run(entrees, params) -> dict (voir README_module_5.md).
Aucun code de presentation ici ; aucune variable globale mutable.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import pandas as pd

from config.settings import PROJECT_ROOT, SCENARIOS_DIR, get_module_output_dir

MODULE_ID = 5
FAMILLES = ("sec", "froid")

# ---------------------------------------------------------------------------
# Entrees declarees. "source" est relatif a la racine du projet ({scenario} est
# remplace par le nom du scenario) ; "secours" est utilise si la source n'existe pas.
# ---------------------------------------------------------------------------
ENTREES: dict[str, dict[str, Any]] = {
    "achats": {
        "source": "outputs/{scenario}/module_4/achats.csv",
        "secours": "data/module_5/test_inputs/achats.csv",
        "colonnes": ["fournisseur_id", "site_id", "produit_id", "periode", "quantite_kg", "cout_dt"],
    },
    "reseau": {
        "source": "outputs/{scenario}/module_1/reseau.csv",
        "secours": "data/module_5/test_inputs/reseau.csv",
        "colonnes": ["site_id", "periode", "niveau_capacite", "ouvert"],
        # fournies par M1 : capacites effectives du mois (niveau deja applique)
        "colonnes_optionnelles": ["capacite_kg", "capacite_froid_kg"],
    },
    "affectation": {
        "source": "outputs/{scenario}/module_1/affectation.csv",
        "secours": "data/module_5/test_inputs/affectation.csv",
        "colonnes": ["village_id", "site_principal", "site_secours"],
    },
    "demande": {
        "source": "outputs/{scenario}/module_2/demande.csv",
        "secours": "data/module_5/test_inputs/demande.csv",
        "colonnes": ["village_id", "produit_id", "periode", "quantite_kg"],
    },
    "sites": {
        "source": "data/master/sites_candidats.csv",
        "secours": "data/module_5/test_inputs/sites_candidats.csv",
        "colonnes": ["site_id", "capacite_kg", "capacite_froid_kg"],
    },
    "produits": {
        "source": "data/master/produits.csv",
        "secours": "data/module_5/test_inputs/produits.csv",
        "colonnes": ["produit_id", "nom", "famille", "besoin_froid"],
    },
    "stock_params": {
        "source": "data/module_5/stock_params.csv",
        "colonnes": ["produit_id", "duree_vie_periodes", "cout_stock_kg", "cout_lancement",
                     "stock_secu_kg", "cout_perte_kg", "penalite_rupture_kg"],
    },
    "stock_initial": {
        "source": "data/module_5/stock_initial.csv",
        "colonnes": ["site_id", "produit_id", "stock_kg"],
    },
    "dons": {
        "source": "data/module_4/dons.csv",
        "secours": "data/module_5/test_inputs/dons.csv",
        "colonnes": ["produit_id", "periode", "quantite_kg"],
        "facultatif": True,   # dons en nature (nationaux), deduits de la demande par M4
    },
}

PRODUCTEURS = {"achats": "M4 — Achats", "reseau": "M1 — Réseau", "affectation": "M1 — Réseau",
               "demande": "M2 — Besoins", "sites": "Données maîtres", "produits": "Données maîtres",
               "dons": "M4 — Achats"}

PARAMS_DEFAUT: dict[str, Any] = {
    "time_limit": 60.0,
    "mip_gap": 0.01,
    "scenario": "base",
    "rupture_autorisee": True,
    "facteur_demande": 1.0,
    "facteur_cout_stockage": 1.0,
    "facteur_capacite": 1.0,
    "facteur_capacite_froid": 1.0,   # multiplie en plus la capacite froide (scenario froid -30 %)
    "facteur_duree_vie": 1.0,
    "sites_fermes": [],
    "penalite_secu": 1.0,            # sigma, DT par kg de deficit de stock de securite et par mois
    "nb_periodes": 12,
    "decomposition": "auto",         # auto | monolithique | par_site
    "ecrire": True,
    "verbose": False,
    "scenario_config": None,         # dict ou chemin JSON du scenario
}

# Cles acceptees dans un JSON de scenario -> parametre du module
ALIAS_SCENARIO = {
    "demande": "facteur_demande",
    "capacite": "facteur_capacite",
    "capacite_froid": "facteur_capacite_froid",
    "duree_vie": "facteur_duree_vie",
    "cout_stockage": "facteur_cout_stockage",
}

# Correspondance si niveau_capacite est un libelle et non un facteur numerique
NIVEAUX_TEXTE = {"ferme": 0.0, "petit": 0.5, "faible": 0.5, "moyen": 0.75,
                 "normal": 1.0, "grand": 1.0, "eleve": 1.0, "etendu": 1.25}

COLONNES_STOCKS = ["site_id", "produit_id", "periode", "stock_debut_kg", "entree_kg",
                   "sortie_kg", "stock_fin_kg", "rupture_kg", "perte_kg", "commande"]

ERREUR_TAILLE_LICENCE = 10010


# ===========================================================================
# Lecture des entrees
# ===========================================================================
def _colonnes_id(colonnes: list[str]) -> list[str]:
    return [c for c in colonnes if c.endswith("_id") or c in ("site_principal", "site_secours")]


def _normaliser(df: pd.DataFrame, nom: str) -> pd.DataFrame:
    """Garde les colonnes declarees (et les optionnelles presentes), ids en texte, periodes en entier."""
    colonnes = ENTREES[nom]["colonnes"]
    optionnelles = ENTREES[nom].get("colonnes_optionnelles", [])
    df = df.rename(columns=lambda c: str(c).strip().lower())
    manquantes = [c for c in colonnes if c not in df.columns]
    if manquantes:
        raise ValueError(f"Entree '{nom}' : colonnes manquantes {manquantes}")
    df = df[colonnes + [c for c in optionnelles if c in df.columns]].copy()
    for c in _colonnes_id(colonnes):
        df[c] = df[c].where(df[c].isna(), df[c].astype(str).str.strip())
    if "periode" in df.columns:
        df["periode"] = pd.to_numeric(df["periode"]).astype(int)
    return df


def _chemins_candidats(nom: str, scenario: str) -> list[tuple[Path, str]]:
    """(chemin, type) dans l'ordre de priorite : 'reel' (sortie amont ou donnee du module) puis 'secours'."""
    decl = ENTREES[nom]
    chemins = [(PROJECT_ROOT / decl["source"].format(scenario=scenario), "reel")]
    if scenario != "base" and "{scenario}" in decl["source"]:
        # scenario propre a M5 : les modules amont n'ont pas ete relances, on lit leurs sorties de base
        chemins.append((PROJECT_ROOT / decl["source"].format(scenario="base"), "reel"))
    if "secours" in decl:
        chemins.append((PROJECT_ROOT / decl["secours"], "secours"))
    return chemins


def _relatif(chemin: Path) -> str:
    try:
        return chemin.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(chemin)


def _lire_entree(nom: str, valeur: Any, scenario: str) -> tuple[pd.DataFrame, str]:
    decl = ENTREES[nom]
    if isinstance(valeur, pd.DataFrame):
        return _normaliser(valeur, nom), "dataframe"
    chemins = [(Path(valeur), "fichier")] if valeur is not None else _chemins_candidats(nom, scenario)
    lisibles = set(decl["colonnes"]) | set(decl.get("colonnes_optionnelles", []))
    for chemin, _ in chemins:
        if chemin.exists():
            df = pd.read_csv(chemin, usecols=lambda c: str(c).strip().lower() in lisibles, encoding="utf-8",
                             dtype={c: str for c in _colonnes_id(decl["colonnes"])})
            return _normaliser(df, nom), _relatif(chemin)
    if decl.get("facultatif") and valeur is None:
        return pd.DataFrame(columns=decl["colonnes"]), "absent (facultatif)"
    raise FileNotFoundError(f"Entree '{nom}' introuvable : {[str(c) for c, _ in chemins]}")


def charger_entrees(entrees: dict | None = None, scenario: str = "base") -> tuple[dict, dict]:
    """Charge toutes les entrees declarees. `entrees[nom]` peut etre un DataFrame,
    un chemin, ou absent (source par defaut, puis repli sur test_inputs)."""
    entrees = entrees or {}
    tables, sources = {}, {}
    for nom in ENTREES:
        tables[nom], sources[nom] = _lire_entree(nom, entrees.get(nom), scenario)
    return tables, sources


def diagnostic_entrees(scenario: str = "base", entrees: dict | None = None) -> list[dict]:
    """Etat de chaque entree, sans la charger entierement :
    etat = ok (sortie reelle ou fournie), secours (fichier de test), optionnel_absent, manquant."""
    entrees = entrees or {}
    etats = []
    for nom, decl in ENTREES.items():
        valeur = entrees.get(nom)
        if isinstance(valeur, pd.DataFrame):
            manq = [c for c in decl["colonnes"] if c not in {str(x).strip().lower() for x in valeur.columns}]
            etats.append({"nom": nom, "etat": "manquant" if manq else "ok",
                          "chemin": f"Colonnes manquantes : {manq}" if manq else "Fichier importé"})
            continue
        trouve = next(((c, t) for c, t in _chemins_candidats(nom, scenario) if c.exists()), None)
        if trouve and trouve[1] == "reel":
            etats.append({"nom": nom, "etat": "ok", "chemin": _relatif(trouve[0])})
        elif trouve:
            etats.append({"nom": nom, "etat": "secours",
                          "chemin": f"Fichier de test ({_relatif(trouve[0])}) en attendant "
                                    f"{decl['source'].format(scenario=scenario)}"})
        elif decl.get("facultatif"):
            etats.append({"nom": nom, "etat": "optionnel_absent", "chemin": "Facultatif"})
        else:
            etats.append({"nom": nom, "etat": "manquant",
                          "chemin": f"Attendu : {decl['source'].format(scenario=scenario)}"})
    return etats


def _vers_bool(v: Any) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "vrai", "oui", "yes", "o", "y", "froid")
    try:
        return bool(int(v))
    except (TypeError, ValueError):
        return False


def _facteur_niveau(v: Any, avert: list[str]) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        cle = str(v).strip().lower()
        if cle in NIVEAUX_TEXTE:
            return NIVEAUX_TEXTE[cle]
        avert.append(f"niveau_capacite '{v}' inconnu : facteur 1.0 retenu")
        return 1.0


# ===========================================================================
# Parametres
# ===========================================================================
def params_scenario(config: dict | str | Path | None) -> dict:
    """Traduit un JSON de scenario en parametres du module. Formats acceptes :
    - commun : {"nom", "coefficients": {"demande", "sites_fermes", ...}, "modules": {"module_5": {...}}}
    - a plat : {"nom", "demande": 1.1, "sites_fermes": [...], "module_5": {...}}
    Les blocs propres au module (modules.module_5 ou module_5) l'emportent sur les coefficients communs."""
    if config is None:
        return {}
    if isinstance(config, (str, Path)):
        config = json.loads(Path(config).read_text(encoding="utf-8"))
    blocs = [config, config.get("coefficients") or {}, config.get("module_5") or {},
             (config.get("modules") or {}).get("module_5") or {}]
    out: dict[str, Any] = {}
    for bloc in blocs:
        for cle, val in bloc.items():
            cible = ALIAS_SCENARIO.get(cle, cle)
            if isinstance(val, dict) and "facteur" in val:
                val = val["facteur"]
            if cible in PARAMS_DEFAUT and cible not in ("scenario_config", "scenario"):
                out[cible] = val
    if "nom" in config:
        out["scenario"] = str(config["nom"])
    return out


def fusionner_params(params: dict | None = None) -> dict:
    """Defauts < cles du JSON de scenario < parametres explicites."""
    params = dict(params or {})
    p = dict(PARAMS_DEFAUT)
    du_scenario = params_scenario(params.get("scenario_config"))
    p.update(du_scenario)
    p.update({k: v for k, v in params.items() if k != "scenario_config"})
    # le coefficient de demande d'un scenario n'est applique que si la demande n'est pas deja
    # une sortie de M2 pour ce scenario (voir run)
    p["_demande_du_scenario"] = "facteur_demande" in du_scenario and "facteur_demande" not in params
    p["sites_fermes"] = [str(s) for s in (p.get("sites_fermes") or [])]
    return p


# ===========================================================================
# Instance (parametres derives)
# ===========================================================================
def preparer_instance(tables: dict, p: dict) -> dict:
    """Calcule les ensembles et parametres derives du modele (d, a, Cap, M, ...)."""
    avert: list[str] = []
    T = list(range(1, int(p["nb_periodes"]) + 1))
    Tmax = T[-1]

    # Produits et familles
    prod = tables["produits"].drop_duplicates("produit_id")
    P = sorted(prod["produit_id"])
    fam = {r.produit_id: ("froid" if _vers_bool(r.besoin_froid) else "sec") for r in prod.itertuples()}
    noms = dict(zip(prod["produit_id"], prod["nom"]))
    sp = tables["stock_params"].drop_duplicates("produit_id").set_index("produit_id")
    sans_params = [q for q in P if q not in sp.index]
    if sans_params:
        raise ValueError(f"stock_params : produits sans parametres {sans_params}")
    sp = sp.apply(pd.to_numeric)
    h = {q: float(sp.at[q, "cout_stock_kg"]) * float(p["facteur_cout_stockage"]) for q in P}
    K = {q: float(sp.at[q, "cout_lancement"]) for q in P}
    pi = {q: float(sp.at[q, "penalite_rupture_kg"]) for q in P}
    cw = {q: float(sp.at[q, "cout_perte_kg"]) for q in P}
    SS = {q: float(sp.at[q, "stock_secu_kg"]) for q in P}
    L = {q: max(0, int(math.floor(float(sp.at[q, "duree_vie_periodes"]) * float(p["facteur_duree_vie"]) + 1e-9)))
         for q in P}

    # Reseau : ouverture et niveau de capacite
    sites_tab = tables["sites"].drop_duplicates("site_id").set_index("site_id")
    tous_sites = sorted(sites_tab.index)
    o = {(s, t): 0 for s in tous_sites for t in T}
    niveau = {(s, t): 1.0 for s in tous_sites for t in T}
    # Si M1 fournit les capacites du mois (niveau deja applique), on les utilise directement ;
    # sinon capacite du site candidat x facteur niveau_capacite.
    res = tables["reseau"]
    cap_m1 = {"sec": "capacite_kg", "froid": "capacite_froid_kg"}
    avec_cap_m1 = all(c in res.columns for c in cap_m1.values())
    cap_reseau: dict[tuple, float] = {}
    for r in res.itertuples():
        if r.site_id in sites_tab.index and r.periode in T:
            o[(r.site_id, r.periode)] = 1 if _vers_bool(r.ouvert) else 0
            if avec_cap_m1:
                for f, col in cap_m1.items():
                    v = pd.to_numeric(getattr(r, col), errors="coerce")
                    if pd.notna(v):
                        cap_reseau[(r.site_id, f, r.periode)] = float(v)
            else:
                niveau[(r.site_id, r.periode)] = _facteur_niveau(r.niveau_capacite, avert)
    for s in p["sites_fermes"]:
        for t in T:
            if (s, t) in o:
                o[(s, t)] = 0
    S = [s for s in tous_sites if any(o[(s, t)] for t in T)]

    # Demande par site, avec reroutage vers le site de secours
    aff = tables["affectation"].drop_duplicates("village_id").set_index("village_id")
    dem = tables["demande"].copy()
    dem["quantite_kg"] = pd.to_numeric(dem["quantite_kg"]) * float(p["facteur_demande"])
    dem = dem[dem["periode"].isin(T) & dem["produit_id"].isin(P)]
    dem = dem.groupby(["village_id", "produit_id", "periode"], as_index=False)["quantite_kg"].sum()
    d = {(s, q, t): 0.0 for s in S for q in P for t in T}
    non_couverte = 0.0
    hors_affectation = sorted(set(dem["village_id"]) - set(aff.index))
    if hors_affectation:
        avert.append(f"villages de la demande absents de affectation.csv (demande non couverte) : "
                     f"{hors_affectation}")
    for r in dem.itertuples():
        if r.village_id not in aff.index:
            non_couverte += r.quantite_kg
            continue
        s1, s2 = aff.at[r.village_id, "site_principal"], aff.at[r.village_id, "site_secours"]
        if o.get((s1, r.periode), 0):
            d[(s1, r.produit_id, r.periode)] += r.quantite_kg
        elif isinstance(s2, str) and s2 in S:
            d[(s2, r.produit_id, r.periode)] += r.quantite_kg
        else:
            non_couverte += r.quantite_kg
    if non_couverte > 1e-6:
        avert.append(f"{non_couverte:.1f} kg de demande sans site principal ni secours disponible")

    # Achats a[s,p,t] et cumul
    ach = tables["achats"].copy()
    ach["quantite_kg"] = pd.to_numeric(ach["quantite_kg"])
    ach = ach.groupby(["site_id", "produit_id", "periode"])["quantite_kg"].sum()
    a = {(s, q, t): float(ach.get((s, q, t), 0.0)) for s in S for q in P for t in T}
    sites_sans_achats = sorted(set(ach.index.get_level_values(0)) - set(S)) if len(ach) else []
    if sites_sans_achats:
        avert.append(f"achats ignores pour des sites fermes sur tout l'horizon : {sites_sans_achats}")

    # Dons en nature (nationaux, M4) : repartis entre les sites au prorata de leur demande
    dons = tables["dons"].copy()
    dons_total = 0.0
    if len(dons):
        dons["quantite_kg"] = pd.to_numeric(dons["quantite_kg"])
        dons = dons[dons["periode"].isin(T) & dons["produit_id"].isin(P)]
        for (q, t), qte in dons.groupby(["produit_id", "periode"])["quantite_kg"].sum().items():
            tot = sum(d[(s, q, t)] for s in S)
            if tot <= 0 or qte <= 0:
                continue
            for s in S:
                a[(s, q, t)] += qte * d[(s, q, t)] / tot
            dons_total += qte
    cumA = {}
    for s in S:
        for q in P:
            c = 0.0
            for t in T:
                c += a[(s, q, t)]
                cumA[(s, q, t)] = c

    # Capacites par famille
    cap = {}
    for s in S:
        base = {"sec": float(sites_tab.at[s, "capacite_kg"]), "froid": float(sites_tab.at[s, "capacite_froid_kg"])}
        for f in FAMILLES:
            facteur = float(p["facteur_capacite"]) * (float(p["facteur_capacite_froid"]) if f == "froid" else 1.0)
            for t in T:
                brut = cap_reseau.get((s, f, t), base[f] * niveau[(s, t)])
                cap[(s, f, t)] = brut * facteur * o[(s, t)]

    # Stock initial (ramene a la capacite de la periode 1 si necessaire)
    ini = tables["stock_initial"].copy()
    ini["stock_kg"] = pd.to_numeric(ini["stock_kg"])
    ini = ini.groupby(["site_id", "produit_id"])["stock_kg"].sum()
    I0 = {(s, q): max(0.0, float(ini.get((s, q), 0.0))) for s in S for q in P}
    for s in S:
        for f in FAMILLES:
            Pf = [q for q in P if fam[q] == f]
            total = sum(I0[(s, q)] for q in Pf)
            if total > cap[(s, f, 1)] + 1e-6:
                ratio = cap[(s, f, 1)] / total if total > 0 else 0.0
                for q in Pf:
                    I0[(s, q)] *= ratio
                avert.append(f"{s}/{f} : stock initial {total:.1f} kg > capacite periode 1 "
                             f"{cap[(s, f, 1)]:.1f} kg, ramene a la capacite")

    # Grand M, borne de peremption
    M = {(s, q, t): min(cumA[(s, q, t)], cap[(s, fam[q], t)]) for s in S for q in P for t in T}
    peremption = {(s, q, t): sum(d[(s, q, u)] for u in range(t + 1, min(t + L[q], Tmax) + 1))
                  for s in S for q in P for t in T}

    return {
        "S": S, "P": P, "T": T, "fam": fam, "noms": noms, "o": o,
        "d": d, "a": a, "cumA": cumA, "cap": cap, "M": M, "I0": I0, "peremption": peremption,
        "h": h, "K": K, "pi": pi, "cw": cw, "SS": SS, "L": L, "sigma": float(p["penalite_secu"]),
        "demande_non_couverte_kg": non_couverte, "dons_kg": dons_total, "avertissements": avert,
        "capacites_source": "reseau (M1)" if avec_cap_m1 else "sites_candidats x niveau_capacite",
    }


# ===========================================================================
# Modele d'optimisation
# ===========================================================================
def _statut(code: int) -> str:
    from gurobipy import GRB
    return {
        GRB.OPTIMAL: "OPTIMAL", GRB.INFEASIBLE: "INFEASIBLE", GRB.INF_OR_UNBD: "INF_OR_UNBD",
        GRB.UNBOUNDED: "UNBOUNDED", GRB.TIME_LIMIT: "TIME_LIMIT", GRB.INTERRUPTED: "INTERRUPTED",
        GRB.SUBOPTIMAL: "SUBOPTIMAL", GRB.NODE_LIMIT: "NODE_LIMIT", GRB.SOLUTION_LIMIT: "SOLUTION_LIMIT",
    }.get(code, f"GUROBI_{code}")


def _construire(inst: dict, sites: list[str], p: dict, env):
    import gurobipy as gp
    from gurobipy import GRB

    P, T = inst["P"], inst["T"]
    d, M, cap, I0, fam = inst["d"], inst["M"], inst["cap"], inst["I0"], inst["fam"]
    m = gp.Model("m5_stocks", env=env)
    idx = [(s, q, t) for s in sites for q in P for t in T]
    x = m.addVars(idx, lb=0.0, name="x")
    y = m.addVars(idx, vtype=GRB.BINARY, name="y")
    I = m.addVars(idx, lb=0.0, name="I")
    r = m.addVars(idx, lb=0.0, name="r")
    w = m.addVars(idx, lb=0.0, name="w")
    u = m.addVars(idx, lb=0.0, name="u")
    if not p["rupture_autorisee"]:
        for k in idx:
            r[k].UB = 0.0

    m.setObjective(
        gp.quicksum(inst["h"][q] * I[s, q, t] + inst["K"][q] * y[s, q, t] + inst["pi"][q] * r[s, q, t]
                    + inst["cw"][q] * w[s, q, t] + inst["sigma"] * u[s, q, t] for s, q, t in idx),
        GRB.MINIMIZE,
    )

    def stock_prec(s, q, t):
        return I[s, q, t - 1] if t > 1 else I0[(s, q)]

    for s, q, t in idx:
        n = f"[{s},{q},{t}]"
        # (1) bilan
        m.addConstr(stock_prec(s, q, t) + x[s, q, t] == d[(s, q, t)] - r[s, q, t] + w[s, q, t] + I[s, q, t],
                    name=f"bilan{n}")
        # (2) rupture bornee par la demande
        m.addConstr(r[s, q, t] <= d[(s, q, t)], name=f"rupture_max{n}")
        # (3) disponibilite cumulee des achats
        m.addConstr(gp.quicksum(x[s, q, u_] for u_ in T if u_ <= t) <= inst["cumA"][(s, q, t)],
                    name=f"dispo_achats{n}")
        # (4) lancement
        m.addConstr(x[s, q, t] <= M[(s, q, t)] * y[s, q, t], name=f"lancement{n}")
        # (6) duree de vie (approximation FIFO)
        m.addConstr(I[s, q, t] <= inst["peremption"][(s, q, t)], name=f"peremption{n}")
        # (7) stock de securite (souple)
        m.addConstr(I[s, q, t] + u[s, q, t] >= inst["SS"][q], name=f"stock_secu{n}")
    # (5) capacite par famille
    for s in sites:
        for f in FAMILLES:
            Pf = [q for q in P if fam[q] == f]
            if not Pf:
                continue
            for t in T:
                m.addConstr(gp.quicksum(stock_prec(s, q, t) + x[s, q, t] for q in Pf) <= cap[(s, f, t)],
                            name=f"capacite[{s},{f},{t}]")
    m.update()
    return m, {"x": x, "y": y, "I": I, "r": r, "w": w, "u": u}


def _iis(m) -> list[str]:
    try:
        m.computeIIS()
    except Exception as exc:  # licence ou modele trop gros : on n'echoue pas
        return [f"IIS indisponible : {exc}"]
    noms = [c.ConstrName for c in m.getConstrs() if c.IISConstr]
    for v in m.getVars():
        if v.IISUB:
            noms.append(f"borne_sup({v.VarName})")
        if v.IISLB:
            noms.append(f"borne_inf({v.VarName})")
    return noms


def _resoudre(inst: dict, sites: list[str], p: dict, env, temps_max: float) -> dict:
    from gurobipy import GRB

    m, v = _construire(inst, sites, p, env)
    m.Params.TimeLimit = max(1.0, float(temps_max))
    m.Params.MIPGap = float(p["mip_gap"])
    m.optimize()
    if m.Status == GRB.INF_OR_UNBD:
        m.Params.DualReductions = 0
        m.optimize()
    res = {
        "status": _statut(m.Status), "temps": m.Runtime, "nb_variables": m.NumVars,
        "nb_binaires": m.NumBinVars, "nb_contraintes": m.NumConstrs, "solution": None,
        "objectif": None, "borne": None, "iis": [],
    }
    if m.Status == GRB.INFEASIBLE:
        res["iis"] = _iis(m)
    elif m.SolCount > 0:
        res["objectif"] = m.ObjVal
        res["borne"] = m.ObjBound
        res["solution"] = {nom: m.getAttr("X", var) for nom, var in v.items()}
    m.dispose()
    return res


def _optimiser(inst: dict, p: dict) -> dict:
    """Resout le PLM ; en mode auto, decoupe par site si la licence limite la taille.
    Les sites sont independants (pas de transfert entre sites) : la decomposition est exacte."""
    import gurobipy as gp

    env = gp.Env(empty=True)
    env.setParam("OutputFlag", 1 if p["verbose"] else 0)
    env.start()
    debut = time.perf_counter()
    try:
        mode = p["decomposition"]
        if mode in ("auto", "monolithique"):
            try:
                res = _resoudre(inst, inst["S"], p, env, p["time_limit"])
                res["mode_resolution"] = "monolithique"
                return res
            except gp.GurobiError as exc:
                if mode == "monolithique" or exc.errno != ERREUR_TAILLE_LICENCE:
                    raise
        # decomposition par site
        parts = []
        for s in inst["S"]:
            restant = float(p["time_limit"]) - (time.perf_counter() - debut)
            parts.append(_resoudre(inst, [s], p, env, restant))
        statuts = [r["status"] for r in parts]
        if "INFEASIBLE" in statuts:
            statut = "INFEASIBLE"
        elif any(r["solution"] is None for r in parts):
            statut = next(s for s in statuts if s != "OPTIMAL")
        elif all(s == "OPTIMAL" for s in statuts):
            statut = "OPTIMAL"
        else:
            statut = next(s for s in statuts if s != "OPTIMAL")
        res = {
            "status": statut, "mode_resolution": "par_site",
            "temps": sum(r["temps"] for r in parts),
            "nb_variables": sum(r["nb_variables"] for r in parts),
            "nb_binaires": sum(r["nb_binaires"] for r in parts),
            "nb_contraintes": sum(r["nb_contraintes"] for r in parts),
            "iis": [n for r in parts for n in r["iis"]], "solution": None, "objectif": None, "borne": None,
        }
        if all(r["solution"] is not None for r in parts):
            res["objectif"] = sum(r["objectif"] for r in parts)
            res["borne"] = sum(r["borne"] for r in parts)
            res["solution"] = {k: {cle: val for r in parts for cle, val in r["solution"][k].items()}
                               for k in parts[0]["solution"]} if parts else {}
        return res
    finally:
        env.dispose()


# ===========================================================================
# Mise en forme des resultats
# ===========================================================================
def _propre(v: float) -> float:
    v = round(float(v), 3)
    return 0.0 if abs(v) < 1e-3 else v


def _detail(inst: dict, flux: dict) -> pd.DataFrame:
    """Construit le tableau detaille a partir de flux {(s,q,t): {x, r, w, I, y, perte_cap}}.
    Les valeurs sont arrondies a 3 decimales, et la sortie est deduite pour que
    stock_debut + entree - sortie = stock_fin soit exact."""
    lignes = []
    for s in inst["S"]:
        for q in inst["P"]:
            debut = _propre(inst["I0"][(s, q)])
            for t in inst["T"]:
                f = flux[(s, q, t)]
                entree, fin = _propre(f["x"]), _propre(f["I"])
                rupture, perte = _propre(f["r"]), _propre(f["w"])
                sortie = round(debut + entree - fin, 3)
                lignes.append({
                    "site_id": s, "produit_id": q, "periode": t,
                    "stock_debut_kg": debut, "entree_kg": entree, "sortie_kg": sortie, "stock_fin_kg": fin,
                    "rupture_kg": rupture, "perte_kg": perte, "commande": int(round(f["y"])),
                    "demande_kg": round(inst["d"][(s, q, t)], 3),
                    "famille": inst["fam"][q],
                    "charge_kg": round(debut + entree - f.get("perte_cap", 0.0), 3),
                    "deficit_secu_kg": round(max(0.0, inst["SS"][q] - fin), 3),
                })
                debut = fin
    colonnes = COLONNES_STOCKS + ["demande_kg", "famille", "charge_kg", "deficit_secu_kg"]
    df = pd.DataFrame(lignes, columns=colonnes)
    return df.astype({"periode": "int64", "commande": "int64"})


def _stocks(detail: pd.DataFrame) -> pd.DataFrame:
    return detail[COLONNES_STOCKS].reset_index(drop=True)


def solution_base(inst: dict | None = None, entrees: dict | None = None, params: dict | None = None) -> pd.DataFrame:
    """Solution de reference (sans solveur) : chaque mois ouvert, commande fixe
    x = demande moyenne du (site, produit), dans la limite des achats deja recus.
    Simulation du bilan avec les memes regles : le surplus au-dela de la capacite
    ou de la duree de vie devient perte, le manque devient rupture.
    Retourne le tableau detaille (colonnes de stocks.csv + colonnes de calcul)."""
    if inst is None:
        p = fusionner_params(params)
        tables, _ = charger_entrees(entrees, p["scenario"])
        inst = preparer_instance(tables, p)
    S, P, T, fam, d, cap = inst["S"], inst["P"], inst["T"], inst["fam"], inst["d"], inst["cap"]
    Tmax = T[-1]
    flux = {}
    for s in S:
        xbar = {q: sum(d[(s, q, t)] for t in T) / len(T) for q in P}
        stock = {q: inst["I0"][(s, q)] for q in P}
        tire = {q: 0.0 for q in P}
        for t in T:
            x = {}
            for q in P:
                dispo = max(0.0, inst["cumA"][(s, q, t)] - tire[q])
                x[q] = min(xbar[q], dispo) if inst["o"][(s, t)] else 0.0
                tire[q] += x[q]
            perte_cap = {q: 0.0 for q in P}
            for f in FAMILLES:
                Pf = [q for q in P if fam[q] == f]
                charge = sum(stock[q] + x[q] for q in Pf)
                exces = charge - cap[(s, f, t)]
                if exces > 1e-9:
                    poids = {q: x[q] for q in Pf}
                    if sum(poids.values()) < exces - 1e-9:  # le surplus vient aussi du stock
                        poids = {q: stock[q] + x[q] for q in Pf}
                    total = sum(poids.values())
                    for q in Pf:
                        perte_cap[q] = exces * poids[q] / total if total > 0 else 0.0
            for q in P:
                dispo = stock[q] + x[q] - perte_cap[q]
                servi = min(dispo, d[(s, q, t)])
                reste = dispo - servi
                limite = sum(d[(s, q, u)] for u in range(t + 1, min(t + inst["L"][q], Tmax) + 1))
                perte_dv = max(0.0, reste - limite)
                fin = reste - perte_dv
                flux[(s, q, t)] = {"x": x[q], "I": fin, "r": d[(s, q, t)] - servi,
                                   "w": perte_cap[q] + perte_dv, "y": 1.0 if x[q] > 1e-9 else 0.0,
                                   "perte_cap": perte_cap[q]}
                stock[q] = fin
    return _detail(inst, flux)


def _valeurs_kpi(detail: pd.DataFrame, inst: dict) -> dict[str, float]:
    h = detail["produit_id"].map(inst["h"])
    K = detail["produit_id"].map(inst["K"])
    pi = detail["produit_id"].map(inst["pi"])
    cw = detail["produit_id"].map(inst["cw"])
    v = {
        "cout_stockage": float((h * detail["stock_fin_kg"]).sum()),
        "cout_lancement": float((K * detail["commande"]).sum()),
        "cout_rupture": float((pi * detail["rupture_kg"]).sum()),
        "cout_perte": float((cw * detail["perte_kg"]).sum()),
        "cout_stock_secu": float(inst["sigma"] * detail["deficit_secu_kg"].sum()),
    }
    v["cout_total"] = sum(v.values())
    dem = float(detail["demande_kg"].sum())
    v["demande_totale_kg"] = dem
    v["rupture_totale_kg"] = float(detail["rupture_kg"].sum())
    v["perte_totale_kg"] = float(detail["perte_kg"].sum())
    v["taux_service_pct"] = 100.0 * (1 - v["rupture_totale_kg"] / dem) if dem > 0 else 100.0
    v["nb_commandes"] = float(detail["commande"].sum())
    occ = _occupation(detail, inst)
    for f in FAMILLES:
        o = occ.loc[occ["famille"] == f, "occupation_pct"]
        v[f"occupation_moy_{f}_pct"] = float(o.mean()) if len(o) else 0.0
        v[f"occupation_max_{f}_pct"] = float(o.max()) if len(o) else 0.0
    return {k: round(val, 3) for k, val in v.items()}


def _occupation(detail: pd.DataFrame, inst: dict) -> pd.DataFrame:
    g = detail.groupby(["site_id", "famille", "periode"], as_index=False)["charge_kg"].sum()
    g["capacite_kg"] = [inst["cap"][(r.site_id, r.famille, r.periode)] for r in g.itertuples()]
    g = g[g["capacite_kg"] > 0].copy()
    g["occupation_pct"] = (100 * g["charge_kg"] / g["capacite_kg"]).clip(upper=100).round(2)
    return g.reset_index(drop=True)


KPI_DEFS = {
    "cout_total": ("DT", "Cout total de gestion des stocks (stockage + lancement + rupture + perte + securite)"),
    "cout_stockage": ("DT", "Cout de possession du stock"),
    "cout_lancement": ("DT", "Cout fixe des commandes lancees"),
    "cout_rupture": ("DT", "Penalites de rupture"),
    "cout_perte": ("DT", "Valeur des produits perimes ou jetes"),
    "cout_stock_secu": ("DT", "Penalite de deficit du stock de securite"),
    "taux_service_pct": ("%", "1 - rupture totale / demande totale"),
    "demande_totale_kg": ("kg", "Demande totale servie par les sites ouverts"),
    "rupture_totale_kg": ("kg", "Quantite non servie"),
    "perte_totale_kg": ("kg", "Quantite perimee ou jetee"),
    "nb_commandes": ("commandes", "Nombre de lancements (site, produit, mois)"),
    "occupation_moy_sec_pct": ("%", "Occupation moyenne de la capacite seche"),
    "occupation_max_sec_pct": ("%", "Occupation maximale de la capacite seche"),
    "occupation_moy_froid_pct": ("%", "Occupation moyenne de la capacite froide"),
    "occupation_max_froid_pct": ("%", "Occupation maximale de la capacite froide"),
}


def _liste_kpi(v_opt: dict, v_base: dict, non_couverte: float) -> list[dict]:
    kpi = []
    for nom, (unite, desc) in KPI_DEFS.items():
        kpi.append({"nom": nom, "valeur": v_opt[nom], "unite": unite, "description": desc + " (optimise)"})
    for nom, (unite, desc) in KPI_DEFS.items():
        kpi.append({"nom": f"{nom}_base", "valeur": v_base[nom], "unite": unite,
                    "description": desc + " (solution de base)"})
    gain = v_base["cout_total"] - v_opt["cout_total"]
    kpi += [
        {"nom": "gain_cout_total", "valeur": round(gain, 3), "unite": "DT",
         "description": "Economie par rapport a la solution de base"},
        {"nom": "gain_cout_total_pct", "valeur": round(100 * gain / v_base["cout_total"], 2) if v_base["cout_total"] else 0.0,
         "unite": "%", "description": "Economie relative par rapport a la solution de base"},
        {"nom": "gain_taux_service", "valeur": round(v_opt["taux_service_pct"] - v_base["taux_service_pct"], 3),
         "unite": "points", "description": "Amelioration du taux de service"},
        {"nom": "gain_rupture_kg", "valeur": round(v_base["rupture_totale_kg"] - v_opt["rupture_totale_kg"], 3),
         "unite": "kg", "description": "Ruptures evitees"},
        {"nom": "gain_perte_kg", "valeur": round(v_base["perte_totale_kg"] - v_opt["perte_totale_kg"], 3),
         "unite": "kg", "description": "Pertes evitees"},
        {"nom": "gain_nb_commandes", "valeur": v_base["nb_commandes"] - v_opt["nb_commandes"],
         "unite": "commandes", "description": "Commandes economisees"},
        {"nom": "demande_non_couverte_kg", "valeur": round(non_couverte, 3), "unite": "kg",
         "description": "Demande sans site principal ni secours disponible (hors modele)"},
    ]
    return kpi


def tableau_kpi(resultat: dict) -> pd.DataFrame:
    """KPI optimise vs base sous forme de tableau (pour le rapport ou l'interface)."""
    k = {e["nom"]: e for e in resultat["kpi"]}
    lignes = []
    for nom, (unite, _) in KPI_DEFS.items():
        if nom in k:
            opt, base = k[nom]["valeur"], k[f"{nom}_base"]["valeur"]
            lignes.append({"indicateur": nom, "unite": unite, "optimise": opt, "base": base,
                           "ecart": round(opt - base, 3)})
    return pd.DataFrame(lignes)


def _graphiques(det: pd.DataFrame, base: pd.DataFrame, inst: dict, v_opt: dict, v_base: dict) -> dict:
    noms = inst["noms"]
    niv = det.groupby(["site_id", "famille", "periode"], as_index=False)["stock_fin_kg"].sum()
    svd = det.groupby(["produit_id", "periode"], as_index=False)[["stock_fin_kg", "demande_kg", "entree_kg"]].sum()
    svd.insert(1, "nom", svd["produit_id"].map(noms))
    postes = ["cout_stockage", "cout_lancement", "cout_rupture", "cout_perte", "cout_stock_secu"]
    couts = pd.DataFrame(
        [{"poste": c.replace("cout_", ""), "solution": sol, "cout_dt": v[c]}
         for sol, v in (("optimise", v_opt), ("base", v_base)) for c in postes]
    )
    occ = _occupation(det, inst)[["site_id", "famille", "periode", "occupation_pct"]]
    rp = det.groupby("produit_id", as_index=False)[["rupture_kg", "perte_kg"]].sum()
    rpb = base.groupby("produit_id", as_index=False)[["rupture_kg", "perte_kg"]].sum()
    rp = rp.merge(rpb.rename(columns={"rupture_kg": "rupture_base_kg", "perte_kg": "perte_base_kg"}),
                  on="produit_id")
    rp.insert(1, "nom", rp["produit_id"].map(noms))
    return {
        "stock_par_famille_site": {"type": "line", "data": niv,
                                   "description": "Stock de fin de mois (kg) par site et famille"},
        "stock_vs_demande_produit": {"type": "line", "data": svd,
                                     "description": "Stock de fin, entrees et demande (kg) par produit, tous sites"},
        "couts_optimise_vs_base": {"type": "bar", "data": couts,
                                   "description": "Decomposition des couts (DT) : optimise vs base"},
        "occupation_capacite": {"type": "heatmap", "data": occ,
                                "description": "Occupation (%) de la capacite par site x mois et famille"},
        "ruptures_pertes_produit": {"type": "bar", "data": rp,
                                    "description": "Ruptures et pertes (kg) par produit, optimise vs base"},
    }


# ===========================================================================
# Point d'entree
# ===========================================================================
def run(entrees: dict | None = None, params: dict | None = None) -> dict:
    p = fusionner_params(params)
    t0 = time.perf_counter()
    meta: dict[str, Any] = {"module": MODULE_ID, "scenario": p["scenario"], "temps_resolution_s": 0.0,
                            "objectif": None, "gap": None, "nb_variables": 0, "nb_binaires": 0}
    vide = {"status": None, "resultats": {"stocks": pd.DataFrame(columns=COLONNES_STOCKS)},
            "kpi": [], "graphiques": {}, "meta": meta}
    avert_params = []
    try:
        tables, sources = charger_entrees(entrees, p["scenario"])
        # Demande deja produite par M2 pour ce scenario : le coefficient du scenario y est deja inclus.
        if p["_demande_du_scenario"] and sources["demande"].startswith(f"outputs/{p['scenario']}/") \
                and float(p["facteur_demande"]) != 1.0:
            avert_params.append(f"coefficient de demande du scenario ({p['facteur_demande']}) non applique : "
                                f"la demande de M2 ({sources['demande']}) l'inclut deja")
            p["facteur_demande"] = 1.0
        inst = preparer_instance(tables, p)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        vide["status"] = "ERREUR_ENTREES"
        meta["erreur"] = str(exc)
        return vide
    meta["sources"] = sources
    meta["avertissements"] = avert_params + inst["avertissements"]
    meta["demande_non_couverte_kg"] = round(inst["demande_non_couverte_kg"], 3)
    meta["dons_kg"] = round(inst["dons_kg"], 3)
    meta["capacites_source"] = inst["capacites_source"]
    meta["sites_ouverts"] = inst["S"]
    meta["params"] = {k: v for k, v in p.items() if not k.startswith("_") and k != "scenario_config"}

    if not inst["S"]:
        vide["status"] = "AUCUN_SITE_OUVERT"
        return vide

    res = _optimiser(inst, p)
    meta.update({
        "temps_resolution_s": round(res["temps"], 3),
        "temps_total_s": round(time.perf_counter() - t0, 3),
        "nb_variables": res["nb_variables"], "nb_binaires": res["nb_binaires"],
        "nb_contraintes": res["nb_contraintes"], "mode_resolution": res["mode_resolution"],
    })
    if res["solution"] is None:
        vide["status"] = res["status"]
        if res["iis"]:
            meta["iis"] = res["iis"]
        return vide

    obj, borne = res["objectif"], res["borne"]
    meta["objectif"] = round(obj, 3)
    meta["gap"] = round(abs(obj - borne) / max(abs(obj), 1e-9), 6)
    sol = res["solution"]
    flux = {k: {"x": sol["x"][k], "I": sol["I"][k], "r": sol["r"][k], "w": sol["w"][k], "y": sol["y"][k]}
            for k in sol["x"]}
    det = _detail(inst, flux)
    base = solution_base(inst)
    v_opt, v_base = _valeurs_kpi(det, inst), _valeurs_kpi(base, inst)
    stocks = _stocks(det)
    sortie = {
        "status": res["status"],
        "resultats": {"stocks": stocks, "stocks_base": _stocks(base)},
        "kpi": _liste_kpi(v_opt, v_base, inst["demande_non_couverte_kg"]),
        "graphiques": _graphiques(det, base, inst, v_opt, v_base),
        "meta": meta,
    }
    if p["ecrire"]:
        dossier = get_module_output_dir(p["scenario"], MODULE_ID)
        dossier.mkdir(parents=True, exist_ok=True)
        stocks.to_csv(dossier / "stocks.csv", index=False, encoding="utf-8")
        meta["fichier_sortie"] = (dossier / "stocks.csv").relative_to(PROJECT_ROOT).as_posix()
    return sortie


# ===========================================================================
# Scenarios
# ===========================================================================
def scenarios_defaut(entrees: dict | None = None) -> dict[str, dict]:
    """Scenarios de comparaison ; le site ferme est le site principal le plus charge."""
    tables, _ = charger_entrees(entrees, "base")
    site = tables["affectation"]["site_principal"].value_counts().sort_index().idxmax()
    return {
        "base": {},
        "demande_plus_20": {"facteur_demande": 1.2},
        f"site_{site}_ferme": {"sites_fermes": [site]},
        "froid_moins_30": {"facteur_capacite_froid": 0.7},
        "duree_vie_divisee_2": {"facteur_duree_vie": 0.5},
    }


def lister_scenarios_json(dossier: Path | None = None) -> list[str]:
    """Noms des scenarios de scenarios/*.json qui concernent M5 : portee commune (ou absente)
    ou module_5, ou contenant un bloc module_5."""
    dossier = dossier or SCENARIOS_DIR
    noms = []
    for f in sorted(dossier.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        portee = d.get("portee", "commun")
        propre = "module_5" in d or "module_5" in (d.get("modules") or {})
        if portee in ("commun", "module_5") or propre:
            noms.append(f.stem)
    return noms


def charger_scenario(nom: str, dossier: Path | None = None) -> dict:
    """Contenu de scenarios/<nom>.json ; scenario de reference neutre si absent."""
    chemin = (dossier or SCENARIOS_DIR) / f"{nom}.json"
    if chemin.exists():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return {"nom": nom, "description": "Scénario de référence : données par défaut.", "coefficients": {}}


def comparer_scenarios(entrees: dict | None = None, scenarios: dict[str, dict] | None = None,
                       params: dict | None = None) -> pd.DataFrame:
    """Lance run() pour chaque scenario et renvoie un tableau comparatif des KPI.
    Chaque scenario est un dict de parametres, ou un JSON de scenario (cles coefficients/modules)."""
    scenarios = scenarios if scenarios is not None else scenarios_defaut(entrees)
    cols = ["cout_total", "cout_stockage", "cout_lancement", "cout_rupture", "cout_perte",
            "cout_stock_secu", "taux_service_pct", "rupture_totale_kg", "perte_totale_kg",
            "nb_commandes", "occupation_max_froid_pct", "cout_total_base", "gain_cout_total_pct"]
    lignes = []
    for nom, sp in scenarios.items():
        if "coefficients" in sp or "modules" in sp:
            sp = {"scenario_config": sp}
        prm = {"ecrire": False, **(params or {}), **sp}
        res = run(entrees, prm)
        k = {e["nom"]: e["valeur"] for e in res["kpi"]}
        ligne = {"scenario": nom, "status": res["status"],
                 "temps_resolution_s": res["meta"]["temps_resolution_s"]}
        ligne.update({c: k.get(c) for c in cols})
        lignes.append(ligne)
    return pd.DataFrame(lignes)


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 30)
    resultat = run()
    print("Statut :", resultat["status"], "| meta :",
          {k: resultat["meta"].get(k) for k in ("temps_resolution_s", "objectif", "gap", "nb_variables",
                                                 "nb_binaires", "mode_resolution")})
    print(tableau_kpi(resultat).to_string(index=False))
    print()
    print(comparer_scenarios().to_string(index=False))
