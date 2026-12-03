"""Suite de tests complète et autonome pour le Module 8."""

from pathlib import Path
import sys
from unittest.mock import patch

import pandas as pd
import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config.settings import get_module_data_dir  # noqa: E402
from modules.module_8 import (  # noqa: E402
    COLONNES_COUVERTURE,
    COLONNES_INVESTISSEMENTS,
    COLONNES_PLANNING,
    ENTREES,
    ErreurValidationM8,
    _preparer_tournees,
    comparer_scenarios,
    est_format_m7,
    filtrer_tournees_m7_par_periode,
    generer_besoins_depuis_tournees,
    inspecter_etapes_tournees,
    preparer_donnees_gantt,
    resoudre_affectation_personnel,
    resoudre_investissements,
    run,
    verifier_coherence_planning,
)

DATA_DIR = get_module_data_dir(8)


def _charger_donnees_csv() -> dict[str, pd.DataFrame]:
    """Charge les fichiers CSV de référence en lecture seule."""
    return {
        "tournees": pd.read_csv(DATA_DIR / "tournees_m7_test.csv")[
            ENTREES["tournees"]["colonnes"]
        ],
        "personnel": pd.read_csv(DATA_DIR / "personnel.csv")[
            ENTREES["personnel"]["colonnes"]
        ],
        "besoins": pd.read_csv(DATA_DIR / "besoins_tournees.csv")[
            ENTREES["besoins"]["colonnes"]
        ],
        "projets": pd.read_csv(DATA_DIR / "projets.csv")[
            ENTREES["projets"]["colonnes"]
        ],
    }


def _kpi_dict(res: dict) -> dict:
    return {k["nom"]: k["valeur"] for k in res["kpi"]}


# ---------------------------------------------------------------------------
# 1. Optimisation (souhaité, minimal, abandon, priorités, lexicographie, statuts)
# ---------------------------------------------------------------------------


def test_opt_01_postes_souhaites_satisfaits_quand_possibles():
    """Tous les postes souhaités doivent être pourvus lorsqu'ils sont réalisables (règles par défaut : trajet + 60 min)."""
    entrees = _charger_donnees_csv()
    res = run(entrees, {"budget_max": 60000.0})
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["optimalite_prouvee"] is True
    assert res["meta"]["statut_operationnel"] == "COMPLET"
    assert res["meta"]["convention_horaire"] == "trajet"
    assert res["meta"]["tampon_transition_min"] == pytest.approx(60.0)

    couv = res["resultats"]["couverture_besoins"]
    assert list(couv.columns) == COLONNES_COUVERTURE
    assert (couv["nombre_affecte"] == couv["nombre_souhaite"]).all()


def test_opt_02_reduction_effectif_minimal():
    """Si souhaité impossible mais minimal possible, la tournée est maintenue en effectif réduit."""
    entrees = _charger_donnees_csv()
    # Retire PER10 (bénévole) -> T01/T02/T04/T05/T06 restent maintenues avec effectif réduit
    pers_red = entrees["personnel"][
        entrees["personnel"]["personne_id"] != "PER10"
    ].reset_index(drop=True)

    res = resoudre_affectation_personnel(
        entrees["tournees"], pers_red, entrees["besoins"]
    )
    assert res["optimalite_prouvee"] is True
    assert res["statut_solveur"] == "OPTIMAL"
    assert res["statut_operationnel"] == "EFFECTIF_REDUIT"
    assert res["status"] == "OPTIMAL_EFFECTIF_REDUIT"
    assert not res["planning"].empty
    assert not res["besoins_non_couverts"].empty


