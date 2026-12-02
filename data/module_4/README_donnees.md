# Données du module M4 — Achats

Fichiers CSV UTF-8 générés par `python scripts/generer_donnees_m4.py` (après M3, aucun tirage aléatoire).

| Fichier | Colonnes (unité) | Rôle |
|---|---|---|
| `fournisseurs.csv` | fournisseur_id, nom, type | 10 fournisseurs types |
| `prix.csv` | fournisseur_id, produit_id, palier, qmin (kg), prix_unitaire (DT/kg) | Remise « toutes unités » : si la quantité commandée ≥ qmin, tout est payé au prix du palier |
| `capacites.csv` | fournisseur_id, produit_id, capacite_kg_mois (kg) | Quantité maximale livrable par mois |
| `dons.csv` | produit_id, periode, quantite_kg (kg) | Dons en nature attendus, déduits de la demande |
| `budget.csv` | periode, budget_dt (DT) | Budget d'achat mensuel |

## Fichiers factices (`factice/`) — utilisés tant que les modules amont n'ont pas produit leurs sorties

| Fichier | Remplace | Contenu |
|---|---|---|
| `demande.csv` | `outputs/<scenario>/module_2/demande.csv` | Menu de M3 × effectifs supposés de 8 villages × 30 jours × facteur saisonnier ; kit hygiène 0,25 kg/enfant/mois (+40 % à la rentrée) |
| `affectation.csv` | `outputs/<scenario>/module_1/affectation.csv` | V01, V02, V06, V08 → S01 ; V03, V05 → S02 ; V04, V07 → S03 |
| `menus.csv` | `outputs/<scenario>/module_3/menus.csv` | Copie de la sortie de base de M3 |

Le module lit en priorité les sorties réelles dans `outputs/<scenario>/module_X/` et ne prend le fichier factice
que si elles n'existent pas encore. Il lit aussi `data/master/produits.csv` (famille).

## Hypothèses (ordres de grandeur)

- **Deux logiques de fournisseurs** : des acteurs locaux (épicerie de gros, producteurs en circuit court,
  coopérative laitière) moins chers « au catalogue » mais limités en capacité et sans remise, face à des
  grossistes et industriels plus chers au départ mais avec de fortes remises au volume. Le supermarché est cher
  mais a une grande capacité : il sert de fournisseur de secours.
- **Dons** : semoule, huile, lait et lentilles au moment du Ramadan supposé (période 3), fournitures à la rentrée
  (9) et fruits en fin d'année (12).
- **Budget** : 59 500 DT × facteur saisonnier de la demande, soit environ 8 % au-dessus du coût optimal de chaque
  mois. Un fournisseur indisponible (+6,6 %) reste finançable ; une inflation de 10 % ne l'est plus.
- **Effectifs factices** : 713 enfants (141 de 4-6 ans, 328 de 7-12 ans, 244 de 13-18 ans). Le fichier officiel des
  effectifs appartient à M2.
