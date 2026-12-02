"""M3 — Menus et mélange nutritionnel (programmation linéaire, PL).

Question métier : quelles quantités de chaque denrée servir chaque jour à un enfant de chaque tranche d'âge
pour respecter les normes nutritionnelles au moindre coût, mois par mois (prix saisonniers) ?

Interface commune (cadrage) :
    ENTREES                      fichiers et colonnes lus par le module
    run(entrees, params) -> dict {status, resultats, kpi, graphiques, meta}
Le module ne contient aucun code d'interface (Streamlit) et ne lit que les colonnes déclarées.

Sortie du contrat : menus.csv (tranche_age, produit_id, kg_par_enfant_jour), lue par M2 et M4.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

NOM_MODULE = "module_3"
TOL = 1e-3   # tolérance relative pour juger le respect d'une norme (arrondis)
RACINE_PROJET = Path(__file__).resolve().parents[1]

# nutriment -> colonne de denrees.csv (valeurs pour 100 g)
NUTRIMENTS = {
    "kcal": "kcal_100g", "prot": "prot_100g", "lip": "lip_100g", "fibres": "fibres_100g",
    "ca": "ca_100g", "fe": "fe_100g", "vitc": "vitc_100g",
}

ENTREES = {
    "produits": {
        "source": "data/master/produits.csv",
        "colonnes": ["produit_id", "nom"],
        "description": "Référentiel commun : seules les denrées présentes ici sont utilisées.",
    },
    "denrees": {
        "source": "data/module_3/denrees.csv",
        "colonnes": ["produit_id", "groupe", "prix_kg"] + list(NUTRIMENTS.values()),
        "description": "Composition nutritionnelle pour 100 g et prix de référence (DT/kg).",
    },
    "normes": {
        "source": "data/module_3/normes.csv",
        "colonnes": ["tranche_age", "nutriment", "min", "max"],
        "description": "Apports journaliers min/max par tranche d'âge (max vide = pas de borne).",
    },
    "limites_denrees": {
        "source": "data/module_3/limites_denrees.csv",
        "colonnes": ["tranche_age", "produit_id", "min_kg_jour", "max_kg_jour"],
        "description": "Portions min/max par denrée (acceptabilité, variété).",
    },
    "regles_groupes": {
        "source": "data/module_3/regles_groupes.csv",
        "colonnes": ["tranche_age", "groupe", "min_kg_jour", "max_kg_jour"],
        "description": "Quantités min/max par groupe d'aliments (recommandations OMS/FAO).",
    },
    "saisonnalite": {
        "source": "data/module_3/saisonnalite.csv",
        "colonnes": ["produit_id", "periode", "coef_prix", "disponible"],
        "description": "Coefficient de prix et disponibilité de chaque denrée par mois.",
    },
    "menu_actuel": {
        "source": "data/module_3/menu_actuel.csv",
        "colonnes": ["tranche_age", "produit_id", "kg_par_enfant_jour"],
        "description": "Menu actuel (solution de base de comparaison).",
    },
}

PARAMS_DEFAUT = {
    "time_limit": 60,              # secondes
    "mip_gap": 0.0,                # sans effet (modèle continu), accepté pour l'uniformité
    "prix_denrees": 1.0,           # coefficient global de scénario (JSON commun)
    "coef_prix_denrees": 1.0,      # coefficient propre au module (curseur IHM)
    "coef_prix_produits": {},      # ex. {"P13": 1.4, "P14": 1.4} : hausse ciblée (sécheresse)
    "coef_normes": {},             # ex. {"prot": 1.10} : minimum de protéines +10 %
    "denrees_exclues": [],         # ex. ["P11"] : rupture / indisponibilité
    "budget_jour_enfant_dt": None, # float ou {tranche: DT} : coût max par enfant et par jour
    "periodes": None,              # liste de périodes, None = toutes celles de saisonnalite.csv
    "jours_par_an": 365,
    "verbose": False,
}


# =========================================================================== chargement
def charger_entrees(racine: str | Path | None = None, scenario: str = "base",
                    remplacements: dict | None = None) -> dict:
    """Lit les fichiers déclarés dans ENTREES et ne garde que les colonnes déclarées.

    remplacements : {nom_entree: DataFrame ou chemin} pour utiliser un fichier importé à la place du défaut.
    """
    racine = Path(racine) if racine else RACINE_PROJET
    remplacements = remplacements or {}
    entrees = {}
    for nom, spec in ENTREES.items():
        src = remplacements.get(nom)
        if isinstance(src, pd.DataFrame):
            df = src.copy()
        else:
            chemin = Path(src) if src else racine / spec["source"].format(scenario=scenario)
            if not chemin.exists():
                raise FileNotFoundError(f"[M3] entrée '{nom}' introuvable : {chemin}")
            df = pd.read_csv(chemin, encoding="utf-8")
        manquantes = [c for c in spec["colonnes"] if c not in df.columns]
        if manquantes:
            raise ValueError(f"[M3] entrée '{nom}' : colonnes manquantes {manquantes}")
        entrees[nom] = df[spec["colonnes"]].copy()
    return entrees


# =========================================================================== outils
def _borne(v):
    """Valeur numérique ou None si vide."""
    return None if v is None or pd.isna(v) else float(v)


def _apports(menu: dict, compo: dict) -> dict:
    """Apports journaliers d'un menu {denree: kg} -> {nutriment: valeur}. compo[d][n] est pour 100 g."""
    return {n: sum(10.0 * compo[d][n] * q for d, q in menu.items() if d in compo) for n in NUTRIMENTS}