def test_opt_03_abandon_tournee_impossible():
    """Une tournée dont le minimum est impossible est abandonnée sans aucune affectation."""
    tournees = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
        ]
    )
    personnel = pd.DataFrame(
        [
            {"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 15.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
        ]
    )
    besoins = pd.DataFrame(
        [
            {"tournee_id": "T1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
            {"tournee_id": "T1", "role": "logisticien", "nombre_souhaite": 1, "nombre_minimal": 1},
        ]
    )
    res = resoudre_affectation_personnel(tournees, personnel, besoins)
    assert res["statut_operationnel"] == "AUCUNE_TOURNEE_COUVERTE"
    assert res["planning"].empty
    assert res["etat_tournees"].loc[0, "etat_tournee"] == "abandonnee"


def test_opt_04_respect_priorites():
    """Une tournée prioritaire ne doit jamais être sacrifiée pour plusieurs moins prioritaires."""
    tournees = pd.DataFrame(
        [
            {"tournee_id": "T_PRIO", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T_B1", "vehicule_id": "VEH02", "site_id": "S01", "ordre": 1, "village_id": "V02", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T_B2", "vehicule_id": "VEH03", "site_id": "S01", "ordre": 1, "village_id": "V03", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
        ]
    )
    personnel = pd.DataFrame(
        [
            {"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 15.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
            {"personne_id": "PER02", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 15.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
        ]
    )
    besoins = pd.DataFrame(
        [
            {"tournee_id": "T_PRIO", "role": "chauffeur", "nombre_souhaite": 2, "nombre_minimal": 2, "priorite_tournee": 5},
            {"tournee_id": "T_B1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1, "priorite_tournee": 1},
            {"tournee_id": "T_B2", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1, "priorite_tournee": 1},
        ]
    )
    res = resoudre_affectation_personnel(tournees, personnel, besoins)
    etats = dict(zip(res["etat_tournees"]["tournee_id"], res["etat_tournees"]["etat_tournee"]))
    assert etats["T_PRIO"] == "couverte"
    assert etats["T_B1"] == "abandonnee"
    assert etats["T_B2"] == "abandonnee"
    assert set(res["planning"]["tournee_id"]) == {"T_PRIO"}


def test_opt_05_lexicographie_et_couts_differents():
    """Exemple obligatoire : 3 personnes nécessaires et 3 disponibles de coûts différents -> toutes 3 affectées, pas seulement les 2 moins chères."""
    tournees = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
        ]
    )
    personnel = pd.DataFrame(
        [
            {"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 10.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
            {"personne_id": "PER02", "role": "logisticien", "competence": "stock", "heures_max": 8.0, "cout_h": 12.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
            {"personne_id": "PER03", "role": "logisticien", "competence": "stock", "heures_max": 8.0, "cout_h": 80.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
            {"personne_id": "PER04", "role": "logisticien", "competence": "stock", "heures_max": 8.0, "cout_h": 120.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
        ]
    )
    besoins = pd.DataFrame(
        [
            {"tournee_id": "T1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
            {"tournee_id": "T1", "role": "logisticien", "nombre_souhaite": 2, "nombre_minimal": 1},
        ]
    )
    res = resoudre_affectation_personnel(tournees, personnel, besoins)
    assert res["status"] == "OPTIMAL"
    # 1 chauffeur (PER01) + 2 logisticiens les moins chers (PER02 à 12 DT/h et PER03 à 80 DT/h, pas PER04 à 120 DT/h)
    assert set(res["planning"]["personne_id"]) == {"PER01", "PER02", "PER03"}
    assert res["cout_total_dt"] == pytest.approx((10.0 + 12.0 + 80.0) * 2.0)


def test_opt_06_limite_temps_et_statut_non_optimal():
    """Si une étape lexicographique retourne TIME_LIMIT ou SUBOPTIMAL, status ne doit JAMAIS être OPTIMAL."""
    entrees = _charger_donnees_csv()

    # 1. Simulation d'un TIME_LIMIT à la première étape lexicographique (avec solution réalisable trouvée)
    def _faux_tl(model, deadline):
        model.optimize()
        return "TIME_LIMIT", False

    with patch("modules.module_8._executer_passe_gurobi", side_effect=_faux_tl):
        res_tl = run(entrees, {"time_limit": 0.001, "budget_max": 60000.0})
    assert res_tl["status"] == "TIME_LIMIT"
    assert not res_tl["status"].startswith("OPTIMAL")
    assert res_tl["meta"]["optimalite_prouvee"] is False
    assert res_tl["meta"]["lexicographie_garantie"] is False
    assert res_tl["meta"]["type_resultat"] == "SOLUTION_REALISABLE_NON_OPTIMALE"
    assert len(res_tl["meta"]["etapes_lexico"]) == 1

    # 2. Étapes 1 & 2 optimales mais passe suivante SUBOPTIMAL -> résultat global non optimal
    appels = {"n": 0}

    def _faux_exec(model, deadline):
        model.optimize()
        appels["n"] += 1
        if appels["n"] <= 2:
            return "OPTIMAL", True
        return "SUBOPTIMAL", False

    with patch("modules.module_8._executer_passe_gurobi", side_effect=_faux_exec):
        res_sub = run(entrees, {"budget_max": 60000.0})
    assert res_sub["status"] == "SUBOPTIMAL"
    assert not res_sub["status"].startswith("OPTIMAL")
    assert res_sub["meta"]["optimalite_prouvee"] is False
    assert res_sub["meta"]["lexicographie_garantie"] is False
    assert len(res_sub["meta"]["etapes_lexico"]) == 3


# ---------------------------------------------------------------------------
# 2. Contraintes d'affectation, temps, minuit, multi-jours et transitions
# ---------------------------------------------------------------------------


def test_constr_01_chevauchement_horaire():
    """Une même personne ne peut couvrir deux tournées simultanées."""
    tournees = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T2", "vehicule_id": "VEH02", "site_id": "S01", "ordre": 1, "village_id": "V02", "heure_depart": "09:30", "heure_arrivee": "11:30", "quantite_kg": 100},
        ]
    )
    personnel = pd.DataFrame(
        [{"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 12.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"}]
    )
    besoins = pd.DataFrame(
        [
            {"tournee_id": "T1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
            {"tournee_id": "T2", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
        ]
    )
    res = resoudre_affectation_personnel(tournees, personnel, besoins)
    assert len(res["planning"]) == 1
    assert res["statut_operationnel"] == "PARTIEL"


def test_constr_02_convention_trajet_definitive_et_meme_jour():
    """Convention 'trajet' exclusive : 08:00->11:00 = 3h, rejet arrivée < départ, minuit et 'arret'."""
    t_trajet_ok = pd.DataFrame(
        [{"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "11:00", "quantite_kg": 100}]
    )
    agg_t = _preparer_tournees(t_trajet_ok)
    assert agg_t.loc[0, "duree_h"] == pytest.approx(3.0)
    assert "nb_jours" not in agg_t.columns

    # La convention 'arret' n'est plus autorisée
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_trajet_ok, convention_horaire="arret")
    with pytest.raises(ErreurValidationM8):
        run(_charger_donnees_csv(), {"convention_horaire": "arret"})

    # Arrivée antérieure au départ et passage à minuit (22:00 -> 02:00) doivent être rejetés
    t_invalide_ordre = pd.DataFrame(
        [{"tournee_id": "T_INV", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "11:00", "heure_arrivee": "09:00", "quantite_kg": 100}]
    )
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_invalide_ordre)

    t_minuit = pd.DataFrame(
        [{"tournee_id": "TN1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "22:00", "heure_arrivee": "02:00", "quantite_kg": 100}]
    )
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_minuit)


def test_constr_03_dates_et_jour_offset_meme_jour():
    """Dates différentes, date partielle ou chronologie décroissante entre étapes lèvent ErreurValidationM8."""
    # Même date valide
    t_date_ok = pd.DataFrame(
        [{"tournee_id": "TD1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "date_depart": "2026-12-01", "heure_depart": "08:00", "date_arrivee": "2026-12-01", "heure_arrivee": "12:00", "quantite_kg": 100}]
    )
    agg_d = _preparer_tournees(t_date_ok, convention_horaire="trajet")
    assert agg_d.loc[0, "duree_h"] == pytest.approx(4.0)

    # Une seule des deux colonnes de date -> rejet explicite
    t_une_date = pd.DataFrame(
        [{"tournee_id": "TD2", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "date_depart": "2026-12-01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100}]
    )
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_une_date, convention_horaire="trajet")

    # Deux dates différentes -> rejet explicite (pas de tournée multi-jours)
    t_multi_dates = pd.DataFrame(
        [{"tournee_id": "TD3", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "date_depart": "2026-12-01", "heure_depart": "22:00", "date_arrivee": "2026-12-02", "heure_arrivee": "02:00", "quantite_kg": 100}]
    )
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_multi_dates, convention_horaire="trajet")

    # jour_offset différent entre deux étapes d'une même tournée -> rejet explicite
    t_off_diff = pd.DataFrame(
        [
            {"tournee_id": "TO1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "jour_offset": 0, "quantite_kg": 100},
            {"tournee_id": "TO1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 2, "village_id": "V02", "heure_depart": "11:00", "heure_arrivee": "12:00", "jour_offset": 1, "quantite_kg": 100},
        ]
    )
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_off_diff, convention_horaire="trajet")

    # Chronologie décroissante selon ordre -> rejet explicite
    t_ordre_inv = pd.DataFrame(
        [
            {"tournee_id": "TO2", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "11:00", "heure_arrivee": "12:00", "quantite_kg": 100},
            {"tournee_id": "TO2", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 2, "village_id": "V02", "heure_depart": "09:00", "heure_arrivee": "10:00", "quantite_kg": 100},
        ]
    )
    with pytest.raises(ErreurValidationM8):
        _preparer_tournees(t_ordre_inv, convention_horaire="trajet")


def test_constr_04_05_06_07_indispo_competence_role_et_heures_max():
    """Vérifie indisponibilité, compétence manquante, rôle incompatible et heures_max."""
    tournees = pd.DataFrame(
        [{"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "12:00", "quantite_kg": 100}]
    )
    besoins = pd.DataFrame(
        [{"tournee_id": "T1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1, "competence_requise": "frigo"}]
    )

    # 1. Rôle incompatible (logisticien avec compétence frigo, pas chauffeur)
    p_role = pd.DataFrame([{"personne_id": "P1", "role": "logisticien", "competence": "frigo", "heures_max": 8.0, "cout_h": 10.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"}])
    res1 = resoudre_affectation_personnel(tournees, p_role, besoins)
    assert res1["planning"].empty

    # 2. Compétence manquante
    p_comp = pd.DataFrame([{"personne_id": "P2", "role": "chauffeur", "competence": "permis_B", "heures_max": 8.0, "cout_h": 10.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"}])
    res2 = resoudre_affectation_personnel(tournees, p_comp, besoins)
    assert res2["planning"].empty
    assert res2["besoins_non_couverts"].iloc[0]["motif"] == "competence_manquante"

    # 3. Indisponibilité horaire
    p_ind = pd.DataFrame([{"personne_id": "P3", "role": "chauffeur", "competence": "frigo", "heures_max": 8.0, "cout_h": 10.0, "dispo_debut_h": "13:00", "dispo_fin_h": "18:00"}])
    res3 = resoudre_affectation_personnel(tournees, p_ind, besoins)
    assert res3["planning"].empty
    assert res3["besoins_non_couverts"].iloc[0]["motif"] == "disponibilite_insuffisante"

    # 4. Dépassement heures_max (tournée 4h, max 3h)
    p_hmax = pd.DataFrame([{"personne_id": "P4", "role": "chauffeur", "competence": "frigo", "heures_max": 3.0, "cout_h": 10.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"}])
    res4 = resoudre_affectation_personnel(tournees, p_hmax, besoins)
    assert res4["planning"].empty


def test_constr_08_tampon_60_min_et_regles_transition():
    """Tampon par défaut = 60 min : 60 min et >60 min acceptés, <60 min refusé pour une personne,
    autorisé pour deux personnes différentes, aucun tampon aux extrémités, personnalisable."""
    besoins = pd.DataFrame(
        [
            {"tournee_id": "T1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
            {"tournee_id": "T2", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
        ]
    )
    # 1. Exactement 60 min d'écart (08:00-10:00 puis 11:00-13:00), dispo exacte 08:00-13:00 et heures_max=4h :
    # prouve qu'aucun tampon n'est ajouté avant T1 ou après T2 et que 60 min est accepté par défaut.
    t_60 = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T2", "vehicule_id": "VEH01", "site_id": "S02", "ordre": 1, "village_id": "V02", "heure_depart": "11:00", "heure_arrivee": "13:00", "quantite_kg": 100},
        ]
    )
    p_un = pd.DataFrame(
        [{"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 4.0, "cout_h": 12.0, "dispo_debut_h": "08:00", "dispo_fin_h": "13:00"}]
    )
    res_60 = resoudre_affectation_personnel(t_60, p_un, besoins)
    assert res_60["status"] == "OPTIMAL"
    assert len(res_60["planning"]) == 2

    # 2. Plus de 60 min d'écart (75 min) -> accepté
    t_75 = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T2", "vehicule_id": "VEH01", "site_id": "S02", "ordre": 1, "village_id": "V02", "heure_depart": "11:15", "heure_arrivee": "13:15", "quantite_kg": 100},
        ]
    )
    p_un_large = pd.DataFrame(
        [{"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 12.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"}]
    )
    res_75 = resoudre_affectation_personnel(t_75, p_un_large, besoins)
    assert len(res_75["planning"]) == 2

    # 3. Moins de 60 min d'écart (45 min : 10:00 -> 10:45) : impossible pour une seule personne par défaut,
    # possible avec une valeur personnalisée (30 min), et possible avec 2 personnes différentes à 60 min !
    t_45 = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T2", "vehicule_id": "VEH01", "site_id": "S02", "ordre": 1, "village_id": "V02", "heure_depart": "10:45", "heure_arrivee": "12:45", "quantite_kg": 100},
        ]
    )
    res_45_un = resoudre_affectation_personnel(t_45, p_un_large, besoins)
    assert len(res_45_un["planning"]) == 1

    res_45_perso = resoudre_affectation_personnel(
        t_45, p_un_large, besoins, {"tampon_transition_min": 30.0}
    )
    assert len(res_45_perso["planning"]) == 2

    p_deux = pd.DataFrame(
        [
            {"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 12.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
            {"personne_id": "PER02", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 14.0, "dispo_debut_h": "07:00", "dispo_fin_h": "18:00"},
        ]
    )
    res_45_deux = resoudre_affectation_personnel(t_45, p_deux, besoins)
    assert len(res_45_deux["planning"]) == 2
    assert set(res_45_deux["planning"]["personne_id"]) == {"PER01", "PER02"}

    # 4. Tampon spécifique entre sites
    res_site = resoudre_affectation_personnel(
        t_60,
        p_un_large,
        besoins,
        {"tampon_transition_min": 60.0, "tampons_sites": {("S01", "S02"): 75.0}},
    )
    assert len(res_site["planning"]) == 1


def test_constr_09_parametres_transition_invalides():
    """Paramètres de transition négatifs ou non finis lèvent ErreurValidationM8."""
    entrees = _charger_donnees_csv()
    for bad in (-5.0, float("nan"), float("inf"), "abc"):
        with pytest.raises(ErreurValidationM8):
            run(entrees, {"tampon_transition_min": bad})
    with pytest.raises(ErreurValidationM8):
        run(entrees, {"tampons_sites": {("S01", "S02"): -10.0}})


# ---------------------------------------------------------------------------
# 3. Investissements
# ---------------------------------------------------------------------------


def test_inv_tous_cas_budget_et_gains():
    """Budget suffisant, insuffisant, nul, projet trop cher, et gain nul/négatif."""
    entrees = _charger_donnees_csv()

    # Budget suffisant
    res_ok = resoudre_investissements(entrees["projets"], {"budget_max": 60000.0})
    assert res_ok["status"] == "OPTIMAL"
    assert res_ok["budget_utilise_dt"] <= 60000.0
    assert res_ok["budget_restant_dt"] == pytest.approx(60000.0 - res_ok["budget_utilise_dt"])
    assert res_ok["gain_total_dt"] >= res_ok["base"]["gain_total_dt"]

    # Budget insuffisant (< projet le moins cher à 5000 DT)
    res_insuff = resoudre_investissements(entrees["projets"], {"budget_max": 4000.0})
    assert res_insuff["investissements"]["retenu"].sum() == 0
    assert res_insuff["budget_restant_dt"] == pytest.approx(4000.0)

    # Budget nul
    res_nul = resoudre_investissements(entrees["projets"], {"budget_max": 0.0})
    assert res_nul["status"] == "OPTIMAL"
    assert res_nul["investissements"]["retenu"].sum() == 0

    # Gain nul ou négatif : ne doit jamais sélectionner un projet à gain négatif
    proj_gains = pd.DataFrame(
        [
            {"projet_id": "PRJ_POS", "nom": "Utile", "cout_dt": 1000.0, "gain_estime_dt": 3000.0},
            {"projet_id": "PRJ_NUL", "nom": "Neutre", "cout_dt": 1000.0, "gain_estime_dt": 0.0},
            {"projet_id": "PRJ_NEG", "nom": "Deficit", "cout_dt": 1000.0, "gain_estime_dt": -500.0},
        ]
    )
    res_g = resoudre_investissements(proj_gains, {"budget_max": 5000.0})
    retenus = dict(zip(res_g["investissements"]["projet_id"], res_g["investissements"]["retenu"]))
    assert retenus["PRJ_POS"] == 1
    assert retenus["PRJ_NEG"] == 0

    # Budget négatif -> entrée invalide
    with pytest.raises(ErreurValidationM8):
        resoudre_investissements(entrees["projets"], {"budget_max": -100.0})


# ---------------------------------------------------------------------------
# 4. Validation stricte des données
# ---------------------------------------------------------------------------


def test_val_donnees_invalides():
    """Doublons après strip, références absentes, colonnes manquantes, heures/valeurs invalides."""
    entrees = _charger_donnees_csv()

    # Doublons après normalisation d'espaces
    p_space = entrees["personnel"].copy()
    p_space.loc[1, "personne_id"] = " PER01 "
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "personnel": p_space})

    # Référence vers tournée inexistante
    b_unk = entrees["besoins"].copy()
    b_unk.loc[0, "tournee_id"] = "T_INEXISTANTE"
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "besoins": b_unk})

    # Colonne manquante
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "projets": entrees["projets"].drop(columns=["cout_dt"])})

    # Heure invalide & durée nulle
    t_bad = entrees["tournees"].copy()
    t_bad.loc[0, "heure_depart"] = "25:00"
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "tournees": t_bad})

    t_zero = pd.DataFrame(
        [{"tournee_id": "T01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "08:00", "quantite_kg": 100}]
    )
    b_zero = pd.DataFrame(
        [{"tournee_id": "T01", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1}]
    )
    with pytest.raises(ErreurValidationM8):
        resoudre_affectation_personnel(t_zero, entrees["personnel"], b_zero)

    # nombre_minimal > nombre_souhaite et effectifs négatifs
    b_min = entrees["besoins"].copy()
    b_min.loc[0, "nombre_minimal"] = 3
    b_min.loc[0, "nombre_souhaite"] = 1
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "besoins": b_min})

    b_neg = entrees["besoins"].copy()
    b_neg.loc[0, "nombre_minimal"] = -1
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "besoins": b_neg})

    # Valeurs numériques invalides / coûts négatifs / rôles inconnus
    p_nan = entrees["personnel"].copy()
    p_nan["cout_h"] = p_nan["cout_h"].astype(object)
    p_nan.loc[0, "cout_h"] = "invalide"
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "personnel": p_nan})

    p_role = entrees["personnel"].copy()
    p_role.loc[0, "role"] = "pilote"
    with pytest.raises(ErreurValidationM8):
        run({**entrees, "personnel": p_role})


# ---------------------------------------------------------------------------
# 5. Contrat commun, Gantt transitions réelles, et Scénarios
# ---------------------------------------------------------------------------


def test_contrat_01_structure_et_aucune_validation_humaine():
    """Vérifie les 5 clés du contrat, le format des DataFrames et l'absence de statut_validation."""
    entrees = _charger_donnees_csv()
    res = run(entrees, {"budget_max": 60000.0})
    assert set(res.keys()) == {"status", "resultats", "kpi", "graphiques", "meta"}
    assert "statut_validation" not in res
    assert "statut_validation" not in res["meta"]
    assert list(res["resultats"]["planning"].columns) == COLONNES_PLANNING
    assert list(res["resultats"]["investissements"].columns) == COLONNES_INVESTISSEMENTS

    k = _kpi_dict(res)
    for nom_kpi in (
        "tournees_maintenues",
        "tournees_abandonnees",
        "postes_souhaites_satisfaits",
        "postes_minimaux_satisfaits",
        "taux_couverture_besoins",
        "nb_personnes_affectees",
        "heures_totales_affectees",
        "cout_main_oeuvre",
        "taux_utilisation_disponibilites",
        "budget_disponible",
        "budget_utilise",
        "budget_restant",
        "gain_estime_investissements",
    ):
        assert nom_kpi in k


def test_contrat_02_gantt_transitions_uniquement_entre_tournees():
    """Les transitions Gantt (60 min par défaut) ne doivent exister qu'entre deux tournées consécutives d'une même personne."""
    entrees = _charger_donnees_csv()
    res = run(entrees)
    gantt = res["graphiques"]["planning_gantt"]["data"]
    df_trav = gantt["barres_travail"]
    df_trans = gantt["transitions_reelles"]

    # Nombre attendu de transitions = sum_p max(0, nb_tournees_p - 1)
    nb_attendu = sum(max(0, len(grp) - 1) for _, grp in df_trav.groupby("personne_id"))
    assert len(df_trans) == nb_attendu
    assert ((df_trans["tampon_requis_min"] - 60.0).abs() < 1e-6).all()
    assert (df_trans["ecart_reel_min"] >= df_trans["tampon_requis_min"] - 1e-6).all()


def test_contrat_03_scenarios_sans_effet_secondaire():
    """Compare 4 scénarios et vérifie que les CSV sources ne sont pas modifiés."""
    contenu_avant = {
        f.name: f.read_text(encoding="utf-8")
        for f in DATA_DIR.glob("*.csv")
    }
    entrees = _charger_donnees_csv()
    comp = comparer_scenarios(
        {
            "base": {},
            "effectif_reduit": {"personnes_indisponibles": ["PER01", "PER10"]},
            "budget_reduit": {"budget_max": 35000.0},
            "besoins_renforces": {"facteur_souhaite": 1.5},
        },
        entrees,
        {"budget_max": 60000.0},
    )
    assert len(comp) == 4
    assert comp.loc[comp["scenario"] == "base", "status"].iloc[0] == "OPTIMAL"

    for nom, txt in contenu_avant.items():
        assert (DATA_DIR / nom).read_text(encoding="utf-8") == txt


def test_statuts_investissements_echec_et_limite_temps_globale():
    """Vérifie combinaison statuts, infaisabilité, erreur d'exécution et deadline avant/entre les modèles."""
    import gurobipy as gp
    from modules.module_8 import _executer_passe_gurobi as _real_exec

    entrees = _charger_donnees_csv()

    # 1. Échéance expirée entre Partie A et Partie B
    def _exec_timeout_b(model, deadline):
        if model.ModelName == "M8_PartieB_Investissements":
            return "TIME_LIMIT", False
        return _real_exec(model, deadline)

    with patch("modules.module_8._executer_passe_gurobi", side_effect=_exec_timeout_b):
        res = run(entrees, {"time_limit": 10.0, "budget_max": 60000.0})

    assert not res["status"].startswith("OPTIMAL")
    assert res["meta"]["optimalite_prouvee"] is False
    assert res["meta"]["type_resultat"] == "RESULTAT_PARTIEL_ECHEC_SOUS_MODELE"
    assert res["meta"]["personnel"]["solution_trouvee"] is True
    assert res["meta"]["investissements"]["solution_trouvee"] is False
    assert res["meta"]["investissements"]["etat_solution"] == "AUCUNE_SOLUTION_EXPLOITABLE"
    assert not res["resultats"]["planning"].empty
    assert res["resultats"]["investissements"].empty

    # 2. Investissements réalisables mais non prouvés optimaux (SUBOPTIMAL avec SolCount > 0)
    def _exec_subopt_b(model, deadline):
        model.optimize()
        if model.ModelName == "M8_PartieB_Investissements":
            return "SUBOPTIMAL", False
        return "OPTIMAL", True

    with patch("modules.module_8._executer_passe_gurobi", side_effect=_exec_subopt_b):
        res_sub = run(entrees, {"budget_max": 60000.0})
    assert res_sub["status"] == "SUBOPTIMAL"
    assert res_sub["meta"]["type_resultat"] == "SOLUTION_REALISABLE_NON_OPTIMALE"
    assert res_sub["meta"]["investissements"]["solution_trouvee"] is True
    assert res_sub["meta"]["investissements"]["optimalite_prouvee"] is False

    # 3. Modèle d'investissement infaisable pendant que Partie A réussit -> résultat global partiel
    with patch("modules.module_8._executer_passe_gurobi", side_effect=lambda m, d: ("INFEASIBLE", False) if m.ModelName == "M8_PartieB_Investissements" else _real_exec(m, d)):
        res_inf_b = run(entrees, {"budget_max": 60000.0})
    assert res_inf_b["meta"]["type_resultat"] == "RESULTAT_PARTIEL_ECHEC_SOUS_MODELE"
    assert res_inf_b["meta"]["investissements"]["etat_solution"] == "INFAISABLE"
    assert res_inf_b["resultats"]["investissements"].empty
    assert not res_inf_b["resultats"]["planning"].empty

    # 4. Erreur d'exécution Gurobi sur investissements -> préserve Partie A
    with patch("modules.module_8._executer_passe_gurobi", side_effect=lambda m, d: (_ for _ in ()).throw(gp.GurobiError(10001, "Erreur sim")) if m.ModelName == "M8_PartieB_Investissements" else _real_exec(m, d)):
        res_err_b = run(entrees, {"budget_max": 60000.0})
    assert res_err_b["meta"]["investissements"]["etat_solution"] == "ERREUR_EXECUTION"
    assert res_err_b["meta"]["investissements"]["solution_trouvee"] is False
    assert not res_err_b["resultats"]["planning"].empty

    # 5. Deadline expirée avant le premier modèle -> aucun des deux modèles ne résout
    res_a_exp = resoudre_affectation_personnel(
        entrees["tournees"], entrees["personnel"], entrees["besoins"], {}, _deadline=0.0
    )
    assert res_a_exp["statut_solveur"] == "TIME_LIMIT"
    assert res_a_exp["solution_trouvee"] is False
    assert res_a_exp["planning"].empty

    res_b_exp = resoudre_investissements(entrees["projets"], {"budget_max": 60000.0}, _deadline=0.0)
    assert res_b_exp["statut_solveur"] == "TIME_LIMIT"
    assert res_b_exp["solution_trouvee"] is False
    assert res_b_exp["investissements"].empty


def test_taux_utilisation_disponibilites_partielles_multi_plages_et_chevauchements():
    """Vérifie disponibilités partielles, plages multiples, fusion des chevauchements, hors horizon et 0 h."""
    tournees = pd.DataFrame(
        [
            {"tournee_id": "T1", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_depart": "08:00", "heure_arrivee": "10:00", "quantite_kg": 100},
            {"tournee_id": "T2", "vehicule_id": "VEH02", "site_id": "S01", "ordre": 1, "village_id": "V02", "heure_depart": "14:00", "heure_arrivee": "16:00", "quantite_kg": 100},
        ]
    )
    # Horizon exact des tournées : [08:00, 16:00]
    # PER01 : plages qui se chevauchent (07:00-11:00 et 09:00-12:00 -> fusion 07:00-12:00 = 4h dans [08,16])
    #         + 2ème plage (13:30-18:00 -> 2.5h dans [08,16]) => 6.5h réelles sans double comptage !
    # PER02 : hors horizon (18:00-21:00 -> 0h exploitable sur [08,16])
    personnel = pd.DataFrame(
        [
            {"personne_id": "PER01", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 15.0, "dispo_debut_h": "07:00;09:00;13:30", "dispo_fin_h": "11:00;12:00;18:00"},
            {"personne_id": "PER02", "role": "chauffeur", "competence": "permis", "heures_max": 8.0, "cout_h": 10.0, "dispo_debut_h": "18:00", "dispo_fin_h": "21:00"},
        ]
    )
    besoins = pd.DataFrame(
        [
            {"tournee_id": "T1", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
            {"tournee_id": "T2", "role": "chauffeur", "nombre_souhaite": 1, "nombre_minimal": 1},
        ]
    )
    projets = pd.DataFrame(
        [{"projet_id": "PRJ1", "nom": "Test", "cout_dt": 1000.0, "gain_estime_dt": 2000.0}]
    )
    res = run({"tournees": tournees, "personnel": personnel, "besoins": besoins, "projets": projets})
    assert res["status"] == "OPTIMAL"
    assert len(res["resultats"]["planning"]) == 2
    assert set(res["resultats"]["planning"]["personne_id"]) == {"PER01"}

    k = _kpi_dict(res)
    assert k["heures_totales_affectees"] == pytest.approx(4.0)
    assert k["heures_disponibles_horizon"] == pytest.approx(6.5)
    assert k["taux_utilisation_disponibilites"] == pytest.approx(round(100.0 * 4.0 / 6.5, 2))

    # Cas où aucune personne n'a de disponibilité exploitable (hors horizon ou plages_dispo="aucune") -> 0% sans division par zéro
    pers_aucune = personnel[personnel["personne_id"] == "PER02"].copy().reset_index(drop=True)
    pers_aucune["plages_dispo"] = "aucune"
    res_z = run({"tournees": tournees, "personnel": pers_aucune, "besoins": besoins, "projets": projets})
    kz = _kpi_dict(res_z)
    assert kz["heures_disponibles_horizon"] == pytest.approx(0.0)
    assert kz["taux_utilisation_disponibilites"] == pytest.approx(0.0)


def test_integration_format_m7_natif():
    """M8 accepte une sortie réelle de M7 (heure_arrivee < heure_depart, IDs T01_VEH01)."""
    base_data = _charger_donnees_csv()
    tournees_m7 = pd.DataFrame(
        [
            {"tournee_id": "T01_VEH01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V01", "heure_arrivee": 7.42, "heure_depart": 7.92, "quantite_kg": 450.0},
            {"tournee_id": "T01_VEH01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 2, "village_id": "V05", "heure_arrivee": 8.98, "heure_depart": 9.48, "quantite_kg": 350.0},
            {"tournee_id": "T02_VEH01", "vehicule_id": "VEH01", "site_id": "S01", "ordre": 1, "village_id": "V04", "heure_arrivee": 9.0, "heure_depart": 9.5, "quantite_kg": 300.0},
        ]
    )
    assert est_format_m7(tournees_m7) is True
    assert est_format_m7(base_data["tournees"]) is False

    df_p1, periodes = filtrer_tournees_m7_par_periode(tournees_m7, periode=1)
    assert periodes == [1, 2]
    assert list(df_p1["tournee_id"].unique()) == ["T01_VEH01"]

    besoins_m7 = generer_besoins_depuis_tournees(df_p1, base_data["besoins"])
    res = run(
        {
            "tournees": df_p1,
            "personnel": base_data["personnel"],
            "besoins": besoins_m7,
            "projets": base_data["projets"],
        },
        {"convention_horaire": "m7", "budget_max": 60000.0},
    )
    assert res["status"] == "OPTIMAL"
    assert res["meta"]["convention_horaire"] == "m7"
    assert res["resultats"]["etat_tournees"].loc[0, "etat_tournee"] == "couverte"
