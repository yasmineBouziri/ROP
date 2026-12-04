"""Lecture des entrées déclarées (ENTREES) et sauvegarde des sorties.

Convention pour le champ ``source`` d'une entrée :
- ``data/...``     : fichier de référence, relatif à la racine du projet ;
- ``outputs/...``  : sortie d'un autre module, lue dans outputs/<scenario>/... .

Clés optionnelles d'une entrée :
- ``secours``    : fichier factice utilisé tant que la sortie amont n'existe pas ;
- ``optionnel``  : True si le module sait fonctionner sans ce fichier (valeur None).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from config.settings import OUTPUTS_DIR, PROJECT_ROOT, get_module_output_dir


class ErreurEntree(ValueError):
    """Fichier absent ou colonnes manquantes."""


def resoudre_chemin(source: str, scenario: str = "base") -> Path:
    if source.startswith("outputs/"):
        return OUTPUTS_DIR / scenario / source[len("outputs/"):]
    return PROJECT_ROOT / source


def lire_csv(chemin: Path | str, colonnes: list[str] | None = None, nom: str = "") -> pd.DataFrame:
    df = pd.read_csv(chemin, encoding="utf-8")
    df.columns = [c.strip().lower() for c in df.columns]
    if colonnes:
        manquantes = [c for c in colonnes if c not in df.columns]
        if manquantes:
            raise ErreurEntree(f"{nom or chemin} : colonnes manquantes {manquantes}")
        df = df[colonnes]
    return df


def charger_entrees(entrees_declarees: dict, scenario: str = "base",
                    fichiers_importes: dict | None = None) -> dict:
    """Charge chaque entrée déclarée et ne garde que les colonnes déclarées.

    ``fichiers_importes`` : {nom_entree: chemin ou objet fichier} pour remplacer
    une entrée par un fichier importé depuis l'IHM.
    Chaque DataFrame porte sa provenance dans ``df.attrs["source"]``.
    """
    fichiers_importes = fichiers_importes or {}
    resultat = {}
    for nom, decl in entrees_declarees.items():
        colonnes = decl.get("colonnes")
        if nom in fichiers_importes and fichiers_importes[nom] is not None:
            df = lire_csv(fichiers_importes[nom], colonnes, nom)
            df.attrs["source"] = "import"
            resultat[nom] = df
            continue
        candidats = [resoudre_chemin(decl["source"], scenario)]
        if scenario != "base" and decl["source"].startswith("outputs/"):
            candidats.append(resoudre_chemin(decl["source"], "base"))
        if decl.get("secours"):
            candidats.append(resoudre_chemin(decl["secours"], scenario))
        chemin = next((c for c in candidats if c.exists()), None)
        if chemin is None:
            if decl.get("optionnel"):
                resultat[nom] = None
                continue
            raise ErreurEntree(f"{nom} : aucun fichier trouvé parmi {[str(c) for c in candidats]}")
        df = lire_csv(chemin, colonnes, nom)
        df.attrs["source"] = str(chemin.relative_to(PROJECT_ROOT))
        resultat[nom] = df
    return resultat


def sauvegarder_sorties(resultats: dict, module_id: int, scenario: str = "base") -> list[Path]:
    """Écrit chaque DataFrame de ``resultats`` dans outputs/<scenario>/module_X/<nom>.csv."""
    dossier = get_module_output_dir(scenario, module_id)
    dossier.mkdir(parents=True, exist_ok=True)
    chemins = []
    for nom, df in resultats.items():
        if isinstance(df, pd.DataFrame):
            chemin = dossier / f"{nom}.csv"
            df.to_csv(chemin, index=False, encoding="utf-8")
            chemins.append(chemin)
    return chemins


def etat_entrees(entrees_declarees: dict, scenario: str = "base") -> list[dict]:
    """État de chaque entrée sans la lire (bloc « Dépendances » de l'IHM).

    ``etat`` vaut ``ok`` (fichier principal présent), ``secours`` (fichier
    factice utilisé), ``optionnel_absent`` ou ``manquant``.
    """
    etats = []
    for nom, decl in entrees_declarees.items():
        principal = resoudre_chemin(decl["source"], scenario)
        repli_base = (
            resoudre_chemin(decl["source"], "base")
            if scenario != "base" and decl["source"].startswith("outputs/")
            else None
        )
        secours = resoudre_chemin(decl["secours"], scenario) if decl.get("secours") else None
        if principal.exists():
            etat, chemin = "ok", principal
        elif repli_base is not None and repli_base.exists():
            etat, chemin = "ok", repli_base
        elif secours is not None and secours.exists():
            etat, chemin = "secours", secours
        else:
            etat, chemin = ("optionnel_absent" if decl.get("optionnel") else "manquant"), principal
        etats.append({"nom": nom, "source": decl["source"], "etat": etat,
                      "chemin": str(chemin.relative_to(PROJECT_ROOT))})
    return etats
