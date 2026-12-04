"""M7 - Tournées de véhicules (PLNE).

Entrées : allocation (M6), distances (maître), vehicules/fenetres/parametres (M7).
Sorties : tournees.csv et couts_transport.csv (contrat du Cadrage).
Ce fichier ne contient ni interface ni écriture de fichiers.
"""
from pathlib import Path

import gurobipy as gp
import pandas as pd
from gurobipy import GRB
from config.settings import MASTER_FILES, get_module_data_dir, get_module_output_dir

ENTREES = {
    "allocation": {"fichier": get_module_output_dir("base", 6) / "allocation.csv",
                   "secours": get_module_data_dir(7) / "allocation_secours.csv",
                   "colonnes": ["site_id", "village_id", "periode", "quantite_kg"]},
    "distances":  {"fichier": MASTER_FILES["distances"],
                   "colonnes": ["origine", "destination", "km", "minutes"]},
    "villages":   {"fichier": MASTER_FILES["villages"],
                   "colonnes": ["village_id", "nom", "lat", "lon"]},
    "vehicules":  {"fichier": get_module_data_dir(7) / "vehicules.csv",
                   "colonnes": ["vehicule_id", "site_id", "capacite_kg",
                                "cout_km", "cout_fixe_dt"]},
    "fenetres":   {"fichier": get_module_data_dir(7) / "fenetres.csv",
                   "colonnes": ["village_id", "debut_h", "fin_h", "duree_service_min"]},
    "parametres": {"fichier": get_module_data_dir(7) / "parametres.csv",
                   "colonnes": ["parametre", "valeur"]},
}


def resoudre_chemin_entree(nom: str, spec: dict, scenario: str = "base") -> tuple[Path, str]:
    """Retourne (chemin, etat) avec gestion du fichier de secours pour allocation."""
    if nom == "allocation":
        candidats = [get_module_output_dir(scenario, 6) / "allocation.csv"]
        if scenario != "base":
            candidats.append(get_module_output_dir("base", 6) / "allocation.csv")
        for cand in candidats:
            if cand.exists():
                return cand, "ok"
        secours = spec.get("secours")
        if secours is not None and Path(secours).exists():
            return Path(secours), "secours"
        return candidats[0], "manquant"

    principal = Path(spec["fichier"])
    if principal.exists():
        return principal, "ok"
    secours = spec.get("secours")
    if secours is not None and Path(secours).exists():
        return Path(secours), "secours"
    return principal, "manquant"


def charger_entrees(scenario: str = "base") -> dict[str, pd.DataFrame]:
    """Charge les entrées déclarées dans ENTREES avec repli sur les fichiers de secours."""
    entrees = {}
    for nom, spec in ENTREES.items():
        chemin, etat = resoudre_chemin_entree(nom, spec, scenario=scenario)
        df = pd.read_csv(chemin)[spec["colonnes"]].copy()
        if nom == "allocation" and etat == "ok":
            df.attrs["mensuelle"] = True
        entrees[nom] = df
    return entrees


def preparer(entrees, periode, site="S01", frequence_livraisons: float = 7.0):
    """Transforme les tableaux en dictionnaires pour le modèle Gurobi."""
    alloc = entrees["allocation"]
    est_mensuelle = bool(getattr(alloc, "attrs", {}).get("mensuelle", False))
    alloc = alloc[(alloc["periode"] == periode) & (alloc["site_id"] == site)]
    d = alloc.groupby("village_id")["quantite_kg"].sum().to_dict()
    if est_mensuelle and frequence_livraisons > 1:
        d = {v: round(q / float(frequence_livraisons), 3) for v, q in d.items()}
    veh = entrees["vehicules"]
    veh = veh[veh["site_id"] == site].set_index("vehicule_id")
    villages = sorted(d)
    noeuds = [site] + villages
    lignes = [r for r in entrees["distances"].itertuples()
              if r.origine in noeuds and r.destination in noeuds]
    par = dict(zip(entrees["parametres"]["parametre"], entrees["parametres"]["valeur"]))
    fen = entrees["fenetres"].set_index("village_id")
    return {"periode": int(periode), "depot": site, "villages": villages,
            "noeuds": noeuds, "camions": list(veh.index), "d": d,
            "Q": veh["capacite_kg"].to_dict(), "cout_km": veh["cout_km"].to_dict(),
            "F": veh["cout_fixe_dt"].to_dict(),
            "dist": {(r.origine, r.destination): r.km for r in lignes},
            "duree_h": {(r.origine, r.destination): r.minutes / 60 for r in lignes},
            "service_h": (fen["duree_service_min"] / 60).to_dict(),
            "debut": fen["debut_h"].to_dict(), "fin": fen["fin_h"].to_dict(),
            "depart_h": par["depart_depot_h"], "retour_max_h": par["retour_max_h"],
            "arcs": [(i, j) for i in noeuds for j in noeuds if i != j]}


