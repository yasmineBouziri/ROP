"""Composants UI réutilisables par les pages modules et les vues transversales."""

from ui.components.badge_statut import afficher_badge, badge_html, code_depuis_solveur
from ui.components.bloc_comparaison import bloc_comparaison
from ui.components.bloc_dependances import afficher_dependances, bloc_dependances
from ui.components.bloc_section import (
    barre_titre_section,
    bouton_resoudre,
    carte_contenu,
    sous_titre,
    titre_bloc,
)
from ui.components.carte_kpi import (
    barre_kpi_unifiee,
    carte_kpi,
    ecart,
    formater,
    grille_kpi,
    liste_kpi,
)
from ui.components.entete_general import entete_general
from ui.components.entete_module import entete_module
from ui.components.graphiques import afficher_graphique, carte_reseau
from ui.components.menu_outils import OUTILS, menu_outils
from ui.components.messages import (
    afficher_avertissement,
    afficher_avertissements,
    afficher_donnees_indisponibles,
    afficher_erreur,
    afficher_succes,
    controles_import_csv,
)
from ui.components.navigation_module import navigation_module
from ui.components.navigation_principale import ACCUEIL, MODULES, navigation_principale
from ui.components.page_module import rendre_page_module
from ui.components.pied_de_page import pied_de_page
from ui.components.tableaux import afficher_tableau
from ui.components.zone_export import zone_export

__all__ = [
    "ACCUEIL",
    "MODULES",
    "OUTILS",
    "afficher_avertissement",
    "afficher_avertissements",
    "afficher_badge",
    "afficher_dependances",
    "afficher_donnees_indisponibles",
    "afficher_erreur",
    "afficher_graphique",
    "afficher_succes",
    "afficher_tableau",
    "badge_html",
    "barre_kpi_unifiee",
    "barre_titre_section",
    "bloc_comparaison",
    "bloc_dependances",
    "bouton_resoudre",
    "carte_contenu",
    "carte_kpi",
    "carte_reseau",
    "code_depuis_solveur",
    "controles_import_csv",
    "ecart",
    "entete_general",
    "entete_module",
    "formater",
    "grille_kpi",
    "liste_kpi",
    "menu_outils",
    "navigation_module",
    "navigation_principale",
    "pied_de_page",
    "rendre_page_module",
    "sous_titre",
    "titre_bloc",
    "zone_export",
]
