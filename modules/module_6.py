"""Module M6 - Allocation equitable entre villages (PL).

Repartit le stock disponible dans les sites entre les villages quand il ne suffit
pas a satisfaire toute la demande : equite max-min ponderee par la priorite des
produits, puis usage du stock, puis cout d'acheminement.

Le module ne contient ni code Streamlit ni variable globale partagee.
Interface commune :
    ENTREES                     fichiers et colonnes requis
    run(entrees, params) -> dict  {status, resultats, kpi, graphiques, meta}

Remarque de modelisation : aucune contrainte ne lie deux periodes, donc le PL se
decompose en une resolution par periode (12 petits PL). L'optimum est identique
au grand modele, et chaque sous-probleme reste tres petit.
"""
from __future__ import annotations

import time
from pathlib import Path

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

EPS = 1e-6

# --------------------------------------------------------------------------- #
# Declaration des entrees (contrat d'echange)
# "source"  : chemin relatif a la racine ({scenario} = nom du scenario)
# "factice" : fichier de test utilise tant que le module amont n'a rien produit
# Ordre de lecture : outputs/<scenario>/... -> outputs/base/... -> factice
# --------------------------------------------------------------------------- #
ENTREES = {
    "demande": {
        "source": "outputs/{scenario}/module_2/demande.csv",
        "factice": "data/module_6/factices/demande.csv",
        "colonnes": ["village_id", "produit_id", "periode", "quantite_kg"],
    },
    "stocks": {
        "source": "outputs/{scenario}/module_5/stocks.csv",
        "factice": "data/module_6/factices/stocks.csv",
        "colonnes": ["site_id", "produit_id", "periode", "stock_debut_kg", "entree_kg"],
    },
    "reseau": {
        "source": "outputs/{scenario}/module_1/reseau.csv",
        "factice": "data/module_6/factices/reseau.csv",
        "colonnes": ["site_id", "periode", "ouvert"],
    },
    "affectation": {
        "source": "outputs/{scenario}/module_1/affectation.csv",
        "factice": "data/module_6/factices/affectation.csv",
        "colonnes": ["village_id", "site_principal", "site_secours"],
    },
    "priorites": {
        "source": "data/module_6/priorites.csv",
        "colonnes": ["produit_id", "poids"],
    },
    "couts": {
        "source": "data/module_6/couts_acheminement.csv",
        "colonnes": ["site_id", "village_id", "cout_kg"],
    },
}

PRODUCTEURS = {"demande": "M2 — Besoins", "stocks": "M5 — Stocks", "reseau": "M1 — Réseau",
               "affectation": "M1 — Réseau"}

# Cles des scenarios partages (scenarios/*.json) -> parametres de M6
ALIAS_SCENARIO = {"demande": "facteur_demande", "stock": "facteur_stock"}

PARAMS_DEFAUT = {
    "gamma": 0.01,               # poids du terme "usage du stock"
    "epsilon": 1e-4,             # poids du terme "cout d'acheminement"
    "z_min": None,               # satisfaction minimale imposee (0 a 1), optionnelle
    "facteur_demande": 1.0,      # scenario : coefficient sur la demande
    "facteur_stock": 1.0,        # scenario : coefficient sur le stock
    "sites_fermes": [],          # scenario : sites en panne (toutes periodes)
    "limite_transport_kg": None,  # optionnelle : kg max sortant d'un site et par periode (M7)
    "time_limit": 60,            # secondes, pour l'ensemble des periodes
    "mip_gap": 1e-4,             # configurable (sans effet sur un PL, prevu par le contrat)
    "verbose": False,
}

_COLONNES_TEXTE = {"village_id", "site_id", "produit_id", "site_principal", "site_secours"}

_DEFINITION_KPI = [
    ("satisfaction_min", "%", "Taux de satisfaction du couple village-produit-periode le moins bien servi"),
    ("satisfaction_min_village", "%", "Satisfaction du village le moins bien servi (ponderee par les priorites)"),
    ("satisfaction_moyenne_ponderee", "%", "Part de la demande livree, ponderee par la priorite des produits"),
    ("demande_non_servie_kg", "kg", "Demande totale moins quantite livree"),
    ("cout_acheminement_dt", "DT", "Cout d'acheminement total des quantites livrees"),
    ("ecart_satisfaction_villages", "points de %", "Ecart entre le village le mieux et le moins bien servi"),
]


