"""M1 — Réseau logistique : conception et reconfiguration (PLNE).

Question : quels dépôts ouvrir, quand et à quelle taille, et quel dépôt
principal / de secours affecter à chaque village, au moindre coût annuel ?

Modèle complet : README_module_1.md. Interface commune :
    ENTREES                      fichiers et colonnes lus
    run(entrees, params) -> dict {status, resultats, kpi, graphiques, meta}

Exécution en ligne de commande :
    python -m modules.module_1 --scenario base1
"""

from __future__ import annotations

import json
import math
import time

import gurobipy as gp
import pandas as pd
from gurobipy import GRB

from config.settings import get_module_data_dir
from core.results import graphique, kpi, resultat

MODULE_ID = 1

ENTREES = {
    "sites": {"source": "data/master/sites_candidats.csv",
              "colonnes": ["site_id", "nom", "lat", "lon", "niveau",
                           "capacite_kg", "capacite_froid_kg", "cout_fixe_dt"]},
    "villages": {"source": "data/master/villages.csv",
                 "colonnes": ["village_id", "nom", "lat", "lon"]},
    "produits": {"source": "data/master/produits.csv",
                 "colonnes": ["produit_id", "besoin_froid"]},
    "periodes": {"source": "data/master/periodes.csv",
                 "colonnes": ["periode", "libelle"]},
    "distances": {"source": "data/master/distances.csv",
                  "colonnes": ["origine", "destination", "km"]},
    "niveaux": {"source": "data/module_1/niveaux.csv",
                "colonnes": ["niveau", "libelle", "facteur_capacite",
                             "facteur_cout_fixe", "facteur_investissement"]},
    "investissements": {"source": "data/module_1/investissements_sites.csv",
                        "colonnes": ["site_id", "cout_ouverture_dt", "niveau_max"]},
    "indisponibilites": {"source": "data/module_1/indisponibilites.csv",
                         "colonnes": ["site_id", "periode_debut", "periode_fin"]},
    "demande": {"source": "outputs/module_2/demande.csv",
                "secours": "data/module_1/fictifs/demande.csv",
                "colonnes": ["village_id", "produit_id", "periode", "quantite_kg"]},
    # Retour de coûts de M7 : utilisé seulement s'il existe (boucle M7 -> M1).
    "couts_m7": {"source": "outputs/module_7/couts_transport.csv",
                 "colonnes": ["site_id", "distance_totale_km", "cout_total_dt"],
                 "optionnel": True},
}

FAMILLES = ("sec", "froid")


