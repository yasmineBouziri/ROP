# Données du module M4 — Achats

Fichiers CSV UTF-8 générés par `python scripts/generer_donnees_m4.py` (après M3, aucun tirage aléatoire).

| Fichier | Colonnes (unité) | Rôle |
|---|---|---|
| `fournisseurs.csv` | fournisseur_id, nom, type | 11 fournisseurs types |
| `prix.csv` | fournisseur_id, produit_id, palier, qmin (kg), prix_unitaire (DT/kg) | Remise « toutes unités » : si la quantité commandée ≥ qmin, tout est payé au prix du palier |
| `capacites.csv` | fournisseur_id, produit_id, capacite_kg_mois (kg) | Quantité maximale livrable par mois |
| `dons.csv` | produit_id, periode, quantite_kg (kg) | Dons en nature attendus, déduits de la demande |
| `budget.csv` | periode, budget_dt (DT) | Budget d'achat mensuel |

## Fichiers factices (`factice/`) — utilisés tant que les modules amont n'ont pas produit leurs sorties

| Fichier | Remplace | Contenu |
|---|---|---|
| `demande.csv` | `outputs/<scenario>/module_2/demande.csv` | Menu de M3 × effectifs de M2 (villages V01–V08 du fichier maître) × 30 jours × facteur saisonnier ; hygiène (P11) et fournitures (P12, ×3 à la rentrée) d'après les normes non alimentaires de M2 |
| `affectation.csv` | `outputs/<scenario>/module_1/affectation.csv` | Même affectation que la sortie actuelle de M1 : V01, V04, V05, V06 → S01 ; V02, V07 → S02 ; V03, V08 → S03 |
| `menus.csv` | `outputs/<scenario>/module_3/menus.csv` | Copie de la sortie de base de M3 |

Le module lit en priorité les sorties réelles dans `outputs/<scenario>/module_X/` et ne prend le fichier factice
que si elles n'existent pas encore. Il lit aussi le fichier maître `data/master/produits.csv` (famille `non_alim` = hygiène et fournitures).

## Hypothèses (ordres de grandeur)

- **Deux logiques de fournisseurs** : des acteurs locaux (épicerie de gros, producteurs en circuit court,
  coopérative laitière) moins chers « au catalogue » mais limités en capacité et sans remise, face à des
  grossistes et industriels plus chers au départ mais avec de fortes remises au volume. Le supermarché est cher
  mais a une grande capacité : il sert de fournisseur de secours.
- **Dons** : riz, semoule, huile, lait et sucre au moment du Ramadan supposé (période 3), hygiène et fournitures à
  la rentrée (9), fruits et huile en fin d'année (12).
- **Budget** : 46 800 DT × facteur saisonnier de la demande, soit environ 7 à 8 % au-dessus du coût optimal de
  chaque mois. Un fournisseur indisponible (+4,8 %) reste finançable ; une inflation de 10 % ne l'est plus.
  Le budget est calibré sur la demande factice : il faudra le recalibrer sur la demande réelle de M2.
- **Effectifs** : ceux de `data/module_2/effectifs.csv` pour V01–V08 (666 enfants). Le fichier officiel des
  effectifs appartient à M2.
