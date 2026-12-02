# Données du module M4 — Achats

Fichiers CSV UTF-8 générés par `python scripts/generer_donnees_m4.py` (après M3, aucun tirage aléatoire).

| Fichier | Colonnes (unité) | Rôle |
|---|---|---|
| `fournisseurs.csv` | fournisseur_id, nom, type, cout_commande (DT par commande), delai_j (jours), min_commande_kg (kg) | 10 fournisseurs types |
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
que si elles n'existent pas encore. Il lit aussi `data/master/produits.csv` (famille, besoin_froid).

## Hypothèses (ordres de grandeur)

- **Deux logiques de fournisseurs** : des acteurs locaux (épicerie de gros, producteurs en circuit court,
  coopérative laitière) moins chers « au catalogue » mais limités en capacité et sans remise, face à des
  grossistes et industriels plus chers au départ mais avec de fortes remises au volume. C'est ce qui rend le
  choix non trivial : la règle « toujours le moins cher » se trompe.
- **Coûts fixes de commande** : 10 à 150 DT (transport, gestion administrative).
- **Délais** : de 0 jour (boulangerie) à 7 jours (fournisseur hygiène). Un produit périssable (besoin de froid ou
  famille fraîche) ne peut pas venir d'un fournisseur plus lent que `delai_max_frais_j` (3 jours par défaut).
- **Dons** : semoule, huile, lait et lentilles au moment du Ramadan supposé (période 3), fournitures à la rentrée
  (9) et fruits en fin d'année (12).
- **Budget** : 68 700 DT × facteur saisonnier de la demande, soit environ 0,8 % de plus que le coût optimal
  annuel. En juillet et août la dépense optimale dépasse le budget du mois : le report du budget non dépensé
  des mois précédents est nécessaire.
- **Effectifs factices** : 713 enfants (141 de 4-6 ans, 328 de 7-12 ans, 244 de 13-18 ans). Le fichier officiel des
  effectifs appartient à M2.
