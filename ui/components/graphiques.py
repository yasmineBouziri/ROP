"""Composants génériques de graphiques Plotly et cartes Folium (Guide IHM §5-6)."""

from __future__ import annotations

import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_folium import st_folium

from ui.components.messages import afficher_donnees_indisponibles
from ui.components.tableaux import afficher_tableau
from ui.theme import C


def _labels_propres(df: pd.DataFrame) -> dict[str, str]:
    return {c: str(c).replace("_", " ").capitalize() for c in df.columns}


def _fig_bar(df: pd.DataFrame, empile: bool = False):
    noms = _labels_propres(df)
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if c not in num_cols]
    x_col = cat_cols[0] if cat_cols else df.columns[0]

    if len(num_cols) == 1 and len(cat_cols) >= 2:
        color_col = cat_cols[1]
        return px.bar(
            df,
            x=x_col,
            y=num_cols[0],
            color=color_col,
            barmode="stack" if empile else "group",
            labels=noms,
        )
    if len(num_cols) >= 2:
        long = df.melt(id_vars=x_col, value_vars=num_cols, var_name="serie", value_name="valeur")
        return px.bar(
            long,
            x=x_col,
            y="valeur",
            color="serie",
            barmode="stack" if empile else "group",
            labels={**noms, "serie": "Série", "valeur": "Valeur"},
        )
    y_col = num_cols[0] if num_cols else df.columns[min(1, len(df.columns) - 1)]
    return px.bar(df, x=x_col, y=y_col, labels=noms)


def _fig_line(df: pd.DataFrame):
    noms = _labels_propres(df)
    if len(df.columns) >= 3:
        return px.line(
            df,
            x=df.columns[1],
            y=df.columns[2],
            color=df.columns[0],
            markers=True,
            labels=noms,
        )
    if len(df.columns) == 2:
        return px.line(df, x=df.columns[0], y=df.columns[1], markers=True, labels=noms)
    return None


def _fig_pie(df: pd.DataFrame):
    noms = _labels_propres(df)
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if c not in num_cols]
    if not num_cols or not cat_cols:
        return None
    return px.pie(df, names=cat_cols[-1], values=num_cols[0], hole=0.35, labels=noms)


def _fig_heatmap(df: pd.DataFrame):
    pivot = df
    if len(df.columns) == 3 and pd.api.types.is_numeric_dtype(df[df.columns[2]]):
        pivot = df.pivot(index=df.columns[0], columns=df.columns[1], values=df.columns[2])
    else:
        pivot = df.set_index(df.columns[0])
    return px.imshow(
        pivot,
        text_auto=True,
        aspect="auto",
        color_continuous_scale=[C["bleu_clair"], C["bleu"]],
    )


def _fig_gantt(df: pd.DataFrame):
    if {"debut", "fin"} <= set(df.columns) and "ressource" in df.columns:
        return px.timeline(
            df,
            x_start="debut",
            x_end="fin",
            y="ressource",
            color="tache" if "tache" in df.columns else None,
            labels=_labels_propres(df),
        )
    return None


def carte_reseau(data: dict, hauteur: int = 420, cle: str | None = None) -> None:
    """Affiche une carte Folium générique (nœuds et liens optionnels)."""
    if not isinstance(data, dict) or not data.get("noeuds"):
        afficher_donnees_indisponibles("Aucune coordonnée géographique à afficher sur la carte.")
        return

    noeuds = data["noeuds"]
    centre = [
        sum(float(n["lat"]) for n in noeuds) / len(noeuds),
        sum(float(n["lon"]) for n in noeuds) / len(noeuds),
    ]
    carte = folium.Map(location=centre, zoom_start=7, tiles="OpenStreetMap", control_scale=True)

    for lien in data.get("liens", []):
        principal = lien.get("role") == "principal"
        tooltip_txt = (
            lien.get("tooltip")
            or f"{lien.get('village_id', '')} ← {lien.get('site_id', '')} ({lien.get('role', '')})"
        )
        folium.PolyLine(
            [(float(lien["lat_s"]), float(lien["lon_s"])), (float(lien["lat_v"]), float(lien["lon_v"]))],
            color=C["bleu"] if principal else C["jaune"],
            weight=3.5 if principal else 2,
            dash_array=None if principal else "6 6",
            opacity=0.9,
            tooltip=tooltip_txt,
        ).add_to(carte)

    for noeud in noeuds:
        if noeud.get("type") == "site":
            ouvert = bool(noeud.get("ouvert"))
            niveau = noeud.get("niveau") or 0
            folium.CircleMarker(
                (noeud["lat"], noeud["lon"]),
                radius=7 + 4 * niveau,
                color=C["bleu_fonce"] if ouvert else C["gris"],
                weight=2,
                fill=True,
                fill_color=C["vert"] if ouvert else C["carte"],
                fill_opacity=0.9,
                tooltip=f"{noeud.get('id', '')} {noeud.get('nom', '')}",
            ).add_to(carte)
        else:
            folium.Marker(
                (noeud["lat"], noeud["lon"]),
                tooltip=f"{noeud.get('id', '')} {noeud.get('nom', '')}",
                icon=folium.Icon(color="darkblue", icon="home", prefix="fa"),
            ).add_to(carte)

    st_folium(carte, height=hauteur, use_container_width=True, returned_objects=[], key=cle)


def afficher_graphique(nom: str, graphique: dict | None, hauteur: int = 380) -> None:
    """Affiche un graphique {type, data, description} produit selon le contrat commun."""
    if not isinstance(graphique, dict):
        afficher_donnees_indisponibles("Graphique non disponible.")
        return

    description = graphique.get("description")
    if description:
        st.caption(description)

    type_g = str(graphique.get("type", "")).lower()
    data = graphique.get("data")

    if type_g == "map":
        carte_reseau(data, hauteur=hauteur, cle=f"carte_{nom}")
        return

    df = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data or [])
    if df.empty:
        afficher_donnees_indisponibles("Aucune donnée disponible pour ce graphique.")
        return

    constructeurs = {
        "bar": lambda d: _fig_bar(d, empile=False),
        "bar_empile": lambda d: _fig_bar(d, empile=True),
        "line": _fig_line,
        "pie": _fig_pie,
        "heatmap": _fig_heatmap,
        "gantt": _fig_gantt,
    }
    fig = constructeurs[type_g](df) if type_g in constructeurs else None
    if fig is None:
        afficher_tableau(df)
        return

    fig.update_layout(height=hauteur, legend_title_text="")
    st.plotly_chart(
        fig,
        width="stretch",
        config={"displayModeBar": False},
        key=f"graphique_{nom}",
    )
