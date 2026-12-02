"""Badges de statut communs (guide IHM §4 : statut de la dernière résolution)."""

from __future__ import annotations

from ui.theme import C, icone

# code -> (libellé, icône, couleur du texte, couleur de fond)
STATUTS = {
    "pret": ("Prêt à optimiser", "check_circle", C["vert"], C["vert_clair"]),
    "donnees_fictives": ("Prêt · données fictives", "info", C["orange"], C["orange_clair"]),
    "donnees_manquantes": ("Données manquantes", "error", C["rouge"], C["rouge_clair"]),
    "en_cours": ("Résolution en cours", "hourglass_top", C["bleu"], C["bleu_clair"]),
    "optimal": ("Optimal", "verified", C["vert"], C["vert_clair"]),
    "limite_temps": ("Limite de temps atteinte", "timer", C["orange"], C["orange_clair"]),
    "infaisable": ("Infaisable", "block", C["rouge"], C["rouge_clair"]),
    "erreur": ("Erreur", "report", C["rouge"], C["rouge_clair"]),
    "a_venir": ("Page à venir", "schedule", C["gris"], C["gris_clair"]),
}

# Statut Gurobi renvoyé par run() -> code de badge
DEPUIS_SOLVEUR = {"OPTIMAL": "optimal", "TIME_LIMIT": "limite_temps",
                  "INFEASIBLE": "infaisable", "INF_OR_UNBD": "infaisable"}


def badge_html(code: str, libelle: str | None = None) -> str:
    texte, ic, coul, fond = STATUTS.get(code, STATUTS["erreur"])
    return (f'<span class="badge" style="color:{coul};background:{fond}">'
            f'{icone(ic)}{libelle or texte}</span>')


def code_depuis_solveur(status: str) -> str:
    return DEPUIS_SOLVEUR.get(status, "erreur")