def _preparer(entrees: dict, p: dict) -> dict:
    produits_ok = set(entrees["produits"]["produit_id"])
    den = entrees["denrees"][entrees["denrees"]["produit_id"].isin(produits_ok)].copy()
    if den.empty:
        raise ValueError("[M3] aucune denrée de denrees.csv n'existe dans produits.csv")
    den = den.set_index("produit_id")
    D = list(den.index)
    noms = entrees["produits"].set_index("produit_id")["nom"].to_dict()

    normes = entrees["normes"]
    A = list(dict.fromkeys(normes["tranche_age"]))
    sais = entrees["saisonnalite"]
    T = sorted(int(t) for t in sais["periode"].unique()) if p["periodes"] is None else [int(t) for t in p["periodes"]]

    coef_global = float(p["prix_denrees"]) * float(p["coef_prix_denrees"])
    s_idx = sais.set_index(["produit_id", "periode"])
    prix, dispo = {}, {}
    for d in D:
        for t in T:
            cs, ok = 1.0, 1
            if (d, t) in s_idx.index:
                row = s_idx.loc[(d, t)]
                cs, ok = float(row["coef_prix"]), int(row["disponible"])
            prix[d, t] = float(den.at[d, "prix_kg"]) * cs * coef_global * float((p["coef_prix_produits"] or {}).get(d, 1.0))
            dispo[d, t] = ok and d not in set(p["denrees_exclues"])

    compo = {d: {n: float(den.at[d, col]) for n, col in NUTRIMENTS.items()} for d in D}
    coef_n = p["coef_normes"] or {}
    nmin, nmax = {}, {}
    for _, r in normes.iterrows():
        if r["nutriment"] not in NUTRIMENTS:
            continue
        mi, ma = _borne(r["min"]), _borne(r["max"])
        if mi is not None:
            mi *= float(coef_n.get(r["nutriment"], 1.0))
        nmin[r["tranche_age"], r["nutriment"]] = mi
        nmax[r["tranche_age"], r["nutriment"]] = ma

    lim = entrees["limites_denrees"].set_index(["tranche_age", "produit_id"])
    lb, ub = {}, {}
    for a in A:
        for d in D:
            lo, hi = 0.0, None
            if (a, d) in lim.index:
                lo = _borne(lim.at[(a, d), "min_kg_jour"]) or 0.0
                hi = _borne(lim.at[(a, d), "max_kg_jour"])
            lb[a, d], ub[a, d] = lo, hi

    groupes = den["groupe"].to_dict()
    regles = entrees["regles_groupes"]

    budget = p["budget_jour_enfant_dt"]
    if budget is not None and not isinstance(budget, dict):
        budget = {a: float(budget) for a in A}

    base = entrees["menu_actuel"]
    menu_base = {a: base[base["tranche_age"] == a].set_index("produit_id")["kg_par_enfant_jour"].to_dict() for a in A}

    return dict(D=D, A=A, T=T, den=den, noms=noms, prix=prix, dispo=dispo, compo=compo, nmin=nmin, nmax=nmax,
                lb=lb, ub=ub, groupes=groupes, regles=regles, budget=budget, menu_base=menu_base)


