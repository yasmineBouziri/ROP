"""Carte blanche indépendante « Dépendances » (Guide IHM §9.2)."""

from __future__ import annotations

import html

import streamlit as st

from ui.components.bloc_section import carte_contenu, sous_titre
from ui.theme import C, icone

_ETATS_DEP = {
    "ok": ("check_circle", C["vert"], "Disponible"),
    "secours": ("info", C["orange"], "Données de secours"),
    "optionnel_absent": ("radio_button_unchecked", C["gris"], "Optionnel absent"),
    "manquant": ("cancel", C["orange"], "Données manquantes"),
}


def afficher_dependances(
    dependances: list[dict],
    libelles: dict[str, str] | None = None,
    producteurs: dict[str, str] | None = None,
) -> bool:
    """Affiche l'état réel de chaque dépendance et retourne True si aucune ne manque."""
    if not dependances:
        st.markdown(
            f'<div class="sos-empty-state">{icone("info")}'
            f'<span>Aucune dépendance déclarée pour le moment.</span></div>',
            unsafe_allow_html=True,
        )
        return False

    libelles = libelles or {}
    producteurs = producteurs or {}
    pret = True
    lignes = []
    for dep in dependances:
        nom = str(dep.get("nom", ""))
        etat = str(dep.get("etat", "manquant"))
        if etat == "manquant":
            pret = False
        ic, coul, defaut_txt = _ETATS_DEP.get(etat, _ETATS_DEP["manquant"])
        prod = producteurs.get(nom)
        sous_txt = str(dep.get("chemin", dep.get("source", "—")))
        if prod:
            sous_txt = f"{prod} · {sous_txt}"
        titre = libelles.get(nom, nom)
        lignes.append(
            f'<div class="dep">'
            f'{icone(ic, coul)}'
            f'<div><b>{html.escape(titre)}</b> — {html.escape(defaut_txt)}'
            f'<small>{html.escape(sous_txt)}</small></div>'
            f'</div>'
        )
    st.markdown("".join(lignes), unsafe_allow_html=True)
    return pret


def bloc_dependances(
    cle: str,
    *,
    message: str | None = None,
    dependances: list[dict] | None = None,
    libelles: dict[str, str] | None = None,
    producteurs: dict[str, str] | None = None,
) -> bool:
    """Rend la carte blanche indépendante « Dépendances » sans bandeau bleu intégré."""
    with carte_contenu(f"etat_{cle}"):
        sous_titre("Dépendances", "account_tree")
        if message:
            st.markdown(
                f'<div style="color:{C["gris"]};font-size:0.86rem;line-height:1.4;'
                f'margin-bottom:6px;overflow-wrap:anywhere">{html.escape(message)}</div>',
                unsafe_allow_html=True,
            )
        if dependances is not None:
            return afficher_dependances(dependances, libelles=libelles, producteurs=producteurs)
        return False