# --------------------------------------------------------------------------- #
# Chargement et validation
# --------------------------------------------------------------------------- #
def _candidats(racine: Path, nom: str, scenario: str, factices: bool) -> list[tuple[Path, str]]:
    """Chemins possibles d'une entree, dans l'ordre de priorite, avec leur etat ('ok' ou 'secours')."""
    spec = ENTREES[nom]
    factice = [(racine / spec["factice"], "secours")] if "factice" in spec else []
    if factices and factice:
        return factice
    reels = [(racine / spec["source"].format(scenario=scenario), "ok")]
    if scenario != "base" and "{scenario}" in spec["source"]:
        # scenario propre a M6 : les modules amont n'ont pas ete relances, on lit leurs sorties de base
        reels.append((racine / spec["source"].format(scenario="base"), "ok"))
    return reels + factice


def _relatif(chemin: Path, racine: Path) -> str:
    try:
        return chemin.resolve().relative_to(racine.resolve()).as_posix()
    except ValueError:
        return str(chemin)


def diagnostic_entrees(racine=".", scenario: str = "base", factices: bool = False,
                       remplacements: dict | None = None) -> list[dict]:
    """Etat de chaque entree pour l'IHM : ok (sortie reelle ou import), secours (fichier factice), manquant."""
    racine, remplacements = Path(racine), remplacements or {}
    etats = []
    for nom, spec in ENTREES.items():
        if nom in remplacements:
            manque = [c for c in spec["colonnes"] if c not in remplacements[nom].columns]
            etats.append({"nom": nom, "etat": "manquant" if manque else "ok",
                          "chemin": f"Colonnes manquantes : {manque}" if manque else "Fichier importé"})
            continue
        trouve = next(((c, e) for c, e in _candidats(racine, nom, scenario, factices) if c.exists()), None)
        if trouve is None:
            etats.append({"nom": nom, "etat": "manquant",
                          "chemin": "Attendu : " + spec["source"].format(scenario=scenario)})
        elif trouve[1] == "secours":
            etats.append({"nom": nom, "etat": "secours",
                          "chemin": f"Fichier factice ({_relatif(trouve[0], racine)}) en attendant "
                                    + spec["source"].format(scenario=scenario)})
        else:
            etats.append({"nom": nom, "etat": "ok", "chemin": _relatif(trouve[0], racine)})
    return etats


def charger_entrees(racine=".", scenario: str = "base", factices: bool = False,
                    remplacements: dict | None = None) -> dict:
    """Lit les CSV declares dans ENTREES et retourne {nom: DataFrame}.

    Pour chaque entree : fichier importe (remplacements), sinon sortie du module amont
    (outputs/<scenario>/..., puis outputs/base/...), sinon fichier factice de data/module_6/factices/.
    factices=True force les fichiers factices. La cle "_sources" indique le fichier lu.
    """
    racine, remplacements = Path(racine), remplacements or {}
    dtypes = {c: str for c in _COLONNES_TEXTE}
    entrees, sources = {}, {}
    for nom in ENTREES:
        if nom in remplacements:
            entrees[nom], sources[nom] = remplacements[nom].copy(), "import"
            continue
        chemin = next((c for c, _ in _candidats(racine, nom, scenario, factices) if c.exists()), None)
        if chemin is None:
            raise FileNotFoundError(f"Entree '{nom}' introuvable (attendue : "
                                    f"{ENTREES[nom]['source'].format(scenario=scenario)})")
        entrees[nom] = pd.read_csv(chemin, dtype=dtypes, encoding="utf-8")
        sources[nom] = _relatif(chemin, racine)
    entrees["_sources"] = sources
    return entrees


def params_scenario(config: dict | None) -> dict:
    """Traduit un JSON de scenario en parametres de M6. Formats acceptes :
    - commun : {"coefficients": {"demande", "sites_fermes", ...}, "modules": {"module_6": {...}}}
    - a plat : {"demande": 1.1, "sites_fermes": [...], "module_6": {...}} (ou "parametres": {...})
    Le bloc propre au module l'emporte sur les coefficients communs."""
    if not isinstance(config, dict):
        return {}
    blocs = [config, config.get("coefficients") or {}, config.get("parametres") or {},
             config.get("module_6") or {}, (config.get("modules") or {}).get("module_6") or {}]
    out = {}
    for bloc in blocs:
        for cle, val in bloc.items():
            cible = ALIAS_SCENARIO.get(cle, cle)
            if cible in PARAMS_DEFAUT and cible != "verbose":
                out[cible] = val
    return out


