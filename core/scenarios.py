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

from config.settings import SCENARIOS_DIR


def lister_scenarios() -> list[str]:
    return sorted(p.stem for p in SCENARIOS_DIR.glob("*.json"))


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
