"""Section 3 — Comparaison des scénarios, toujours visible (sans expander, Guide IHM §9.5)."""

from __future__ import annotations

from typing import Callable

import pandas as pd
import streamlit as st

from ui.components.bloc_section import barre_titre_section, carte_contenu
from ui.components.messages import afficher_donnees_indisponibles
from ui.theme import C


def _style_tableau_comparaison(df: pd.DataFrame, ref_nom: str | None) -> pd.io.formats.style.Styler:
    """Surligne la ligne de référence en #FFF8DC et formate les valeurs manquantes par —."""

    def surligner_ref(row):
        if ref_nom and str(row.get("scenario", "")) == str(ref_nom):
            return [f"background-color: {C['ref_surligne']}; font-weight: 700;"] * len(row)
        return [""] * len(row)

    return df.style.apply(surligner_ref, axis=1).format(na_rep="—")


def bloc_comparaison(
    cle: str,
    *,
    scenarios: list[str] | None = None,
    sur_comparer: Callable[[str, list[str]], pd.DataFrame | None] | None = None,
    table_existante: pd.DataFrame | None = None,
    reference_active: str | None = None,
    desactive: bool = False,
) -> None:
    """Rend la section 3 (barre indépendante + carte contrôles + carte tableau comparatif)."""
    barre_titre_section("3. Comparaison des scénarios", "balance", ancre="comparaison")

    scenarios_dispo = scenarios or []
    cle_ref = f"comp_ref_{cle}"
    cle_autres = f"comp_autres_{cle}"

    with carte_contenu(f"comp_ctrl_{cle}"):
        c_ref, c_autres, c_btn = st.columns([1, 2.2, 1.1], vertical_alignment="bottom", gap="medium")
        if scenarios_dispo:
            idx_base = scenarios_dispo.index("base") if "base" in scenarios_dispo else 0
            ref = c_ref.selectbox("Référence", scenarios_dispo, index=idx_base, key=cle_ref)
            autres = c_autres.multiselect(
                "Comparer avec",
                [s for s in scenarios_dispo if s != ref],
                default=[s for s in scenarios_dispo if s != ref][:2],
                key=cle_autres,
            )
        else:
            ref = c_ref.selectbox("Référence", ["—"], disabled=True, key=cle_ref)
            autres = c_autres.multiselect("Comparer avec", [], disabled=True, key=cle_autres)

        with c_btn:
            with st.container(key=f"btn_sec_comp_{cle}"):
                clic = st.button(
                    "Comparer les scénarios",
                    icon=":material/bar_chart:",
                    disabled=desactive or not scenarios_dispo,
                    width="stretch",
                )
        if clic and sur_comparer is not None and scenarios_dispo:
            res_df = sur_comparer(ref, autres)
            if res_df is not None:
                st.session_state[f"comp_table_{cle}"] = {"ref": ref, "table": res_df}

    etat_comp = st.session_state.get(f"comp_table_{cle}")
    df_aff = table_existante if table_existante is not None else (etat_comp["table"] if etat_comp else None)
    ref_aff = reference_active or (etat_comp["ref"] if etat_comp else None)

    with carte_contenu(f"comp_tab_{cle}"):
        if df_aff is None or df_aff.empty:
            afficher_donnees_indisponibles("Choisissez des scénarios à comparer.")
        else:
            st.dataframe(
                _style_tableau_comparaison(df_aff, ref_aff),
                width="stretch",
                hide_index=True,
            )