def _valider(entrees: dict) -> None:
    for nom, spec in ENTREES.items():
        if nom not in entrees:
            raise ValueError(f"Entree manquante : '{nom}' (attendue : {spec['source']})")
        manque = [c for c in spec["colonnes"] if c not in entrees[nom].columns]
        if manque:
            raise ValueError(f"Colonnes manquantes dans '{nom}' : {manque}")


# --------------------------------------------------------------------------- #
# Preparation des donnees (application du scenario)
# --------------------------------------------------------------------------- #
def _preparer(entrees: dict, p: dict) -> dict:
    # Demande
    dem = entrees["demande"][ENTREES["demande"]["colonnes"]].copy()
    dem["periode"] = dem["periode"].astype(int)
    dem = dem.groupby(["village_id", "produit_id", "periode"], as_index=False)["quantite_kg"].sum()
    dem["d"] = dem["quantite_kg"] * float(p["facteur_demande"])
    dem = dem[dem["d"] > EPS][["village_id", "produit_id", "periode", "d"]].reset_index(drop=True)

    # Reseau : sites ouverts par periode (un site absent du fichier est suppose ouvert)
    res = entrees["reseau"].copy()
    res["periode"] = res["periode"].astype(int)
    ouvert = {(r.site_id, int(r.periode)): int(r.ouvert) for r in res.itertuples()}
    fermes = {str(s) for s in (p["sites_fermes"] or [])}

    def est_ouvert(s, t):
        return 0 if s in fermes else ouvert.get((s, int(t)), 1)

    # Stock disponible = stock_debut_kg + entree_kg (sortie_kg est la decision de M6)
    st = entrees["stocks"].copy()
    st["periode"] = st["periode"].astype(int)
    st["st_dispo"] = (st["stock_debut_kg"] + st["entree_kg"]).clip(lower=0) * float(p["facteur_stock"])
    st = st.groupby(["site_id", "produit_id", "periode"], as_index=False)["st_dispo"].sum()
    st["st_dispo"] = [
        v * est_ouvert(s, t) for v, s, t in zip(st["st_dispo"], st["site_id"], st["periode"])
    ]

    # Arcs autorises : site principal et site de secours de chaque village
    aff = entrees["affectation"]
    sites_du_village, principal = {}, {}
    for r in aff.itertuples():
        liste = [r.site_principal]
        if isinstance(r.site_secours, str) and r.site_secours and r.site_secours != r.site_principal:
            liste.append(r.site_secours)
        sites_du_village[r.village_id] = liste
        principal[r.village_id] = r.site_principal
    manquants = sorted(set(dem["village_id"]) - set(sites_du_village))
    if manquants:
        raise ValueError(f"Villages sans affectation (affectation.csv) : {manquants}")

    # Priorites et couts
    w = dict(zip(entrees["priorites"]["produit_id"], entrees["priorites"]["poids"].astype(float)))
    cout = {(r.site_id, r.village_id): float(r.cout_kg) for r in entrees["couts"].itertuples()}
    for v in set(dem["village_id"]):
        for s in sites_du_village[v]:
            if (s, v) not in cout:
                raise ValueError(f"Cout d'acheminement manquant pour l'arc ({s}, {v})")

    return {
        "demande": dem,
        "stock": st,
        "sites_du_village": sites_du_village,
        "principal": principal,
        "w": w,
        "cout": cout,
        "periodes": sorted(dem["periode"].unique().tolist()),
    }


