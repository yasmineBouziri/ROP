"""Accueil : tableau de bord global (Guide IHM §11 et maquette de référence)."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from config.settings import DATA_DIR, OUTPUTS_DIR, SCENARIOS_DIR, UI_DIR
from ui.components.badge_statut import badge_html
from ui.components.bloc_section import barre_titre_section, carte_contenu
from ui.components.carte_kpi import barre_kpi_unifiee, formater
from ui.components.entete_module import entete_module
from ui.components.messages import afficher_donnees_indisponibles
from ui.components.navigation_principale import MODULES
from ui.components.tableaux import afficher_tableau
from ui.theme import icone

# ----------------------------------------------------------------------------- En-tête
entete_module(
    0,
    "Tableau de bord général",
    "Vue d'ensemble des huit modules d'optimisation et des ressources disponibles (aucun solveur lancé automatiquement).",
    "dashboard",
    "pret",
    "Plateforme prête",
)

# ----------------------------------------------------------------------------- Indicateurs de disponibilité
barre_titre_section("Indicateurs de disponibilité de la plateforme", "monitoring", espace_haut=False)

nb_pages_modules = sum(
    1 for fichier, *_ in MODULES.values() if (UI_DIR / "pages" / fichier).exists()
)
nb_sorties_base = sum(
    1
    for num in MODULES
    if (OUTPUTS_DIR / "base" / f"module_{num}").exists()
    and any((OUTPUTS_DIR / "base" / f"module_{num}").glob("*.csv"))
)
nb_fichiers_donnees = len(list(DATA_DIR.rglob("*.csv"))) if DATA_DIR.exists() else 0
nb_scenarios = len(list(SCENARIOS_DIR.glob("*.json"))) if SCENARIOS_DIR.exists() else 0

barre_kpi_unifiee(
    [
        {"titre": "Pages modules intégrées", "valeur": f"{nb_pages_modules} / {len(MODULES)}"},
        {
            "titre": "Modules avec sorties (base)",
            "valeur": f"{nb_sorties_base} / {len(MODULES)}" if nb_sorties_base > 0 else "—",
            "complement": "Aucun module résolu" if nb_sorties_base == 0 else "",
        },
        {
            "titre": "Fichiers de données CSV",
            "valeur": formater(nb_fichiers_donnees) if nb_fichiers_donnees > 0 else "—",
            "complement": "Aucune donnée chargée" if nb_fichiers_donnees == 0 else "",
        },
        {
            "titre": "Scénarios enregistrés",
            "valeur": formater(nb_scenarios) if nb_scenarios > 0 else "—",
            "complement": "Aucun scénario JSON" if nb_scenarios == 0 else "",
        },
    ]
)

# ----------------------------------------------------------------------------- Accès rapide et état des modules (sans carte englobante)
barre_titre_section("Accès rapide et état des modules (M1 à M8)", "apps")
pages_nav = st.session_state.get("_pages_nav", {})

for rangee in (range(0, 4), range(4, 8)):
    cols = st.columns(4, gap="medium")
    modules_liste = list(MODULES.items())
    for col_idx, mod_idx in enumerate(rangee):
        num, (fichier, _, _, ic, nom, desc) = modules_liste[mod_idx]
        dossier_sortie = OUTPUTS_DIR / "base" / f"module_{num}"
        sorties = sorted(dossier_sortie.glob("*.csv")) if dossier_sortie.exists() else []
        page_existe = (UI_DIR / "pages" / fichier).exists()

        if sorties:
            code, lib = "pret", f"{len(sorties)} sortie(s) CSV"
        elif page_existe:
            code, lib = "donnees_manquantes", "Page prête · sans sortie"
        else:
            code, lib = "a_venir", "En attente d'intégration"

        with cols[col_idx]:
            with st.container(key=f"sos_mod_item_{num}", border=True):
                st.markdown(
                    f'<div class="mod-grid-card">'
                    f'<div class="mod-grid-top">'
                    f'<div class="mod-grid-ico">{icone(ic)}</div>'
                    f'<div>'
                    f'<div class="mod-grid-title">M{num} — {html.escape(nom)}</div>'
                    f'<div class="mod-grid-desc">{html.escape(desc)}</div>'
                    f'</div>'
                    f'</div>'
                    f'<div class="mod-grid-foot">{badge_html(code, lib)}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                if fichier in pages_nav:
                    st.page_link(
                        pages_nav[fichier],
                        label=f"Ouvrir M{num}",
                        icon=":material/arrow_forward:",
                        width="stretch",
                    )

# ----------------------------------------------------------------------------- Dernières exécutions
barre_titre_section("Dernières exécutions", "history")
with carte_contenu("acc_hist"):
    historique = st.session_state.get("historique", [])
    if historique:
        afficher_tableau(pd.DataFrame(historique[::-1][:10]))
    else:
        afficher_donnees_indisponibles(
            "Aucune optimisation exécutée pendant cette session. Ouvrez un module pour lancer un calcul."
        )
