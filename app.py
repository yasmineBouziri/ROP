"""Point d'entrée Streamlit : streamlit run app.py"""

from pathlib import Path

import streamlit as st

st.set_page_config(page_title="SOS Resource Manager", layout="wide")

PAGES = Path(__file__).parent / "ui" / "pages"
TITRES = {
    1: "M1 Réseau logistique", 2: "M2 Besoins", 3: "M3 Menus", 4: "M4 Achats",
    5: "M5 Stocks", 6: "M6 Allocation", 7: "M7 Tournées", 8: "M8 Planning",
}
# Chaque module ajoute sa page ui/pages/module_X.py ; seules les pages présentes sont listées.
pages = [st.Page(str(PAGES / f"module_{i}.py"), title=t, url_path=f"module_{i}")
         for i, t in TITRES.items() if (PAGES / f"module_{i}.py").exists()]
st.navigation(pages).run()