# --------------------------------------------------------------------------- #
# Modele PL (une periode)
# --------------------------------------------------------------------------- #
def _resoudre_periode(t, D_t, St_t, prep, p, temps_max):
    """Resout le PL de la periode t. Retourne (statut, lignes, objectif, nb_var, nb_contr)."""
    sites_du_village, w, cout = prep["sites_du_village"], prep["w"], prep["cout"]
    gamma, eps = float(p["gamma"]), float(p["epsilon"])
    z_min = float(p["z_min"]) if p["z_min"] else 0.0
    if not 0.0 <= z_min <= 1.0:
        raise ValueError("z_min doit etre compris entre 0 et 1")

    # Variables x[s,v,pr] : uniquement si la demande existe et si le site a du stock
    x_idx = [
        (s, v, pr)
        for (v, pr), _ in D_t.items()
        for s in sites_du_village[v]
        if St_t.get((s, pr), 0.0) > EPS
    ]
    servables = {(v, pr) for _, v, pr in x_idx}
    # Ensemble equite : couples servables ; avec z_min, tous les couples (donc infaisable si stock nul)
    equite = set(D_t) if z_min > 0 else servables
    prods_z = sorted({pr for _, pr in equite})
    cmax = max([cout[(s, v)] for s, v, _ in x_idx], default=1.0) or 1.0

    m = gp.Model(f"m6_periode_{t}")
    m.Params.OutputFlag = 1 if p["verbose"] else 0
    m.Params.TimeLimit = max(1.0, float(temps_max))
    m.Params.DualReductions = 0  # distinguer INFEASIBLE de UNBOUNDED

    x = m.addVars(x_idx, lb=0.0, name="x")
    z = m.addVars(prods_z, lb=z_min, ub=1.0, name="z")  # C4 (z <= 1) et C6 (z >= z_min)

    # C1 : stock par site et produit
    par_site_prod = {}
    for s, v, pr in x_idx:
        par_site_prod.setdefault((s, pr), []).append(x[s, v, pr])
    for (s, pr), vs in par_site_prod.items():
        m.addConstr(gp.quicksum(vs) <= St_t[(s, pr)], name=f"C1_{s}_{pr}")

    # C2 : demande par village et produit
    par_village_prod = {}
    for s, v, pr in x_idx:
        par_village_prod.setdefault((v, pr), []).append(x[s, v, pr])
    for (v, pr), vs in par_village_prod.items():
        m.addConstr(gp.quicksum(vs) <= D_t[(v, pr)], name=f"C2_{v}_{pr}")

    # C3 : equite max-min  (livre >= z * demande)
    for (v, pr) in equite:
        livre = gp.quicksum(par_village_prod.get((v, pr), []))
        m.addConstr(livre - D_t[(v, pr)] * z[pr] >= 0, name=f"C3_{v}_{pr}")

    # C5 (optionnelle) : limite de transport par site
    if p["limite_transport_kg"] is not None:
        par_site = {}
        for s, v, pr in x_idx:
            par_site.setdefault(s, []).append(x[s, v, pr])
        for s, vs in par_site.items():
            m.addConstr(gp.quicksum(vs) <= float(p["limite_transport_kg"]), name=f"C5_{s}")

    # Objectif : equite + gamma * usage du stock - epsilon * cout (normalise)
    equite_terme = gp.quicksum(w.get(pr, 1.0) * z[pr] for pr in prods_z)
    usage = gp.quicksum(w.get(pr, 1.0) * x[s, v, pr] / D_t[(v, pr)] for s, v, pr in x_idx)
    cout_terme = gp.quicksum(
        (cout[(s, v)] / cmax) * x[s, v, pr] / D_t[(v, pr)] for s, v, pr in x_idx
    )
    m.setObjective(equite_terme + gamma * usage - eps * cout_terme, GRB.MAXIMIZE)
    m.optimize()

    if m.Status in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return "INFEASIBLE", [], None, m.NumVars, m.NumConstrs
    if m.SolCount == 0:
        statut = "TIME_LIMIT" if m.Status == GRB.TIME_LIMIT else "ERROR"
        return statut, [], None, m.NumVars, m.NumConstrs
    statut = "OPTIMAL" if m.Status == GRB.OPTIMAL else "TIME_LIMIT"

    lignes = []
    for (s, v, pr), var in x.items():
        q = var.X
        if q > EPS:
            lignes.append(
                {"site_id": s, "village_id": v, "produit_id": pr, "periode": int(t),
                 "quantite_kg": round(q, 3)}
            )
    return statut, lignes, m.ObjVal, m.NumVars, m.NumConstrs


