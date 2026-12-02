"""Composants d'affichage communs : KPI, graphiques, cartes, export.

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


def afficher_kpis(kpis: list, par_ligne: int = 4) -> None:
    """Cartes KPI ; l'écart avec la solution de base est affiché si fourni."""
    for i in range(0, len(kpis), par_ligne):
        cols = st.columns(par_ligne)
        for col, k in zip(cols, kpis[i:i + par_ligne]):
            delta = None
            if k.get("valeur_base") is not None:
                d = k["valeur"] - k["valeur_base"]
                delta = f"{d:+,.1f} vs base".replace(",", " ")
            sens = "inverse" if k["unite"] in ("DT", "kg", "km") else "normal"
            col.metric(f"{k['nom'].replace('_', ' ')} ({k['unite']})",
                       f"{k['valeur']:,.1f}".replace(",", " "), delta,
                       delta_color=sens, help=k["description"])


def afficher_graphique(nom: str, g: dict) -> None:
    data = g["data"]
    st.markdown(f"**{g['description']}**")
    if g["type"] == "map":
        carte_reseau(data)
    elif g["type"] == "bar":
        df = data.melt(id_vars=data.columns[0], var_name="solution", value_name="valeur")
        st.plotly_chart(px.bar(df, x=data.columns[0], y="valeur", color="solution", barmode="group"),
                        width="stretch", key=nom)
    elif g["type"] == "line":
        df = pd.DataFrame(data)
        st.plotly_chart(px.line(df, x=df.columns[1], y=df.columns[2], color=df.columns[0], markers=True),
                        width="stretch", key=nom)
    elif g["type"] == "heatmap":
        df = pd.DataFrame(data).set_index(data.columns[0])
        st.plotly_chart(px.imshow(df, text_auto=True, aspect="auto", color_continuous_scale="Blues"),
                        width="stretch", key=nom)
    else:
        st.dataframe(pd.DataFrame(data))


def carte_reseau(data: dict) -> None:
    """Carte Folium : sites (ouverts / fermés), villages, liens principal / secours."""
    noeuds = data["noeuds"]
    centre = [sum(n["lat"] for n in noeuds) / len(noeuds), sum(n["lon"] for n in noeuds) / len(noeuds)]
    carte = folium.Map(location=centre, zoom_start=7, tiles="cartodbpositron")
    for l in data["liens"]:
        folium.PolyLine([(l["lat_s"], l["lon_s"]), (l["lat_v"], l["lon_v"])],
                        color="#1f6feb" if l["role"] == "principal" else "#d29922",
                        weight=3 if l["role"] == "principal" else 1.5,
                        dash_array=None if l["role"] == "principal" else "6",
                        tooltip=f"{l['village_id']} ← {l['site_id']} ({l['role']})").add_to(carte)
    for n in noeuds:
        if n["type"] == "site":
            folium.CircleMarker((n["lat"], n["lon"]), radius=6 + 3 * (n["niveau"] or 0),
                                color="#2da44e" if n["ouvert"] else "#8c959f", fill=True,
                                fill_opacity=0.8,
                                tooltip=f"{n['id']} {n['nom']} — niveau {n['niveau']}").add_to(carte)
        else:
            folium.Marker((n["lat"], n["lon"]), tooltip=f"{n['id']} {n['nom']}",
                          icon=folium.Icon(color="red", icon="home")).add_to(carte)
    st_folium(carte, height=480, use_container_width=True, returned_objects=[])


def bouton_export(resultats: dict, nom_fichier: str) -> None:
    """Télécharge toutes les sorties dans une archive ZIP de CSV."""
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        for nom, df in resultats.items():
            z.writestr(f"{nom}.csv", df.to_csv(index=False))
    st.download_button("Exporter les résultats (ZIP)", tampon.getvalue(), nom_fichier, "application/zip")
