"""M4 — Achats et choix des fournisseurs (programmation linéaire mixte, PLM).

Question métier : chez quel fournisseur acheter chaque produit, chaque mois, et en quelle quantité, pour couvrir
la demande (nette des dons) au moindre coût, en tenant compte des remises par palier, des coûts fixes de commande,
des minimums de commande, des capacités, des délais (produits frais) et du budget mensuel ?

Interface commune (cadrage) :
    ENTREES                      fichiers et colonnes lus par le module
    run(entrees, params) -> dict {status, resultats, kpi, graphiques, meta}
Sortie du contrat : achats.csv (fournisseur_id, site_id, produit_id, periode, quantite_kg, cout_dt), lue par M5.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

NOM_MODULE = "module_4"
RACINE_PROJET = Path(__file__).resolve().parents[1]
INF = float("inf")

ENTREES = {
    "demande": {
        "source": "outputs/{scenario}/module_2/demande.csv",
        "factice": "data/module_4/factice/demande.csv",
        "colonnes": ["village_id", "produit_id", "periode", "quantite_kg"],
        "description": "Demande par village, produit et mois (sortie de M2).",
    },
    "affectation": {
        "source": "outputs/{scenario}/module_1/affectation.csv",
        "factice": "data/module_4/factice/affectation.csv",
        "colonnes": ["village_id", "site_principal"],
        "description": "Site de livraison de chaque village (sortie de M1) : sert à répartir les achats par site.",
    },
    "menus": {
        "source": "outputs/{scenario}/module_3/menus.csv",
        "factice": "data/module_4/factice/menus.csv",
        "colonnes": ["tranche_age", "produit_id", "kg_par_enfant_jour"],
        "description": "Menus de M3 : contrôle que chaque denrée du menu a au moins un fournisseur.",
        "facultatif": True,
    },
    "produits": {
        "source": "data/master/produits.csv",
        "colonnes": ["produit_id", "nom", "famille", "besoin_froid"],
        "description": "Référentiel commun : famille et besoin de froid (produits périssables).",
    },
    "fournisseurs": {
        "source": "data/module_4/fournisseurs.csv",
        "colonnes": ["fournisseur_id", "nom", "cout_commande", "delai_j", "min_commande_kg"],
        "description": "Coût fixe par commande (DT), délai de livraison (jours), minimum de commande (kg).",
    },
    "prix": {
        "source": "data/module_4/prix.csv",
        "colonnes": ["fournisseur_id", "produit_id", "palier", "qmin", "prix_unitaire"],
        "description": "Prix (DT/kg) par palier : le prix du palier s'applique à toute la quantité si q >= qmin.",
    },
    "capacites": {
        "source": "data/module_4/capacites.csv",
        "colonnes": ["fournisseur_id", "produit_id", "capacite_kg_mois"],
        "description": "Quantité maximale livrable par mois.",
    },
    "dons": {
        "source": "data/module_4/dons.csv",
        "colonnes": ["produit_id", "periode", "quantite_kg"],
        "description": "Dons en nature attendus (kg), déduits de la demande.",
    },
    "budget": {
        "source": "data/module_4/budget.csv",
        "colonnes": ["periode", "budget_dt"],
        "description": "Budget d'achat mensuel (DT).",
    },
}

PARAMS_DEFAUT = {
    "time_limit": 60,
    "mip_gap": 1e-5,
    "prix_denrees": 1.0,            # coefficient de scénario (JSON commun) sur les prix alimentaires
    "budget": 1.0,                  # coefficient de scénario (JSON commun) sur le budget
    "coef_prix": 1.0,               # coefficients propres au module (curseurs IHM)
    "coef_budget": 1.0,
    "coef_demande": 1.0,            # la hausse de demande du scénario est déjà appliquée par M2 : 1.0 par défaut
    "coef_dons": 1.0,
    "report_budget": True,          # le budget non dépensé d'un mois reste disponible les mois suivants
    "autoriser_rupture": True,      # False : toute la demande doit être couverte (sinon infaisable)
    "priorite_rupture": {"cereales": 5, "laitiers": 5, "legumineuses": 4, "proteines_animales": 4,
                         "legumes": 3.5, "matieres_grasses": 3, "fruits": 2.5, "hygiene": 3.5, "autre": 3},
                                    # coût d'1 kg non couvert = priorité x prix de référence du produit
                                    # (une famille de priorité basse est rationnée en premier si le budget manque)
    "delai_max_frais_j": 3,         # un produit périssable ne peut venir d'un fournisseur plus lent
    "surplus_max": {"perissable": 0.05, "sec": 0.25},   # achat max au-delà du besoin (pour atteindre un palier)
    "part_max_fournisseur": None,   # ex. 0.7 : aucun fournisseur > 70 % d'un produit (diversification)
    "fournisseurs_exclus": [],      # ex. ["F01"] : fournisseur indisponible
    "familles_non_alimentaires": ["hygiene", "scolaire", "sante"],
    "familles_perissables": ["legumes", "fruits", "laitiers", "proteines_animales"],
    "verbose": False,
}


# =========================================================================== chargement
def charger_entrees(racine: str | Path | None = None, scenario: str = "base",
                    remplacements: dict | None = None) -> dict:
    """Lit les entrées déclarées. Si la sortie d'un module amont n'existe pas encore, utilise le fichier factice."""
    racine = Path(racine) if racine else RACINE_PROJET
    remplacements = remplacements or {}
    entrees, sources = {}, {}
    for nom, spec in ENTREES.items():
        src = remplacements.get(nom)
        if isinstance(src, pd.DataFrame):
            df, sources[nom] = src.copy(), "import"
        else:
            chemin = Path(src) if src else racine / spec["source"].format(scenario=scenario)
            if not chemin.exists() and "factice" in spec and not src:
                chemin = racine / spec["factice"]
            if not chemin.exists():
                if spec.get("facultatif"):
                    continue
                raise FileNotFoundError(f"[M4] entrée '{nom}' introuvable : {chemin}")
            df, sources[nom] = pd.read_csv(chemin, encoding="utf-8"), str(chemin.relative_to(racine) if chemin.is_relative_to(racine) else chemin)
        manquantes = [c for c in spec["colonnes"] if c not in df.columns]
        if manquantes:
            raise ValueError(f"[M4] entrée '{nom}' : colonnes manquantes {manquantes}")
        entrees[nom] = df[spec["colonnes"]].copy()
    entrees["_sources"] = sources
    return entrees


# =========================================================================== préparation
def _preparer(entrees: dict, p: dict) -> dict:
    prod = entrees["produits"].set_index("produit_id")
    four = entrees["fournisseurs"].set_index("fournisseur_id")
    exclus = set(p["fournisseurs_exclus"])
    F = [f for f in four.index if f not in exclus]

    dem = entrees["demande"].copy()
    dem["quantite_kg"] *= float(p["coef_demande"])
    T = sorted(int(t) for t in dem["periode"].unique())
    D = dem.groupby(["produit_id", "periode"])["quantite_kg"].sum().to_dict()
    P = sorted(dem["produit_id"].unique())
    avert = [f"produit {x} absent de produits.csv" for x in P if x not in prod.index]

    dons = entrees["dons"].groupby(["produit_id", "periode"])["quantite_kg"].sum() * float(p["coef_dons"])
    dons = dons.to_dict()

    def perissable(x):
        if x not in prod.index:
            return False
        return bool(int(prod.at[x, "besoin_froid"])) or prod.at[x, "famille"] in p["familles_perissables"]

    def alimentaire(x):
        return x not in prod.index or prod.at[x, "famille"] not in p["familles_non_alimentaires"]

    besoin, maxi = {}, {}
    for x in P:
        s = p["surplus_max"]["perissable" if perissable(x) else "sec"]
        for t in T:
            d, g = D.get((x, t), 0.0), dons.get((x, t), 0.0)
            besoin[x, t] = max(0.0, d - g)
            maxi[x, t] = max(0.0, d * (1 + s) - g)

    cap = entrees["capacites"].set_index(["fournisseur_id", "produit_id"])["capacite_kg_mois"].to_dict()
    coef_alim = float(p["prix_denrees"]) * float(p["coef_prix"])
    coef_autre = float(p["coef_prix"])
    paliers = {}   # (f, x) -> liste triée de (k, qmin, prix)
    for (f, x), g in entrees["prix"].groupby(["fournisseur_id", "produit_id"]):
        if f not in F or x not in P:
            continue
        if perissable(x) and float(four.at[f, "delai_j"]) > float(p["delai_max_frais_j"]):
            continue                                     # (C8) délai trop long pour un produit frais
        coef = coef_alim if alimentaire(x) else coef_autre
        g = g.sort_values("qmin")
        paliers[f, x] = [(int(r.palier), float(r.qmin), float(r.prix_unitaire) * coef) for r in g.itertuples()]

    for x in P:
        if not any((f, x) in paliers for f in F) and any(besoin[x, t] > 0 for t in T):
            avert.append(f"aucun fournisseur éligible pour {x}")

    bud = entrees["budget"].set_index("periode")["budget_dt"].to_dict()
    coef_b = float(p["budget"]) * float(p["coef_budget"])
    B = {t: float(bud.get(t, 0.0)) * coef_b for t in T}

    menus = entrees.get("menus")
    if menus is not None:
        for x in sorted(set(menus["produit_id"])):
            if not any((f, x) in paliers for f in F):
                avert.append(f"denrée du menu {x} sans fournisseur éligible")

    # prix de référence = plus petit prix catalogue (palier 1) du produit, tous fournisseurs confondus
    cat = entrees["prix"].sort_values("qmin").groupby(["fournisseur_id", "produit_id"]).first().reset_index()
    prix_ref = cat.groupby("produit_id")["prix_unitaire"].min().to_dict()
    prio = p["priorite_rupture"]
    fam = lambda x: prod.at[x, "famille"] if x in prod.index else "autre"
    poids = {x: float(prio.get(fam(x), prio.get("autre", 3))) if isinstance(prio, dict) else float(prio) for x in P}
    penalite = {x: poids[x] * float(prix_ref.get(x, 10.0)) * coef_alim for x in P}

    return dict(F=F, P=P, T=T, four=four, prod=prod, D=D, dons=dons, besoin=besoin, maxi=maxi, cap=cap,
                paliers=paliers, B=B, dem=dem, avert=avert, penalite=penalite)


# =========================================================================== modèle
def construire_modele(dt: dict, p: dict):
    F, P, T = dt["F"], dt["P"], dt["T"]
    four = dt["four"]
    m = gp.Model("M4_achats")
    m.Params.OutputFlag = 1 if p["verbose"] else 0
    m.Params.TimeLimit = float(p["time_limit"])
    m.Params.MIPGap = float(p["mip_gap"])

    q, y = {}, {}                  # q[f,x,k,t] kg achetés au palier k ; y[f,x,k,t] = 1 si palier k retenu
    z = {(f, t): m.addVar(vtype=GRB.BINARY, name=f"z[{f},{t}]") for f in F for t in T}   # commande passée
    for (f, x), pal in dt["paliers"].items():
        capa = float(dt["cap"].get((f, x), INF))
        for t in T:
            borne = min(capa, dt["maxi"][x, t])
            if borne <= 1e-9:
                continue
            if len(pal) == 1:
                k = pal[0][0]
                q[f, x, k, t] = m.addVar(ub=borne, name=f"q[{f},{x},{k},{t}]")
                m.addConstr(q[f, x, k, t] <= borne * z[f, t], name=f"lien[{f},{x},{t}]")          # (C3)
            else:
                ys = []
                for i, (k, qmin, _) in enumerate(pal):
                    qmax = min(pal[i + 1][1], borne) if i + 1 < len(pal) else borne
                    if qmin > qmax + 1e-9:
                        continue                                                  # palier hors d'atteinte
                    q[f, x, k, t] = m.addVar(ub=qmax, name=f"q[{f},{x},{k},{t}]")
                    y[f, x, k, t] = m.addVar(vtype=GRB.BINARY, name=f"y[{f},{x},{k},{t}]")
                    m.addConstr(q[f, x, k, t] >= qmin * y[f, x, k, t], name=f"pmin[{f},{x},{k},{t}]")  # (C4)
                    m.addConstr(q[f, x, k, t] <= qmax * y[f, x, k, t], name=f"pmax[{f},{x},{k},{t}]")  # (C4)
                    ys.append(y[f, x, k, t])
                if ys:
                    m.addConstr(gp.quicksum(ys) <= z[f, t], name=f"unpalier[{f},{x},{t}]")          # (C3)

    prix = {(f, x, k): c for (f, x), pal in dt["paliers"].items() for (k, _, c) in pal}
    r = {}
    if p["autoriser_rupture"]:
        r = {(x, t): m.addVar(name=f"r[{x},{t}]") for x in P for t in T if dt["besoin"][x, t] > 0}

    def achete(x, t):
        return gp.quicksum(v for (f, xx, k, tt), v in q.items() if xx == x and tt == t)

    for x in P:
        for t in T:
            if dt["besoin"][x, t] > 0:     # (C1) couverture de la demande nette des dons
                m.addConstr(achete(x, t) + (r[x, t] if (x, t) in r else 0) >= dt["besoin"][x, t], name=f"dem[{x},{t}]")
            m.addConstr(achete(x, t) <= dt["maxi"][x, t], name=f"surplus[{x},{t}]")                   # (C2)
            if p["part_max_fournisseur"]:
                fs = {f for (f, xx, k, tt) in q if xx == x and tt == t}
                if len(fs) >= 2:           # (C7) diversification
                    for f in fs:
                        m.addConstr(gp.quicksum(v for (ff, xx, k, tt), v in q.items() if ff == f and xx == x and tt == t)
                                    <= float(p["part_max_fournisseur"]) * dt["besoin"][x, t], name=f"div[{f},{x},{t}]")

    depense = {}
    for t in T:
        depense[t] = (gp.quicksum(prix[f, x, k] * v for (f, x, k, tt), v in q.items() if tt == t)
                      + gp.quicksum(float(four.at[f, "cout_commande"]) * z[f, t] for f in F))
        for f in F:                         # (C5) minimum de commande
            mc = float(four.at[f, "min_commande_kg"])
            if mc > 0:
                m.addConstr(gp.quicksum(v for (ff, x, k, tt), v in q.items() if ff == f and tt == t) >= mc * z[f, t],
                            name=f"mincmd[{f},{t}]")
    for i, t in enumerate(T):               # (C6) budget mensuel, avec ou sans report
        if p["report_budget"]:
            m.addConstr(gp.quicksum(depense[u] for u in T[:i + 1]) <= sum(dt["B"][u] for u in T[:i + 1]), name=f"budget[{t}]")
        else:
            m.addConstr(depense[t] <= dt["B"][t], name=f"budget[{t}]")

    # (O) coût d'achat + coûts fixes de commande + pénalité de rupture
    m.setObjective(gp.quicksum(depense[t] for t in T)
                   + gp.quicksum(dt["penalite"][x] * v for (x, t), v in r.items()), GRB.MINIMIZE)
    return m, q, y, z, r, prix, depense


# =========================================================================== solution de base
def solution_base(dt: dict) -> pd.DataFrame:
    """« Toujours le moins cher » : chaque produit chez le fournisseur au plus petit prix catalogue (palier 1),
    sans regrouper les commandes ni viser les paliers ni regarder le budget. Le coût réel est ensuite recalculé
    (palier atteint, coût fixe par commande, complément pour atteindre le minimum de commande)."""
    four = dt["four"]
    lignes = []
    for t in dt["T"]:
        for x in dt["P"]:
            reste = dt["besoin"][x, t]
            offres = sorted([(pal[0][2], f) for (f, xx), pal in dt["paliers"].items() if xx == x])
            for _, f in offres:
                if reste <= 1e-9:
                    break
                qte = min(reste, float(dt["cap"].get((f, x), INF)))
                if qte > 0:
                    lignes.append({"fournisseur_id": f, "produit_id": x, "periode": t, "quantite_kg": qte})
                    reste -= qte
    base = pd.DataFrame(lignes, columns=["fournisseur_id", "produit_id", "periode", "quantite_kg"])
    if base.empty:
        return base.assign(cout_dt=[])
    tot = base.groupby(["fournisseur_id", "periode"])["quantite_kg"].transform("sum")
    mc = base["fournisseur_id"].map(four["min_commande_kg"]).astype(float)
    base["quantite_kg"] = base["quantite_kg"] * (mc / tot).clip(lower=1.0)   # complément jusqu'au minimum
    def prix_reel(rw):
        pal = dt["paliers"][rw.fournisseur_id, rw.produit_id]
        return [c for (_, qmin, c) in pal if rw.quantite_kg >= qmin - 1e-9][-1]
    base["prix_unitaire_dt"] = base.apply(prix_reel, axis=1)
    base["cout_dt"] = base["quantite_kg"] * base["prix_unitaire_dt"]
    return base


# =========================================================================== run
def run(entrees: dict, params: dict | None = None) -> dict:
    p = {**PARAMS_DEFAUT, **(params or {})}
    t0 = time.time()
    try:
        dt = _preparer(entrees, p)
        m, q, y, z, r, prix, depense = construire_modele(dt, p)
        m.optimize()
    except gp.GurobiError as e:
        return _echec("ERREUR", f"Gurobi : {e}", t0)
    except (ValueError, KeyError) as e:
        return _echec("ERREUR", str(e), t0)

    statuts = {GRB.OPTIMAL: "OPTIMAL", GRB.INFEASIBLE: "INFEASIBLE", GRB.INF_OR_UNBD: "INFEASIBLE",
               GRB.TIME_LIMIT: "TIME_LIMIT"}
    statut = statuts.get(m.Status, f"GUROBI_{m.Status}")
    if m.SolCount == 0:
        diag = []
        if statut == "INFEASIBLE":
            try:
                m.computeIIS()
                diag = [c.ConstrName for c in m.getConstrs() if c.IISConstr][:15]
            except gp.GurobiError:
                pass
        res = _echec(statut, "Aucun plan d'achat ne respecte toutes les contraintes (voir 'diagnostic').", t0)
        res["meta"]["diagnostic"] = diag
        return res

    F, P, T, four = dt["F"], dt["P"], dt["T"], dt["four"]
    noms_f = four["nom"].to_dict()

    # ---------------------------------------------------------------- achats agrégés
    lig = []
    for (f, x, k, t), v in q.items():
        if v.X > 1e-6:
            lig.append({"fournisseur_id": f, "produit_id": x, "periode": t, "palier": k,
                        "quantite_kg": v.X, "prix_unitaire_dt": prix[f, x, k], "cout_dt": v.X * prix[f, x, k]})
    ach = pd.DataFrame(lig, columns=["fournisseur_id", "produit_id", "periode", "palier", "quantite_kg", "prix_unitaire_dt", "cout_dt"])

    # répartition par site de livraison, au prorata de la demande des villages affectés (sortie M1)
    aff = entrees["affectation"].set_index("village_id")["site_principal"].to_dict()
    dem = dt["dem"].copy()
    dem["site_id"] = dem["village_id"].map(aff).fillna("NON_AFFECTE")
    parts = dem.groupby(["produit_id", "periode", "site_id"])["quantite_kg"].sum()
    parts = (parts / parts.groupby(level=[0, 1]).transform("sum")).rename("part").reset_index()
    achats = ach.merge(parts, on=["produit_id", "periode"], how="left")
    achats["site_id"] = achats["site_id"].fillna("NON_AFFECTE")
    achats["part"] = achats["part"].fillna(1.0)
    achats["quantite_kg"] = (achats["quantite_kg"] * achats["part"]).round(2)
    achats["cout_dt"] = (achats["cout_dt"] * achats["part"]).round(2)
    achats = achats[achats["quantite_kg"] > 0][["fournisseur_id", "site_id", "produit_id", "periode", "quantite_kg",
                                                  "cout_dt", "palier", "prix_unitaire_dt"]].sort_values(
        ["periode", "fournisseur_id", "produit_id", "site_id"]).reset_index(drop=True)
    if (dem["site_id"] == "NON_AFFECTE").any():
        dt["avert"].append("villages sans site dans affectation.csv : achats marqués NON_AFFECTE")

    # ---------------------------------------------------------------- commandes, couverture, budget
    cmd = []
    for f in F:
        for t in T:
            if z[f, t].X > 0.5:
                sous = ach[(ach.fournisseur_id == f) & (ach.periode == t)]
                cmd.append({"fournisseur_id": f, "nom": noms_f[f], "periode": t, "nb_produits": sous["produit_id"].nunique(),
                            "quantite_kg": round(sous["quantite_kg"].sum(), 2), "cout_achat_dt": round(sous["cout_dt"].sum(), 2),
                            "cout_commande_dt": float(four.at[f, "cout_commande"])})
    commandes = pd.DataFrame(cmd)

    base = solution_base(dt)
    cov = []
    for x in P:
        for t in T:
            a = float(ach[(ach.produit_id == x) & (ach.periode == t)]["quantite_kg"].sum())
            d, g = dt["D"].get((x, t), 0.0), dt["dons"].get((x, t), 0.0)
            rr = r[x, t].X if (x, t) in r else 0.0
            cov.append({"produit_id": x, "periode": t, "demande_kg": round(d, 2), "dons_kg": round(g, 2),
                        "achats_kg": round(a, 2), "rupture_kg": round(rr, 2), "surplus_kg": round(max(0.0, a + g - d), 2)})
    couverture = pd.DataFrame(cov)

    bud = []
    cum_d = cum_b = 0.0
    for t in T:
        dep = depense[t].getValue()
        cum_d += dep
        cum_b += dt["B"][t]
        bb = base[base.periode == t]
        dep_base = float(bb["cout_dt"].sum()) + sum(float(four.at[f, "cout_commande"]) for f in bb["fournisseur_id"].unique())
        bud.append({"periode": t, "budget_dt": round(dt["B"][t], 2), "depense_dt": round(dep, 2),
                    "budget_cumule_dt": round(cum_b, 2), "depense_cumulee_dt": round(cum_d, 2),
                    "depense_base_dt": round(dep_base, 2)})
    budget_suivi = pd.DataFrame(bud)

    # ---------------------------------------------------------------- KPI
    cout_opt = float(budget_suivi["depense_dt"].sum())
    cout_base = float(budget_suivi["depense_base_dt"].sum())
    besoin_tot = sum(dt["besoin"].values())
    rupture = float(couverture["rupture_kg"].sum())
    nb_cmd_base = int(base.groupby(["fournisseur_id", "periode"]).ngroups) if not base.empty else 0
    remise = sum(v.X * (dt["paliers"][f, x][0][2] - prix[f, x, k]) for (f, x, k, t), v in q.items() if v.X > 1e-6)
    demande_tot = sum(dt["D"].values())
    mois_sature = int(sum(1 for _, rw in budget_suivi.iterrows()
                          if (rw.depense_cumulee_dt if p["report_budget"] else rw.depense_dt)
                          >= (rw.budget_cumule_dt if p["report_budget"] else rw.budget_dt) - 1.0))
    kpi = [
        {"nom": "cout_total_achats", "valeur": round(cout_opt, 2), "unite": "DT",
         "description": "Achats + coûts fixes de commande sur l'horizon"},
        {"nom": "cout_base", "valeur": round(cout_base, 2), "unite": "DT",
         "description": "Coût de la solution de base « toujours le moins cher »"},
        {"nom": "economie_vs_base", "valeur": round(100 * (cout_base - cout_opt) / cout_base, 1) if cout_base else 0.0,
         "unite": "%", "description": "Économie par rapport à la solution de base"},
        {"nom": "nb_commandes", "valeur": int(round(sum(v.X for v in z.values()))), "unite": "commandes",
         "description": f"Commandes passées (base : {nb_cmd_base})"},
        {"nom": "remises_obtenues", "valeur": round(remise, 2), "unite": "DT",
         "description": "Économie due aux paliers de prix atteints"},
        {"nom": "taux_couverture", "valeur": round(100 * (1 - rupture / besoin_tot), 2) if besoin_tot else 100.0,
         "unite": "%", "description": "Part de la demande nette couverte par les achats"},
        {"nom": "rupture_totale", "valeur": round(rupture, 1), "unite": "kg", "description": "Demande non couverte"},
        {"nom": "budget_utilise", "valeur": round(100 * cout_opt / sum(dt["B"].values()), 1) if sum(dt["B"].values()) else 0.0,
         "unite": "%", "description": "Dépense / budget de l'horizon"},
        {"nom": "depassement_budget_base", "valeur": round(max(0.0, cout_base - sum(dt["B"].values())), 2), "unite": "DT",
         "description": "Dépassement du budget de l'horizon par la solution de base"},
        {"nom": "mois_budget_sature", "valeur": mois_sature, "unite": "mois",
         "description": "Mois où la contrainte de budget est atteinte"},
        {"nom": "nb_fournisseurs_actifs", "valeur": int(ach["fournisseur_id"].nunique()), "unite": "fournisseurs",
         "description": "Fournisseurs utilisés au moins une fois"},
        {"nom": "part_dons", "valeur": round(100 * sum(dt["dons"].values()) / demande_tot, 2) if demande_tot else 0.0,
         "unite": "%", "description": "Part de la demande couverte par les dons"},
    ]

    # ---------------------------------------------------------------- graphiques
    rep = ach.groupby("fournisseur_id", as_index=False)["cout_dt"].sum()
    rep["nom"] = rep["fournisseur_id"].map(noms_f)
    graphiques = {
        "depense_mensuelle": {"type": "bar_empile", "description": "Dépense mensuelle par fournisseur (DT)",
                              "data": ach.groupby(["periode", "fournisseur_id"], as_index=False)["cout_dt"].sum()},
        "budget_vs_depense": {"type": "line", "description": "Budget et dépense cumulés, comparés à la solution de base",
                              "data": budget_suivi},
        "repartition_fournisseurs": {"type": "pie", "description": "Part de chaque fournisseur dans les achats", "data": rep},
        "couverture": {"type": "bar", "description": "Demande, dons, achats et ruptures par produit (horizon)",
                       "data": couverture.groupby("produit_id", as_index=False)[["demande_kg", "dons_kg", "achats_kg", "rupture_kg"]].sum()},
    }

    return {
        "status": statut,
        "resultats": {"achats": achats, "commandes": commandes, "couverture": couverture,
                      "budget_suivi": budget_suivi, "achats_base": base},
        "kpi": kpi,
        "graphiques": graphiques,
        "meta": {"temps_resolution_s": round(time.time() - t0, 3), "objectif": round(m.ObjVal, 2),
                 "borne_inf": round(m.ObjBound, 2), "gap": round(m.MIPGap, 6), "type_modele": "PLM",
                 "nb_variables": m.NumVars, "nb_binaires": m.NumBinVars, "nb_contraintes": m.NumConstrs,
                 "avertissements": dt["avert"], "sources": entrees.get("_sources", {}),
                 "parametres": {k: v for k, v in p.items() if k != "verbose"}},
    }


def _echec(statut: str, message: str, t0: float) -> dict:
    return {"status": statut, "resultats": {}, "kpi": [], "graphiques": {},
            "meta": {"temps_resolution_s": round(time.time() - t0, 3), "objectif": None, "message": message}}


# =========================================================================== sauvegarde
def sauvegarder_sorties(resultat: dict, racine: str | Path | None = None, scenario: str = "base") -> Path:
    """Écrit outputs/<scenario>/module_4/*.csv (+ kpi.json). Seul M4 écrit dans ce dossier."""
    racine = Path(racine) if racine else RACINE_PROJET
    dossier = racine / "outputs" / scenario / NOM_MODULE
    dossier.mkdir(parents=True, exist_ok=True)
    for nom, df in resultat["resultats"].items():
        df.to_csv(dossier / f"{nom}.csv", index=False, encoding="utf-8")
    with open(dossier / "kpi.json", "w", encoding="utf-8") as f:
        json.dump({"status": resultat["status"], "kpi": resultat["kpi"],
                   "meta": {k: v for k, v in resultat["meta"].items() if k != "parametres"}},
                  f, ensure_ascii=False, indent=2, default=str)
    return dossier


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Lance le module M4 (achats) et écrit ses sorties.")
    ap.add_argument("--scenario", default="base")
    ap.add_argument("--params", default="{}", help="paramètres JSON, ex. '{\"budget\": 0.9}'")
    args = ap.parse_args()
    res = run(charger_entrees(scenario=args.scenario), json.loads(args.params))
    print("Statut :", res["status"], "| temps :", res["meta"]["temps_resolution_s"], "s")
    for k in res["kpi"]:
        print(f"  {k['nom']:<24} {k['valeur']} {k['unite']}")
    for a in res["meta"].get("avertissements", []):
        print("  ! ", a)
    if res["resultats"]:
        print("Sorties :", sauvegarder_sorties(res, scenario=args.scenario))
    else:
        print(res["meta"].get("message"), res["meta"].get("diagnostic", ""))
