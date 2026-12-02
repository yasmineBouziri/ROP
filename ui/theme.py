"""Thème commun de l'IHM (guide IHM §3 et §5).

Les couleurs sont définies ici une seule fois ; .streamlit/config.toml en
reprend les quatre couleurs de base parce que Streamlit le lit avant le code.
Les valeurs sont indicatives (pas de charte officielle SOS).
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

COULEURS = {
    "bleu": "#1F5FAD",          # bleu SOS dominant : en-tête, navigation, titres
    "bleu_fonce": "#173F73",
    "bleu_clair": "#E8F0FA",
    "jaune": "#F6B91A",         # accent : élément actif, action principale
    "jaune_clair": "#FFF4D6",
    "fond": "#FFFDF8",          # fond crème
    "carte": "#FFFFFF",
    "texte": "#1B2B45",
    "gris": "#6B7A90",          # textes secondaires
    "gris_clair": "#E3E8F0",    # séparateurs
    "vert": "#2E9E5B",          # validation, état prêt
    "vert_clair": "#E3F5EA",
    "orange": "#E68A00",        # avertissements
    "orange_clair": "#FFF0DB",
    "rouge": "#D64545",         # erreurs, indisponibilités
    "rouge_clair": "#FDE7E7",
}
C = COULEURS

# Suite de couleurs des graphiques (bleu SOS d'abord, jaune en second)
PALETTE = [C["bleu"], C["jaune"], "#5B9BE0", "#9BB7D9", C["vert"], C["orange"], "#8A6FC2", C["gris"]]
POLICE = "Nunito, 'Segoe UI', sans-serif"

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@24,500,1,0');
.block-container {{ padding-top: 2.2rem; padding-bottom: 1rem; max-width: 1500px; }}
h1, h2, h3, h4 {{ color: {C['bleu_fonce']}; font-weight: 800; }}
.ms {{ font-family: 'Material Symbols Rounded'; font-weight: normal; font-style: normal;
       line-height: 1; letter-spacing: normal; text-transform: none; white-space: nowrap;
       -webkit-font-feature-settings: 'liga'; font-feature-settings: 'liga'; display: inline-block; }}

/* ---------- en-tête général ---------- */
.sos-entete {{ display: flex; align-items: center; gap: 14px; margin-bottom: .4rem; }}
.sos-logo {{ width: 52px; height: 52px; border-radius: 14px; background: {C['bleu']};
             color: #fff; display: flex; align-items: center; justify-content: center; }}
.sos-logo .ms {{ font-size: 32px; }}
.sos-titre {{ font-size: 1.65rem; font-weight: 800; color: {C['bleu_fonce']}; line-height: 1.1; }}
.sos-sous-titre {{ color: {C['gris']}; font-size: .95rem; }}

/* ---------- navigation principale ---------- */
.st-key-nav_principale {{ background: {C['bleu_clair']}; border-radius: 16px; padding: 6px 8px; gap: 6px; }}
.st-key-nav_principale [data-testid="stPageLink"] a {{
    background: #fff; border-radius: 999px; padding: 2px 10px; border: 1px solid {C['gris_clair']};
    box-shadow: 0 1px 2px rgba(23,63,115,.06); }}
.st-key-nav_principale [data-testid="stPageLink"] a:hover {{ border-color: {C['bleu']}; }}
.st-key-nav_principale [data-testid="stPageLink"] p {{ font-weight: 700; color: {C['bleu_fonce']}; font-size: .9rem; white-space: nowrap; }}
.st-key-nav_principale [class*="st-key-nav_actif"] [data-testid="stPageLink"] a {{
    background: {C['jaune']}; border-color: {C['jaune']}; }}
.st-key-nav_principale .st-key-nav_actif_accueil [data-testid="stPageLink"] a {{
    background: {C['bleu']}; border-color: {C['bleu']}; }}
.st-key-nav_principale .st-key-nav_actif_accueil [data-testid="stPageLink"] p,
.st-key-nav_principale .st-key-nav_actif_accueil [data-testid="stPageLink"] span {{ color: #fff; }}
.st-key-menu_outils button {{ background: {C['bleu']}; color: #fff; border: none; font-weight: 700; }}
.st-key-menu_outils button p {{ white-space: nowrap; }}
.st-key-menu_outils button:hover {{ background: {C['bleu_fonce']}; color: #fff; }}

/* ---------- en-tête de module ---------- */
.mod-entete {{ display: flex; align-items: center; gap: 18px; padding: 16px 22px; border-radius: 18px;
               background: linear-gradient(100deg, #fff 0%, {C['bleu_clair']} 100%);
               border: 1px solid {C['gris_clair']}; margin: .6rem 0 .8rem; }}
.mod-icone {{ width: 64px; height: 64px; border-radius: 16px; background: {C['bleu']}; color: #fff;
              display: flex; align-items: center; justify-content: center; flex-shrink: 0; }}
.mod-icone .ms {{ font-size: 40px; }}
.mod-titre {{ font-size: 1.7rem; font-weight: 800; color: {C['bleu_fonce']}; line-height: 1.15; }}
.mod-desc {{ color: {C['gris']}; }}
.mod-statut {{ margin-left: auto; }}

/* ---------- blocs (titre bleu) ---------- */
.bloc-titre {{ background: {C['bleu']}; color: #fff; font-weight: 800; font-size: 1.05rem;
               padding: 8px 16px; border-radius: 12px; margin: .4rem 0 .6rem;
               display: flex; align-items: center; gap: 8px; }}
.bloc-titre .ms {{ font-size: 22px; }}
.sous-titre {{ font-weight: 800; color: {C['bleu_fonce']}; margin: .2rem 0 .3rem;
               display: flex; align-items: center; gap: 6px; }}
.sous-titre .ms {{ font-size: 20px; color: {C['bleu']}; }}

/* ---------- badges de statut ---------- */
.badge {{ display: inline-flex; align-items: center; gap: 6px; padding: 4px 12px; border-radius: 999px;
          font-weight: 700; font-size: .9rem; }}
.badge .ms {{ font-size: 18px; }}

/* ---------- cartes KPI ---------- */
.kpi {{ background: #fff; border: 1px solid {C['gris_clair']}; border-radius: 16px; padding: 14px 16px;
        display: flex; align-items: center; gap: 14px; box-shadow: 0 2px 6px rgba(23,63,115,.05);
        height: 100%; }}
.kpi-icone {{ width: 48px; height: 48px; border-radius: 12px; display: flex; align-items: center;
              justify-content: center; flex-shrink: 0; }}
.kpi-icone .ms {{ font-size: 28px; }}
.kpi-nom {{ color: {C['gris']}; font-size: .9rem; }}
.kpi-valeur {{ font-size: 1.45rem; font-weight: 800; color: {C['bleu_fonce']}; line-height: 1.2; }}
.kpi-valeur small {{ display: block; font-size: .85rem; font-weight: 600; color: {C['gris']}; }}
.kpi-delta {{ font-size: .8rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }}
.kpi-ligne {{ display: flex; align-items: center; gap: 12px; padding: 9px 0;
              border-bottom: 1px solid {C['gris_clair']}; }}
.kpi-ligne:last-child {{ border-bottom: none; }}
.kpi-ligne .ms {{ font-size: 26px; color: {C['bleu']}; width: 32px; flex-shrink: 0; }}
.kpi-ligne .kpi-nom {{ font-size: .85rem; line-height: 1.2; }}
.kpi-ligne .kpi-valeur {{ font-size: 1.15rem; }}
.kpi-ligne .kpi-delta {{ margin-left: auto; }}

/* ---------- dépendances ---------- */
.dep {{ display: flex; align-items: flex-start; gap: 8px; padding: 3px 0; font-size: .93rem; }}
.dep .ms {{ font-size: 20px; }}
.dep small {{ color: {C['gris']}; display: block; }}

/* ---------- divers ---------- */
section[data-testid="stSidebar"] {{ width: 230px !important; min-width: 230px !important; }}
.st-key-bouton_resoudre button {{ color: {C['bleu_fonce']}; font-weight: 800; }}
.st-key-nav_interne [data-testid="stPageLink"] p {{ font-weight: 700; }}
.pied {{ display: flex; justify-content: space-between; color: {C['gris']}; font-size: .85rem;
         border-top: 1px solid {C['gris_clair']}; margin-top: 1.5rem; padding-top: .6rem; }}
</style>
"""


def appliquer_theme() -> None:
    """Injecte le CSS commun ; à appeler une fois par exécution (app.py)."""
    st.markdown(_CSS, unsafe_allow_html=True)


def icone(nom: str, couleur: str | None = None, taille: int | None = None) -> str:
    """Icône Material Symbols en HTML (même style partout)."""
    style = ";".join(s for s in (f"color:{couleur}" if couleur else "",
                                 f"font-size:{taille}px" if taille else "") if s)
    return f'<span class="ms" style="{style}">{nom}</span>'


def _modele_plotly() -> go.layout.Template:
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family=POLICE, color=C["texte"], size=13),
        colorway=PALETTE,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis=dict(gridcolor=C["gris_clair"], linecolor=C["gris_clair"], zeroline=False),
        yaxis=dict(gridcolor=C["gris_clair"], linecolor=C["gris_clair"], zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""),
        hoverlabel=dict(font_family=POLICE),
    )
    t.layout.legend.title = dict(text="")
    return t


pio.templates["sos"] = _modele_plotly()
pio.templates.default = "plotly_white+sos"
