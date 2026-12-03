"""Lance M3 et M4 sur le scénario de base et sur leurs scénarios, puis écrit les tableaux comparatifs.

Exécution (depuis la racine) :  python scripts/lancer_scenarios_m3_m4.py
Format commun d'un scénario (scenarios/<nom>.json) :
  {"nom", "description", "portee": "commun" | "module_X",
   "coefficients": {"demande", "cout_transport", "prix_denrees", "budget", "sites_fermes"},
   "modules": {"module_3": {...}, "module_4": {...}}}
Chaque scénario écrit dans outputs/<nom>/.
"""
import json
import sys
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from modules import module_3, module_4  # noqa: E402

SCENARIOS_M3 = ["base", "hausse_prix_denrees", "m3_secheresse_fruits_legumes", "m3_normes_renforcees",
                "m3_rupture_pates", "m3_normes_impossibles_infaisable"]
SCENARIOS_M4 = ["base", "hausse_prix_denrees", "m4_grossiste_indisponible", "m4_dons_doubles", "m4_baisse_demande"]


def lire_scenario(nom: str) -> dict:
    chemin = RACINE / "scenarios" / f"{nom}.json"
    if not chemin.exists():   # base.json absent : scénario de référence = données par défaut
        return {"nom": nom, "description": "Scénario de référence : données par défaut"}
    scn = json.loads(chemin.read_text(encoding="utf-8"))
    scn.setdefault("description", "")
    return scn


def kpi_dict(res: dict) -> dict:
    return {k["nom"]: k["valeur"] for k in res["kpi"]}


def main():
    lignes = []
    for nom in SCENARIOS_M3:
        scn = lire_scenario(nom)
        res = module_3.run(module_3.charger_entrees(RACINE, nom), module_3.params_scenario(scn))
        if res["resultats"]:
            module_3.sauvegarder_sorties(res, RACINE, nom)
        k = kpi_dict(res)
        lignes.append({"scenario": nom, "description": scn["description"], "statut": res["status"],
                       "cout_moyen_dt_jour": k.get("cout_moyen_enfant_jour"), "economie_vs_menu_actuel_pct": k.get("economie_vs_base"),
                       "normes_respectees": k.get("normes_respectees"), "nb_denrees": k.get("nb_denrees_utilisees"),
                       "temps_s": res["meta"]["temps_resolution_s"],
                       "diagnostic": "; ".join(res["meta"].get("diagnostic", [])[:4])})
    t3 = pd.DataFrame(lignes)
    base = t3.loc[t3.scenario == "base", "cout_moyen_dt_jour"].iloc[0]
    t3["ecart_vs_scenario_base_pct"] = (100 * (t3["cout_moyen_dt_jour"] / base - 1)).round(1)
    t3.to_csv(RACINE / "outputs" / "comparaison_scenarios_m3.csv", index=False, encoding="utf-8")

    lignes = []
    for nom in SCENARIOS_M4:
        scn = lire_scenario(nom)
        entrees = module_4.charger_entrees(RACINE, nom)
        res = module_4.run(entrees, module_4.params_scenario(scn, module_4.demande_fictive(entrees)))
        if res["resultats"]:
            module_4.sauvegarder_sorties(res, RACINE, nom)
        k = kpi_dict(res)
        lignes.append({"scenario": nom, "description": scn["description"], "statut": res["status"],
                       "cout_total_dt": k.get("cout_total_achats"), "cout_base_dt": k.get("cout_base"),
                       "economie_vs_base_pct": k.get("economie_vs_base"), "remises_dt": k.get("remises_obtenues"),
                       "budget_utilise_pct": k.get("budget_utilise"),
                       "nb_fournisseurs": k.get("nb_fournisseurs_actifs"), "temps_s": res["meta"]["temps_resolution_s"],
                       "diagnostic": "; ".join(res["meta"].get("diagnostic", [])[:4])})
    t4 = pd.DataFrame(lignes)
    t4.to_csv(RACINE / "outputs" / "comparaison_scenarios_m4.csv", index=False, encoding="utf-8")

    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(t3.drop(columns=["description"]).to_string(index=False))
        print()
        print(t4.drop(columns=["description"]).to_string(index=False))


if __name__ == "__main__":
    main()
