import streamlit as st

from utils import format_time_saved, inject_base_css, kpi_card, load_tracker

st.set_page_config(page_title="DECIMAL - Suivi des documents", page_icon="📁", layout="wide")
inject_base_css()

st.title("📁 DECIMAL")
st.subheader("Plateforme de suivi de collecte de documents comptables")

st.markdown(
    """
Bienvenue sur l'outil interne de suivi documentaire du cabinet **DECIMAL**.

Utilisez le menu à gauche pour naviguer :

- **Dashboard** — vue d'ensemble des documents attendus et reçus pour chaque client.
- **Upload Document** — déposez un document reçu, l'IA l'identifie et met à jour le suivi automatiquement.
- **Follow-up Emails** — générez en un clic des emails de relance pour les clients en retard.
"""
)

try:
    data = load_tracker()
    clients = data.get("clients", [])
    total_docs = sum(len(c["documents"]) for c in clients)
    missing_docs = sum(1 for c in clients for d in c["documents"] if d["status"] == "Missing")

    st.write("")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(
            kpi_card(
                "🏢",
                "Clients suivis",
                str(len(clients)),
                "Entreprises clientes actuellement suivies par le cabinet.",
            ),
            unsafe_allow_html=True,
        )
    with col2:
        st.markdown(
            kpi_card(
                "📄",
                "Documents attendus",
                str(total_docs),
                "Total des documents comptables attendus ce mois-ci, tous clients confondus.",
            ),
            unsafe_allow_html=True,
        )
    with col3:
        st.markdown(
            kpi_card(
                "🔴",
                "Documents manquants",
                str(missing_docs),
                "Documents pas encore reçus : ils nécessitent une relance auprès du client.",
            ),
            unsafe_allow_html=True,
        )
    with col4:
        st.markdown(
            kpi_card(
                "⏱️",
                "Temps estimé économisé",
                format_time_saved(missing_docs),
                "Temps de relance manuelle évité grâce aux emails générés automatiquement par l'IA.",
            ),
            unsafe_allow_html=True,
        )
except FileNotFoundError:
    st.error("Le fichier tracker.json est introuvable.")
