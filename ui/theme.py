"""Design System centralisé de SOS Resource Manager (Guide IHM §3, §5, §6 et §13).

Toutes les couleurs, typographies, rayons, ombres, espacements et règles CSS
communes sont définies ici une seule fois.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from ui.assets_config import lire_svg_background

COULEURS = {
    "bleu": "#1B4F9C",          # Bleu SOS principal
    "bleu_fonce": "#12336B",    # Bleu foncé (titres, en-tête menu gauche, Outils)
    "bleu_clair": "#EAF2FC",    # Bleu très clair (tags, lien actif, alertes douces)
    "bleu_bord": "#D5E2F2",     # Bordure bleutée discrète
    "jaune": "#F6C945",         # Jaune soleil (pilule active, bouton Résoudre)
    "jaune_hover": "#E6B427",
    "jaune_clair": "#FFF6D8",
    "ref_surligne": "#FFF8DC",  # Surlignage scénario de référence dans tableaux
    "fond": "#F6F9FD",          # Fond général clair
    "carte": "#FFFFFF",         # Fond des cartes
    "texte": "#182740",
    "gris": "#5B6678",          # Textes secondaires
    "gris_clair": "#E3E8F0",    # Bordures 1 px et séparateurs fins
    "vert": "#2E9E5B",          # Validations et états prêts
    "vert_clair": "#E6F6EC",
    "orange": "#F08A24",        # Avertissements et données manquantes
    "orange_clair": "#FFF2E2",
    "rouge": "#D64545",         # Erreurs critiques et infaisabilité
    "rouge_clair": "#FDECEC",
}
C = COULEURS

RAYONS = {
    "barre_titre": "10px",
    "carte": "14px",
    "bouton": "10px",
    "badge": "999px",
    "icone": "11px",
}
ESPACEMENTS = {
    "page_x": "32px",
    "section": "28px",
    "titre_carte": "14px",
    "carte": "18px",
}
OMBRES = {
    "carte": "0 2px 10px rgba(18, 51, 107, 0.05)",
    "menu_gauche": "0 4px 14px rgba(18, 51, 107, 0.08)",
    "nav": "0 2px 5px rgba(18, 51, 107, 0.07)",
    "actif": "0 3px 10px rgba(246, 201, 69, 0.34)",
}

PALETTE = [
    C["bleu"],
    C["jaune"],
    "#5B9BE0",
    "#9BB7D9",
    C["vert"],
    C["orange"],
    "#8A6FC2",
    C["gris"],
]

POLICE = "Nunito, 'Segoe UI', sans-serif"

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700;800&display=swap');
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@24,500,1,0');

html, body, .stApp {{
    font-family: {POLICE};
    color: {C['texte']};
    background-color: {C['fond']} !important;
}}
[data-testid="stAppViewContainer"] {{
    background: transparent !important;
    position: relative;
    z-index: 0;
}}
/* Masquage des éléments natifs Streamlit en doublon (header, hamburger, sidebar, footer) */
header[data-testid="stHeader"],
[data-testid="stToolbar"],
[data-testid="stDecoration"],
[data-testid="stSidebar"],
[data-testid="collapsedControl"],
#MainMenu,
footer {{
    display: none !important;
    visibility: hidden !important;
}}
/* Conteneur principal centré : 1440 px max, padding horizontal 32 px */
.block-container {{
    padding-top: 1rem !important;
    padding-bottom: 1.5rem !important;
    padding-left: {ESPACEMENTS['page_x']} !important;
    padding-right: {ESPACEMENTS['page_x']} !important;
    max-width: 1440px !important;
    position: relative;
    z-index: 1;
}}
[data-testid="stColumn"] {{
    min-width: 0 !important;
}}
h1, h2, h3, h4 {{
    color: {C['bleu_fonce']};
    font-weight: 800;
}}
.ms {{
    font-family: 'Material Symbols Rounded';
    font-weight: normal;
    font-style: normal;
    line-height: 1;
    letter-spacing: normal;
    text-transform: none;
    white-space: nowrap;
    -webkit-font-feature-settings: 'liga';
    font-feature-settings: 'liga';
    display: inline-block;
    vertical-align: middle;
}}

/* ---------- Couche SVG d'arrière-plan discrète ---------- */
[data-testid="stElementContainer"]:has(.sos-bg-layer) {{
    height: 0 !important;
    min-height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    overflow: visible !important;
}}
.sos-bg-layer {{
    position: fixed;
    inset: 0;
    z-index: -1;
    pointer-events: none;
    overflow: hidden;
}}
.sos-bg-layer svg {{
    width: 100%;
    height: 100%;
    display: block;
}}

/* ---------- En-tête général (non fixe, avec courbe jaune et cercles en haut à droite) ---------- */
.sos-entete {{
    position: relative;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 4px 2px 8px 2px;
    margin-bottom: 4px;
}}
.sos-entete-gauche {{
    display: flex;
    align-items: center;
    gap: 12px;
    position: relative;
    z-index: 1;
}}
.sos-logo {{
    width: 44px;
    height: 44px;
    border-radius: {RAYONS['icone']};
    background: linear-gradient(135deg, {C['bleu']} 0%, {C['bleu_fonce']} 100%);
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: {OMBRES['nav']};
    flex-shrink: 0;
}}
.sos-logo .ms {{
    font-size: 26px;
}}
.sos-titre {{
    font-size: 1.42rem;
    font-weight: 800;
    color: {C['bleu_fonce']};
    line-height: 1.08;
}}
.sos-sous-titre {{
    color: {C['gris']};
    font-size: 0.85rem;
    font-weight: 600;
}}
.sos-entete-deco {{
    position: absolute;
    right: 0;
    top: -4px;
    pointer-events: none;
}}

/* ---------- Barre de navigation horizontale reliée jusqu'au bouton Outils ---------- */
.st-key-barre_nav_globale {{
    position: relative;
    background: transparent;
    padding: 2px 0 12px 0;
    margin-bottom: 14px;
}}
.st-key-barre_nav_globale::before {{
    content: "";
    position: absolute;
    left: 18px;
    right: 18px;
    top: 17px;
    height: 2px;
    background: #CBD8EA;
    z-index: 0;
    pointer-events: none;
}}
.st-key-barre_nav_globale > [data-testid="stHorizontalBlock"] {{
    position: relative;
    z-index: 1;
}}
.st-key-nav_principale {{
    position: relative;
    display: flex;
    flex-wrap: wrap !important;
    align-items: center;
    gap: 8px !important;
    row-gap: 6px !important;
    padding: 0;
}}
.st-key-nav_principale [data-testid="stPageLink"] a {{
    background: {C['carte']};
    border-radius: {RAYONS['badge']};
    padding: 4px 10px !important;
    min-height: 32px !important;
    border: 1px solid {C['gris_clair']};
    box-shadow: {OMBRES['nav']};
    transition: border-color 0.15s ease;
}}
.st-key-nav_principale [data-testid="stPageLink"] a:hover {{
    border-color: {C['bleu']};
}}
.st-key-nav_principale [data-testid="stPageLink"] p {{
    font-weight: 600;
    color: {C['bleu_fonce']};
    font-size: 0.78rem !important;
    white-space: nowrap;
    line-height: 1.2 !important;
}}
.st-key-nav_principale [data-testid="stPageLink"] span[data-testid="stIconMaterial"] {{
    font-size: 16px !important;
    color: {C['bleu']};
}}
/* Élément actif : fond jaune #F6C945, texte bleu foncé #12336B (Accueil ET M1..M8) */
[class*="st-key-nav_actif"] [data-testid="stPageLink"] a {{
    background: {C['jaune']} !important;
    border-color: {C['jaune_hover']} !important;
    box-shadow: {OMBRES['actif']} !important;
}}
[class*="st-key-nav_actif"] [data-testid="stPageLink"] p,
[class*="st-key-nav_actif"] [data-testid="stPageLink"] span {{
    color: {C['bleu_fonce']} !important;
    font-weight: 700 !important;
}}

/* ---------- Menu Outils à droite ---------- */
.st-key-menu_outils,
.st-key-menu_outils_actif {{
    position: relative;
    z-index: 2;
}}
.st-key-menu_outils button,
.st-key-menu_outils button:focus,
.st-key-menu_outils button:active,
.st-key-menu_outils button[aria-expanded="true"] {{
    background: {C['bleu_fonce']} !important;
    color: #FFFFFF !important;
    border: 1px solid {C['bleu_fonce']} !important;
    border-radius: {RAYONS['badge']} !important;
    min-height: 32px !important;
    padding: 4px 13px !important;
    font-weight: 700 !important;
    box-shadow: {OMBRES['nav']};
}}
.st-key-menu_outils button:hover {{
    background: {C['bleu']} !important;
}}
.st-key-menu_outils button p,
.st-key-menu_outils button span,
.st-key-menu_outils button svg {{
    color: #FFFFFF !important;
    fill: #FFFFFF !important;
    font-size: 0.79rem !important;
    white-space: nowrap;
}}
.st-key-menu_outils_actif button,
.st-key-menu_outils_actif button:focus,
.st-key-menu_outils_actif button:active,
.st-key-menu_outils_actif button[aria-expanded="true"] {{
    background: {C['jaune']} !important;
    color: {C['bleu_fonce']} !important;
    border: 1px solid {C['jaune_hover']} !important;
    border-radius: {RAYONS['badge']} !important;
    min-height: 32px !important;
    padding: 4px 13px !important;
    font-weight: 700 !important;
}}
.st-key-menu_outils_actif button p,
.st-key-menu_outils_actif button span,
.st-key-menu_outils_actif button svg {{
    color: {C['bleu_fonce']} !important;
    fill: {C['bleu_fonce']} !important;
    font-size: 0.79rem !important;
    white-space: nowrap;
}}

@media (max-width: 1360px) {{
    .block-container {{
        padding-left: 1.15rem !important;
        padding-right: 1.15rem !important;
    }}
    .st-key-nav_principale {{
        gap: 5px !important;
    }}
    .st-key-nav_principale [data-testid="stPageLink"] a {{
        padding: 3px 8px !important;
        min-height: 29px !important;
    }}
    .st-key-nav_principale [data-testid="stPageLink"] p {{
        font-size: 0.74rem !important;
    }}
}}

/* ---------- Menu gauche des modules (~260 px, sticky ciblé sur la colonne gauche) ---------- */
@media (min-width: 860px) {{
    [data-testid="stHorizontalBlock"]:has([class*="st-key-sos_nav_module"]) {{
        overflow: visible !important;
        align-items: stretch !important;
    }}
    [data-testid="stHorizontalBlock"]:has([class*="st-key-sos_nav_module"]) > [data-testid="stColumn"]:first-child {{
        position: sticky !important;
        top: 20px !important;
        align-self: flex-start !important;
        flex: 0 0 260px !important;
        max-width: 260px !important;
        min-width: 240px !important;
        z-index: 2;
    }}
    [data-testid="stHorizontalBlock"]:has([class*="st-key-sos_nav_module"]) > [data-testid="stColumn"]:nth-child(2) {{
        flex: 1 1 0% !important;
        min-width: 0 !important;
    }}
}}
[class*="st-key-sos_nav_module"] {{
    background: {C['carte']} !important;
    border: 1px solid {C['gris_clair']} !important;
    border-radius: {RAYONS['carte']} !important;
    box-shadow: {OMBRES['menu_gauche']} !important;
    padding: 0 !important;
    overflow: hidden !important;
}}
[class*="st-key-sos_nav_module"] > div,
[class*="st-key-sos_nav_module"] [data-testid="stVerticalBlock"] {{
    padding: 0 !important;
    gap: 0 !important;
}}
.nav-mod-head {{
    display: flex;
    align-items: center;
    gap: 10px;
    background: linear-gradient(135deg, {C['bleu_fonce']} 0%, {C['bleu']} 100%);
    color: #FFFFFF;
    padding: 14px;
}}
.nav-mod-ico {{
    width: 36px;
    height: 36px;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}
.nav-mod-ico .ms {{
    font-size: 21px;
}}
.nav-mod-title {{
    font-weight: 800;
    font-size: 0.96rem;
    line-height: 1.15;
    color: #FFFFFF;
}}
.nav-mod-sub {{
    font-size: 0.78rem;
    color: rgba(255, 255, 255, 0.86);
    line-height: 1.25;
    overflow-wrap: anywhere;
}}
.nav-mod-links {{
    padding: 10px 8px 8px 8px;
}}
.nav-interne-lien {{
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 10px;
    margin-bottom: 4px;
    border-radius: 9px;
    color: {C['texte']};
    font-weight: 700;
    font-size: 0.86rem;
    border-left: 3px solid transparent;
}}
.nav-interne-lien-actif {{
    background: {C['bleu_clair']};
    color: {C['bleu_fonce']};
    border-left: 3px solid {C['bleu']};
}}
.nav-interne-lien:hover {{
    background: {C['bleu_clair']};
    color: {C['bleu_fonce']};
}}
.nav-interne-lien .ms {{
    font-size: 18px;
    color: {C['bleu']};
}}
[class*="st-key-sos_nav_module"] [data-testid="stImage"] {{
    margin-top: 6px;
    border-top: 1px solid {C['bleu_clair']};
}}
.sos-illus-fallback {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 16px 12px;
    margin: 6px 10px 10px 10px;
    border-radius: 12px;
    background: {C['bleu_clair']};
    color: {C['bleu_fonce']};
    font-size: 0.82rem;
    font-weight: 700;
    text-align: center;
}}
.sos-illus-fallback .ms {{
    font-size: 26px;
    color: {C['bleu']};
}}

/* ---------- En-tête de page (Accueil & Module, sans boîte englobante superflue) ---------- */
.page-entete {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 2px 0 10px 0;
    margin-bottom: 10px;
}}
.page-entete-gauche {{
    min-width: 0;
}}
.page-titre {{
    font-size: 1.55rem;
    font-weight: 800;
    color: {C['bleu_fonce']};
    line-height: 1.18;
    overflow-wrap: anywhere;
}}
.page-desc {{
    color: {C['gris']};
    font-size: 0.91rem;
    margin-top: 3px;
    overflow-wrap: anywhere;
}}
.page-statut {{
    flex-shrink: 0;
}}

/* ---------- Barres de titre indépendantes (jamais collées aux cartes) ---------- */
.sos-section-space {{
    height: {ESPACEMENTS['section']};
}}
.bloc-titre {{
    min-height: 42px;
    background: linear-gradient(90deg, {C['bleu_fonce']} 0%, {C['bleu']} 100%);
    color: #FFFFFF;
    font-weight: 600;
    font-size: 17px;
    padding: 8px 18px;
    border-radius: {RAYONS['barre_titre']};
    margin: 0 0 {ESPACEMENTS['titre_carte']} 0;
    display: flex;
    align-items: center;
    gap: 10px;
    box-shadow: 0 2px 6px rgba(18, 51, 107, 0.10);
}}
.bloc-titre .ms {{
    font-size: 20px;
}}
.sous-titre {{
    font-weight: 800;
    color: {C['bleu_fonce']};
    font-size: 0.96rem;
    margin: 0 0 8px 0;
    display: flex;
    align-items: center;
    gap: 6px;
}}
.sous-titre .ms {{
    font-size: 19px;
    color: {C['bleu']};
}}

/* ---------- Cartes blanches simples (1 seule couche max, padding 18-20 px) ---------- */
[class*="st-key-sos_card"] {{
    background: {C['carte']} !important;
    border: 1px solid {C['gris_clair']} !important;
    border-radius: {RAYONS['carte']} !important;
    box-shadow: {OMBRES['carte']} !important;
    padding: {ESPACEMENTS['carte']} 20px !important;
}}
[class*="st-key-sos_card"] [data-testid="stVerticalBlock"] {{
    gap: 0.65rem !important;
}}
/* Alignement vertical des deux cartes côte à côte (Scénario & Dépendances) */
[data-testid="stHorizontalBlock"]:has([class*="st-key-sos_card_hyp_"]) {{
    align-items: stretch !important;
}}
[data-testid="stHorizontalBlock"]:has([class*="st-key-sos_card_hyp_"]) > [data-testid="stColumn"] {{
    display: flex !important;
    flex-direction: column !important;
}}
[data-testid="stHorizontalBlock"]:has([class*="st-key-sos_card_hyp_"]) > [data-testid="stColumn"] > [data-testid="stVerticalBlock"],
[data-testid="stHorizontalBlock"]:has([class*="st-key-sos_card_hyp_"]) > [data-testid="stColumn"] > div,
[data-testid="stHorizontalBlock"]:has([class*="st-key-sos_card_hyp_"]) [class*="st-key-sos_card"] {{
    flex: 1 1 auto !important;
    height: 100% !important;
}}

/* ---------- Carte unique des KPI avec séparateurs verticaux fins ---------- */
.sos-kpi-bar {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    background: {C['carte']};
    border: 1px solid {C['gris_clair']};
    border-radius: {RAYONS['carte']};
    box-shadow: {OMBRES['carte']};
    padding: 16px 6px;
}}
.sos-kpi-cell {{
    padding: 4px 18px;
    border-right: 1px solid {C['gris_clair']};
    min-width: 0;
    overflow-wrap: anywhere;
}}
.sos-kpi-cell:last-child {{
    border-right: none;
}}
@media (max-width: 780px) {{
    .sos-kpi-cell {{
        border-right: none;
        border-bottom: 1px solid {C['gris_clair']};
        padding: 10px 16px;
    }}
    .sos-kpi-cell:last-child {{
        border-bottom: none;
    }}
}}
.kpi-nom {{
    color: {C['gris']};
    font-size: 0.82rem;
    font-weight: 600;
    margin-bottom: 3px;
}}
.kpi-valeur {{
    font-size: 1.4rem;
    font-weight: 800;
    color: {C['bleu_fonce']};
    line-height: 1.2;
}}
.kpi-valeur small {{
    display: block;
    font-size: 0.78rem;
    font-weight: 600;
    color: {C['gris']};
    margin-top: 2px;
}}
.kpi-delta {{
    font-size: 0.75rem;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: {RAYONS['badge']};
    white-space: nowrap;
    display: inline-block;
    margin-top: 4px;
}}
.kpi-ligne {{
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 8px 0;
    border-bottom: 1px solid {C['gris_clair']};
}}
.kpi-ligne:last-child {{
    border-bottom: none;
}}
.kpi-ligne .ms {{
    font-size: 22px;
    color: {C['bleu']};
    width: 28px;
    flex-shrink: 0;
}}
.kpi-ligne .kpi-valeur {{
    font-size: 1.06rem;
}}
.kpi-ligne .kpi-delta {{
    margin-left: auto;
}}

/* ---------- Accueil : 8 cartes directes sans carte englobante ---------- */
[class*="st-key-sos_mod_item"] {{
    background: {C['carte']} !important;
    border: 1px solid {C['gris_clair']} !important;
    border-radius: {RAYONS['carte']} !important;
    box-shadow: {OMBRES['carte']} !important;
    padding: 16px 18px !important;
    height: 100% !important;
}}
.mod-grid-card {{
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    min-height: 132px;
}}
.mod-grid-top {{
    display: flex;
    align-items: flex-start;
    gap: 10px;
}}
.mod-grid-ico {{
    width: 38px;
    height: 38px;
    border-radius: 10px;
    background: {C['bleu_clair']};
    color: {C['bleu']};
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}}
.mod-grid-ico .ms {{
    font-size: 21px;
}}
.mod-grid-title {{
    font-weight: 800;
    font-size: 0.94rem;
    color: {C['bleu_fonce']};
    line-height: 1.25;
    overflow-wrap: anywhere;
}}
.mod-grid-desc {{
    color: {C['gris']};
    font-size: 0.81rem;
    line-height: 1.35;
    margin-top: 3px;
    overflow-wrap: anywhere;
}}
.mod-grid-foot {{
    margin-top: 12px;
}}

/* ---------- Badges, Dépendances & États vides ---------- */
.badge {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 12px;
    border-radius: {RAYONS['badge']};
    font-weight: 700;
    font-size: 0.82rem;
    white-space: nowrap;
}}
.badge .ms {{
    font-size: 16px;
}}
.dep {{
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 4px 0;
    font-size: 0.88rem;
    min-width: 0;
}}
.dep > div {{
    min-width: 0;
    overflow-wrap: anywhere;
}}
.dep .ms {{
    font-size: 18px;
    flex-shrink: 0;
    margin-top: 1px;
}}
.dep small {{
    color: {C['gris']};
    display: block;
    overflow-wrap: anywhere;
}}
.sos-empty-state {{
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 15px;
    border-radius: 11px;
    background: {C['bleu_clair']};
    border: 1px solid {C['bleu_bord']};
    color: {C['bleu_fonce']};
    font-size: 0.9rem;
    font-weight: 600;
    overflow-wrap: anywhere;
}}
.sos-empty-state .ms {{
    font-size: 22px;
    color: {C['bleu']};
    flex-shrink: 0;
}}

/* ---------- Boutons (Résoudre compact jaune + secondaires contour bleu) ---------- */
[class*="st-key-bouton_resoudre"] {{
    display: flex;
    justify-content: flex-end;
}}
[class*="st-key-bouton_resoudre"] button {{
    width: auto !important;
    min-width: 148px;
    background: {C['jaune']} !important;
    color: {C['bleu_fonce']} !important;
    border: 1px solid {C['jaune_hover']} !important;
    font-weight: 800 !important;
    border-radius: {RAYONS['bouton']} !important;
    min-height: 38px !important;
    padding: 0 20px !important;
    box-shadow: {OMBRES['actif']};
}}
[class*="st-key-bouton_resoudre"] button:hover:not(:disabled) {{
    background: {C['jaune_hover']} !important;
    color: {C['bleu_fonce']} !important;
}}
[class*="st-key-bouton_resoudre"] button:disabled {{
    background: #EAEEF5 !important;
    color: {C['gris']} !important;
    border-color: #D0D7E3 !important;
    box-shadow: none;
    opacity: 1;
}}
[class*="st-key-bouton_resoudre"] button p,
[class*="st-key-bouton_resoudre"] button span {{
    color: inherit !important;
    font-weight: 800 !important;
}}
[class*="st-key-btn_sec_"] button {{
    background: {C['carte']} !important;
    color: {C['bleu_fonce']} !important;
    border: 1px solid {C['bleu']} !important;
    border-radius: {RAYONS['bouton']} !important;
    font-weight: 700 !important;
    min-height: 36px !important;
}}
[class*="st-key-btn_sec_"] button:hover {{
    background: {C['bleu_clair']} !important;
}}

/* ---------- Multiselect tags (#EAF2FC avec passage à la ligne, jamais coupés) ---------- */
.stApp [data-baseweb="select"] > div,
[data-baseweb="select"] > div {{
    flex-wrap: wrap !important;
    gap: 4px !important;
    border-radius: {RAYONS['bouton']} !important;
    min-height: 38px !important;
}}
.stApp span.eo2qvtu3,
.stApp [data-baseweb="select"] span[class*="eo2qvtu3"],
.stApp [data-baseweb="select"] span[data-baseweb="tag"],
.stApp [data-baseweb="select"] [data-baseweb="tag"],
[data-baseweb="select"] span[data-baseweb="tag"],
[data-baseweb="select"] [data-baseweb="tag"] {{
    background: {C['bleu_clair']} !important;
    background-color: {C['bleu_clair']} !important;
    color: {C['bleu_fonce']} !important;
    border: 1px solid {C['bleu_bord']} !important;
    border-radius: 8px !important;
    max-width: 100% !important;
    height: auto !important;
    min-height: 24px !important;
    padding: 2px 6px !important;
}}
.stApp span.eo2qvtu3 *,
.stApp [data-baseweb="select"] span[class*="eo2qvtu3"] *,
.stApp [data-baseweb="select"] [data-baseweb="tag"] span,
.stApp [data-baseweb="select"] [data-baseweb="tag"] *,
[data-baseweb="select"] [data-baseweb="tag"] span,
[data-baseweb="select"] [data-baseweb="tag"] * {{
    color: {C['bleu_fonce']} !important;
    white-space: normal !important;
    overflow-wrap: anywhere !important;
}}
.stApp span.eo2qvtu3 svg,
.stApp [data-baseweb="select"] span[class*="eo2qvtu3"] svg,
.stApp [data-baseweb="select"] [data-baseweb="tag"] svg,
[data-baseweb="select"] [data-baseweb="tag"] svg {{
    fill: {C['bleu_fonce']} !important;
    color: {C['bleu_fonce']} !important;
}}

/* ---------- NumberInput compact sous 1360px pour éviter la troncature ---------- */
@media (max-width: 1360px) {{
    [data-testid="stNumberInput"] input {{
        padding-left: 8px !important;
        padding-right: 4px !important;
        font-size: 0.85rem !important;
    }}
    [data-testid="stNumberInput"] button {{
        width: 24px !important;
        min-width: 24px !important;
        padding: 0 !important;
    }}
}}

/* ---------- Tableaux, Formulaires & Pied de page ---------- */
[data-testid="stDataFrame"] {{
    border: 1px solid {C['gris_clair']};
    border-radius: 11px;
}}
.stNumberInput > div > div,
.stTextInput > div > div {{
    border-radius: {RAYONS['bouton']} !important;
}}
.pied {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
    color: {C['gris']};
    font-size: 0.82rem;
    border-top: 1px solid {C['gris_clair']};
    margin-top: 28px;
    padding-top: 12px;
}}
.pied-statut {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
}}
.pied-pastille {{
    width: 8px;
    height: 8px;
    border-radius: 999px;
    background: {C['vert']};
    display: inline-block;
}}
</style>
"""


