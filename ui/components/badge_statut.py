"""Badges de statut réutilisables (Guide IHM §4)."""

from __future__ import annotations

import html

import streamlit as st

from ui.theme import C, icone

# code -> (libellé par défaut, icône Material Symbols, couleur texte, couleur fond)
STATUTS = {
    "pret": ("Prêt à optimiser", "check_circle", C["vert"], C["vert_clair"]),
    "donnees_fictives": ("Prêt · données fictives", "info", C["orange"], C["orange_clair"]),
    "donnees_manquantes": ("Données manquantes", "warning", C["orange"], C["orange_clair"]),
    "en_cours": ("Résolution en cours", "hourglass_top", C["bleu"], C["bleu_clair"]),
    "optimal": ("Optimal", "verified", C["vert"], C["vert_clair"]),
    "limite_temps": ("Limite de temps atteinte", "timer", C["orange"], C["orange_clair"]),
    "infaisable": ("Infaisable", "block", C["rouge"], C["rouge_clair"]),
    "erreur": ("Erreur", "report", C["rouge"], C["rouge_clair"]),
    "a_venir": ("Page à venir", "schedule", C["gris"], C["gris_clair"]),
}

DEPUIS_SOLVEUR = {
    "OPTIMAL": "optimal",
    "TIME_LIMIT": "limite_temps",
    "SUBOPTIMAL": "limite_temps",
    "INFEASIBLE": "infaisable",
    "INF_OR_UNBD": "infaisable",
    "ERREUR": "erreur",
    "ERREUR_ENTREES": "donnees_manquantes",
}


def code_depuis_solveur(status: str) -> str:
    """Traduit un statut retourné par run() en code de badge."""
    return DEPUIS_SOLVEUR.get(str(status).upper(), "erreur")


def badge_html(code: str, libelle: str | None = None) -> str:
    """Construit le fragment HTML d'un badge de statut."""
    defaut, ic, coul, fond = STATUTS.get(code, STATUTS["erreur"])
    texte = html.escape(libelle or defaut)
    return (
        f'<span class="badge" style="color:{coul};background:{fond}">'
        f"{icone(ic)}{texte}</span>"
    )


def afficher_badge(code: str, libelle: str | None = None) -> None:
    """Affiche directement un badge de statut dans Streamlit."""
    st.markdown(badge_html(code, libelle), unsafe_allow_html=True)