def params_defaut() -> dict:
    with open(get_module_data_dir(MODULE_ID) / "parametres.json", encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------
# Préparation de l'instance
# --------------------------------------------------------------------------
def _sites_fermes(valeur, periodes) -> dict:
    """Normalise sites_fermes en {site_id: set(periodes)}."""
    if not valeur:
        return {}
    if isinstance(valeur, dict):
        return {s: set(int(t) for t in ts) for s, ts in valeur.items()}
    return {s: set(periodes) for s in valeur}


def preparer_instance(entrees: dict, p: dict) -> dict:
    sites = entrees["sites"].set_index("site_id")
    villages = entrees["villages"].set_index("village_id")
    niveaux = entrees["niveaux"].sort_values("niveau").set_index("niveau")
    inv = entrees["investissements"].set_index("site_id")

    S = list(sites.index)
    V = list(villages.index)
    T = sorted(int(t) for t in entrees["periodes"]["periode"])
    L = list(niveaux.index)

    # Disponibilité a[s,t] : pannes connues + sites fermés du scénario
    a = {(s, t): 1 for s in S for t in T}
    for _, r in entrees["indisponibilites"].iterrows():
        for t in range(int(r.periode_debut), int(r.periode_fin) + 1):
            if (r.site_id, t) in a:
                a[r.site_id, t] = 0
    for s, ts in _sites_fermes(p.get("sites_fermes"), T).items():
        for t in ts:
            if (s, t) in a:
                a[s, t] = 0

    # Distances site -> village (symétrie si une seule direction est fournie)
    dist = entrees["distances"]
    km_map = {(r.origine, r.destination): float(r.km) for r in dist.itertuples()}
    km = {}
    for s in S:
        for v in V:
            d = km_map.get((s, v), km_map.get((v, s)))
            if d is None:
                raise ValueError(f"distance manquante entre {s} et {v}")
            km[s, v] = d

    # Demande D[v,t,k] en kg, agrégée par famille de stockage
    dem = entrees["demande"].merge(entrees["produits"], on="produit_id", how="left")
    if dem["besoin_froid"].isna().any():
        inconnus = sorted(dem.loc[dem["besoin_froid"].isna(), "produit_id"].unique())
        raise ValueError(f"produits de la demande absents de produits.csv : {inconnus}")
    dem["famille"] = dem["besoin_froid"].map(lambda x: "froid" if int(x) == 1 else "sec")
    agg = dem.groupby(["village_id", "periode", "famille"])["quantite_kg"].sum()
    fd = float(p.get("demande", 1.0))
    D = {(v, t, k): fd * float(agg.get((v, t, k), 0.0)) for v in V for t in T for k in FAMILLES}

    # Niveaux : valeurs incrémentales (niveau l en plus du niveau l-1)
    def incr(col):
        cum = niveaux[col].to_dict()
        return {l: cum[l] - cum.get(l - 1, 0.0) for l in L}

    fcap, ffix, finv = incr("facteur_capacite"), incr("facteur_cout_fixe"), incr("facteur_investissement")
    niv_max = {s: int(inv.loc[s, "niveau_max"]) if s in inv.index else max(L) for s in S}
    niv0 = {s: int(sites.loc[s, "niveau"]) for s in S}
    Ls = {s: [l for l in L if l <= max(niv_max[s], niv0[s])] for s in S}
    cap = {}
    for s in S:
        for l in Ls[s]:
            cap[s, l, "sec"] = float(sites.loc[s, "capacite_kg"]) * fcap[l]
            cap[s, l, "froid"] = float(sites.loc[s, "capacite_froid_kg"]) * fcap[l]
    F = {(s, l): float(sites.loc[s, "cout_fixe_dt"]) * ffix[l] for s in S for l in Ls[s]}
    fb = float(p.get("budget", 1.0))
    O = {(s, l): (0.0 if l <= niv0[s] else
                  float(inv.loc[s, "cout_ouverture_dt"]) * finv[l]) for s in S for l in Ls[s]}

    # Coût de transport : nb de trajets aller-retour × 2 × km × coût/km
    ct = float(p.get("cout_transport", 1.0))
    cout_km = {s: float(p["cout_km_dt"]) * ct for s in S}
    source_cout = "parametre"
    m7 = entrees.get("couts_m7")
    if p.get("utiliser_couts_m7", True) and m7 is not None and len(m7):
        g = m7.groupby("site_id")[["cout_total_dt", "distance_totale_km"]].sum()
        for s in S:
            if s in g.index and g.loc[s, "distance_totale_km"] > 0:
                cout_km[s] = float(g.loc[s, "cout_total_dt"] / g.loc[s, "distance_totale_km"]) * ct
        source_cout = "M7"
    N = {}
    for v in V:
        for t in T:
            tot = D[v, t, "sec"] + D[v, t, "froid"]
            N[v, t] = max(int(p["frequence_min_livraisons"]),
                          math.ceil(tot / float(p["capacite_vehicule_kg"]))) if tot > 0 else 0
    TC = {(s, v, t): N[v, t] * 2 * km[s, v] * cout_km[s] for s in S for v in V for t in T}

    arcs_p = [(v, s) for v in V for s in S if km[s, v] <= float(p["dmax_principal_km"])]
    arcs_b = [(v, s) for v in V for s in S if km[s, v] <= float(p["dmax_secours_km"])]
    arcs_q = sorted(set(arcs_p) | set(arcs_b))

    return dict(S=S, V=V, T=T, L=L, Ls=Ls, a=a, km=km, D=D, cap=cap, F=F, O=O,
                TC=TC, N=N, cout_km=cout_km, source_cout=source_cout, niv0=niv0,
                arcs_p=arcs_p, arcs_b=arcs_b, arcs_q=arcs_q,
                budget=float(p["budget_investissement_dt"]) * fb,
                amort=float(p["duree_amortissement_mois"]),
                sites=sites, villages=villages,
                libelles=dict(zip(entrees["periodes"]["periode"], entrees["periodes"]["libelle"])))


# --------------------------------------------------------------------------
# Modèle PLNE
# --------------------------------------------------------------------------
def construire_modele(I: dict, p: dict):
    S, V, T, Ls = I["S"], I["V"], I["T"], I["Ls"]
    a, D, cap, F, O, TC = I["a"], I["D"], I["cap"], I["F"], I["O"], I["TC"]
    T_fin = T[-1]
    m = gp.Model("M1_reseau")
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = float(p.get("time_limit", 30))
    if p.get("mip_gap") is not None:
        m.Params.MIPGap = float(p["mip_gap"])

    idx_g = [(s, l, t) for s in S for l in Ls[s] for t in T]
    g = m.addVars(idx_g, vtype=GRB.BINARY, name="g")          # niveau l construit en s à t
    x = m.addVars(I["arcs_p"], vtype=GRB.BINARY, name="x")    # site principal
    b = m.addVars(I["arcs_b"], vtype=GRB.BINARY, name="b")    # site de secours
    q = m.addVars([(s, v, t) for (v, s) in I["arcs_q"] for t in T],
                  lb=0.0, ub=1.0, name="q")                    # part de v servie par s à t
    u = m.addVars(V, T, lb=0.0, ub=1.0, name="u")              # part de v non servie à t

    # Niveaux déjà construits (site existant) : fixés à 1
    for (s, l, t) in idx_g:
        if l <= I["niv0"][s]:
            g[s, l, t].LB = 1.0

    amort = I["amort"]
    cout_fixe = gp.quicksum(F[s, l] * g[s, l, t] for (s, l, t) in idx_g)
    cout_amort = gp.quicksum(O[s, l] / amort * g[s, l, t] for (s, l, t) in idx_g)
    cout_transp = gp.quicksum(TC[s, v, t] * q[s, v, t] for (s, v, t) in q.keys())
    pen = float(p["penalite_non_servie_dt_kg"])
    cout_penal = gp.quicksum(pen * (D[v, t, "sec"] + D[v, t, "froid"]) * u[v, t] for v in V for t in T)
    m.setObjective(cout_fixe + cout_amort + cout_transp + cout_penal, GRB.MINIMIZE)

    sp = {v: [s for (vv, s) in I["arcs_p"] if vv == v] for v in V}
    sb = {v: [s for (vv, s) in I["arcs_b"] if vv == v] for v in V}
    sq = {v: [s for (vv, s) in I["arcs_q"] if vv == v] for v in V}
    vq = {s: [v for (v, ss) in I["arcs_q"] if ss == s] for s in S}

    # (C1) un site principal par village
    m.addConstrs((x.sum(v, "*") == 1 for v in V), name="C1_principal")
    # (C2) un site de secours par village, distinct du principal
    if p.get("exiger_secours", True):
        m.addConstrs((b.sum(v, "*") == 1 for v in V), name="C2_secours")
    m.addConstrs((x[v, s] + b[v, s] <= 1 for (v, s) in I["arcs_p"] if (v, s) in b),
                 name="C3_distincts")
    # (C4) niveaux emboîtés : le niveau l suppose le niveau l-1
    m.addConstrs((g[s, l, t] <= g[s, l - 1, t] for (s, l, t) in idx_g if l > 1),
                 name="C4_niveaux")
    # (C5) pas de fermeture : une capacité construite reste construite
    m.addConstrs((g[s, l, t - 1] <= g[s, l, t] for (s, l, t) in idx_g if t != T[0]),
                 name="C5_irreversible")
    # (C6) capacité sèche et froide, nulle si le site est en panne
    for s in S:
        for t in T:
            for k in FAMILLES:
                m.addConstr(gp.quicksum(D[v, t, k] * q[s, v, t] for v in vq[s])
                            <= a[s, t] * gp.quicksum(cap[s, l, k] * g[s, l, t] for l in Ls[s]),
                            name=f"C6_cap[{s},{t},{k}]")
    # (C7) la demande est servie, ou comptée comme non servie (pénalisée)
    m.addConstrs((gp.quicksum(q[s, v, t] for s in sq[v]) + u[v, t] == 1 for v in V for t in T),
                 name="C7_demande")
    # (C8) seuls le principal et le secours servent le village
    m.addConstrs((q[s, v, t] <= (x[v, s] if (v, s) in x else 0) + (b[v, s] if (v, s) in b else 0)
                  for (s, v, t) in q.keys()), name="C8_liens")
    # (C9) quand le principal est construit et disponible, le secours n'est pas
    #      sollicité : le principal sert le village (le manque éventuel est non servi)
    m.addConstrs((q[s, v, t] + u[v, t] >= x[v, s] + g[s, 1, t] - 1
                  for (v, s) in I["arcs_p"] for t in T if a[s, t] == 1), name="C9_priorite")
    # (C10) principal et secours sont construits d'ici la fin de l'horizon
    m.addConstrs((x[v, s] <= g[s, 1, T_fin] for (v, s) in I["arcs_p"]), name="C10a")
    m.addConstrs((b[v, s] <= g[s, 1, T_fin] for (v, s) in I["arcs_b"]), name="C10b")
    # (C11) budget d'investissement sur l'horizon
    m.addConstr(gp.quicksum(O[s, l] * g[s, l, T_fin] for s in S for l in Ls[s]) <= I["budget"],
                name="C11_budget")
    # (C12) nombre maximal de sites (optionnel)
    if p.get("nb_max_sites"):
        m.addConstr(gp.quicksum(g[s, 1, T_fin] for s in S) <= int(p["nb_max_sites"]),
                    name="C12_nb_sites")

    m._v = dict(g=g, x=x, b=b, q=q, u=u)
    m._couts = dict(fixe=cout_fixe, amort=cout_amort, transport=cout_transp, penalite=cout_penal)
    return m


# --------------------------------------------------------------------------
# Solution de base : un seul dépôt central
# --------------------------------------------------------------------------
def solution_base(I: dict, p: dict) -> dict:
    """Tous les villages servis par le dépôt central, agrandi au plus petit
    niveau couvrant la demande de pointe. Pas de secours : pendant une panne
    du dépôt central, la demande n'est pas servie (et elle est pénalisée)."""
    s0 = p.get("site_central_base", I["S"][0])
    S, V, T = I["S"], I["V"], I["T"]
    pic = {k: max(sum(I["D"][v, t, k] for v in V) for t in T) for k in FAMILLES}
    niveau = I["Ls"][s0][-1]
    for l in I["Ls"][s0]:
        if all(sum(I["cap"][s0, ll, k] for ll in I["Ls"][s0] if ll <= l) >= pic[k] for k in FAMILLES):
            niveau = max(l, I["niv0"][s0])
            break
    lv = [l for l in I["Ls"][s0] if l <= niveau]
    capk = {k: sum(I["cap"][s0, l, k] for l in lv) for k in FAMILLES}
    fixe = len(T) * sum(I["F"][s0, l] for l in lv)
    amort = len(T) * sum(I["O"][s0, l] / I["amort"] for l in lv)
    invest = sum(I["O"][s0, l] for l in lv)
    transport, non_servie, dist_pond, kg_servis, charges = 0.0, 0.0, 0.0, 0.0, []
    for t in T:
        dem = {k: sum(I["D"][v, t, k] for v in V) for k in FAMILLES}
        if I["a"][s0, t] == 0:
            non_servie += sum(dem.values())
            continue
        taux = min(1.0, *(capk[k] / dem[k] for k in FAMILLES if dem[k] > 0))
        non_servie += (1 - taux) * sum(dem.values())
        for v in V:
            kg = taux * (I["D"][v, t, "sec"] + I["D"][v, t, "froid"])
            transport += taux * I["TC"][s0, v, t]
            dist_pond += kg * I["km"][s0, v]
            kg_servis += kg
        charges.append(sum(taux * dem[k] for k in FAMILLES) / sum(capk.values()))
    penalite = non_servie * float(p["penalite_non_servie_dt_kg"])
    return dict(site=s0, niveau=niveau, fixe=fixe, amort=amort, transport=transport,
                penalite=penalite, total=fixe + amort + transport + penalite, investissement=invest,
                non_servie=non_servie, nb_sites=1,
                distance_moy=dist_pond / kg_servis if kg_servis else 0.0,
                utilisation=100 * sum(charges) / len(charges) if charges else 0.0,
                secours_pct=0.0)


# --------------------------------------------------------------------------
# run()
# --------------------------------------------------------------------------
def run(entrees: dict, params: dict | None = None) -> dict:
    p = params_defaut()
    p.update({k: v for k, v in (params or {}).items() if v is not None or k == "nb_max_sites"})
    t0 = time.perf_counter()
    I = preparer_instance(entrees, p)
    m = construire_modele(I, p)
    m.optimize()
    duree = time.perf_counter() - t0
    base = solution_base(I, p)
    meta = {"temps_resolution_s": round(duree, 3), "nb_variables": m.NumVars,
            "nb_contraintes": m.NumConstrs, "cout_km_source": I["source_cout"],
            "source_demande": entrees["demande"].attrs.get("source", "?")}

    if m.SolCount == 0:
        status = {GRB.INFEASIBLE: "INFEASIBLE", GRB.INF_OR_UNBD: "INFEASIBLE",
                  GRB.TIME_LIMIT: "TIME_LIMIT"}.get(m.Status, f"GUROBI_{m.Status}")
        if status == "INFEASIBLE":
            m.computeIIS()
            meta["contraintes_conflit"] = sorted({c.ConstrName.split("[")[0]
                                                  for c in m.getConstrs() if c.IISConstr})
        return resultat(status, {}, [], {}, meta)

    status = "OPTIMAL" if m.Status == GRB.OPTIMAL else "TIME_LIMIT"
    meta.update(objectif=round(m.ObjVal, 2), gap=round(m.MIPGap, 6))
    return _construire_sorties(I, p, m, base, status, meta)


def _construire_sorties(I, p, m, base, status, meta) -> dict:
    S, V, T, Ls = I["S"], I["V"], I["T"], I["Ls"]
    g, x, b, q, u = (m._v[k] for k in ("g", "x", "b", "q", "u"))
    T_fin = T[-1]
    niv = {(s, t): sum(round(g[s, l, t].X) for l in Ls[s]) for s in S for t in T}

    # --- reseau.csv
    lignes = []
    for s in S:
        for t in T:
            n = niv[s, t]
            capk = {k: I["a"][s, t] * sum(I["cap"][s, l, k] for l in Ls[s] if l <= n) for k in FAMILLES}
            ch = {k: sum(I["D"][v, t, k] * q[s, v, t].X for v in V if (s, v, t) in q) for k in FAMILLES}
            tot_cap = capk["sec"] + capk["froid"]
            lignes.append(dict(
                site_id=s, periode=t, niveau_capacite=n,
                ouvert=int(n > 0 and I["a"][s, t] == 1), construit=int(n > 0),
                disponible=I["a"][s, t],
                capacite_kg=round(capk["sec"], 1), capacite_froid_kg=round(capk["froid"], 1),
                charge_kg=round(ch["sec"], 1), charge_froid_kg=round(ch["froid"], 1),
                taux_utilisation=round(100 * (ch["sec"] + ch["froid"]) / tot_cap, 1) if tot_cap else 0.0))
    reseau = pd.DataFrame(lignes)

    # --- affectation.csv
    principal = {v: s for (v, s) in x.keys() if x[v, s].X > 0.5}
    secours = {v: s for (v, s) in b.keys() if b[v, s].X > 0.5}
    affectation = pd.DataFrame([dict(
        village_id=v, site_principal=principal[v], site_secours=secours.get(v, ""),
        km_principal=I["km"][principal[v], v],
        km_secours=I["km"][secours[v], v] if v in secours else None) for v in V])

    # --- flux.csv (quel site sert quel village à chaque période)
    flux = pd.DataFrame([dict(
        site_id=s, village_id=v, periode=t, part=round(q[s, v, t].X, 4),
        quantite_kg=round(q[s, v, t].X * I["D"][v, t, "sec"], 1),
        quantite_froid_kg=round(q[s, v, t].X * I["D"][v, t, "froid"], 1),
        role="principal" if principal[v] == s else "secours")
        for (s, v, t) in q.keys() if q[s, v, t].X > 1e-6])

    # --- KPI
    couts = {k: e.getValue() for k, e in m._couts.items()}
    total = sum(couts.values())
    invest = sum(I["O"][s, l] * round(g[s, l, T_fin].X) for s in S for l in Ls[s])
    kg_tot = flux["quantite_kg"].sum() + flux["quantite_froid_kg"].sum()
    dist_moy = ((flux["quantite_kg"] + flux["quantite_froid_kg"])
                * [I["km"][s, v] for s, v in zip(flux.site_id, flux.village_id)]).sum() / kg_tot
    ouverts = reseau[reseau.ouvert == 1]
    util = ouverts["taux_utilisation"].mean() if len(ouverts) else 0.0
    nb_sites = int(sum(round(g[s, 1, T_fin].X) for s in S))
    non_servie = sum(u[v, t].X * (I["D"][v, t, "sec"] + I["D"][v, t, "froid"]) for v in V for t in T)
    secours_pct = 100 * len(secours) / len(V)
    gain = 100 * (base["total"] - total) / base["total"] if base["total"] else 0.0

    kpis = [
        kpi("cout_total", round(total, 0), "DT", "Coût annuel : fonctionnement + amortissement + transport + non servi",
            round(base["total"], 0)),
        kpi("cout_transport", round(couts["transport"], 0), "DT", "Coût annuel de transport dépôt → villages",
            round(base["transport"], 0)),
        kpi("cout_fonctionnement", round(couts["fixe"], 0), "DT", "Coûts fixes annuels des dépôts",
            round(base["fixe"], 0)),
        kpi("cout_amortissement", round(couts["amort"], 0), "DT", "Part de l'investissement imputée à l'horizon",
            round(base["amort"], 0)),
        kpi("investissement", round(invest, 0), "DT", "Investissement décaissé (ouvertures et agrandissements)",
            round(base["investissement"], 0)),
        kpi("nb_sites_ouverts", nb_sites, "sites", "Dépôts construits en fin d'horizon", base["nb_sites"]),
        kpi("distance_moyenne", round(dist_moy, 1), "km", "Distance dépôt → village pondérée par les kg",
            round(base["distance_moy"], 1)),
        kpi("taux_utilisation", round(util, 1), "%", "Utilisation moyenne des capacités des sites ouverts",
            round(base["utilisation"], 1)),
        kpi("cout_non_servi", round(couts["penalite"], 0), "DT",
            "Pénalité de la demande non servie (achats d'urgence)", round(base["penalite"], 0)),
        kpi("demande_non_servie", round(non_servie, 0), "kg", "Demande non couverte (pannes, capacité)",
            round(base["non_servie"], 0)),
        kpi("villages_avec_secours", round(secours_pct, 0), "%", "Villages disposant d'un dépôt de secours",
            base["secours_pct"]),
        kpi("gain_vs_base", round(gain, 1), "%", "Économie par rapport au dépôt central unique"),
    ]
    comparaison = pd.DataFrame([dict(kpi=k["nom"], unite=k["unite"], optimise=k["valeur"],
                                     base=k.get("valeur_base")) for k in kpis])

    # --- données de graphiques (l'affichage est fait par l'IHM)
    sites_df = I["sites"].reset_index()
    noeuds = [dict(id=r.site_id, nom=r.nom, type="site", lat=r.lat, lon=r.lon,
                   niveau=niv[r.site_id, T_fin], ouvert=int(niv[r.site_id, T_fin] > 0))
              for r in sites_df.itertuples()]
    noeuds += [dict(id=v, nom=r.nom, type="village", lat=r.lat, lon=r.lon, niveau=None, ouvert=None)
               for v, r in I["villages"].iterrows()]
    pos = {n["id"]: (n["lat"], n["lon"]) for n in noeuds}
    liens = [dict(village_id=v, site_id=s, role=role, lat_v=pos[v][0], lon_v=pos[v][1],
                  lat_s=pos[s][0], lon_s=pos[s][1])
             for role, d in (("principal", principal), ("secours", secours)) for v, s in d.items()]
    postes = pd.DataFrame([
        dict(poste="Transport", optimise=couts["transport"], base=base["transport"]),
        dict(poste="Fonctionnement", optimise=couts["fixe"], base=base["fixe"]),
        dict(poste="Amortissement", optimise=couts["amort"], base=base["amort"]),
        dict(poste="Demande non servie", optimise=couts["penalite"], base=base["penalite"]),
    ]).round(0)
    graphiques = {
        "carte_reseau": graphique("map", {"noeuds": noeuds, "liens": liens},
                                  "Dépôts ouverts (fin d'horizon) et affectation des villages"),
        "couts_vs_base": graphique("bar", postes, "Postes de coût : réseau optimisé vs dépôt central unique"),
        "utilisation": graphique("line", reseau[reseau.construit == 1][["site_id", "periode", "taux_utilisation"]],
                                 "Taux d'utilisation des capacités par site et par période"),
        "niveaux": graphique("heatmap", reseau.pivot(index="site_id", columns="periode",
                                                     values="niveau_capacite").reset_index(),
                             "Niveau de capacité de chaque site par période (0 = fermé)"),
    }
    return resultat(status, {"reseau": reseau, "affectation": affectation, "flux": flux,
                             "comparaison_base": comparaison}, kpis, graphiques, meta)


# --------------------------------------------------------------------------
# Ligne de commande
# --------------------------------------------------------------------------
def main(argv=None) -> int:
    import argparse

    from core.io import charger_entrees, sauvegarder_sorties
    from core.scenarios import charger_scenario, params_module

    ap = argparse.ArgumentParser(description="M1 — Réseau logistique")
    ap.add_argument("--scenario", default="base1")
    args = ap.parse_args(argv)
    sc = charger_scenario(args.scenario)
    entrees = charger_entrees(ENTREES, args.scenario)
    res = run(entrees, params_module(sc, MODULE_ID))
    print(f"Scénario {args.scenario} : {res['status']}  ({res['meta']['temps_resolution_s']} s, "
          f"{res['meta']['nb_variables']} var., {res['meta']['nb_contraintes']} contr.)")
    if res["status"] not in ("OPTIMAL", "TIME_LIMIT"):
        print(res["meta"])
        return 1
    for k in res["kpi"]:
        base = f"   (base : {k['valeur_base']})" if "valeur_base" in k else ""
        print(f"  {k['nom']:<24}{k['valeur']:>12} {k['unite']}{base}")
    print(res["resultats"]["affectation"].to_string(index=False))
    for c in sauvegarder_sorties(res["resultats"], MODULE_ID, args.scenario):
        print("  ->", c)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
