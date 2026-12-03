"""Contrat d'échange : colonnes minimales obligatoires de chaque sortie."""

CONTRAT = {
    "module_1/reseau.csv": ["site_id", "periode", "niveau_capacite", "ouvert"],
    "module_1/affectation.csv": ["village_id", "site_principal", "site_secours"],
    "module_3/menus.csv": ["tranche_age", "produit_id", "kg_par_enfant_jour"],
    "module_2/demande.csv": ["village_id", "produit_id", "periode", "quantite_kg"],
    "module_4/achats.csv": ["fournisseur_id", "site_id", "produit_id", "periode",
                            "quantite_kg", "cout_dt"],
    "module_5/stocks.csv": ["site_id", "produit_id", "periode", "stock_debut_kg",
                            "entree_kg", "sortie_kg", "stock_fin_kg"],
    "module_6/allocation.csv": ["site_id", "village_id", "produit_id", "periode", "quantite_kg"],
    "module_7/tournees.csv": ["tournee_id", "vehicule_id", "site_id", "ordre", "village_id",
                              "heure_arrivee", "heure_depart", "quantite_kg"],
    "module_7/couts_transport.csv": ["site_id", "periode", "distance_totale_km",
                                     "duree_totale_h", "cout_total_dt"],
    "module_8/planning.csv": ["personne_id", "tournee_id", "role", "creneau", "heures"],
    "module_8/investissements.csv": ["projet_id", "retenu", "cout_dt", "gain_estime_dt"],
}


def verifier_sortie(cle: str, df) -> list[str]:
    """Retourne la liste des colonnes du contrat absentes de df."""
    return [c for c in CONTRAT.get(cle, []) if c not in df.columns]