def appliquer_scenario(entrees, scenario):
    """Retourne une copie des entrées modifiée par les coefficients du scénario.
    Accepte le format à plat (M7) et le format commun (`coefficients` + `modules.module_7`)."""
    e = {nom: df.copy() for nom, df in entrees.items()}
    sc = scenario if isinstance(scenario, dict) else {}
    coefs = sc.get("coefficients", {}) if isinstance(sc.get("coefficients"), dict) else {}
    mod7 = sc.get("modules", {}).get("module_7", {}) if isinstance(sc.get("modules"), dict) else {}
    demande = mod7.get("demande", sc.get("demande", coefs.get("demande", 1.0)))
    cout_transport = mod7.get("cout_transport", sc.get("cout_transport", coefs.get("cout_transport", 1.0)))
    panne = mod7.get(
        "vehicules_indisponibles",
        sc.get("vehicules_indisponibles", coefs.get("vehicules_indisponibles", [])),
    )
    e["allocation"]["quantite_kg"] *= float(demande)
    if "allocation" in entrees:
        e["allocation"].attrs["mensuelle"] = bool(getattr(entrees["allocation"], "attrs", {}).get("mensuelle", False))
    e["vehicules"]["cout_km"] *= float(cout_transport)
    e["vehicules"] = e["vehicules"][~e["vehicules"]["vehicule_id"].isin(panne or [])]
    return e


def solution_base(donnees):
    """Référence : un camion par village (le moins cher qui peut porter la demande).
    Hypothèse : flotte illimitée et pas de contrainte horaire (borne de comparaison)."""
    depot, d, dist = donnees["depot"], donnees["d"], donnees["dist"]
    cout = km = 0.0
    for v in donnees["villages"]:
        aller_retour = dist[depot, v] + dist[v, depot]
        possibles = [k for k in donnees["camions"] if donnees["Q"][k] >= d[v]]
        if not possibles:
            return None
        k = min(possibles, key=lambda k: donnees["F"][k] + donnees["cout_km"][k] * aller_retour)
        cout += donnees["F"][k] + donnees["cout_km"][k] * aller_retour
        km += aller_retour
    return {"cout": round(cout, 2), "km": round(km, 1), "nb_tournees": len(donnees["villages"])}


