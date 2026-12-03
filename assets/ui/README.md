# Ressources graphiques de l'interface (`assets/ui/`)

Toutes les ressources visuelles sont stockées indépendamment des composants Python et référencées dans `ui/assets_config.py`.

## Inventaire des fichiers

| Fichier | Rôle | Emplacement d'affichage | Format recommandé |
| :--- | :--- | :--- | :--- |
| `backgrounds/background_principal.svg` | Arrière-plan clair discret commun à toutes les pages | Fond global de l'application (`ui/theme.py`) | SVG léger (1440×900) |
| `illustrations/accueil.png` | Illustration principale de la page d'accueil | Bandeau d'accueil (`ui/pages/00_accueil.py`) | PNG fond clair/blanc (~16:9) |
| `illustrations/logistique_defaut.png` | Illustration par défaut du panneau latéral des modules | Bas du menu interne des modules (`ui/components/navigation_module.py`) | PNG fond clair (~4:3) |

## Comment remplacer ou ajouter une image

1. **Remplacer une illustration existante** : remplacez directement le fichier dans `assets/ui/illustrations/` en conservant le même nom (`accueil.png`, `logistique_defaut.png`), ou déposez un nouveau fichier et modifiez le chemin correspondant dans `ui/assets_config.py`.
2. **Ajouter une illustration spécifique à un module** (ex. M7) : placez `module_07.png` dans `assets/ui/illustrations/` puis associez-le dans `ILLUSTRATIONS_MODULES` de `ui/assets_config.py`.
3. **Supprimer une illustration** : si un fichier est absent, l'interface bascule automatiquement sur un affichage sobre sans erreur grâce au fallback prévu dans `ui/assets_config.py`.
