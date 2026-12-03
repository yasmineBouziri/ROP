"""En-tête général commun à toutes les pages (Guide IHM §2 et §7)."""

from __future__ import annotations

import streamlit as st

from ui.theme import C, icone

_DECO_ENTETE_SVG = f"""
<svg class="sos-entete-deco" width="320" height="58" viewBox="0 0 320 58" fill="none" xmlns="http://www.w3.org/2000/svg">
  <circle cx="170" cy="18" r="24" fill="{C['jaune']}" fill-opacity="0.22"/>
  <circle cx="205" cy="40" r="14" fill="{C['jaune']}" fill-opacity="0.32"/>
  <circle cx="255" cy="22" r="28" fill="{C['bleu_clair']}" fill-opacity="0.85"/>
  <path d="M10 46 Q95 10 185 38 T320 18" stroke="{C['jaune']}" stroke-opacity="0.50" stroke-width="2" fill="none"/>
  <path d="M40 54 Q145 20 235 44 T320 30" stroke="{C['bleu_bord']}" stroke-opacity="0.65" stroke-width="1.5" fill="none"/>
</svg>
"""


def entete_general() -> None:
    """Affiche l'identité SOS Resource Manager avec courbe et cercles décoratifs en haut à droite."""
    st.markdown(
        f'<div class="sos-entete">'
        f'{_DECO_ENTETE_SVG}'
        f'<div class="sos-entete-gauche">'
        f'<div class="sos-logo">{icone("family_restroom")}</div>'
        f'<div>'
        f'<div class="sos-titre">SOS Resource Manager</div>'
        f'<div class="sos-sous-titre">Une plateforme d\'aide à la décision</div>'
        f'</div>'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
