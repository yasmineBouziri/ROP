"""Blocs de résultats communs : graphiques, cartes, tableaux, export (guide IHM §5).

Ils lisent le format de retour commun de run() ; aucun calcul d'optimisation ici.
"""

from __future__ import annotations

import io
import zipfile

import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_folium import st_folium

from ui.theme import C


def afficher_graphique(nom: str, g: dict, hauteur: int = 380) -> None:
    """Affiche un graphique {type, data, description} produit par run()."""
    data = g["data"]
    st.caption(g["description"])
    if g["type"] == "map":
        carte_reseau(data, hauteur)
        return
    df = pd.DataFrame(data)
    noms = {c: str(c).replace("_", " ").capitalize() for c in df.columns}
    if g["type"] == "bar":
        long = df.melt(id_vars=df.columns[0], var_name="solution", value_name="valeur")
        fig = px.bar(long, x=df.columns[0], y="valeur", color="solution", barmode="group", labels=noms)
    elif g["type"] == "line":
        fig = px.line(df, x=df.columns[1], y=df.columns[2], color=df.columns[0], markers=True, labels=noms)
    elif g["type"] == "heatmap":
        fig = px.imshow(df.set_index(df.columns[0]), text_auto=True, aspect="auto",
                        color_continuous_scale=[C["bleu_clair"], C["bleu"]],
                        labels={"x": "Période", "y": "Site", "color": "Niveau"})
    else:
        st.dataframe(df, hide_index=True, width="stretch")
        return
    fig.update_layout(height=hauteur, legend_title_text="")
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=f"graphique_{nom}")


def carte_reseau(data: dict, hauteur: int = 420) -> None:
    """Carte Folium : sites ouverts / fermés, villages, liens principal (plein) et secours (pointillé)."""
    noeuds = data["noeuds"]
    centre = [sum(n["lat"] for n in noeuds) / len(noeuds), sum(n["lon"] for n in noeuds) / len(noeuds)]
    carte = folium.Map(location=centre, zoom_start=7, tiles="OpenStreetMap", control_scale=True)
    for l in data["liens"]:
        principal = l["role"] == "principal"
        folium.PolyLine([(l["lat_s"], l["lon_s"]), (l["lat_v"], l["lon_v"])],
                        color=C["bleu"] if principal else C["jaune"], weight=3.5 if principal else 2,
                        dash_array=None if principal else "6 6", opacity=0.9,
                        tooltip=f"{l['village_id']} ← {l['site_id']} ({l['role']})").add_to(carte)
    for n in noeuds:
        if n["type"] == "site":
            ouvert = bool(n["ouvert"])
            folium.CircleMarker(
                (n["lat"], n["lon"]), radius=7 + 4 * (n["niveau"] or 0),
                color=C["bleu_fonce"] if ouvert else C["gris"], weight=2, fill=True,
                fill_color=C["vert"] if ouvert else "#FFFFFF", fill_opacity=0.9,
                tooltip=(f"{n['id']} {n['nom']} — niveau {n['niveau']}" if ouvert
                         else f"{n['id']} {n['nom']} — non ouvert")).add_to(carte)
        else:
            folium.Marker((n["lat"], n["lon"]), tooltip=f"{n['id']} {n['nom']}",
                          icon=folium.Icon(color="darkblue", icon="home", prefix="fa")).add_to(carte)
    legende = (
        f'<div style="position:absolute;bottom:18px;left:12px;z-index:9999;background:#fff;'
        f'padding:8px 12px;border-radius:10px;font:13px Nunito,sans-serif;box-shadow:0 1px 4px #0003">'
        f'<span style="color:{C["vert"]}">●</span> dépôt ouvert (taille ∝ niveau)<br>'
        f'<span style="color:{C["gris"]}">○</span> site non ouvert<br>'
        f'<span style="color:{C["bleu"]}">━</span> dépôt principal<br>'
        f'<span style="color:{C["jaune"]}">┅</span> dépôt de secours</div>')
    carte.get_root().html.add_child(folium.Element(legende))
    st_folium(carte, height=hauteur, use_container_width=True, returned_objects=[])


def tableau(df: pd.DataFrame, **config) -> None:
    st.dataframe(df, width="stretch", hide_index=True, column_config=config or None)


def zone_export(resultats: dict, kpis: list, nom_fichier: str) -> None:
    """Export des sorties : archive ZIP de CSV et classeur Excel (une feuille par sortie)."""
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as z:
        for nom, df in resultats.items():
            z.writestr(f"{nom}.csv", df.to_csv(index=False))
        z.writestr("kpi.csv", pd.DataFrame(kpis).to_csv(index=False))
    xls_buf = io.BytesIO()
    with pd.ExcelWriter(xls_buf, engine="openpyxl") as xw:
        pd.DataFrame(kpis).to_excel(xw, sheet_name="kpi", index=False)
        for nom, df in resultats.items():
            df.to_excel(xw, sheet_name=nom[:31], index=False)
    c1, c2 = st.columns(2)
    c1.download_button("Télécharger les CSV (ZIP)", zip_buf.getvalue(), f"{nom_fichier}.zip",
                       "application/zip", icon=":material/folder_zip:", width="stretch")
    c2.download_button("Télécharger le classeur Excel", xls_buf.getvalue(), f"{nom_fichier}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       icon=":material/table_view:", width="stretch")
