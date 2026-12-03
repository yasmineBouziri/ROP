"""M4 — Achats et choix des fournisseurs (programmation linéaire mixte, PLM).

Question métier : chez quel fournisseur acheter chaque produit, chaque mois, et en quelle quantité, pour couvrir
la demande (moins les dons) au moindre coût, en profitant des remises par palier et sans dépasser le budget ?

Modèle (volontairement simple) :
    variables   q[f,p,k,t] >= 0 : kg du produit p achetés chez f au palier de prix k, le mois t
                y[f,p,k,t] in {0,1} : 1 si on utilise le palier k (offres avec remise)
    objectif    min somme des prix x quantités
    C1          achats + dons >= demande                       (couvrir les besoins)
    C2          quantité achetée chez f <= capacité de f        (borne des variables)
    C3          palier : seuil_k * y <= q_k <= seuil_k+1 * y, et un seul palier par produit
    C4          dépense du mois <= budget du mois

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
        "colonnes": ["produit_id", "nom", "famille"],
        "description": "Référentiel commun : famille (alimentaire ou non) des produits.",
    },
    "fournisseurs": {
        "source": "data/module_4/fournisseurs.csv",
        "colonnes": ["fournisseur_id", "nom"],
        "description": "Liste des fournisseurs.",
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
    "fournisseurs_exclus": [],      # ex. ["F01"] : fournisseur indisponible
    "familles_non_alimentaires": ["non_alim"],   # famille de produits.csv (fichier maître)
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
            df = pd.read_csv(chemin, encoding="utf-8")
            sources[nom] = str(chemin.relative_to(racine)) if chemin.is_relative_to(racine) else str(chemin)
        manquantes = [c for c in spec["colonnes"] if c not in df.columns]
        if manquantes:
            raise ValueError(f"[M4] entrée '{nom}' : colonnes manquantes {manquantes}")
        entrees[nom] = df[spec["colonnes"]].copy()
    entrees["_sources"] = sources
    return entrees


# =========================================================================== scénarios
def demande_fictive(entrees: dict) -> bool:
    """Vrai si la demande vient du fichier factice (M2 n'a pas encore produit demande.csv pour ce scénario)."""
    return "factice" in str(entrees.get("_sources", {}).get("demande", ""))


def params_scenario(scenario: dict, demande_est_fictive: bool = True) -> dict:
    """Paramètres de run() tirés d'un scénario JSON au format commun
    {"coefficients": {...}, "modules": {"module_4": {...}}}.
    M4 lit prix_denrees et budget. Le coefficient demande est appliqué par M2 ; M4 ne l'applique que
    s'il travaille sur la demande factice, pour ne pas le compter deux fois."""
    coefficients = scenario.get("coefficients", {})
    params = {"prix_denrees": coefficients.get("prix_denrees", 1.0), "budget": coefficients.get("budget", 1.0)}
    if demande_est_fictive:
        params["coef_demande"] = coefficients.get("demande", 1.0)
    params.update(scenario.get("modules", {}).get(NOM_MODULE, {}))
    return params


# =========================================================================== préparation
def _preparer(entrees: dict, p: dict) -> dict:
    prod = entrees["produits"].set_index("produit_id")
    four = entrees["fournisseurs"].set_index("fournisseur_id")
    F = [f for f in four.index if f not in set(p["fournisseurs_exclus"])]

    dem = entrees["demande"].copy()
    dem["quantite_kg"] *= float(p["coef_demande"])
    T = sorted(int(t) for t in dem["periode"].unique())
    D = dem.groupby(["produit_id", "periode"])["quantite_kg"].sum().to_dict()
    P = sorted(dem["produit_id"].unique())
    avert = [f"produit {x} absent de produits.csv" for x in P if x not in prod.index]

    dons = (entrees["dons"].groupby(["produit_id", "periode"])["quantite_kg"].sum() * float(p["coef_dons"])).to_dict()
    besoin = {(x, t): max(0.0, D.get((x, t), 0.0) - dons.get((x, t), 0.0)) for x in P for t in T}   # demande - dons

    def alimentaire(x):
        return x not in prod.index or prod.at[x, "famille"] not in p["familles_non_alimentaires"]

    cap = entrees["capacites"].set_index(["fournisseur_id", "produit_id"])["capacite_kg_mois"].to_dict()
    coef_alim = float(p["prix_denrees"]) * float(p["coef_prix"])
    coef_autre = float(p["coef_prix"])
    paliers = {}   # (f, x) -> liste triée de (k, qmin, prix)
    for (f, x), g in entrees["prix"].groupby(["fournisseur_id", "produit_id"]):
        if f in F and x in P:
            coef = coef_alim if alimentaire(x) else coef_autre
            g = g.sort_values("qmin")
            paliers[f, x] = [(int(r.palier), float(r.qmin), float(r.prix_unitaire) * coef) for r in g.itertuples()]

    for x in P:
        if not any((f, x) in paliers for f in F) and any(besoin[x, t] > 0 for t in T):
            avert.append(f"aucun fournisseur pour {x}")
    menus = entrees.get("menus")
    if menus is not None:
        for x in sorted(set(menus["produit_id"])):
            if not any((f, x) in paliers for f in F):
                avert.append(f"denrée du menu {x} sans fournisseur")

    bud = entrees["budget"].set_index("periode")["budget_dt"].to_dict()
    coef_b = float(p["budget"]) * float(p["coef_budget"])
    B = {t: float(bud.get(t, 0.0)) * coef_b for t in T}

    return dict(F=F, P=P, T=T, four=four, prod=prod, D=D, dons=dons, besoin=besoin, cap=cap,
                paliers=paliers, B=B, dem=dem, avert=avert)


# =========================================================================== modèle
def construire_modele(dt: dict, p: dict):
    P, T = dt["P"], dt["T"]
    m = gp.Model("M4_achats")
    m.Params.OutputFlag = 1 if p["verbose"] else 0
    m.Params.TimeLimit = float(p["time_limit"])
    m.Params.MIPGap = float(p["mip_gap"])

    q, y = {}, {}
    for (f, x), pal in dt["paliers"].items():
        capa = float(dt["cap"].get((f, x), INF))                  # (C2) capacité du fournisseur
        if capa == INF:                                             # pas de capacité connue : borne large
            capa = 10 * max(dt["besoin"][x, t] for t in T)
        for t in T:
            if dt["besoin"][x, t] <= 0:
                continue
            if len(pal) == 1:                                       # offre sans remise : une seule variable
                k = pal[0][0]
                q[f, x, k, t] = m.addVar(ub=capa, name=f"q[{f},{x},{k},{t}]")
                continue
            ys = []
            for i, (k, qmin, _) in enumerate(pal):                  # (C3) remise par palier
                qmax = min(pal[i + 1][1], capa) if i + 1 < len(pal) else capa
                if qmin > qmax:
                    continue                                        # palier inaccessible (capacité trop faible)
                q[f, x, k, t] = m.addVar(ub=qmax, name=f"q[{f},{x},{k},{t}]")
                y[f, x, k, t] = m.addVar(vtype=GRB.BINARY, name=f"y[{f},{x},{k},{t}]")
                m.addConstr(q[f, x, k, t] >= qmin * y[f, x, k, t], name=f"palier_min[{f},{x},{k},{t}]")
                m.addConstr(q[f, x, k, t] <= qmax * y[f, x, k, t], name=f"palier_max[{f},{x},{k},{t}]")
                ys.append(y[f, x, k, t])
            m.addConstr(gp.quicksum(ys) <= 1, name=f"un_palier[{f},{x},{t}]")

    prix = {(f, x, k): c for (f, x), pal in dt["paliers"].items() for (k, _, c) in pal}

    for x in P:                                                     # (C1) achats + dons >= demande
        for t in T:
            if dt["besoin"][x, t] > 0:
                m.addConstr(gp.quicksum(v for (f, xx, k, tt), v in q.items() if xx == x and tt == t)
                            >= dt["besoin"][x, t], name=f"demande[{x},{t}]")

    depense = {t: gp.quicksum(prix[f, x, k] * v for (f, x, k, tt), v in q.items() if tt == t) for t in T}
    for t in T:                                                     # (C4) budget du mois
        m.addConstr(depense[t] <= dt["B"][t], name=f"budget[{t}]")

    m.setObjective(gp.quicksum(depense.values()), GRB.MINIMIZE)    # (O) coût total des achats
    return m, q, y, prix, depense


# =========================================================================== solution de base
def solution_base(dt: dict) -> pd.DataFrame:
    """« Toujours le moins cher » : chaque produit chez le fournisseur au plus petit prix catalogue (palier 1),
    jusqu'à sa capacité puis chez le suivant, sans viser les paliers de remise ni regarder le budget.
    Le coût réel est ensuite recalculé avec le palier effectivement atteint."""
    lignes = []
    for t in dt["T"]:
        for x in dt["P"]:
            reste = dt["besoin"][x, t]
            for _, f in sorted((pal[0][2], f) for (f, xx), pal in dt["paliers"].items() if xx == x):
                if reste <= 1e-9:
                    break
                qte = min(reste, float(dt["cap"].get((f, x), INF)))
                if qte > 0:
                    lignes.append({"fournisseur_id": f, "produit_id": x, "periode": t, "quantite_kg": qte})
                    reste -= qte
    base = pd.DataFrame(lignes, columns=["fournisseur_id", "produit_id", "periode", "quantite_kg"])
    base["prix_unitaire_dt"] = [[c for (_, qmin, c) in dt["paliers"][r.fournisseur_id, r.produit_id]
                                 if r.quantite_kg >= qmin - 1e-9][-1] for r in base.itertuples()]
    base["cout_dt"] = base["quantite_kg"] * base["prix_unitaire_dt"]
    return base


# =========================================================================== run
def run(entrees: dict, params: dict | None = None) -> dict:
    p = {**PARAMS_DEFAUT, **(params or {})}
    t0 = time.time()
    try:
        dt = _preparer(entrees, p)
        m, q, y, prix, depense = construire_modele(dt, p)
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

    P, T, four = dt["P"], dt["T"], dt["four"]
    noms_f = four["nom"].to_dict()

    # ---------------------------------------------------------------- achats agrégés
    lig = [{"fournisseur_id": f, "produit_id": x, "periode": t, "palier": k, "quantite_kg": v.X,
            "prix_unitaire_dt": prix[f, x, k], "cout_dt": v.X * prix[f, x, k]}
           for (f, x, k, t), v in q.items() if v.X > 1e-6]
    ach = pd.DataFrame(lig, columns=["fournisseur_id", "produit_id", "periode", "palier", "quantite_kg",
                                     "prix_unitaire_dt", "cout_dt"])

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
                                                  "cout_dt"]].sort_values(
        ["periode", "fournisseur_id", "produit_id", "site_id"]).reset_index(drop=True)
    if (dem["site_id"] == "NON_AFFECTE").any():
        dt["avert"].append("villages sans site dans affectation.csv : achats marqués NON_AFFECTE")

    # ---------------------------------------------------------------- commandes, couverture, budget
    commandes = (ach.groupby(["fournisseur_id", "periode"])
                 .agg(nb_produits=("produit_id", "nunique"), quantite_kg=("quantite_kg", "sum"), cout_dt=("cout_dt", "sum"))
                 .round(2).reset_index())
    commandes.insert(1, "nom", commandes["fournisseur_id"].map(noms_f))

    base = solution_base(dt)
    cov = []
    for x in P:
        for t in T:
            a = float(ach[(ach.produit_id == x) & (ach.periode == t)]["quantite_kg"].sum())
            d, g = dt["D"].get((x, t), 0.0), dt["dons"].get((x, t), 0.0)
            cov.append({"produit_id": x, "periode": t, "demande_kg": round(d, 2), "dons_kg": round(g, 2),
                        "achats_kg": round(a, 2), "surplus_kg": round(max(0.0, a + g - d), 2)})
    couverture = pd.DataFrame(cov)

    budget_suivi = pd.DataFrame([{"periode": t, "budget_dt": round(dt["B"][t], 2),
                                  "depense_dt": round(depense[t].getValue(), 2),
                                  "depense_base_dt": round(float(base[base.periode == t]["cout_dt"].sum()), 2)}
                                 for t in T])

    # ---------------------------------------------------------------- KPI
    cout_opt = float(budget_suivi["depense_dt"].sum())
    cout_base = float(budget_suivi["depense_base_dt"].sum())
    remise = sum(v.X * (dt["paliers"][f, x][0][2] - prix[f, x, k]) for (f, x, k, t), v in q.items() if v.X > 1e-6)
    demande_tot = sum(dt["D"].values())
    budget_tot = sum(dt["B"].values())
    mois_base_hors_budget = int((budget_suivi["depense_base_dt"] > budget_suivi["budget_dt"] + 0.5).sum())
    kpi = [
        {"nom": "cout_total_achats", "valeur": round(cout_opt, 2), "unite": "DT", "description": "Coût des achats sur l'horizon"},
        {"nom": "cout_base", "valeur": round(cout_base, 2), "unite": "DT",
         "description": "Coût de la solution de base « toujours le moins cher »"},
        {"nom": "economie_vs_base", "valeur": round(100 * (cout_base - cout_opt) / cout_base, 1) if cout_base else 0.0,
         "unite": "%", "description": "Économie par rapport à la solution de base"},
        {"nom": "remises_obtenues", "valeur": round(remise, 2), "unite": "DT",
         "description": "Économie due aux paliers de prix atteints"},
        {"nom": "budget_utilise", "valeur": round(100 * cout_opt / budget_tot, 1) if budget_tot else 0.0, "unite": "%",
         "description": "Dépense / budget de l'horizon"},
        {"nom": "mois_base_hors_budget", "valeur": mois_base_hors_budget, "unite": "mois",
         "description": "Mois où la solution de base dépasserait le budget"},
        {"nom": "nb_fournisseurs_actifs", "valeur": int(ach["fournisseur_id"].nunique()), "unite": "fournisseurs",
         "description": "Fournisseurs utilisés au moins une fois"},
        {"nom": "part_dons", "valeur": round(100 * sum(dt["dons"].values()) / demande_tot, 2) if demande_tot else 0.0,
         "unite": "%", "description": "Part de la demande couverte par les dons"},
    ]

    rep = ach.groupby("fournisseur_id", as_index=False)["cout_dt"].sum()
    rep["nom"] = rep["fournisseur_id"].map(noms_f)
    graphiques = {
        "depense_mensuelle": {"type": "bar_empile", "description": "Dépense mensuelle par fournisseur (DT)",
                              "data": ach.groupby(["periode", "fournisseur_id"], as_index=False)["cout_dt"].sum()},
        "budget_vs_depense": {"type": "line", "description": "Budget, dépense optimisée et solution de base par mois",
                              "data": budget_suivi},
        "repartition_fournisseurs": {"type": "pie", "description": "Part de chaque fournisseur dans les achats", "data": rep},
        "couverture": {"type": "bar", "description": "Demande, dons et achats par produit (horizon)",
                       "data": couverture.groupby("produit_id", as_index=False)[["demande_kg", "dons_kg", "achats_kg"]].sum()},
    }

    return {
        "status": statut,
        "resultats": {"achats": achats, "commandes": commandes, "couverture": couverture,
                      "budget_suivi": budget_suivi, "achats_base": base},
        "kpi": kpi,
        "graphiques": graphiques,
        "meta": {"temps_resolution_s": round(time.time() - t0, 3), "objectif": round(m.ObjVal, 2),
                 "gap": round(m.MIPGap, 6), "type_modele": "PLM",
                 "nb_variables": m.NumVars, "nb_binaires": m.NumBinVars, "nb_contraintes": m.NumConstrs,
                 "avertissements": dt["avert"], "sources": entrees.get("_sources", {}),
                 "parametres": {k: v for k, v in p.items() if k != "verbose"}},
    }


def _echec(statut: str, message: str, t0: float) -> dict:
    return {"status": statut, "resultats": {}, "kpi": [], "graphiques": {},
            "meta": {"temps_resolution_s": round(time.time() - t0, 3), "objectif": None, "message": message}}


# =========================================================================== sauvegarde
def sauvegarder_sorties(resultat: dict, racine: str | Path | None = None, scenario: str = "base") -> Path:
    """Écrit la sortie du contrat : outputs/<scenario>/module_4/achats.csv. Seul M4 écrit dans ce dossier."""
    racine = Path(racine) if racine else RACINE_PROJET
    dossier = racine / "outputs" / scenario / NOM_MODULE
    dossier.mkdir(parents=True, exist_ok=True)
    resultat["resultats"]["achats"].to_csv(dossier / "achats.csv", index=False, encoding="utf-8")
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
