"""Page IHM du module M1 — Réseau logistique (template commun, guide IHM §4).

Blocs : en-tête · 1. Scénario et hypothèses · État du module / dépendances ·
Résoudre · 2. Résultats (KPI, carte, graphiques, tableaux) · Export ·
3. Comparaison des scénarios (repliée). Aucune logique mathématique ici :
la page appelle modules/module_1.py et n'affiche que ce que run() renvoie.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import MASTER_FILES
from core.io import charger_entrees, etat_entrees, sauvegarder_sorties
from core.scenarios import (charger_scenario, enregistrer_scenario, lister_scenarios,
                            params_module)
from modules import module_1 as m1
from ui.components.affichage_resultats import afficher_graphique, carte_reseau, tableau, zone_export
from ui.components.badge_statut import code_depuis_solveur
from ui.components.carte_kpi import carte_kpi, ecart, formater, liste_kpi
from ui.components.entete_module import entete_module, navigation_interne, sous_titre, titre_bloc
from ui.theme import C, icone

NUM, NOM, ICONE = 1, "Réseau logistique", "hub"
DESCRIPTION = ("Choisir les dépôts à ouvrir, quand et à quelle taille, et le dépôt principal "
               "et de secours de chaque village, au moindre coût annuel.")
CLE_RES, CLE_COMP = "m1_resultat", "m1_comparaison"
SANS_BARRE = {"displayModeBar": False}

# Producteur de chaque entrée, pour le bloc Dépendances
PRODUCTEURS = {"demande": "M2 — Besoins", "couts_m7": "M7 — Tournées"}
LIBELLES_ENTREES = {
    "sites": "Sites candidats", "villages": "Villages", "produits": "Produits", "periodes": "Périodes",
    "distances": "Distances", "niveaux": "Niveaux de capacité", "investissements": "Coûts d'ouverture",
    "indisponibilites": "Indisponibilités", "demande": "Demande (demande.csv)",
    "couts_m7": "Coûts de transport (couts_transport.csv)",
}

navigation_interne(NUM, NOM, ICONE, [("Optimisation", "tune", "optimisation"),
                                     ("Résultats", "insights", "resultats"),
                                     ("Comparaison", "balance", "comparaison")])

defaut = m1.params_defaut()
scenarios = lister_scenarios(NUM)
sites_ids = list(pd.read_csv(MASTER_FILES["sites"])["site_id"]) if MASTER_FILES["sites"].exists() else []

# Le statut de l'en-tête dépend du bloc Dépendances et du dernier résultat : on réserve sa place.
zone_entete = st.empty()

# =============================================================================
# 1. Scénario et hypothèses  |  État du module
# =============================================================================
col_hyp, col_etat = st.columns([2.3, 1], gap="medium")

with col_hyp:
    titre_bloc("1. Scénario et hypothèses", "tune", "optimisation")
    with st.container(border=True):
        c_sc, c_desc = st.columns([1, 2], vertical_alignment="bottom")
        nom_sc = c_sc.selectbox("Scénario", scenarios,
                                index=scenarios.index("base") if "base" in scenarios else 0,
                                format_func=lambda s: "Scénario de référence" if s == "base" else s)
        sc = charger_scenario(nom_sc)
        c_desc.caption(sc.get("description", ""))
        p = {**defaut, **params_module(sc, NUM)}
        k = f"m1_{nom_sc}_"   # clés liées au scénario : changer de scénario recharge ses valeurs

        a, b, c, d = st.columns(4)
        params = {
            "budget_investissement_dt": a.number_input(
                "Budget d'investissement (DT)", 0, 2_000_000, int(p["budget_investissement_dt"]), 10_000,
                key=k + "budget_dt", help="Montant maximal décaissé pour ouvrir ou agrandir des dépôts."),
            "cout_km_dt": b.number_input(
                "Coût du km (DT/km)", 0.1, 5.0, float(p["cout_km_dt"]), 0.05, key=k + "km",
                help="Remplacé par le coût réel de M7 quand couts_transport.csv existe."),
            "penalite_non_servie_dt_kg": c.number_input(
                "Pénalité non servie (DT/kg)", 0.0, 50.0, float(p["penalite_non_servie_dt_kg"]), 0.5,
                key=k + "penalite", help="Coût d'un kg non livré (achat d'urgence). Plus il est élevé, "
                                          "plus le modèle ouvre de dépôts pour tout servir."),
            "frequence_min_livraisons": d.number_input(
                "Livraisons min. / mois", 1, 30, int(p["frequence_min_livraisons"]), key=k + "freq"),
            "dmax_principal_km": a.number_input(
                "Distance max. principal (km)", 10, 1000, int(p["dmax_principal_km"]), 10, key=k + "dmaxp"),
            "dmax_secours_km": b.number_input(
                "Distance max. secours (km)", 10, 1000, int(p["dmax_secours_km"]), 10, key=k + "dmaxs"),
            "demande": c.number_input(
                "Coefficient demande", 0.5, 2.0, float(p["demande"]), 0.05, key=k + "cdem",
                help="1,15 = demande +15 %."),
            "cout_transport": d.number_input(
                "Coefficient transport", 0.5, 3.0, float(p["cout_transport"]), 0.05, key=k + "ctr"),
        }
        e, f, g = st.columns([1.2, 1.6, 1], vertical_alignment="bottom")
        fermes = p.get("sites_fermes") or []
        fermes = list(fermes) if not isinstance(fermes, dict) else list(fermes)
        if isinstance(p.get("sites_fermes"), dict):
            # panne temporaire définie dans le scénario : conservée telle quelle
            params["sites_fermes"] = p["sites_fermes"]
            e.caption(f"Pannes temporaires du scénario : {p['sites_fermes']}")
        else:
            params["sites_fermes"] = e.multiselect("Sites fermés toute l'année", sites_ids,
                                                   [s for s in fermes if s in sites_ids], key=k + "fermes")
        nb_max = f.slider("Nombre max. de dépôts (0 = libre)", 0, max(len(sites_ids), 1),
                          int(p["nb_max_sites"] or 0), key=k + "nbmax")
        params["nb_max_sites"] = nb_max or None
        params["exiger_secours"] = g.checkbox("Exiger un dépôt de secours", bool(p["exiger_secours"]),
                                              key=k + "secours")

        with st.expander("Paramètres avancés et import de données", icon=":material/settings:"):
            a2, b2, c2 = st.columns(3)
            params["budget"] = a2.number_input("Coefficient budget", 0.0, 3.0, float(p["budget"]), 0.05,
                                               key=k + "cbud")
            params["time_limit"] = b2.number_input("Temps max. solveur (s)", 1, 600, int(p["time_limit"]),
                                                   key=k + "tl")
            params["mip_gap"] = c2.number_input("Écart d'optimalité (mip_gap)", 0.0, 0.5,
                                                float(p["mip_gap"]), 0.001, format="%.3f", key=k + "gap")
            st.caption("Les fichiers importés (CSV UTF-8) remplacent les fichiers par défaut "
                       "pour cette résolution uniquement.")
            imports = {}
            cols = st.columns(3)
            for i, (nom, decl) in enumerate(m1.ENTREES.items()):
                imports[nom] = cols[i % 3].file_uploader(
                    LIBELLES_ENTREES[nom], type="csv", key=f"m1_import_{nom}",
                    help="Colonnes attendues : " + ", ".join(decl["colonnes"]))

        b_enr, _, b_res = st.columns([1.3, 1.2, 1], vertical_alignment="bottom")
        with b_enr.popover("Enregistrer comme scénario", icon=":material/save:", width="stretch"):
            libelle = st.text_input("Nom du scénario", placeholder="ex. budget 150k sans Bizerte")
            desc = st.text_area("Description", height=70)
            if st.button("Enregistrer", type="primary", disabled=not libelle):
                coef_cles = ("demande", "cout_transport", "budget", "sites_fermes")
                propres = {cle: v for cle, v in params.items()
                           if cle not in coef_cles and v != defaut.get(cle)}
                try:
                    cree = enregistrer_scenario(libelle, desc, {cle: params[cle] for cle in coef_cles},
                                                NUM, propres)
                    st.success(f"Scénario « {cree} » enregistré dans scenarios/.")
                except (FileExistsError, ValueError) as err:
                    st.error(str(err))

# ----------------------------------------------------------------------------- État du module
etats = etat_entrees(m1.ENTREES, nom_sc)
manquants = [e for e in etats if e["etat"] == "manquant" and not imports.get(e["nom"])]
fictifs = [e for e in etats if e["etat"] == "secours" and not imports.get(e["nom"])]

with col_etat:
    titre_bloc("État du module", "verified_user")
    with st.container(border=True):
        if manquants:
            etat_code, etat_txt, etat_ic, etat_c = ("donnees_manquantes", "Données manquantes",
                                                    "error", C["rouge"])
            detail = "Importez ou générez les fichiers signalés en rouge."
        elif fictifs:
            etat_code, etat_txt, etat_ic, etat_c = ("donnees_fictives", "Prêt à optimiser",
                                                    "check_circle", C["vert"])
            detail = "Certaines entrées sont des données fictives en attendant leur module producteur."
        else:
            etat_code, etat_txt, etat_ic, etat_c = "pret", "Prêt à optimiser", "check_circle", C["vert"]
            detail = "Toutes les données sont disponibles."
        st.markdown(f'<div class="dep" style="gap:12px">{icone(etat_ic, etat_c, 40)}'
                    f'<div><b style="font-size:1.15rem;color:{C["bleu_fonce"]}">{etat_txt}</b>'
                    f'<small>{detail}</small></div></div>', unsafe_allow_html=True)
        st.divider()
        sous_titre("Dépendances", "account_tree")

        def ligne_dep(ic, coul, titre, detail_):
            return (f'<div class="dep">{icone(ic, coul)}<div>{titre}<small>{detail_}</small></div></div>')

        lignes = []
        propres = [e for e in etats if e["nom"] not in PRODUCTEURS]
        absents = [e for e in propres if e["etat"] == "manquant" and not imports.get(e["nom"])]
        if absents:
            for e_ in absents:
                lignes.append(ligne_dep("cancel", C["rouge"], LIBELLES_ENTREES[e_["nom"]],
                                        f"Fichier attendu : {e_['chemin']}"))
        else:
            lignes.append(ligne_dep("check_circle", C["vert"], "Données maîtres et données M1",
                                    f"{len(propres)} fichiers (sites, villages, distances, coûts…)"))
        for e_ in etats:
            if e_["nom"] not in PRODUCTEURS:
                continue
            prod, lib = PRODUCTEURS[e_["nom"]], LIBELLES_ENTREES[e_["nom"]]
            if imports.get(e_["nom"]):
                lignes.append(ligne_dep("upload_file", C["bleu"], prod, f"{lib} : fichier importé"))
            elif e_["etat"] == "ok":
                lignes.append(ligne_dep("check_circle", C["vert"], prod, f"{lib} : {e_['chemin']}"))
            elif e_["etat"] == "secours":
                lignes.append(ligne_dep("warning", C["orange"], prod,
                                        f"{lib} pas encore produit : demande fictive utilisée"))
            elif e_["etat"] == "optionnel_absent":
                lignes.append(ligne_dep("radio_button_unchecked", C["gris"], prod,
                                        f"{lib} facultatif, absent : coût du km par défaut"))
            else:
                lignes.append(ligne_dep("cancel", C["rouge"], prod, f"{lib} manquant : {e_['chemin']}"))
        st.markdown("".join(lignes), unsafe_allow_html=True)

# ----------------------------------------------------------------------------- Résoudre
with b_res:
    with st.container(key="bouton_resoudre"):
        resoudre = st.button("Résoudre", type="primary", icon=":material/play_arrow:",
                             width="stretch", disabled=bool(manquants))

if resoudre:
    try:
        with st.spinner("Résolution avec Gurobi…"):
            entrees = charger_entrees(m1.ENTREES, nom_sc, imports)
            res = m1.run(entrees, params)
        if res["status"] in ("OPTIMAL", "TIME_LIMIT"):
            sauvegarder_sorties(res["resultats"], NUM, nom_sc)
        st.session_state[CLE_RES] = {"scenario": nom_sc, "params": params, "res": res,
                                     "heure": pd.Timestamp.now().strftime("%d/%m/%Y %H:%M")}
        st.session_state.setdefault("historique", []).append(
            {"module": "M1", "scenario": nom_sc, "statut": res["status"],
             "heure": st.session_state[CLE_RES]["heure"],
             "objectif": res["meta"].get("objectif")})
    except Exception as err:   # données invalides : message lisible plutôt qu'une trace
        st.session_state[CLE_RES] = {"scenario": nom_sc, "erreur": str(err),
                                     "heure": pd.Timestamp.now().strftime("%d/%m/%Y %H:%M")}

dernier = st.session_state.get(CLE_RES)
if dernier is None:
    statut_entete, libelle_entete = etat_code, None
elif "erreur" in dernier:
    statut_entete, libelle_entete = "erreur", None
else:
    statut_entete = code_depuis_solveur(dernier["res"]["status"])
    libelle_entete = None
with zone_entete.container():
    entete_module(NUM, NOM, DESCRIPTION, ICONE, statut_entete, libelle_entete)

# =============================================================================
# 2. Résultats
# =============================================================================
titre_bloc("2. Résultats de l'optimisation", "insights", "resultats")

if dernier is None:
    st.info("Aucune résolution pour l'instant. Choisissez un scénario, ajustez les hypothèses "
            "puis cliquez sur **Résoudre**.", icon=":material/play_circle:")
elif "erreur" in dernier:
    st.error(f"La résolution n'a pas pu être lancée : {dernier['erreur']}", icon=":material/report:")
elif dernier["res"]["status"] not in ("OPTIMAL", "TIME_LIMIT"):
    meta = dernier["res"]["meta"]
    st.error(f"Le problème est **infaisable** pour le scénario « {dernier['scenario']} ». "
             "Contraintes en conflit (IIS Gurobi) : "
             f"{', '.join(meta.get('contraintes_conflit', [])) or 'non identifiées'}. "
             "Essayez d'augmenter les distances maximales ou le budget, ou de rouvrir un site.",
             icon=":material/block:")
else:
    res, meta = dernier["res"], dernier["res"]["meta"]
    K = {x["nom"]: x for x in res["kpi"]}
    R = res["resultats"]
    if dernier["scenario"] != nom_sc:
        st.warning(f"Résultats affichés : scénario « {dernier['scenario']} ». Cliquez sur Résoudre "
                   f"pour calculer « {nom_sc} ».", icon=":material/info:")
    if res["status"] == "TIME_LIMIT":
        st.warning("Limite de temps atteinte : solution réalisable, optimalité non prouvée.",
                   icon=":material/timer:")
    st.caption(f"{icone('schedule', taille=14)} {dernier['heure']} · scénario « {dernier['scenario']} » · "
               f"{meta['temps_resolution_s']} s · {meta['nb_variables']} variables · "
               f"{meta['nb_contraintes']} contraintes · demande : {meta['source_demande']} · "
               f"coût du km : {meta['cout_km_source']}", unsafe_allow_html=True)

    # --- KPI principaux (comparés au dépôt central unique)
    nb_sites_total = len(R["reseau"]["site_id"].unique())
    budget_eff = dernier["params"]["budget_investissement_dt"] * dernier["params"].get("budget", 1.0)
    affect = R["affectation"]
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        carte_kpi("Coût total annuel", formater(K["cout_total"]["valeur"], "DT"), "payments",
                  delta=ecart(K["cout_total"]["valeur"], K["cout_total"]["valeur_base"]),
                  couleur=C["jaune"], aide="Écart avec la solution de base (un seul dépôt central).")
    with k2:
        carte_kpi("Investissement", formater(K["investissement"]["valeur"], "DT"), "construction",
                  complement=f"/ {formater(budget_eff)}", aide=K["investissement"]["description"])
    with k3:
        carte_kpi("Dépôts ouverts", f"{K['nb_sites_ouverts']['valeur']} / {nb_sites_total}", "warehouse",
                  aide=K["nb_sites_ouverts"]["description"])
    with k4:
        n_aff = int(affect["site_principal"].notna().sum())
        n_sec = int((affect["site_secours"].fillna("") != "").sum())
        carte_kpi("Villages desservis", f"{n_aff} / {len(affect)}", "home_work",
                  complement=f"· {n_sec} avec secours", couleur=C["vert"],
                  aide="Villages ayant un dépôt principal ; entre parenthèses ceux qui ont un secours.")
    st.write("")

    # --- Carte | coûts | indicateurs clés
    g1, g2, g3 = st.columns([1.5, 1.25, 0.95], gap="medium")
    with g1:
        with st.container(border=True):
            sous_titre("Carte du réseau", "map")
            carte_reseau(res["graphiques"]["carte_reseau"]["data"], hauteur=380)
    with g2:
        with st.container(border=True):
            sous_titre("Coûts : réseau optimisé vs dépôt central", "bar_chart")
            postes = res["graphiques"]["couts_vs_base"]["data"].rename(
                columns={"optimise": "Réseau optimisé", "base": "Dépôt central seul"})
            long = postes.melt(id_vars="poste", var_name="solution", value_name="DT")
            long["poste"] = long["poste"].replace({"Fonctionnement": "Fonction-<br>nement",
                                                    "Amortissement": "Amortis-<br>sement",
                                                    "Demande non servie": "Non servi"})
            fig = px.bar(long, x="poste", y="DT", color="solution", barmode="group",
                         color_discrete_map={"Réseau optimisé": C["bleu"], "Dépôt central seul": C["jaune"]})
            fig.update_layout(height=380, xaxis_title=None, yaxis_title="DT / an", xaxis_tickangle=0,
                              legend_title_text="")
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key="m1_couts")
    with g3:
        with st.container(border=True):
            sous_titre("Indicateurs clés", "monitoring")

            def ind(nom, titre, ic, unite=None, bon_si_baisse=True):
                x = K[nom]
                return {"titre": titre, "icone": ic, "aide": x["description"],
                        "valeur": formater(x["valeur"], unite or x["unite"]),
                        "delta": ecart(x["valeur"], x.get("valeur_base"), bon_si_baisse)}

            liste_kpi([
                ind("cout_transport", "Coût de transport", "local_shipping"),
                ind("distance_moyenne", "Distance moyenne", "route"),
                ind("taux_utilisation", "Utilisation des capacités", "speed", bon_si_baisse=False),
                ind("demande_non_servie", "Demande non servie", "production_quantity_limits"),
            ])
            st.caption("Écarts par rapport au dépôt central seul.")

    # --- Détails
    st.write("")
    t_cap, t_aff, t_tab, t_exp = st.tabs([":material/stacked_bar_chart: Capacités et charge",
                                          ":material/alt_route: Affectations",
                                          ":material/table: Tableaux détaillés",
                                          ":material/download: Export"])
    with t_cap:
        reseau = R["reseau"]
        charge = (reseau[reseau.construit == 1].assign(charge=lambda d: d.charge_kg + d.charge_froid_kg,
                                                        capacite=lambda d: d.capacite_kg + d.capacite_froid_kg)
                  .groupby("site_id")[["charge", "capacite"]].sum().reset_index())
        a3, b3 = st.columns(2)
        with a3:
            st.caption("Charge annuelle par dépôt et capacité disponible (kg)")
            long = charge.rename(columns={"charge": "Charge", "capacite": "Capacité"}) \
                .melt(id_vars="site_id", var_name="mesure", value_name="kg")
            fig = px.bar(long, x="site_id", y="kg", color="mesure", barmode="group", text_auto=".3s",
                         color_discrete_map={"Charge": C["bleu"], "Capacité": C["gris_clair"]})
            fig.update_layout(height=340, xaxis_title=None, legend_title_text="")
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key="m1_charge")
        with b3:
            afficher_graphique("m1_niveaux", res["graphiques"]["niveaux"], hauteur=340)
        afficher_graphique("m1_utilisation", res["graphiques"]["utilisation"], hauteur=320)
    with t_aff:
        tableau(affect, village_id="Village", site_principal="Dépôt principal",
                site_secours="Dépôt de secours",
                km_principal=st.column_config.NumberColumn("km principal", format="%.0f"),
                km_secours=st.column_config.NumberColumn("km secours", format="%.0f"))
        flux = R["flux"]
        secours_utilises = flux[flux.role == "secours"]
        if len(secours_utilises):
            st.caption("Périodes où un village est servi (en tout ou partie) par son dépôt de secours :")
            tableau(secours_utilises)
    with t_tab:
        for nom_t, df in R.items():
            with st.expander(f"{nom_t}.csv · {len(df)} lignes", icon=":material/table_rows:"):
                tableau(df)
    with t_exp:
        st.caption(f"Sorties enregistrées dans outputs/{dernier['scenario']}/module_1/ "
                   "(reseau.csv et affectation.csv sont lus par M5, M6 et M7).")
        zone_export(R, res["kpi"], f"m1_{dernier['scenario']}")

# =============================================================================
# 3. Comparaison des scénarios (repliée par défaut)
# =============================================================================
st.write("")
titre_bloc("3. Comparaison des scénarios", "balance", "comparaison")
with st.expander("Comparer le scénario de référence à des scénarios enregistrés", expanded=False,
                 icon=":material/compare_arrows:"):
    c_ref, c_autres, c_btn = st.columns([1, 2, 1], vertical_alignment="bottom")
    ref = c_ref.selectbox("Référence", scenarios, index=scenarios.index("base") if "base" in scenarios else 0,
                          key="m1_comp_ref")
    autres = c_autres.multiselect("Comparer avec", [s for s in scenarios if s != ref],
                                  [s for s in scenarios if s != ref], key="m1_comp_autres")
    if c_btn.button("Comparer les scénarios", icon=":material/bar_chart:", width="stretch"):
        lignes = []
        barre = st.progress(0.0, "Résolution des scénarios…")
        choix = [ref] + autres
        for i, s in enumerate(choix):
            try:
                r = m1.run(charger_entrees(m1.ENTREES, s), params_module(charger_scenario(s), NUM))
                ligne = {"scenario": s, "statut": r["status"]}
                ligne.update({x["nom"]: x["valeur"] for x in r["kpi"]})
            except Exception as err:
                ligne = {"scenario": s, "statut": f"ERREUR : {err}"}
            lignes.append(ligne)
            barre.progress((i + 1) / len(choix), f"{s} résolu")
        barre.empty()
        st.session_state[CLE_COMP] = {"ref": ref, "table": pd.DataFrame(lignes)}

    comp = st.session_state.get(CLE_COMP)
    if comp is not None and "cout_total" in comp["table"]:
        t = comp["table"]
        ref_cout = t.loc[t.scenario == comp["ref"], "cout_total"]
        if len(ref_cout):
            t = t.assign(ecart_vs_reference=lambda d: (100 * (d.cout_total / ref_cout.iloc[0] - 1)).round(1))
        a4, b4 = st.columns([1.2, 1])
        with a4:
            fig = px.bar(t, x="scenario", y=["cout_total", "investissement"], barmode="group",
                         labels={"value": "DT", "variable": ""},
                         color_discrete_sequence=[C["bleu"], C["jaune"]])
            fig.update_layout(height=340, xaxis_title=None)
            st.plotly_chart(fig, width="stretch", config=SANS_BARRE, key="m1_comp_fig")
        with b4:
            cols_aff = [c_ for c_ in ("scenario", "statut", "cout_total", "ecart_vs_reference",
                                      "investissement", "nb_sites_ouverts", "demande_non_servie",
                                      "gain_vs_base") if c_ in t]
            tableau(t[cols_aff],
                    cout_total=st.column_config.NumberColumn("Coût total (DT)", format="%.0f"),
                    ecart_vs_reference=st.column_config.NumberColumn("Écart vs réf. (%)", format="%+.1f"),
                    investissement=st.column_config.NumberColumn("Investissement (DT)", format="%.0f"),
                    nb_sites_ouverts="Dépôts", demande_non_servie=st.column_config.NumberColumn(
                        "Non servi (kg)", format="%.0f"),
                    gain_vs_base=st.column_config.NumberColumn("Gain vs dépôt central (%)", format="%.1f"))
        with st.expander("Tous les KPI"):
            tableau(t)
