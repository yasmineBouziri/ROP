"""Composants génériques d'affichage des indicateurs KPI (Guide IHM §9.4 et §11.2)."""

from __future__ import annotations

import html

import streamlit as st

from ui.theme import C, icone


def formater(valeur, unite: str = "") -> str:
    """Formate un nombre pour l'affichage (espaces et virgule décimale)."""
    if valeur is None:
        return "—"
    if isinstance(valeur, str):
        return f"{valeur} {unite}".strip()
    if isinstance(valeur, float) and not valeur.is_integer() and abs(valeur) < 1000:
        txt = f"{valeur:,.2f}".rstrip("0").rstrip(".")
    else:
        txt = f"{valeur:,.0f}"
    txt = txt.replace(",", " ").replace(".", ",")
    return f"{txt} {unite}".strip()


def ecart(valeur, reference, bon_si_baisse: bool = True):
    """Calcule (texte, couleur, fond) de l'écart relatif à une référence."""
    if reference in (None, 0) or valeur is None:
        return None
    diff_pct = 100.0 * (valeur - reference) / abs(reference)
    if abs(diff_pct) < 0.05:
        return ("= base", C["gris"], C["gris_clair"])
    bon = (diff_pct < 0) == bon_si_baisse
    fleche = "↓" if diff_pct < 0 else "↑"
    return (
        f"{fleche} {abs(diff_pct):.1f} %".replace(".", ","),
        C["vert"] if bon else C["rouge"],
        C["vert_clair"] if bon else C["rouge_clair"],
    )


def _delta_html(delta) -> str:
    if not delta:
        return ""
    texte, coul, fond = delta
    return f'<span class="kpi-delta" style="color:{coul};background:{fond}">{html.escape(texte)}</span>'


def barre_kpi_unifiee(items: list[dict]) -> None:
    """Affiche une seule carte blanche contenant les KPI séparés par des traits verticaux fins."""
    if not items:
        st.info("Aucun indicateur KPI disponible.", icon=":material/info:")
        return

    cellules = []
    for item in items:
        titre = html.escape(str(item.get("titre", "")))
        valeur = html.escape(str(item.get("valeur", "—")))
        complement = str(item.get("complement", "") or "")
        comp_html = f"<small>{html.escape(complement)}</small>" if complement else ""
        aide = html.escape(str(item.get("aide", "") or ""))
        delta_html = _delta_html(item.get("delta"))
        cellules.append(
            f'<div class="sos-kpi-cell" title="{aide}">'
            f'<div class="kpi-nom">{titre}</div>'
            f'<div class="kpi-valeur">{valeur}{comp_html}</div>'
            f'{delta_html}'
            f'</div>'
        )
    st.markdown(f'<div class="sos-kpi-bar">{"".join(cellules)}</div>', unsafe_allow_html=True)


def carte_kpi(
    titre: str,
    valeur: str,
    ic: str = "monitoring",
    *,
    complement: str = "",
    delta=None,
    couleur: str | None = None,
    aide: str = "",
) -> None:
    """Rend un KPI unique dans une cellule simple (utilisé ponctuellement ou via barre_kpi_unifiee)."""
    del ic, couleur
    barre_kpi_unifiee([{"titre": titre, "valeur": valeur, "complement": complement, "delta": delta, "aide": aide}])


def grille_kpi(
    kpis: list[dict],
    icones: dict[str, str] | None = None,
    par_ligne: int = 4,
    bon_si_baisse_unites: tuple[str, ...] = ("DT", "kg", "km", "h"),
) -> None:
    """Rend une liste de KPI issue de run()['kpi'] dans une carte blanche unifiée par rangée."""
    del icones
    if not kpis:
        st.info("Aucun indicateur KPI disponible.", icon=":material/info:")
        return
    cols_par_ligne = max(1, int(par_ligne))
    for i in range(0, len(kpis), cols_par_ligne):
        bloc = kpis[i : i + cols_par_ligne]
        items = []
        for item in bloc:
            nom = str(item.get("nom", ""))
            unite = str(item.get("unite", ""))
            val = item.get("valeur")
            ref = item.get("valeur_base")
            items.append(
                {
                    "titre": nom.replace("_", " ").capitalize(),
                    "valeur": formater(val, unite),
                    "complement": f"base : {formater(ref, unite)}" if ref is not None else "",
                    "delta": ecart(val, ref, bon_si_baisse=unite in bon_si_baisse_unites),
                    "aide": str(item.get("description", "")),
                }
            )
        barre_kpi_unifiee(items)


def liste_kpi(lignes: list[dict]) -> None:
    """Affiche une liste verticale compacte d'indicateurs clés."""
    if not lignes:
        st.caption("Aucun indicateur complémentaire.")
        return
    html_items = "".join(
        f'<div class="kpi-ligne" title="{html.escape(item.get("aide", ""))}">'
        f'{icone(item.get("icone", "analytics"))}'
        f'<div>'
        f'<div class="kpi-nom">{html.escape(str(item["titre"]))}</div>'
        f'<div class="kpi-valeur">{html.escape(str(item["valeur"]))}</div>'
        f'</div>'
        f'{_delta_html(item.get("delta"))}'
        f'</div>'
        for item in lignes
    )
    st.markdown(html_items, unsafe_allow_html=True)
