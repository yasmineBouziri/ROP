# Données du module M3 — Menus

Tous les fichiers sont en CSV UTF-8, colonnes en minuscules sans accents. Ils sont générés par
`python scripts/generer_donnees_m3.py` (aucun tirage aléatoire, donc toujours identiques).

| Fichier | Colonnes (unité) | Rôle |
|---|---|---|
| `denrees.csv` | produit_id, nom, groupe, prix_kg (DT/kg), kcal_100g (kcal), prot_100g, lip_100g, gluc_100g, fibres_100g (g), ca_100g, fe_100g, vitc_100g (mg) | Composition pour 100 g et prix de référence des 10 produits alimentaires (P01–P10) |
| `normes.csv` | tranche_age, nutriment, min, max, unite | Apports journaliers recommandés ; `max` vide = pas de plafond |
| `limites_denrees.csv` | tranche_age, produit_id, max_kg_jour (kg/enfant/jour) | Portion maximale réaliste par denrée |
| `saisonnalite.csv` | produit_id, periode (1–12), coef_prix, disponible (0/1) | Variation saisonnière des prix, disponibilité |
| `menu_actuel.csv` | tranche_age, produit_id, kg_par_enfant_jour | Menu actuel supposé = solution de base |

Le module lit aussi le fichier maître `data/master/produits.csv` (produit_id, nom), en lecture seule : les
`produit_id` de `denrees.csv` sont ceux de ce référentiel commun (P11 et P12 sont non alimentaires).

## Hypothèses et sources (ordres de grandeur à confirmer)

- **Composition nutritionnelle** : valeurs moyennes arrondies, cohérentes avec les tables CIQUAL (ANSES) et
  FAO/INFOODS pour des produits crus. « Légumes frais » et « fruits frais » sont des mélanges types
  (tomate, carotte, courgette, épinards ; agrumes, pomme). « Viande et volaille » = mélange poulet et viande rouge.
- **Normes par tranche d'âge (0-3, 4-6, 7-12, 13-17 ans, comme `effectifs.csv` de M2)** : énergie d'après FAO/OMS/UNU (2004) pour une activité
  modérée ; protéines entre le niveau de sécurité OMS et un plafond raisonnable ; lipides ≈ 25–35 % de l'énergie ;
  calcium, fer et vitamine C d'après les apports recommandés OMS/FAO (2004), plafonds = limites supérieures de
  sécurité. Les bornes sont des hypothèses simplifiées pour un projet académique, pas une prescription médicale.
- **Prix (DT/kg)** : ordres de grandeur des marchés tunisiens 2025-2026, dont prix encadrés pour le lait
  (≈ 1,35 DT/L), la semoule et le sucre. À vérifier auprès de l'INS
  ou de relevés de prix avant toute utilisation réelle.
- **Portions maximales** : la tranche 7-12 ans sert de référence (par exemple 0,5 kg de lait, 0,2 kg de pain par
  jour) ; 0-3 ans et 4-6 ans = 0,7 fois, 13-17 ans = 1,3 fois.
- **Colonne `groupe`** de `denrees.csv` : sert seulement aux graphiques (composition du menu), pas au modèle.
- **Saisonnalité** : légumes moins chers l'été, agrumes l'hiver, viande plus chère en période 3 (Ramadan supposé)
  et 9 (rentrée), œufs plus chers en période 3, lait un peu plus cher l'été.
- **Menu actuel** : menu type riche en céréales et en viande, pauvre en produits laitiers ; il ne respecte pas
  12 normes sur 28 (notamment le calcium).
