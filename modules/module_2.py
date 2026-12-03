"""M2 — Prévision et dimensionnement des besoins (PL).

Calcule la demande quantite_kg par village, produit et période (demande.csv).

Pipeline :
  1. besoin théorique  base[v,p,t] = sum_a nb[v,a] * (menu[a,p] * jours[t] + nonalim[a,p] * kg_par_unite)
  2. intensité village c[v] (consommation observée / théorique), calculée en pandas
  3. PL gurobi : calibration des facteurs saisonniers f[famille, période] par régression
     quantile (perte asymétrique : sous-estimer coûte plus cher que surestimer), avec
     rappel vers un prior et lissage optionnel. Modèle purement linéaire : `mip_gap`
     est accepté pour respecter le contrat mais n'a pas d'effet (aucune variable entière).
  4. demande[v,p,t] = base * c[v] * f[fam(p),t] * (1 + marge) * (1 + croissance) * coef_demande

Entrées : menus, effectifs, norme_non_alim, produits, periodes, villages (optionnel),
          jours_periode (optionnel), facteurs_saisonniers (optionnel),
          historique_consommation (optionnel)

Sorties : outputs/<scenario>/module_2/demande.csv (contrat d'échange, lu par M4 et M6)
          outputs/<scenario>/module_2/complements/*.csv (facteurs, intensités, KPI...)
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:  # pragma: no cover
    gp = None

RACINE = Path(__file__).resolve().parent.parent
ID_COLS = ("village_id", "produit_id", "tranche_age", "famille")

# source : sortie du module amont ou fichier maître ; source_test : fichier factice autonome
# (si le fichier test n'existe pas, on retombe sur `source`).
ENTREES = {
    "menus": {"source": "outputs/{scenario}/module_3/menus.csv",
              "source_test": "data/module_2/menus_test.csv", "obligatoire": True,
              "colonnes": ["tranche_age", "produit_id", "kg_par_enfant_jour"]},
    "effectifs": {"source": "data/module_2/effectifs.csv",
                  "source_test": "data/module_2/effectifs.csv", "obligatoire": True,
                  "colonnes": ["village_id", "tranche_age", "nb_enfants"]},
    "norme_non_alim": {"source": "data/module_2/norme_non_alim.csv",
                       "source_test": "data/module_2/norme_non_alim.csv", "obligatoire": True,
                       "colonnes": ["produit_id", "tranche_age", "qte_par_enfant_mois"],
                       # kg par unité (ex. savon 0.1 kg) ; absent = la quantité est déjà en kg
                       "optionnelles": ["kg_par_unite"]},
    "produits": {"source": "data/master/produits.csv",
                 "source_test": "data/master/produits.csv", "obligatoire": True,
                 "colonnes": ["produit_id", "famille"]},
    "periodes": {"source": "data/master/periodes.csv",
                 "source_test": "data/master/periodes.csv", "obligatoire": True,
                 "colonnes": ["periode"], "optionnelles": ["facteur_saisonnier"]},
    "villages": {"source": "data/master/villages.csv",
                 "source_test": "data/master/villages.csv", "obligatoire": False,
                 "colonnes": ["village_id"]},
    "jours": {"source": "data/master/jours_periode.csv",
              "source_test": "data/master/jours_periode.csv", "obligatoire": False,
              "colonnes": ["periode", "jours"]},
    "facteurs_saisonniers": {"source": "data/module_2/facteurs_saisonniers.csv",
                             "source_test": "data/module_2/facteurs_saisonniers.csv",
                             "obligatoire": False,
                             "colonnes": ["periode", "famille", "facteur"]},
    "historique": {"source": "data/module_2/historique_consommation.csv",
                   "source_test": "data/module_2/historique_consommation.csv",
                   "obligatoire": False,
                   "colonnes": ["annee", "village_id", "produit_id", "periode", "quantite_kg"]},
}

PARAMS_DEFAUT = {
    "coef_demande": 1.0,               # scénario : multiplicateur global (clé partagée "demande")
    "taux_croissance_effectifs": 0.0,  # scénario : +10 % d'enfants = 0.10
    "marge_securite": 0.05,            # marge relative ajoutée à la demande livrée
    "utiliser_historique": True,       # False : facteurs du fichier saison, sans PL
    "holdout": True,                   # dernière année d'historique réservée à l'évaluation
    "calibrer_intensite_village": True,
    "tau": 0.6,                        # quantile visé (0.5 = LAD ; > 0.5 = prudent)
    "lambda_prior": 0.5,               # poids du rappel vers le prior saisonnier
    "f_min": 0.0, "f_max": 6.0,        # bornes des facteurs saisonniers
    "delta_max": None,                 # variation max |f[t]-f[t-1]| (None = pas de lissage)
    "jours_defaut": 30,                # si jours_periode.csv est absent
    "time_limit": 60, "mip_gap": 1e-4,  # mip_gap sans effet : le modèle est un PL
}

# clés des scénarios partagés (scenarios/*.json) -> paramètres de M2
CLES_SCENARIO_PARTAGE = {"demande": "coef_demande"}


# ----------------------------------------------------------------------------- scénarios
def normaliser_params(params: dict | None) -> dict:
    """Fusionne les défauts, traduit les clés des scénarios partagés et valide."""
    brut = dict(params or {})
    for cle, cible in CLES_SCENARIO_PARTAGE.items():
        if cle in brut:
            brut[cible] = brut.pop(cle)
    p = {**PARAMS_DEFAUT, **{k: v for k, v in brut.items() if k in PARAMS_DEFAUT}}
    if not 0 < p["tau"] < 1:
        raise ValueError("tau doit être dans ]0, 1[")
    if p["coef_demande"] < 0:
        raise ValueError("coef_demande doit être >= 0")
    if p["f_min"] > p["f_max"]:
        raise ValueError("f_min > f_max")
    if p["lambda_prior"] < 0:
        raise ValueError("lambda_prior doit être >= 0")
    return p


def charger_scenario(nom="base", racine=RACINE) -> dict:
    """Lit scenarios/<nom>.json et garde ce qui concerne M2.

    Format commun (core/scenarios.py) :
      {"coefficients": {"demande": 0.85, ...}, "modules": {"module_2": {"tau": 0.8}}}
    L'ancien format plat ({"demande": 0.85}) reste accepté.
    """
    f = Path(racine) / "scenarios" / f"{nom}.json"
    if not f.exists():
        return {}
    brut = json.loads(f.read_text(encoding="utf-8"))
    plat = {**brut, **brut.get("coefficients", {}), **brut.get("modules", {}).get("module_2", {})}
    return {k: v for k, v in plat.items() if k in CLES_SCENARIO_PARTAGE or k in PARAMS_DEFAUT}


# ----------------------------------------------------------------------------- entrées
def _lire(chemin) -> pd.DataFrame:
    return pd.read_csv(chemin, encoding="utf-8", dtype={c: str for c in ID_COLS})


def charger_entrees(scenario="base", racine=RACINE, surcharges=None, forcer_test=False) -> dict:
    """Lit les entrées déclarées dans ENTREES (sortie amont si présente, sinon fichier test).

    `surcharges` : {nom: chemin ou DataFrame} pour un fichier importé depuis l'IHM.
    """
    surcharges = surcharges or {}
    sortie = {}
    for nom, spec in ENTREES.items():
        if nom in surcharges:
            v = surcharges[nom]
            sortie[nom] = v.copy() if isinstance(v, pd.DataFrame) else _lire(v)
            continue
        reel = Path(racine) / spec["source"].format(scenario=scenario)
        test = Path(racine) / spec["source_test"]
        ordre = [test, reel] if forcer_test else [reel, test]
        choisi = next((c for c in ordre if c.exists()), None)
        if choisi is not None:
            sortie[nom] = _lire(choisi)
        elif spec["obligatoire"]:
            raise FileNotFoundError(f"Entrée obligatoire '{nom}' introuvable : {reel}")
    return sortie


def _valider(entrees: dict) -> dict:
    e = {}
    for nom, spec in ENTREES.items():
        if nom not in entrees:
            if spec["obligatoire"]:
                raise ValueError(f"Entrée obligatoire manquante : {nom}")
            continue
        df = entrees[nom]
        manquantes = [c for c in spec["colonnes"] if c not in df.columns]
        if manquantes:
            raise ValueError(f"Entrée '{nom}' : colonnes manquantes {manquantes}")
        cols = spec["colonnes"] + [c for c in spec.get("optionnelles", []) if c in df.columns]
        df = df[cols].copy()
        for c in ID_COLS:
            if c in df.columns:
                df[c] = df[c].astype(str).str.strip()
        for c in ("periode", "annee"):
            if c in df.columns:
                df[c] = df[c].astype(int)
        e[nom] = df

    if e["menus"].duplicated(["tranche_age", "produit_id"]).any():
        raise ValueError("menus : doublons (tranche_age, produit_id)")
    if e["effectifs"].duplicated(["village_id", "tranche_age"]).any():
        raise ValueError("effectifs : doublons (village_id, tranche_age)")
    if e["norme_non_alim"].duplicated(["produit_id", "tranche_age"]).any():
        raise ValueError("norme_non_alim : doublons (produit_id, tranche_age)")

    num = [("menus", "kg_par_enfant_jour"), ("effectifs", "nb_enfants"),
           ("norme_non_alim", "qte_par_enfant_mois")]
    if "kg_par_unite" in e["norme_non_alim"].columns:
        num.append(("norme_non_alim", "kg_par_unite"))
    for nom, c in num:
        if (e[nom][c].dropna() < 0).any():
            raise ValueError(f"{nom}.{c} : valeur négative")

    # périodes : entiers 1..12
    for nom in ("periodes", "jours", "facteurs_saisonniers", "historique"):
        if nom in e and not e[nom]["periode"].between(1, 12).all():
            raise ValueError(f"{nom}.periode : valeurs hors de 1–12")

    # cohérence des identifiants avec les fichiers maîtres
    prod_ids = set(e["produits"]["produit_id"])
    for nom in ("menus", "norme_non_alim"):
        inconnus = sorted(set(e[nom]["produit_id"]) - prod_ids)
        if inconnus:
            raise ValueError(f"{nom} : produit_id absents de produits.csv : {inconnus}")
    if "villages" in e:
        vil = set(e["villages"]["village_id"])
        for nom in ("effectifs", "historique"):
            if nom in e:
                inconnus = sorted(set(e[nom]["village_id"]) - vil)
                if inconnus:
                    raise ValueError(f"{nom} : village_id absents de villages.csv : {inconnus}")
    return e


# ----------------------------------------------------------------------------- calculs
def _periodes(e, params):
    pers = sorted(e["periodes"]["periode"].unique().tolist())
    if "jours" in e:
        j = e["jours"].set_index("periode")["jours"].reindex(pers)
        if j.isna().any():
            raise ValueError("jours_periode : périodes manquantes")
    else:
        j = pd.Series(float(params["jours_defaut"]), index=pers)
    return pers, j


def _construire_base(e, pers, jours) -> pd.DataFrame:
    """Besoin théorique base_kg[v,p,t] (sans saison, sans croissance)."""
    eff = e["effectifs"].groupby(["village_id", "tranche_age"], as_index=False)["nb_enfants"].sum()
    a = eff.merge(e["menus"], on="tranche_age")
    a["kg_jour"] = a["nb_enfants"] * a["kg_par_enfant_jour"]
    alim = a.groupby(["village_id", "produit_id"])["kg_jour"].sum()

    na = e["norme_non_alim"].copy()
    unite = na["kg_par_unite"].fillna(1.0) if "kg_par_unite" in na.columns else 1.0
    na["qte_kg"] = na["qte_par_enfant_mois"] * unite          # conversion en kg
    b = eff.merge(na, on="tranche_age")
    b["kg_mois"] = b["nb_enfants"] * b["qte_kg"]
    nal = b.groupby(["village_id", "produit_id"])["kg_mois"].sum()

    idx = alim.index.union(nal.index)
    d = pd.DataFrame(index=idx).join(alim).join(nal).fillna(0.0).reset_index()
    per = pd.DataFrame({"periode": list(pers), "jours": jours.loc[pers].values})
    d = d.merge(per, how="cross")
    d["base_kg"] = d["kg_jour"] * d["jours"] + d["kg_mois"]
    d = d.merge(e["produits"][["produit_id", "famille"]], on="produit_id", how="left")
    if d["famille"].isna().any():
        inconnus = sorted(d.loc[d["famille"].isna(), "produit_id"].unique())
        raise ValueError(f"Produits absents de produits.csv : {inconnus}")
    return d[["village_id", "produit_id", "famille", "periode", "base_kg"]]


def _prior(e, familles, pers) -> pd.Series:
    """Facteurs a priori par (famille, période), normalisés à moyenne 1."""
    idx = pd.MultiIndex.from_product([familles, pers], names=["famille", "periode"])
    pr = pd.Series(1.0, index=idx)
    p = e["periodes"]
    if "facteur_saisonnier" in p.columns and p["facteur_saisonnier"].notna().all():
        commun = p.set_index("periode")["facteur_saisonnier"]
        pr = pd.Series([float(commun[t]) for _, t in idx], index=idx)
    if "facteurs_saisonniers" in e:
        s = e["facteurs_saisonniers"].drop_duplicates(["famille", "periode"]) \
            .set_index(["famille", "periode"])["facteur"]
        for k in s.index.intersection(idx):
            pr[k] = float(s[k])
    pr = pr.clip(lower=0.0)
    moy = pr.groupby(level=0).transform("mean")
    return (pr / moy.where(moy > 0, 1.0)).where(moy > 0, 1.0)


def _intensite_village(base, hist, prior):
    """c[v] = consommation observée / consommation théorique saisonnière (bornée 0,5–2)."""
    h = hist.merge(base, on=["village_id", "produit_id", "periode"])
    h = h.merge(prior.rename("prior").reset_index(), on=["famille", "periode"])
    h["att"] = h["base_kg"] * h["prior"]
    g = h.groupby("village_id")
    return (g["quantite_kg"].sum() / g["att"].sum()).clip(0.5, 2.0)


def _calibrer(B, H, annees, prior, pers, params):
    """PL de calibration des facteurs saisonniers. Retourne (f dict, statut, objectif).

    Les triplets (famille, année, période) absents de l'historique sont ignorés
    (ils ne sont PAS traités comme une consommation nulle).
    """
    fam = sorted({g for g, _ in B.index})
    tau, lam = params["tau"], params["lambda_prior"]
    T = len(pers)
    m = gp.Model("M2_calibration")
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = float(params["time_limit"])
    m.Params.MIPGap = float(params["mip_gap"])      # sans effet (PL), conservé pour le contrat
    f = m.addVars(fam, pers, lb=params["f_min"], ub=params["f_max"], name="f")
    cles = [(g, t, y) for g in fam for t in pers for y in annees if (g, y, t) in H]
    u = m.addVars(cles, lb=0.0, name="u")    # sous-estimation (observé > ajusté)
    o = m.addVars(cles, lb=0.0, name="o")    # sur-estimation
    dp = m.addVars(fam, pers, lb=0.0, name="dp")
    dm = m.addVars(fam, pers, lb=0.0, name="dm")
    for g, t, y in cles:
        m.addConstr(float(B[(g, t)]) * f[g, t] + u[g, t, y] - o[g, t, y]
                    == float(H[(g, y, t)]))
    for g in fam:
        m.addConstr(gp.quicksum(f[g, t] for t in pers) == T)          # moyenne = 1
        for t in pers:
            m.addConstr(f[g, t] - float(prior[(g, t)]) == dp[g, t] - dm[g, t])
        if params["delta_max"] is not None:
            for t0, t1 in zip(pers[:-1], pers[1:]):
                m.addConstr(f[g, t1] - f[g, t0] <= params["delta_max"])
                m.addConstr(f[g, t0] - f[g, t1] <= params["delta_max"])
    m.setObjective(
        gp.quicksum(tau * u[k] + (1 - tau) * o[k] for k in cles)
        + lam * gp.quicksum(float(B[(g, t)]) * (dp[g, t] + dm[g, t]) for g in fam for t in pers),
        GRB.MINIMIZE)
    m.optimize()
    st = m.Status
    if st in (GRB.INFEASIBLE, GRB.INF_OR_UNBD):
        return None, "INFEASIBLE", None
    if m.SolCount == 0:
        return None, "TIME_LIMIT" if st == GRB.TIME_LIMIT else f"STATUS_{st}", None
    sol = {(g, t): f[g, t].X for g in fam for t in pers}
    return sol, ("OPTIMAL" if st == GRB.OPTIMAL else "TIME_LIMIT"), m.ObjVal


def _metriques(h, pred):
    tot = float(h.sum())
    if tot <= 0:
        return {"wape_pct": float("nan"), "sous_estimation_pct": float("nan")}
    return {"wape_pct": 100 * float((h - pred).abs().sum()) / tot,
            "sous_estimation_pct": 100 * float((h - pred).clip(lower=0).sum()) / tot}


def _controles_coherence(e, base0) -> list:
    """Incohérences entre fichiers qui ne bloquent pas le calcul mais faussent la demande."""
    a = []
    sans_menu = sorted(set(e["effectifs"]["tranche_age"]) - set(e["menus"]["tranche_age"]))
    if sans_menu:
        a.append(f"Tranches d'âge des effectifs sans menu (besoin alimentaire nul) : {sans_menu}")
    menu_sans_eff = sorted(set(e["menus"]["tranche_age"]) - set(e["effectifs"]["tranche_age"]))
    if menu_sans_eff:
        a.append(f"Tranches d'âge des menus absentes des effectifs (ignorées) : {menu_sans_eff}")
    tot = base0.groupby("produit_id")["base_kg"].sum()
    nuls = sorted(set(e["produits"]["produit_id"]) - set(tot[tot > 0].index))
    if nuls:
        a.append(f"Produits sans aucune demande (absents des menus et des normes) : {nuls}")
    if "historique" in e:
        inconnus = sorted(set(e["historique"]["produit_id"]) - set(e["produits"]["produit_id"]))
        if inconnus:
            a.append(f"Historique : produit_id absents de produits.csv (ignorés) : {inconnus}")
    if "facteurs_saisonniers" in e:
        inconnues = sorted(set(e["facteurs_saisonniers"]["famille"]) - set(e["produits"]["famille"]))
        if inconnues:
            a.append(f"facteurs_saisonniers : familles absentes de produits.csv (ignorées) : {inconnues}")
    return a


# ----------------------------------------------------------------------------- run
def run(entrees: dict, params: dict | None = None) -> dict:
    t0 = time.perf_counter()
    p = normaliser_params(params)
    if gp is None:
        raise ImportError("gurobipy est requis pour M2")
    e = _valider(entrees)
    pers, jours = _periodes(e, p)
    base0 = _construire_base(e, pers, jours)
    familles = sorted(base0["famille"].unique())
    prior = _prior(e, familles, pers)
    avert, status, objectif, mode = [], "OPTIMAL", None, "facteurs_fichier"
    avert += _controles_coherence(e, base0)
    hist = e.get("historique")
    utilise_hist = bool(p["utiliser_historique"] and hist is not None and len(hist))
    f_sol = {k: float(v) for k, v in prior.items()}
    c = pd.Series(1.0, index=pd.Index(sorted(base0["village_id"].unique()), name="village_id"))
    annee_test, annees_cal = None, []

    if utilise_hist:
        annees = sorted(hist["annee"].unique())
        if p["holdout"] and len(annees) >= 2:
            annee_test, annees_cal = annees[-1], annees[:-1]
        else:
            annees_cal = annees
        h_cal = hist[hist["annee"].isin(annees_cal)]
        if p["calibrer_intensite_village"]:
            c.update(_intensite_village(base0, h_cal, prior))
        bc = base0.merge(c.rename("c").reset_index(), on="village_id")
        bc["b"] = bc["base_kg"] * bc["c"]
        B = bc.groupby(["famille", "periode"])["b"].sum()
        hh = h_cal.merge(base0[["village_id", "produit_id", "famille"]].drop_duplicates(),
                         on=["village_id", "produit_id"])
        H = hh.groupby(["famille", "annee", "periode"])["quantite_kg"].sum().to_dict()
        fam_cal = sorted({g for g, _, _ in H})
        if len(fam_cal) < len(familles):
            avert.append("Familles sans historique (facteurs du prior conservés) : "
                         + ", ".join(sorted(set(familles) - set(fam_cal))))
        manquants = len(fam_cal) * len(pers) * len(annees_cal) - len(H)
        if manquants > 0:
            avert.append(f"{manquants} triplets (famille, année, période) absents de "
                         "l'historique : ignorés dans la calibration")
        Bc = B[B.index.get_level_values(0).isin(fam_cal)]
        sol, status, objectif = _calibrer(Bc, H, annees_cal, prior, pers, p)
        mode = "calibration_lp"
        if sol is None:
            meta = {"temps_resolution_s": round(time.perf_counter() - t0, 3), "objectif": None,
                    "mode": mode, "avertissements": avert}
            return {"status": status, "resultats": {}, "kpi": [], "graphiques": {}, "meta": meta}
        f_sol.update(sol)

    f_df = pd.DataFrame([(g, t, f_sol[(g, t)], float(prior[(g, t)])) for g in familles
                         for t in pers],
                        columns=["famille", "periode", "facteur", "facteur_prior"])
    cdf = c.rename("intensite").reset_index()

    # --- demande livrée
    d = base0.merge(f_df[["famille", "periode", "facteur"]], on=["famille", "periode"])
    d = d.merge(cdf, on="village_id", how="left")
    d["intensite"] = d["intensite"].fillna(1.0)
    pred_hist = d["base_kg"] * d["intensite"] * d["facteur"]          # sans marge ni scénario
    mult = (1 + p["taux_croissance_effectifs"]) * (1 + p["marge_securite"]) * p["coef_demande"]
    d["quantite_kg"] = (pred_hist * mult).round(3)
    demande = (d[["village_id", "produit_id", "periode", "quantite_kg"]]
               .sort_values(["village_id", "produit_id", "periode"]).reset_index(drop=True))

    # --- base de comparaison : moyenne mensuelle sans saison, sans intensité, sans marge
    # (calculée sur d lui-même : alignement garanti, pas de dépendance à l'ordre des lignes)
    d["moy_base"] = d.groupby(["village_id", "produit_id"])["base_kg"].transform("mean")
    d["demande_base"] = d["moy_base"] * (1 + p["taux_croissance_effectifs"]) * p["coef_demande"]

    # --- évaluation sur l'historique (année test, ou in-sample)
    cmp_rows, kpi_eval = [], []
    if utilise_hist:
        annees_ev = [annee_test] if annee_test is not None else annees_cal
        he = hist[hist["annee"].isin(annees_ev)]
        d["pm"] = pred_hist * (1 + p["marge_securite"])
        x = he.merge(d[["village_id", "produit_id", "periode", "pm", "moy_base"]],
                     on=["village_id", "produit_id", "periode"])
        if len(x) and x["quantite_kg"].sum() > 0:
            mm = _metriques(x["quantite_kg"], x["pm"])
            mb = _metriques(x["quantite_kg"], x["moy_base"])
            etiquette = f"année {annee_test} (hors calibration)" if annee_test else "in-sample"
            cmp_rows = [("WAPE (%)", mm["wape_pct"], mb["wape_pct"]),
                        ("Sous-estimation (% des besoins observés)",
                         mm["sous_estimation_pct"], mb["sous_estimation_pct"])]
            kpi_eval = [
                {"nom": "wape_modele_pct", "valeur": round(mm["wape_pct"], 2), "unite": "%",
                 "description": f"Erreur absolue pondérée du modèle, {etiquette}"},
                {"nom": "wape_base_pct", "valeur": round(mb["wape_pct"], 2), "unite": "%",
                 "description": "Erreur de la base (moyenne mensuelle sans saison)"},
                {"nom": "sous_estimation_modele_pct",
                 "valeur": round(mm["sous_estimation_pct"], 2), "unite": "%",
                 "description": "Part des besoins non couverts, modèle"},
                {"nom": "sous_estimation_base_pct",
                 "valeur": round(mb["sous_estimation_pct"], 2), "unite": "%",
                 "description": "Part des besoins non couverts, base"},
            ]
        else:
            avert.append("Évaluation impossible : aucune ligne d'historique commune avec la demande")

    # --- KPI de dimensionnement
    par_per = demande.groupby("periode")["quantite_kg"].sum()
    tot = float(par_per.sum())
    moyenne = float(par_per.mean()) if len(par_per) else 0.0
    kpi = [
        {"nom": "demande_annuelle_totale", "valeur": round(tot, 1), "unite": "kg",
         "description": "Demande totale sur l'horizon"},
        {"nom": "demande_mensuelle_pic", "valeur": round(float(par_per.max()), 1), "unite": "kg",
         "description": f"Mois le plus chargé : période {int(par_per.idxmax())}"},
        {"nom": "ratio_pic_moyenne",
         "valeur": round(float(par_per.max() / moyenne), 3) if moyenne > 0 else 0.0,
         "unite": "-", "description": "Pic mensuel / moyenne mensuelle (dimensionnement)"},
        {"nom": "nb_lignes_demande", "valeur": int(len(demande)), "unite": "-",
         "description": "Lignes de demande.csv"},
    ] + kpi_eval

    # --- graphiques (données seulement)
    ligne = pd.concat([
        par_per.rename("quantite_kg").reset_index().assign(serie="Modèle M2"),
        d.groupby("periode")["demande_base"].sum().rename("quantite_kg").reset_index()
        .assign(serie="Base (moyenne sans saison)")])
    par_fam = d.groupby(["famille", "periode"])["quantite_kg"].sum().reset_index()
    graph = {
        "demande_mensuelle": {"type": "line", "data": ligne,
                              "description": "Demande totale par période : modèle vs base"},
        "facteurs_saisonniers": {"type": "line", "data": f_df,
                                 "description": "Facteurs saisonniers calibrés vs prior"},
        "demande_par_village": {"type": "bar", "description": "Demande annuelle par village",
                                "data": demande.groupby("village_id")["quantite_kg"].sum()
                                .reset_index()},
        "demande_par_famille": {"type": "bar", "data": par_fam,
                                "description": "Demande par famille et période (empilé)"},
    }
    if cmp_rows:
        graph["comparaison_erreur"] = {
            "type": "bar", "description": "Erreur du modèle vs base",
            "data": pd.DataFrame(cmp_rows, columns=["indicateur", "modele", "base"])}

    resultats = {"demande": demande, "facteurs_saisonniers": f_df, "intensite_village": cdf}
    if cmp_rows:
        resultats["comparaison_base"] = pd.DataFrame(
            cmp_rows, columns=["indicateur", "modele", "base"]).round(3)
    meta = {"temps_resolution_s": round(time.perf_counter() - t0, 3), "objectif": objectif,
            "mode": mode, "annees_calibration": [int(a) for a in annees_cal],
            "annee_test": None if annee_test is None else int(annee_test),
            "avertissements": avert}
    return {"status": status, "resultats": resultats, "kpi": kpi, "graphiques": graph,
            "meta": meta}


# ----------------------------------------------------------------------------- CLI
def ecrire_sorties(res: dict, dossier) -> None:
    """Écrit demande.csv (contrat) dans `dossier`, le reste dans `dossier/complements/`."""
    if not res.get("resultats"):
        return
    dossier = Path(dossier)
    compl = dossier / "complements"
    compl.mkdir(parents=True, exist_ok=True)
    for nom, df in res["resultats"].items():
        cible = dossier if nom == "demande" else compl
        df.to_csv(cible / f"{nom}.csv", index=False, encoding="utf-8")
    pd.DataFrame(res["kpi"]).to_csv(compl / "kpi.csv", index=False, encoding="utf-8")


def comparer_scenarios(fichier=None, scenario_amont="base", racine=RACINE) -> pd.DataFrame:
    """Lance les scénarios propres à M2 (data/module_2/scenarios_m2.json)."""
    fichier = fichier or Path(racine) / "data/module_2/scenarios_m2.json"
    scen = json.loads(Path(fichier).read_text(encoding="utf-8"))
    e = charger_entrees(scenario_amont, racine)
    lignes = []
    for nom, over in scen.items():
        r = run(e, over)
        ecrire_sorties(r, Path(racine) / "outputs" / nom / "module_2")
        k = {x["nom"]: x["valeur"] for x in r["kpi"]}
        lignes.append({"scenario": nom, "status": r["status"], **k,
                       "temps_s": r["meta"]["temps_resolution_s"]})
    out = pd.DataFrame(lignes)
    dest = Path(racine) / "outputs"
    dest.mkdir(parents=True, exist_ok=True)
    out.to_csv(dest / "comparaison_scenarios_module_2.csv", index=False, encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Exécute M2 (écrit outputs/<scenario>/module_2/)")
    ap.add_argument("--scenario", default="base",
                    help="nom du scénario partagé (scenarios/<nom>.json) et du dossier outputs")
    ap.add_argument("--params", help="fichier JSON de paramètres (prioritaire sur le scénario)")
    ap.add_argument("--compare", action="store_true", help="compare les scénarios de M2")
    ap.add_argument("--test", action="store_true", help="force les fichiers d'entrée factices")
    a = ap.parse_args()
    if a.compare:
        print(comparer_scenarios(scenario_amont=a.scenario).to_string(index=False))
    else:
        over = charger_scenario(a.scenario)
        if a.params:
            over.update(json.loads(Path(a.params).read_text(encoding="utf-8")))
        r = run(charger_entrees(a.scenario, forcer_test=a.test), over)
        ecrire_sorties(r, RACINE / "outputs" / a.scenario / "module_2")
        print(r["status"], r["meta"])
        for k in r["kpi"]:
            print(f"  {k['nom']:32s} {k['valeur']} {k['unite']}")