"""Tests du module M7. Lancer depuis la racine du dépôt :
    python tests/test_module_7.py        (ou : pytest tests/test_module_7.py)
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from modules.module_7 import ENTREES, preparer, resoudre, run


def mini_donnees(demande_c=500):
    """Cas minuscule vérifiable à la main (données SYNTHETIQUES de test).
    Dépôt D, villages A, B, C ; 2 camions de 800 kg ; 1 DT/km ; 10 DT fixes."""
    base = {("D", "A"): 10, ("D", "B"): 20, ("D", "C"): 15,
            ("A", "B"): 8, ("A", "C"): 12, ("B", "C"): 9}
    dist = {}
    for (i, j), v in base.items():
        dist[i, j] = dist[j, i] = v
    noeuds = ["D", "A", "B", "C"]
    villages = ["A", "B", "C"]
    return {
        "periode": 1, "depot": "D", "villages": villages, "noeuds": noeuds,
        "camions": ["K1", "K2"], "d": {"A": 300, "B": 400, "C": demande_c},
        "Q": {"K1": 800, "K2": 800}, "cout_km": {"K1": 1, "K2": 1},
        "F": {"K1": 10, "K2": 10}, "dist": dist,
        "duree_h": {k: v / 60 for k, v in dist.items()},
        "service_h": {v: 0.5 for v in villages},
        "debut": {v: 0.0 for v in villages}, "fin": {v: 24.0 for v in villages},
        "depart_h": 7.0, "retour_max_h": 19.0,
        "arcs": [(i, j) for i in noeuds for j in noeuds if i != j]}


def test_cas_minuscule_calcule_a_la_main():
    # Meilleur choix à la main : {A,B} et {C} -> (10+8+20)+(15+15)+20 = 88 DT
    res = resoudre(mini_donnees())
    assert res["status"] == "OPTIMAL"
    assert abs(res["objectif"] - 88.0) < 1e-6
    groupes = {}
    for t in res["tournees"]:
        groupes.setdefault(t["tournee_id"], set()).add(t["village_id"])
    assert sorted(map(sorted, groupes.values())) == [["A", "B"], ["C"]]


def test_cas_infaisable():
    # Village C de 900 kg > capacité maximale (800 kg) : aucune solution
    res = resoudre(mini_donnees(demande_c=900))
    assert res["status"] == "INFAISABLE"
    assert res["tournees"] == []


def charger_reel():
    return {n: pd.read_csv(s["fichier"])[s["colonnes"]] for n, s in ENTREES.items()}


def test_contrat_et_contraintes_sur_donnees_par_defaut():
    entrees = charger_reel()
    debut = time.time()
    sortie = run(entrees, {"periodes": [1], "time_limit": 60})
    assert time.time() - debut < 60                     # résolution en moins d'une minute
    assert sortie["status"] == "OPTIMAL"
    t = sortie["resultats"]["tournees"]
    c = sortie["resultats"]["couts_transport"]
    assert list(t.columns) == ["tournee_id", "vehicule_id", "site_id", "ordre", "village_id",
                               "heure_arrivee", "heure_depart", "quantite_kg"]
    assert list(c.columns) == ["site_id", "periode", "distance_totale_km",
                               "duree_totale_h", "cout_total_dt"]
    donnees = preparer(entrees, 1)
    assert sorted(t["village_id"]) == donnees["villages"]          # chaque village une fois
    assert abs(t["quantite_kg"].sum() - sum(donnees["d"].values())) < 1   # tout est livré
    r = sortie["resultats"]["resume_tournees"]
    assert (r["charge_kg"] <= r["capacite_kg"] + 1e-6).all()       # capacités respectées
    assert r["retour_ok"].all() and r["fenetres_ok"].all()         # contraintes de temps
    assert {"cout_total", "economie_vs_base"} <= {k["nom"] for k in sortie["kpi"]}


if __name__ == "__main__":
    for nom, fonction in list(globals().items()):
        if nom.startswith("test_"):
            fonction()
            print("OK   ", nom)
    print("Tous les tests passent.")
