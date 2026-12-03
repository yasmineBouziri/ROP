"""Format commun du retour de run() (cadrage, section 6)."""

from __future__ import annotations


def kpi(nom: str, valeur, unite: str, description: str, valeur_base=None) -> dict:
    d = {"nom": nom, "valeur": valeur, "unite": unite, "description": description}
    if valeur_base is not None:
        d["valeur_base"] = valeur_base
    return d


def graphique(type_: str, data, description: str) -> dict:
    return {"type": type_, "data": data, "description": description}


def resultat(status: str, resultats: dict, kpis: list, graphiques: dict, meta: dict) -> dict:
    return {"status": status, "resultats": resultats, "kpi": kpis,
            "graphiques": graphiques, "meta": meta}