def resoudre(donnees, params=None):
    """Construit et résout le VRP d'une période avec Gurobi (capacités + temps)."""
    params = params or {}
    depot, villages, noeuds = donnees["depot"], donnees["villages"], donnees["noeuds"]
    camions, d, Q = donnees["camions"], donnees["d"], donnees["Q"]
    cout_km, F, dist, arcs = donnees["cout_km"], donnees["F"], donnees["dist"], donnees["arcs"]
    p = donnees["periode"]
    n = len(villages)

    m = gp.Model("m7_tournees")
    m.Params.OutputFlag = 0
    m.Params.DualReductions = 0
    m.Params.TimeLimit = params.get("time_limit", 60)
    m.Params.MIPGap = params.get("mip_gap", 0.01)

    x = m.addVars(arcs, camions, vtype=GRB.BINARY, name="x")
    y = m.addVars(camions, vtype=GRB.BINARY, name="y")
    s = m.addVars(villages, camions, lb=1, ub=n, name="s")

    avec_temps = params.get("avec_temps", True)
    if avec_temps:
        # t[i,k] : heure d'arrivée du camion k chez i, bornée par la fenêtre (C8)
        t = m.addVars(villages, camions, name="t",
                      lb={(i, k): donnees["debut"][i] for i in villages for k in camions},
                      ub={(i, k): donnees["fin"][i] for i in villages for k in camions})

    m.setObjective(
        gp.quicksum(F[k] * y[k] for k in camions)
        + gp.quicksum(cout_km[k] * dist[i, j] * x[i, j, k]
                      for (i, j) in arcs for k in camions), GRB.MINIMIZE)

    for j in villages:                                   # C1
        m.addConstr(gp.quicksum(x[i, j, k] for i in noeuds if i != j
                                for k in camions) == 1)
    for k in camions:
        for h in villages:                               # C2
            m.addConstr(gp.quicksum(x[i, h, k] for i in noeuds if i != h)
                        == gp.quicksum(x[h, j, k] for j in noeuds if j != h))
        m.addConstr(gp.quicksum(x[depot, j, k] for j in villages) == y[k])   # C3
        m.addConstr(gp.quicksum(d[i] * x[i, j, k] for i in villages          # C4
                                for j in noeuds if j != i) <= Q[k] * y[k])
        for i in villages:                               # C5 (MTZ)
            for j in villages:
                if i != j:
                    m.addConstr(s[j, k] >= s[i, k] + 1 - n * (1 - x[i, j, k]))

    if avec_temps:
        M = 48
        dur, srv = donnees["duree_h"], donnees["service_h"]
        for k in camions:
            for j in villages:                           # C6 : départ du dépôt
                m.addConstr(t[j, k] >= donnees["depart_h"] + dur[depot, j]
                            - M * (1 - x[depot, j, k]))
                m.addConstr(t[j, k] + srv[j] + dur[j, depot]            # C7 : retour
                            <= donnees["retour_max_h"] + M * (1 - x[j, depot, k]))
                for i in villages:                       # C6 : enchaînement
                    if i != j:
                        m.addConstr(t[j, k] >= t[i, k] + srv[i] + dur[i, j]
                                    - M * (1 - x[i, j, k]))

    m.optimize()

    noms = {GRB.OPTIMAL: "OPTIMAL", GRB.INFEASIBLE: "INFAISABLE",
            GRB.TIME_LIMIT: "LIMITE_TEMPS"}
    res = {"status": noms.get(m.Status, f"STATUT_{m.Status}"), "periode": p,
           "objectif": None, "tournees": [], "resume": [], "cout": None,
           "base": solution_base(donnees),
           "temps_s": round(m.Runtime, 2)}
    if m.SolCount == 0:
        return res

    res["objectif"] = round(m.ObjVal, 2)
    km_total = duree_totale = 0.0
    for k in camions:
        if y[k].X < 0.5:
            continue
        suivant = {i: j for (i, j) in arcs if x[i, j, k].X > 0.5}
        tid = f"T{p:02d}_{k}"
        t, prec, ordre, km, charge, fen_ok = donnees["depart_h"], depot, 0, 0.0, 0.0, True
        courant = suivant[depot]
        while True:
            km += dist[prec, courant]
            t += donnees["duree_h"][prec, courant]
            if courant == depot:
                break
            ordre += 1
            arrivee = max(t, donnees["debut"][courant])      # attente si trop tôt
            fen_ok = fen_ok and arrivee <= donnees["fin"][courant] + 1e-6
            t = arrivee + donnees["service_h"][courant]
            charge += d[courant]
            res["tournees"].append({
                "tournee_id": tid, "vehicule_id": k, "site_id": depot, "ordre": ordre,
                "village_id": courant, "heure_arrivee": round(arrivee, 2),
                "heure_depart": round(t, 2), "quantite_kg": round(d[courant], 1)})
            prec, courant = courant, suivant[courant]
        duree = t - donnees["depart_h"]
        km_total += km
        duree_totale += duree
        res["resume"].append({
            "tournee_id": tid, "vehicule_id": k, "nb_villages": ordre,
            "charge_kg": round(charge, 1), "distance_km": round(km, 1),
            "capacite_kg": Q[k], "taux_remplissage_pct": round(100 * charge / Q[k], 1),
            "cout_dt": round(F[k] + cout_km[k] * km, 2), "heure_retour": round(t, 2),
            "retour_ok": t <= donnees["retour_max_h"] + 1e-6,
            "fenetres_ok": fen_ok})
    res["cout"] = {"site_id": depot, "periode": p,
                   "distance_totale_km": round(km_total, 1),
                   "duree_totale_h": round(duree_totale, 2),
                   "cout_total_dt": res["objectif"]}
    return res


