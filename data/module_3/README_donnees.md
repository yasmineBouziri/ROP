# Données du module M3 — Menus

Tous les fichiers sont en CSV UTF-8, colonnes en minuscules sans accents. Ils sont générés par
`python scripts/generer_donnees_m3.py` (aucun tirage aléatoire, donc toujours identiques).

| Fichier | Colonnes (unité) | Rôle |
|---|---|---|
| `denrees.csv` | produit_id, nom, groupe, prix_kg (DT/kg), kcal_100g (kcal), prot_100g, lip_100g, gluc_100g, fibres_100g (g), ca_100g, fe_100g, vitc_100g (mg) | Composition pour 100 g et prix de référence des 14 denrées |
| `normes.csv` | tranche_age, nutriment, min, max, unite | Apports journaliers recommandés ; `max` vide = pas de plafond |
| `limites_denrees.csv` | tranche_age, produit_id, min_kg_jour, max_kg_jour (kg/enfant/jour) | Portions acceptables (variété, habitudes) |
| `regles_groupes.csv` | tranche_age, groupe, min_kg_jour, max_kg_jour | Équilibre entre groupes d'aliments |
| `saisonnalite.csv` | produit_id, periode (1–12), coef_prix, disponible (0/1) | Variation saisonnière des prix, disponibilité |
| `menu_actuel.csv` | tranche_age, produit_id, kg_par_enfant_jour | Menu actuel supposé = solution de base |

Le module lit aussi `data/master/produits.csv` (produit_id, nom) : une denrée absente du référentiel commun est ignorée.

## Hypothèses et sources (ordres de grandeur à confirmer)

- **Composition nutritionnelle** : valeurs moyennes arrondies, cohérentes avec les tables CIQUAL (ANSES) et
  FAO/INFOODS pour des produits crus. « Légumes frais » et « fruits frais » sont des mélanges types
  (tomate, carotte, courgette ; agrumes, pomme).
- **Normes par tranche d'âge (4-6, 7-12, 13-18 ans)** : énergie d'après FAO/OMS/UNU (2004) pour une activité
  modérée ; protéines entre le niveau de sécurité OMS et un plafond raisonnable ; lipides ≈ 25–35 % de l'énergie ;
  calcium, fer et vitamine C d'après les apports recommandés OMS/FAO (2004), plafonds = limites supérieures de
  sécurité. Les bornes sont des hypothèses simplifiées pour un projet académique, pas une prescription médicale.
- **Prix (DT/kg)** : ordres de grandeur des marchés tunisiens 2025-2026, dont prix encadrés pour le pain
  (baguette ≈ 0,190 DT les 220 g → 0,86 DT/kg), le lait (≈ 1,35 DT/L) et la semoule. À vérifier auprès de l'INS
  ou de relevés de prix avant toute utilisation réelle.
- **Portions** : la tranche 7-12 ans sert de référence ; 4-6 ans = 0,7 fois et 13-18 ans = 1,3 fois.
  Minimums : œufs et poulet ≈ 2 fois par semaine, sardines ≈ 2 fois par semaine, un peu d'huile pour la cuisson.
- **Saisonnalité** : légumes moins chers l'été, agrumes l'hiver, sardines meilleur marché au printemps et à l'été,
  poulet plus cher en période 3 (Ramadan supposé) et 9 (rentrée), produits laitiers un peu plus chers l'été.
- **Menu actuel** : menu type riche en céréales et en viande, pauvre en produits laitiers et sans poisson ; il
  dépasse les plafonds d'énergie et de protéines et n'atteint pas le minimum de calcium.
