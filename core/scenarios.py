"""Scénarios : fichiers JSON dans scenarios/.

Format :
{
  "nom": "base",
  "description": "...",
  "coefficients": {"demande": 1.0, "cout_transport": 1.0, "prix_denrees": 1.0,
                   "budget": 1.0, "sites_fermes": []},
  "modules": {"module_1": {"budget_investissement_dt": 150000}}
}
``sites_fermes`` : liste de sites fermés sur tout l'horizon, ou
dictionnaire {site_id: [periodes]} pour une panne temporaire.
"""

from __future__ import annotations

import json
import re
import unicodedata

from config.settings import SCENARIOS_DIR


def lister_scenarios(module_id: int | None = None) -> list[str]:
    """Noms des scénarios ; avec ``module_id``, seulement ceux qui le concernent.

    Un scénario concerne le module s'il porte des coefficients communs ou une
    section ``modules.module_X``, et si sa ``portee`` (facultative) est
    ``commun`` ou ``module_X``.
    """
    noms = []
    for chemin in sorted(SCENARIOS_DIR.glob("*.json")):
        if module_id is not None:
            with open(chemin, encoding="utf-8") as f:
                brut = json.load(f)
            cle = f"module_{module_id}"
            if brut.get("portee", "commun") not in ("commun", cle):
                continue
            if "coefficients" not in brut and cle not in brut.get("modules", {}):
                continue
        noms.append(chemin.stem)
    return noms


def charger_scenario(nom: str) -> dict:
    with open(SCENARIOS_DIR / f"{nom}.json", encoding="utf-8") as f:
        scenario = json.load(f)
    scenario.setdefault("nom", nom)
    scenario.setdefault("coefficients", {})
    scenario.setdefault("modules", {})
    return scenario


def params_module(scenario: dict, module_id: int) -> dict:
    """Coefficients communs + surcharges propres au module."""
    params = dict(scenario.get("coefficients", {}))
    params.update(scenario.get("modules", {}).get(f"module_{module_id}", {}))
    return params


def nom_fichier_scenario(libelle: str) -> str:
    """« Hausse coût transport » -> « hausse_cout_transport » (minuscules, sans accents)."""
    sans_accents = unicodedata.normalize("NFKD", libelle).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", sans_accents.lower()).strip("_")


def enregistrer_scenario(libelle: str, description: str, coefficients: dict, module_id: int,
                         params_module_: dict) -> str:
    """Écrit scenarios/<nom>.json ; refuse d'écraser un scénario existant."""
    nom = nom_fichier_scenario(libelle)
    if not nom:
        raise ValueError("Nom de scénario vide.")
    chemin = SCENARIOS_DIR / f"{nom}.json"
    if chemin.exists():
        raise FileExistsError(f"Le scénario « {nom} » existe déjà.")
    contenu = {"nom": nom, "description": description, "portee": f"module_{module_id}",
               "coefficients": coefficients, "modules": {f"module_{module_id}": params_module_}}
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(contenu, f, ensure_ascii=False, indent=2)
    return nom
