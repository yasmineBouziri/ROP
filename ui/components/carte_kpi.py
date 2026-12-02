"""Indicateurs KPI (guide IHM §5). Lisent le format commun kpi() de core/results.py."""

from __future__ import annotations

import html

import streamlit as st

from ui.theme import C, icone


def formater(valeur, unite: str = "") -> str:
    """Nombre lisible à la française : 341 640 DT, 12,5 %."""
    if valeur is None:
        return "—"
    if isinstance(valeur, float) and not valeur.is_integer() and abs(valeur) < 1000:
        txt = f"{valeur:,.1f}"
    else:
        txt = f"{valeur:,.0f}"
    txt = txt.replace(",", " ").replace(".", ",")
    return f"{txt} {unite}".strip()


def ecart(valeur, reference, bon_si_baisse: bool = True):
    """(texte, couleur, fond) de l'écart relatif à une référence, ou None."""
    if reference in (None, 0) or valeur is None:
        return None
    d = 100 * (valeur - reference) / abs(reference)
    if abs(d) < 0.05:
        return ("= base", C["gris"], C["gris_clair"])
    bon = (d < 0) == bon_si_baisse
    fleche = "↓" if d < 0 else "↑"
    return (f"{fleche} {abs(d):.1f} %".replace(".", ","),
            C["vert"] if bon else C["rouge"], C["vert_clair"] if bon else C["rouge_clair"])


def _delta_html(delta) -> str:
    if not delta:
        return ""
    texte, coul, fond = delta
    return f'<span class="kpi-delta" style="color:{coul};background:{fond}">{html.escape(texte)}</span>'


def carte_kpi(titre: str, valeur: str, ic: str, *, complement: str = "", delta=None,
              couleur: str | None = None, aide: str = "") -> None:
    """Carte KPI : icône, libellé, valeur, écart éventuel (tuple de ecart())."""
    coul = couleur or C["bleu"]
    st.markdown(
        f'<div class="kpi" title="{html.escape(aide)}">'
        f'<div class="kpi-icone" style="background:{coul}1A">{icone(ic, coul)}</div>'
        f'<div><div class="kpi-nom">{html.escape(titre)}</div>'
        f'<div class="kpi-valeur">{html.escape(valeur)} <small>{html.escape(complement)}</small></div>'
        f'{_delta_html(delta)}</div></div>', unsafe_allow_html=True)


def liste_kpi(lignes: list[dict]) -> None:
    """Liste compacte « Indicateurs clés » : dicts {titre, valeur, icone, delta, aide}."""
    st.markdown("".join(
        f'<div class="kpi-ligne" title="{html.escape(l.get("aide", ""))}">{icone(l["icone"])}'
        f'<div><div class="kpi-nom">{html.escape(l["titre"])}</div>'
        f'<div class="kpi-valeur">{html.escape(l["valeur"])}</div></div>{_delta_html(l.get("delta"))}</div>'
        for l in lignes), unsafe_allow_html=True)