def run(entrees, params=None):
    """Interface commune : résout toutes les périodes et retourne le format du Cadrage."""
    params = params or {}
    site = params.get("site", "S01")
    freq = float(params.get("frequence_livraisons", 7.0))
    periodes = params.get("periodes") or sorted(entrees["allocation"]["periode"].unique())
    tournees, resume, couts, comparaison, statuts, temps = [], [], [], [], [], 0.0
    for per in periodes:
        res = resoudre(preparer(entrees, per, site, frequence_livraisons=freq), params)
        statuts.append(res["status"])
        temps += res["temps_s"]
        tournees += res["tournees"]
        resume += res["resume"]
        if res["cout"] and res["base"]:
            couts.append(res["cout"])
            comparaison.append({"periode": res["periode"],
                                "cout_optimise_dt": res["cout"]["cout_total_dt"],
                                "cout_base_dt": res["base"]["cout"],
                                "km_optimise": res["cout"]["distance_totale_km"],
                                "km_base": res["base"]["km"],
                                "nb_tournees_optimise": len([r for r in res["resume"]]),
                                "nb_tournees_base": res["base"]["nb_tournees"]})
    status = "OPTIMAL" if all(s == "OPTIMAL" for s in statuts) else \
        next(s for s in statuts if s != "OPTIMAL")

    df_t, df_c = pd.DataFrame(tournees), pd.DataFrame(couts)
    df_r, df_cmp = pd.DataFrame(resume), pd.DataFrame(comparaison)
    kpi, graphiques = [], {}
    if not df_c.empty:
        cout, base = df_cmp["cout_optimise_dt"].sum(), df_cmp["cout_base_dt"].sum()
        kpi = [
            {"nom": "cout_total", "valeur": round(cout, 2), "unite": "DT",
             "description": "Coût des tournées optimisées sur les périodes résolues"},
            {"nom": "cout_solution_base", "valeur": round(base, 2), "unite": "DT",
             "description": "Coût si chaque village avait son propre camion"},
            {"nom": "economie_vs_base", "valeur": round(100 * (base - cout) / base, 1),
             "unite": "%", "description": "Gain de l'optimisation par rapport à la solution de base"},
            {"nom": "distance_totale", "valeur": round(df_c["distance_totale_km"].sum(), 1),
             "unite": "km", "description": "Distance parcourue par tous les camions"},
            {"nom": "nb_tournees", "valeur": len(df_r), "unite": "tournées",
             "description": "Nombre de tournées réalisées"},
            {"nom": "taux_remplissage_moyen", "valeur": round(df_r["taux_remplissage_pct"].mean(), 1),
             "unite": "%", "description": "Charge moyenne des camions par rapport à leur capacité"},
            {"nom": "heure_arrivee_moyenne", "valeur": round(df_t["heure_arrivee"].mean(), 2),
             "unite": "h", "description": "Heure moyenne d'arrivée chez les villages"},
        ]
        graphiques = {
            "cout_par_periode": {"type": "bar", "data": df_cmp[["periode", "cout_optimise_dt", "cout_base_dt"]],
                                 "description": "Coût mensuel : optimisé et solution de base"},
            "remplissage_par_vehicule": {"type": "bar",
                                         "data": df_r.groupby("vehicule_id", as_index=False)["taux_remplissage_pct"].mean(),
                                         "description": "Taux de remplissage moyen par véhicule"},
            "carte_tournees": {"type": "map",
                               "data": df_t.merge(entrees["villages"], on="village_id")[
                                   ["tournee_id", "vehicule_id", "ordre", "village_id", "nom", "lat", "lon"]],
                               "description": "Villages visités par tournée (coordonnées du dépôt ajoutées à l'intégration)"},
        }
    return {"status": status,
            "resultats": {"tournees": df_t, "couts_transport": df_c,
                          "resume_tournees": df_r, "comparaison_base": df_cmp},
            "kpi": kpi, "graphiques": graphiques,
            "meta": {"temps_resolution_s": round(temps, 2),
                     "objectif": round(float(df_c["cout_total_dt"].sum()), 2) if not df_c.empty else None,
                     "periodes_resolues": len(couts), "statuts": statuts}}