# =========================================================================== modèle
def construire_modele(dt: dict, p: dict):
    D, A, T = dt["D"], dt["A"], dt["T"]
    m = gp.Model("M3_menus")
    m.Params.OutputFlag = 1 if p["verbose"] else 0
    m.Params.TimeLimit = float(p["time_limit"])

    # (V) x[a,d,t] : kg de la denrée d par enfant de la tranche a et par jour, au mois t (continue >= 0)
    x = {}
    for a in A:
        for d in D:
            for t in T:
                if dt["dispo"][d, t]:
                    lo = dt["lb"][a, d]
                    hi = dt["ub"][a, d] if dt["ub"][a, d] is not None else GRB.INFINITY
                else:                                    # (C5) denrée indisponible ou exclue : x = 0
                    lo, hi = 0.0, 0.0
                x[a, d, t] = m.addVar(lb=lo, ub=hi, name=f"x[{a},{d},{t}]")   # (C4) portions min/max

    # (O) minimiser le coût total des menus (somme sur tranches et mois du coût par enfant et par jour)
    m.setObjective(gp.quicksum(dt["prix"][d, t] * x[a, d, t] for a in A for d in D for t in T), GRB.MINIMIZE)

    c_min, c_max = {}, {}
    for a in A:
        for t in T:
            for n in NUTRIMENTS:
                expr = gp.quicksum(10.0 * dt["compo"][d][n] * x[a, d, t] for d in D)
                mi, ma = dt["nmin"].get((a, n)), dt["nmax"].get((a, n))
                if mi is not None:                       # (C1) apport minimal
                    c_min[a, n, t] = m.addConstr(expr >= mi, name=f"min_{n}[{a},{t}]")
                if ma is not None:                       # (C2) apport maximal
                    c_max[a, n, t] = m.addConstr(expr <= ma, name=f"max_{n}[{a},{t}]")
            for _, r in dt["regles"][dt["regles"]["tranche_age"] == a].iterrows():
                g = r["groupe"]
                expr = gp.quicksum(x[a, d, t] for d in D if dt["groupes"][d] == g)
                mi, ma = _borne(r["min_kg_jour"]), _borne(r["max_kg_jour"])
                if mi is not None:                       # (C3) équilibre par groupe d'aliments
                    m.addConstr(expr >= mi, name=f"gmin_{g}[{a},{t}]")
                if ma is not None:
                    m.addConstr(expr <= ma, name=f"gmax_{g}[{a},{t}]")
            if dt["budget"] and a in dt["budget"]:        # (C6) budget par enfant et par jour (optionnel)
                m.addConstr(gp.quicksum(dt["prix"][d, t] * x[a, d, t] for d in D) <= dt["budget"][a],
                            name=f"budget[{a},{t}]")
    return m, x, c_min, c_max


# =========================================================================== solution de base
def evaluer_menu(dt: dict, menus: dict) -> pd.DataFrame:
    """Évalue un menu {tranche: {denree: kg}} : coût moyen, apports, nombre de normes non respectées."""
    lignes = []
    for a in dt["A"]:
        menu = menus.get(a, {})
        app = _apports(menu, dt["compo"])
        cout = sum(sum(dt["prix"][d, t] * q for d, q in menu.items() if (d, t) in dt["prix"]) for t in dt["T"]) / len(dt["T"])
        viol = 0
        for n in NUTRIMENTS:
            mi, ma = dt["nmin"].get((a, n)), dt["nmax"].get((a, n))
            if (mi is not None and app[n] < mi * (1 - TOL)) or (ma is not None and app[n] > ma * (1 + TOL)):
                viol += 1
        lignes.append({"tranche_age": a, "cout_dt_jour": cout, "normes_non_respectees": viol, **app})
    return pd.DataFrame(lignes)