# --------------------------------------------------------------------------- #
# Solution de base : repartition proportionnelle depuis le site principal
# --------------------------------------------------------------------------- #
def _solution_base(prep: dict) -> pd.DataFrame:
    dem = prep["demande"].copy()
    dem["site_id"] = dem["village_id"].map(prep["principal"])
    tot = dem.groupby(["site_id", "produit_id", "periode"], as_index=False)["d"].sum()
    tot = tot.rename(columns={"d": "d_site"})
    dem = dem.merge(tot, on=["site_id", "produit_id", "periode"], how="left")
    dem = dem.merge(prep["stock"], on=["site_id", "produit_id", "periode"], how="left")
    dem["st_dispo"] = dem["st_dispo"].fillna(0.0)
    ratio = (dem["st_dispo"] / dem["d_site"]).clip(upper=1.0)
    dem["quantite_kg"] = (dem["d"] * ratio).round(3)
    out = dem[dem["quantite_kg"] > EPS]
    return out[["site_id", "village_id", "produit_id", "periode", "quantite_kg"]].reset_index(drop=True)


# --------------------------------------------------------------------------- #
# KPI
# --------------------------------------------------------------------------- #
def _evaluer(alloc: pd.DataFrame, prep: dict) -> dict:
    cles = ["village_id", "produit_id", "periode"]
    dem = prep["demande"]
    livre = alloc.groupby(cles, as_index=False)["quantite_kg"].sum().rename(columns={"quantite_kg": "livre"})
    df = dem.merge(livre, on=cles, how="left").fillna({"livre": 0.0})
    df["livre"] = df[["livre", "d"]].min(axis=1)
    df["sat"] = df["livre"] / df["d"]
    df["w"] = df["produit_id"].map(prep["w"]).fillna(1.0)
    df["wl"], df["wd"] = df["w"] * df["livre"], df["w"] * df["d"]

    def part(g):
        return g["wl"].sum() / g["wd"].sum() * 100 if g["wd"].sum() > 0 else 0.0

    sat_village = df.groupby("village_id").apply(part, include_groups=False)
    sat_produit = df.groupby("produit_id").apply(part, include_groups=False)
    sat_periode = df.groupby("periode").apply(part, include_groups=False)

    cout = float(sum(prep["cout"][(r.site_id, r.village_id)] * r.quantite_kg for r in alloc.itertuples()))
    kpi = {
        "satisfaction_min": float(df["sat"].min() * 100) if len(df) else 0.0,
        "satisfaction_min_village": float(sat_village.min()) if len(sat_village) else 0.0,
        "satisfaction_moyenne_ponderee": float(part(df)) if len(df) else 0.0,
        "demande_non_servie_kg": float((df["d"] - df["livre"]).sum()),
        "cout_acheminement_dt": cout,
        "ecart_satisfaction_villages": float(sat_village.max() - sat_village.min()) if len(sat_village) else 0.0,
    }
    return {"kpi": kpi, "village": sat_village, "produit": sat_produit, "periode": sat_periode}


