"""En-tête général et barre de navigation horizontale commune (guide IHM §2).

Ordre fixe : Accueil puis M1 à M8. L'ordre visuel est géré ici, pas par les
préfixes des fichiers de pages.
"""

from __future__ import annotations

import streamlit as st

from ui.components.menu_outils import menu_outils
from ui.theme import icone

ACCUEIL = ("00_accueil.py", "Accueil", ":material/home:")

# numéro -> (fichier de page, libellé court, icône Streamlit, icône HTML, nom complet, description)
MODULES = {
    1: ("01_module_01_reseau.py", "M1 Réseau", ":material/hub:", "hub", "Réseau logistique",
        "Choisir les dépôts à ouvrir, leur taille et le dépôt de chaque village."),
    2: ("02_module_02_besoins.py", "M2 Besoins", ":material/bar_chart:", "bar_chart", "Prévision des besoins",
        "Estimer la demande de chaque village par produit et par mois."),
    3: ("03_module_03_menus.py", "M3 Menus", ":material/restaurant:", "restaurant", "Menus et nutrition",
        "Composer des menus équilibrés au meilleur coût."),
    4: ("04_module_04_achats.py", "M4 Achats", ":material/shopping_cart:", "shopping_cart", "Achats",
        "Choisir les fournisseurs et les quantités achetées."),
    5: ("05_module_05_stocks.py", "M5 Stocks", ":material/inventory_2:", "inventory_2", "Gestion des stocks",
        "Planifier les stocks et les tailles de lots."),
    6: ("06_module_06_allocation.py", "M6 Allocation", ":material/balance:", "balance", "Allocation",
        "Répartir les ressources entre les villages."),
    7: ("07_module_07_tournees.py", "M7 Tournées", ":material/local_shipping:", "local_shipping",
        "Tournées de véhicules", "Optimiser les tournées de livraison."),
    8: ("08_module_08_planning.py", "M8 Planning", ":material/groups:", "groups", "Planning du personnel",
        "Planifier les équipes et les horaires."),
}


def entete_general() -> None:
    # Pictogramme générique : le logo officiel SOS n'est utilisé que s'il est fourni par l'équipe.
    st.markdown(
        f'<div class="sos-entete"><div class="sos-logo">{icone("family_restroom")}</div>'
        f'<div><div class="sos-titre">SOS Resource Manager</div>'
        f'<div class="sos-sous-titre">Une plateforme d\'aide à la décision</div></div></div>',
        unsafe_allow_html=True)


def navigation_principale(pages: dict, actif: str) -> None:
    """``pages`` : {fichier: st.Page} ; ``actif`` : fichier de la page affichée."""
    entete_general()
    gauche, droite = st.columns([12, 1.5], vertical_alignment="center")
    with gauche:
        with st.container(key="nav_principale", horizontal=True, gap="small"):
            entrees = [ACCUEIL] + [(f, lib, ic) for f, lib, ic, *_ in MODULES.values()]
            for fichier, libelle, ic in entrees:
                suffixe = fichier.split("_")[0]
                cle = (f"nav_actif_{'accueil' if suffixe == '00' else suffixe}" if fichier == actif
                       else f"nav_{suffixe}")
                with st.container(key=cle, width="content"):
                    st.page_link(pages[fichier], label=libelle, icon=ic)
    with droite:
        menu_outils(pages)
