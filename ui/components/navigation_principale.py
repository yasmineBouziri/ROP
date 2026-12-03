"""Barre de navigation horizontale commune Accueil + M1..M8 et menu Outils (Guide IHM §2)."""

from __future__ import annotations

import streamlit as st

from ui.components.entete_general import entete_general
from ui.components.menu_outils import menu_outils

ACCUEIL = ("00_accueil.py", "Accueil", ":material/home:")

# numéro -> (fichier de page, libellé court, icône Streamlit, icône HTML, nom complet, description)
MODULES = {
    1: ("01_module_01_reseau.py", "M1 Réseau", ":material/hub:", "hub",
        "Réseau logistique",
        "Choisir les dépôts à ouvrir, leur taille et le dépôt de chaque village."),
    2: ("02_module_02_besoins.py", "M2 Besoins", ":material/bar_chart:", "bar_chart",
        "Prévision des besoins",
        "Estimer la demande de chaque village par produit et par mois."),
    3: ("03_module_03_menus.py", "M3 Menus", ":material/restaurant:", "restaurant",
        "Menus et nutrition",
        "Composer des menus équilibrés au meilleur coût."),
    4: ("04_module_04_achats.py", "M4 Achats", ":material/shopping_cart:", "shopping_cart",
        "Achats",
        "Choisir les fournisseurs et les quantités achetées."),
    5: ("05_module_05_stocks.py", "M5 Stocks", ":material/inventory_2:", "inventory_2",
        "Gestion des stocks",
        "Planifier les stocks et les tailles de lots."),
    6: ("06_module_06_allocation.py", "M6 Allocation", ":material/balance:", "balance",
        "Allocation",
        "Répartir équitablement les ressources entre les villages."),
    7: ("07_module_07_tournees.py", "M7 Tournées", ":material/local_shipping:", "local_shipping",
        "Tournées de véhicules",
        "Optimisez les tournées de livraison pour une distribution efficace et économique."),
    8: ("08_module_08_planning.py", "M8 Planning", ":material/groups:", "groups",
        "Planning du personnel",
        "Planifier les équipes et sélectionner les investissements."),
}


def navigation_principale(pages: dict, actif: str) -> None:
    """Affiche l'en-tête général puis la barre horizontale reliée Accueil -> M1..M8 et Outils."""
    entete_general()
    with st.container(key="barre_nav_globale"):
        gauche, droite = st.columns([11.3, 1.35], vertical_alignment="center")
        with gauche:
            with st.container(key="nav_principale", horizontal=True, gap="small"):
                entrees = [ACCUEIL] + [(f, lib, ic) for f, lib, ic, *_ in MODULES.values()]
                for fichier, libelle, ic in entrees:
                    if fichier not in pages:
                        continue
                    suffixe = fichier.split("_")[0]
                    if fichier == actif:
                        cle = "nav_actif_accueil" if suffixe == "00" else f"nav_actif_{suffixe}"
                    else:
                        cle = "nav_00_accueil" if suffixe == "00" else f"nav_{suffixe}"
                    with st.container(key=cle, width="content"):
                        st.page_link(pages[fichier], label=libelle, icon=ic)
        with droite:
            menu_outils(pages, actif=actif)