# --------------------------------------------------------------------------- #
# Point d'entree du module
# --------------------------------------------------------------------------- #
def run(entrees: dict, params: dict | None = None) -> dict:
    """Execute M6. Retourne {status, resultats, kpi, graphiques, meta}."""
    debut = time.perf_counter()
    p = {**PARAMS_DEFAUT, **(params or {})}
    _valider(entrees)
    prep = _preparer(entrees, p)

    D_par_t, St_par_t = {}, {}
    for r in prep["demande"].itertuples():
        D_par_t.setdefault(r.periode, {})[(r.village_id, r.produit_id)] = r.d
    for r in prep["stock"].itertuples():
        St_par_t.setdefault(r.periode, {})[(r.site_id, r.produit_id)] = r.st_dispo

    statuts, lignes, objectif, nb_var, nb_contr = [], [], 0.0, 0, 0
    for t in prep["periodes"]:
        restant = float(p["time_limit"]) - (time.perf_counter() - debut)
        statut, l, obj, nv, nc = _resoudre_periode(t, D_par_t.get(t, {}), St_par_t.get(t, {}), prep, p, restant)
        statuts.append(statut)
        lignes += l
        objectif += obj or 0.0
        nb_var, nb_contr = nb_var + nv, nb_contr + nc

    for candidat in ("INFEASIBLE", "ERROR", "TIME_LIMIT"):
        if candidat in statuts:
            status = candidat
            break
    else:
        status = "OPTIMAL"
    temps = round(time.perf_counter() - debut, 3)
    meta = {
        "temps_resolution_s": temps,
        "objectif": round(objectif, 6) if status in ("OPTIMAL", "TIME_LIMIT") else None,
        "nb_variables": nb_var,
        "nb_contraintes": nb_contr,
        "nb_periodes": len(prep["periodes"]),
        "parametres": {k: v for k, v in p.items() if k != "verbose"},
        "sources": entrees.get("_sources", {}),
    }
    if status in ("INFEASIBLE", "ERROR"):
        return {"status": status, "resultats": {}, "kpi": [], "graphiques": {}, "meta": meta}

    colonnes = ["site_id", "village_id", "produit_id", "periode", "quantite_kg"]
    alloc = pd.DataFrame(lignes, columns=colonnes)
    base = _solution_base(prep)
    ev_modele, ev_base = _evaluer(alloc, prep), _evaluer(base, prep)

    comparaison = pd.DataFrame(
        [
            {"kpi": nom, "unite": unite, "modele": round(ev_modele["kpi"][nom], 3),
             "base": round(ev_base["kpi"][nom], 3),
             "difference": round(ev_modele["kpi"][nom] - ev_base["kpi"][nom], 3)}
            for nom, unite, _ in _DEFINITION_KPI
        ]
    )
    kpi = [
        {"nom": nom, "valeur": round(ev_modele["kpi"][nom], 3), "unite": unite, "description": desc}
        for nom, unite, desc in _DEFINITION_KPI
    ]

    def comparer(cle, index):
        return pd.DataFrame(
            {index: ev_modele[cle].index, "modele": ev_modele[cle].round(2).values,
             "base": ev_base[cle].reindex(ev_modele[cle].index).round(2).values}
        )

    sat_villages = comparer("village", "village_id")
    graphiques = {
        "satisfaction_par_village": {
            "type": "bar", "data": sat_villages,
            "description": "Satisfaction ponderee par village (%), modele vs base proportionnelle",
        },
        "satisfaction_par_produit": {
            "type": "bar", "data": comparer("produit", "produit_id"),
            "description": "Satisfaction par produit (%), modele vs base proportionnelle",
        },
        "satisfaction_par_periode": {
            "type": "line", "data": comparer("periode", "periode"),
            "description": "Satisfaction par periode (%), modele vs base proportionnelle",
        },
        "flux_sites_villages": {
            "type": "map",
            "data": alloc.groupby(["site_id", "village_id"], as_index=False)["quantite_kg"].sum(),
            "description": "Quantites totales livrees de chaque site vers chaque village (kg)",
        },
    }
    return {
        "status": status,
        "resultats": {
            "allocation": alloc,
            "allocation_base": base,
            "satisfaction_villages": sat_villages,
            "comparaison_kpi": comparaison,
        },
        "kpi": kpi,
        "graphiques": graphiques,
        "meta": meta,
    }


def ecrire_sorties(resultat: dict, racine=".", scenario: str = "base") -> Path:
    """Ecrit allocation.csv (lu par M7) dans outputs/<scenario>/module_6/."""
    dossier = Path(racine) / "outputs" / scenario / "module_6"
    dossier.mkdir(parents=True, exist_ok=True)
    resultat["resultats"]["allocation"].to_csv(dossier / "allocation.csv", index=False, encoding="utf-8")
    resultat["resultats"]["comparaison_kpi"].to_csv(dossier / "comparaison_kpi.csv", index=False, encoding="utf-8")
    return dossier


if __name__ == "__main__":
    racine = Path(__file__).resolve().parents[1]
    entrees = charger_entrees(racine)
    print("Sources :", entrees["_sources"])
    res = run(entrees, {})
    print("Statut :", res["status"], "| temps :", res["meta"]["temps_resolution_s"], "s")
    print(res["resultats"]["comparaison_kpi"].to_string(index=False))
    if res["status"] == "OPTIMAL":
        print("Sorties ecrites dans", ecrire_sorties(res, racine))