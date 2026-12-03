"""Gabarit commun des pages modules sans cartes imbriquées (st.columns, jamais st.sidebar)."""

from __future__ import annotations

from typing import Callable

import pandas as pd
import streamlit as st

from ui.components.bloc_comparaison import bloc_comparaison
from ui.components.bloc_dependances import bloc_dependances
from ui.components.bloc_section import (
    barre_titre_section,
    bouton_resoudre,
    carte_contenu,
)
from ui.components.carte_kpi import barre_kpi_unifiee
from ui.components.entete_module import entete_module
from ui.components.messages import afficher_donnees_indisponibles
from ui.components.navigation_module import navigation_module


def rendre_page_module(
    numero: int,
    nom: str,
    description: str,
    *,
    icone_mod: str,
    integre: bool = True,
    chemin_fichier_module: str | None = None,
    statut_code: str = "a_venir",
    libelle_statut: str | None = None,
    message_etat: str | None = None,
    dependances: list[dict] | None = None,
    libelles_dep: dict[str, str] | None = None,
    producteurs_dep: dict[str, str] | None = None,
    render_parametres: Callable[[], None] | None = None,
    render_actions_gauche: Callable[[], None] | None = None,
    render_resultats: Callable[[], None] | None = None,
    scenarios_comp: list[str] | None = None,
    sur_comparer: Callable[[str, list[str]], pd.DataFrame | None] | None = None,
    render_comparaison: Callable[[], None] | None = None,
    peut_resoudre: bool = False,
    on_resoudre: Callable[[], None] | None = None,
    section_active: str = "optimisation",
) -> None:
    """Rend la structure commune d'une page module sans imposer la logique métier."""
    col_nav, col_contenu = st.columns([2.2, 8.2], gap="large")

    with col_nav:
        navigation_module(numero, nom, icone_mod, section_active=section_active)

    with col_contenu:
        statut_final = statut_code if integre else "a_venir"
        lib_final = libelle_statut if integre else (libelle_statut or "Module non intégré")
        entete_module(numero, nom, description, icone_mod, statut_final, lib_final)

        if not integre:
            afficher_donnees_indisponibles("Ce module sera disponible prochainement.")
            if chemin_fichier_module:
                st.caption(f"Emplacement attendu sur main : ui/pages/{chemin_fichier_module}")

        # ----------------------------------------------------------------- Section 1
        barre_titre_section("1. Scénario et hypothèses", "tune", ancre="optimisation", espace_haut=False)
        col_hyp, col_dep = st.columns([2.05, 1], gap="medium")
        with col_hyp:
            with carte_contenu(f"hyp_m{numero}"):
                if render_parametres is not None:
                    render_parametres()
                else:
                    afficher_donnees_indisponibles(
                        "Ce module sera disponible prochainement."
                        if not integre
                        else "Aucun paramètre configuré."
                    )
                c_gauche, c_droite = st.columns([1.4, 1], vertical_alignment="center")
                with c_gauche:
                    if render_actions_gauche is not None:
                        render_actions_gauche()
                with c_droite:
                    if bouton_resoudre(
                        desactive=not (integre and peut_resoudre),
                        cle=f"bouton_resoudre_m{numero}",
                    ) and on_resoudre is not None:
                        on_resoudre()

        with col_dep:
            bloc_dependances(
                f"m{numero}",
                message=message_etat
                or (
                    "En attente d'intégration sur la branche main. Aucun calcul automatique."
                    if not integre
                    else None
                ),
                dependances=dependances,
                libelles=libelles_dep,
                producteurs=producteurs_dep,
            )

        # ----------------------------------------------------------------- Section 2
        barre_titre_section("2. Résultats", "insights", ancre="resultats")
        if render_resultats is not None:
            render_resultats()
        else:
            barre_kpi_unifiee(
                [
                    {"titre": "Indicateur principal", "valeur": "—"},
                    {"titre": "Coût estimé", "valeur": "—"},
                    {"titre": "Taux de couverture", "valeur": "—"},
                    {"titre": "Temps de résolution", "valeur": "—"},
                ]
            )
            st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
            with carte_contenu(f"res_vide_m{numero}"):
                afficher_donnees_indisponibles(
                    "Les résultats ne sont pas encore disponibles. Lancez « Résoudre » après intégration du module."
                )

        # ----------------------------------------------------------------- Section 3 (toujours visible)
        if render_comparaison is not None:
            barre_titre_section("3. Comparaison des scénarios", "balance", ancre="comparaison")
            render_comparaison()
        else:
            bloc_comparaison(
                f"m{numero}",
                scenarios=scenarios_comp,
                sur_comparer=sur_comparer,
                desactive=not integre,
            )
