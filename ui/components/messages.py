"""Messages d'état, alertes sobres sans image et contrôles d'import génériques."""

from __future__ import annotations

import html

import streamlit as st

from ui.theme import icone


def afficher_erreur(message: str, details: list[str] | None = None) -> None:
    """Affiche une erreur explicite (statut INFEASIBLE ou erreur d'entrée)."""
    st.error(message, icon=":material/error:")
    if details:
        with st.expander("Détails du diagnostic", expanded=False):
            for ligne in details:
                st.code(str(ligne), language=None)


def afficher_avertissement(message: str) -> None:
    """Affiche un avertissement non bloquant."""
    st.warning(message, icon=":material/warning:")


def afficher_succes(message: str) -> None:
    """Affiche un message de validation."""
    st.success(message, icon=":material/check_circle:")


def afficher_donnees_indisponibles(message: str = "Données non disponibles pour le moment.") -> None:
    """État vide sobre en alerte bleu clair avec pictogramme discret (Guide IHM §9)."""
    st.markdown(
        f'<div class="sos-empty-state">{icone("info")}<span>{html.escape(message)}</span></div>',
        unsafe_allow_html=True,
    )


def afficher_avertissements(avertissements: list[str] | None) -> None:
    """Affiche les avertissements remontés dans result['meta']."""
    if not avertissements:
        return
    for msg in avertissements:
        afficher_avertissement(str(msg))


def controles_import_csv(
    entrees_declarees: dict,
    cle_prefixe: str = "imp",
    nb_colonnes: int = 3,
) -> dict:
    """Affiche des champs d'import CSV optionnels pour remplacer les entrées par défaut."""
    if not entrees_declarees:
        afficher_donnees_indisponibles("Aucune entrée configurable pour ce module.")
        return {}

    imports = {}
    cols = st.columns(max(1, int(nb_colonnes)))
    for i, (nom, decl) in enumerate(entrees_declarees.items()):
        colonnes_txt = ", ".join(decl.get("colonnes", []))
        aide = f"Colonnes attendues : {colonnes_txt}" if colonnes_txt else None
        with cols[i % len(cols)]:
            imports[nom] = st.file_uploader(
                nom,
                type=["csv"],
                key=f"{cle_prefixe}_{nom}",
                help=aide,
            )
    return imports