def appliquer_theme() -> None:
    """Injecte le CSS commun et la couche d'arrière-plan SVG discrète."""
    st.markdown(_CSS, unsafe_allow_html=True)
    svg = lire_svg_background()
    if svg:
        st.markdown(f'<div class="sos-bg-layer">{svg}</div>', unsafe_allow_html=True)


def icone(nom: str, couleur: str | None = None, taille: int | None = None) -> str:
    """Retourne un pictogramme Material Symbols cohérent dans toute l'application."""
    style = ";".join(
        part
        for part in (
            f"color:{couleur}" if couleur else "",
            f"font-size:{taille}px" if taille else "",
        )
        if part
    )
    return f'<span class="ms" style="{style}">{nom}</span>'


def _modele_plotly() -> go.layout.Template:
    template = go.layout.Template()
    template.layout = go.Layout(
        font=dict(family=POLICE, color=C["texte"], size=13),
        colorway=PALETTE,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=12, r=12, t=34, b=12),
        xaxis=dict(gridcolor=C["gris_clair"], linecolor=C["gris_clair"], zeroline=False),
        yaxis=dict(gridcolor=C["gris_clair"], linecolor=C["gris_clair"], zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""),
        hoverlabel=dict(font_family=POLICE),
    )
    template.layout.legend.title = dict(text="")
    return template


def configurer_plotly() -> None:
    """Enregistre et active le template Plotly commun."""
    pio.templates["sos"] = _modele_plotly()
    pio.templates.default = "plotly_white+sos"


configurer_plotly()
