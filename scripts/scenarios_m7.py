"""Lance M7 sur plusieurs scénarios et compare leurs KPI."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from config.settings import OUTPUTS_DIR, SCENARIOS_DIR, get_module_output_dir
from modules.module_7 import appliquer_scenario, charger_entrees, run

SCENARIOS = ["base7", "hausse_cout_transport7", "baisse_demande7", "panne_vehicule"]


entrees = charger_entrees("base7")
lignes = []
for nom in SCENARIOS:
    with open(SCENARIOS_DIR / f"{nom}.json", encoding="utf-8") as f:
        scenario = json.load(f)
    sortie = run(appliquer_scenario(entrees, scenario), {"time_limit": 60, "mip_gap": 0.01})

    dossier = get_module_output_dir(nom, 7)
    dossier.mkdir(parents=True, exist_ok=True)
    for fichier, df in sortie["resultats"].items():
        df.to_csv(dossier / f"{fichier}.csv", index=False)

    kpi = {k["nom"]: k["valeur"] for k in sortie["kpi"]}
    n = sortie["meta"]["periodes_resolues"]
    infaisables = [i + 1 for i, s in enumerate(sortie["meta"]["statuts"]) if s != "OPTIMAL"]
    lignes.append({
        "scenario": nom, "statut": sortie["status"], "periodes_resolues": n,
        "periodes_infaisables": " ".join(map(str, infaisables)) or "-",
        "cout_total_dt": kpi.get("cout_total"),
        "cout_moyen_mensuel_dt": round(kpi["cout_total"] / n, 1) if n else None,
        "cout_base_dt": kpi.get("cout_solution_base"),
        "economie_vs_base_pct": kpi.get("economie_vs_base"),
        "distance_km": kpi.get("distance_totale"),
        "nb_tournees": kpi.get("nb_tournees"),
        "remplissage_pct": kpi.get("taux_remplissage_moyen"),
    })
    print("Scenario termine :", nom, "|", sortie["status"], flush=True)

tab = pd.DataFrame(lignes)
ref = tab.loc[tab["scenario"] == "base7", "cout_moyen_mensuel_dt"].iloc[0]
tab["variation_cout_mensuel_vs_base_pct"] = (100 * (tab["cout_moyen_mensuel_dt"] / ref - 1)).round(1)
tab.to_csv(OUTPUTS_DIR / "comparaison_scenarios_m7.csv", index=False)
print("\n" + tab.T.to_string(header=False))