# =========================================================================== run
def run(entrees: dict, params: dict | None = None) -> dict:
    p = {**PARAMS_DEFAUT, **(params or {})}
    t0 = time.time()
    try:
        dt = _preparer(entrees, p)
        m, x, c_min, c_max = construire_modele(dt, p)
        m.optimize()
    except gp.GurobiError as e:
        return _echec("ERREUR", f"Gurobi : {e}", t0)
    except (ValueError, KeyError) as e:
        return _echec("ERREUR", str(e), t0)

    D, A, T = dt["D"], dt["A"], dt["T"]
    statuts = {GRB.OPTIMAL: "OPTIMAL", GRB.INFEASIBLE: "INFEASIBLE", GRB.INF_OR_UNBD: "INFEASIBLE",
               GRB.TIME_LIMIT: "TIME_LIMIT", GRB.UNBOUNDED: "UNBOUNDED"}
    statut = statuts.get(m.Status, f"GUROBI_{m.Status}")

    if statut == "INFEASIBLE" or (statut == "TIME_LIMIT" and m.SolCount == 0):
        diag = []
        try:
            m.computeIIS()
            diag = [c.ConstrName for c in m.getConstrs() if c.IISConstr][:15]
            diag += [f"borne {v.VarName}" for v in m.getVars() if v.IISLB or v.IISUB][:10]
        except gp.GurobiError:
            pass
        res = _echec(statut, "Aucun menu ne respecte toutes les contraintes (voir 'diagnostic').", t0)
        res["meta"]["diagnostic"] = diag
        return res

    # ---------------------------------------------------------------- résultats
    rows = []
    for a in A:
        for t in T:
            for d in D:
                q = x[a, d, t].X
                if q > 1e-6:
                    rows.append({"tranche_age": a, "produit_id": d, "periode": t,
                                 "kg_par_enfant_jour": round(q, 6), "cout_dt_jour": round(q * dt["prix"][d, t], 6)})
    menus_periode = pd.DataFrame(rows, columns=["tranche_age", "produit_id", "periode", "kg_par_enfant_jour", "cout_dt_jour"])

    # menu annuel moyen (contrat) : la moyenne de menus réalisables reste réalisable (contraintes linéaires)
    moy = (menus_periode.groupby(["tranche_age", "produit_id"])["kg_par_enfant_jour"].sum() / len(T)).reset_index()
    moy["kg_par_enfant_jour"] = moy["kg_par_enfant_jour"].round(6)
    menus = moy[moy["kg_par_enfant_jour"] > 0][["tranche_age", "produit_id", "kg_par_enfant_jour"]]

    menus_opt = {a: menus[menus["tranche_age"] == a].set_index("produit_id")["kg_par_enfant_jour"].to_dict() for a in A}
    cout_opt = {a: sum(menus_periode[(menus_periode.tranche_age == a)]["cout_dt_jour"]) / len(T) for a in A}
    ev_base = evaluer_menu(dt, dt["menu_base"])
    ev_opt = evaluer_menu(dt, menus_opt)
    ev_opt["cout_dt_jour"] = ev_opt["tranche_age"].map(cout_opt)

    apports = []
    for _, r in ev_opt.iterrows():
        a = r["tranche_age"]
        for n in NUTRIMENTS:
            mi, ma = dt["nmin"].get((a, n)), dt["nmax"].get((a, n))
            base_val = float(ev_base.loc[ev_base.tranche_age == a, n].iloc[0])
            apports.append({"tranche_age": a, "nutriment": n, "apport": round(r[n], 2),
                            "apport_base": round(base_val, 2), "min": mi, "max": ma,
                            "couverture_pct": round(100 * r[n] / mi, 1) if mi else None,
                            "couverture_base_pct": round(100 * base_val / mi, 1) if mi else None})
    apports = pd.DataFrame(apports)

    couts = []
    for a in A:
        base_menu = dt["menu_base"][a]
        for t in T:
            c_opt = float(menus_periode[(menus_periode.tranche_age == a) & (menus_periode.periode == t)]["cout_dt_jour"].sum())
            c_base = sum(dt["prix"][d, t] * q for d, q in base_menu.items() if (d, t) in dt["prix"])
            couts.append({"tranche_age": a, "periode": t, "cout_opt_dt_jour": round(c_opt, 4), "cout_base_dt_jour": round(c_base, 4)})
    couts = pd.DataFrame(couts)

    # prix marginaux (variables duales) des apports minimaux, moyennés sur les mois
    pm = []
    for a in A:
        for n in NUTRIMENTS:
            vals = [c_min[a, n, t].Pi for t in T if (a, n, t) in c_min]
            if vals:
                pm.append({"tranche_age": a, "nutriment": n, "prix_marginal_dt": round(sum(vals) / len(vals), 6),
                           "mois_contrainte_active": sum(1 for v in vals if v > 1e-9)})
    prix_marg = pd.DataFrame(pm)

    # ---------------------------------------------------------------- KPI
    c_opt_moy = float(ev_opt["cout_dt_jour"].mean())
    c_base_moy = float(ev_base["cout_dt_jour"].mean())
    nb_normes = int(sum(1 for a in A for n in NUTRIMENTS if dt["nmin"].get((a, n)) is not None or dt["nmax"].get((a, n)) is not None))
    kpi = [
        {"nom": "cout_moyen_enfant_jour", "valeur": round(c_opt_moy, 3), "unite": "DT",
         "description": "Coût moyen d'une journée de repas par enfant (moyenne des tranches et des mois)"},
        {"nom": "cout_base_enfant_jour", "valeur": round(c_base_moy, 3), "unite": "DT",
         "description": "Coût du menu actuel (solution de base) aux mêmes prix"},
        {"nom": "economie_vs_base", "valeur": round(100 * (c_base_moy - c_opt_moy) / c_base_moy, 1), "unite": "%",
         "description": "Baisse du coût par rapport au menu actuel"},
        {"nom": "cout_annuel_par_enfant", "valeur": round(c_opt_moy * p["jours_par_an"], 0), "unite": "DT",
         "description": "Coût alimentaire annuel d'un enfant"},
        {"nom": "normes_respectees", "valeur": nb_normes - int(ev_opt["normes_non_respectees"].sum()), "unite": f"/ {nb_normes}",
         "description": "Normes nutritionnelles respectées par le menu optimisé"},
        {"nom": "normes_non_respectees_base", "valeur": int(ev_base["normes_non_respectees"].sum()), "unite": f"/ {nb_normes}",
         "description": "Normes non respectées par le menu actuel"},
        {"nom": "nb_denrees_utilisees", "valeur": int(menus["produit_id"].nunique()), "unite": "denrées",
         "description": "Nombre de denrées différentes dans les menus"},
    ]
    for _, r in ev_opt.iterrows():
        kpi.append({"nom": f"cout_jour_{r['tranche_age']}", "valeur": round(float(r["cout_dt_jour"]), 3), "unite": "DT",
                    "description": f"Coût par enfant et par jour, tranche {r['tranche_age']} ans"})

    # ---------------------------------------------------------------- graphiques (données seulement)
    comp = menus.merge(pd.DataFrame({"produit_id": D, "groupe": [dt["groupes"][d] for d in D],
                                     "nom": [dt["noms"].get(d, d) for d in D]}), on="produit_id")
    graphiques = {
        "cout_par_tranche": {"type": "bar", "description": "Coût par enfant et par jour : menu optimisé vs menu actuel",
                             "data": pd.concat([ev_opt.assign(menu="optimisé")[["tranche_age", "menu", "cout_dt_jour"]],
                                                ev_base.assign(menu="actuel")[["tranche_age", "menu", "cout_dt_jour"]]])},
        "composition_menu": {"type": "bar_empile", "description": "Composition du menu moyen (kg/enfant/jour) par groupe",
                             "data": comp.groupby(["tranche_age", "groupe"], as_index=False)["kg_par_enfant_jour"].sum()},
        "couverture_nutriments": {"type": "bar", "description": "Apport en % du minimum recommandé (100 % = norme)",
                                  "data": apports[["tranche_age", "nutriment", "couverture_pct", "couverture_base_pct"]]},
        "cout_mensuel": {"type": "line", "description": "Coût par enfant et par jour selon le mois (prix saisonniers)",
                         "data": couts},
        "prix_marginaux": {"type": "bar", "description": "Coût d'une unité de nutriment en plus (variable duale)",
                           "data": prix_marg},
    }

    return {
        "status": statut,
        "resultats": {"menus": menus.reset_index(drop=True), "menus_par_periode": menus_periode,
                      "apports": apports, "couts_menus": couts, "prix_marginaux": prix_marg},
        "kpi": kpi,
        "graphiques": graphiques,
        "meta": {"temps_resolution_s": round(time.time() - t0, 3), "objectif": round(m.ObjVal, 4),
                 "nb_variables": m.NumVars, "nb_contraintes": m.NumConstrs, "type_modele": "PL",
                 "periodes": T, "tranches": A, "parametres": {k: v for k, v in p.items() if k != "verbose"}},
    }


