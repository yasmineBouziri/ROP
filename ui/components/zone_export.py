"""Zone d'export générique des résultats (CSV en ZIP et classeur Excel)."""

from __future__ import annotations

import importlib.util
import io
import zipfile

import pandas as pd
import streamlit as st

from ui.components.messages import afficher_donnees_indisponibles


def _construire_zip(tables: dict[str, pd.DataFrame], kpis: list[dict] | None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for nom, df in tables.items():
            if isinstance(df, pd.DataFrame):
                archive.writestr(f"{nom}.csv", df.to_csv(index=False))
        if kpis:
            archive.writestr("kpi.csv", pd.DataFrame(kpis).to_csv(index=False))
    return buf.getvalue()


def _construire_excel(tables: dict[str, pd.DataFrame], kpis: list[dict] | None) -> bytes | None:
    if importlib.util.find_spec("openpyxl") is None:
        return None
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        if kpis:
            pd.DataFrame(kpis).to_excel(writer, sheet_name="kpi", index=False)
        for nom, df in tables.items():
            if isinstance(df, pd.DataFrame):
                df.to_excel(writer, sheet_name=str(nom)[:31], index=False)
    return buf.getvalue()


def zone_export(
    resultats: dict[str, pd.DataFrame] | None,
    kpis: list[dict] | None = None,
    nom_fichier: str = "resultats_module",
) -> None:
    """Affiche les boutons de téléchargement ZIP (CSV) et Excel si des données existent."""
    tables = {
        nom: df for nom, df in (resultats or {}).items() if isinstance(df, pd.DataFrame)
    }
    if not tables and not kpis:
        afficher_donnees_indisponibles("Aucun résultat disponible à exporter.")
        return

    zip_bytes = _construire_zip(tables, kpis)
    xls_bytes = _construire_excel(tables, kpis)

    if xls_bytes is not None:
        c1, c2 = st.columns(2)
        c1.download_button(
            "Exporter les CSV (ZIP)",
            data=zip_bytes,
            file_name=f"{nom_fichier}.zip",
            mime="application/zip",
            icon=":material/folder_zip:",
            width="stretch",
            key=f"dl_zip_{nom_fichier}",
        )
        c2.download_button(
            "Exporter en Excel",
            data=xls_bytes,
            file_name=f"{nom_fichier}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            icon=":material/table_view:",
            width="stretch",
            key=f"dl_xlsx_{nom_fichier}",
        )
    else:
        st.download_button(
            "Exporter les CSV (ZIP)",
            data=zip_bytes,
            file_name=f"{nom_fichier}.zip",
            mime="application/zip",
            icon=":material/folder_zip:",
            width="stretch",
            key=f"dl_zip_{nom_fichier}",
        )
        st.caption("Export Excel indisponible (`openpyxl` absent).")
