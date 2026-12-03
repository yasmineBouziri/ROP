import pandas as pd
from config.settings import get_module_output_dir
from modules.module_7 import ENTREES, run


def charger(spec):
    """Lit les CSV déclarés dans ENTREES et garde seulement les colonnes utiles."""
    return {nom: pd.read_csv(s["fichier"])[s["colonnes"]] for nom, s in spec.items()}


entrees = charger(ENTREES)
sortie = run(entrees, {"time_limit": 60, "mip_gap": 0.01})

# Sauvegarde des fichiers du contrat (le module lui-même n'écrit rien)
dossier = get_module_output_dir("base", 7)
dossier.mkdir(parents=True, exist_ok=True)
for nom, df in sortie["resultats"].items():
    df.to_csv(dossier / f"{nom}.csv", index=False)

print("Statut global :", sortie["status"])
print("Periodes resolues :", sortie["meta"]["periodes_resolues"], "/ 12")
print("Temps total :", sortie["meta"]["temps_resolution_s"], "s")
print("Cout annuel :", sortie["meta"]["objectif"], "DT")
print("\nFichiers ecrits dans :", dossier)
print("\n--- couts_transport.csv ---")
print(sortie["resultats"]["couts_transport"].to_string(index=False))
print("\n--- KPI ---")
for k in sortie["kpi"]:
    print(f"{k['nom']:<24} {k['valeur']:>10} {k['unite']}")
print("\nGraphiques disponibles :", list(sortie["graphiques"]))
r = sortie["resultats"]["resume_tournees"]
print("\nTournees avec retour apres la limite :", int((~r["retour_ok"]).sum()), "/", len(r))
print("Tournees avec une fenetre non respectee :", int((~r["fenetres_ok"]).sum()), "/", len(r))