def _echec(statut: str, message: str, t0: float) -> dict:
    return {"status": statut, "resultats": {}, "kpi": [], "graphiques": {},
            "meta": {"temps_resolution_s": round(time.time() - t0, 3), "objectif": None, "message": message}}


# =========================================================================== sauvegarde
def sauvegarder_sorties(resultat: dict, racine: str | Path | None = None, scenario: str = "base") -> Path:
    """Écrit outputs/<scenario>/module_3/*.csv (+ kpi.json). Seul M3 écrit dans ce dossier."""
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
    ap = argparse.ArgumentParser(description="Lance le module M3 (menus) et écrit ses sorties.")
    ap.add_argument("--scenario", default="base")
    ap.add_argument("--params", default="{}", help="paramètres JSON, ex. '{\"prix_denrees\": 1.2}'")
    args = ap.parse_args()
    res = run(charger_entrees(scenario=args.scenario), json.loads(args.params))
    print("Statut :", res["status"], "| temps :", res["meta"]["temps_resolution_s"], "s")
    for k in res["kpi"]:
        print(f"  {k['nom']:<28} {k['valeur']} {k['unite']}")
    if res["status"] in ("OPTIMAL", "TIME_LIMIT") and res["resultats"]:
        print("Sorties :", sauvegarder_sorties(res, scenario=args.scenario))
    else:
        print(res["meta"].get("message"), res["meta"].get("diagnostic", ""))
