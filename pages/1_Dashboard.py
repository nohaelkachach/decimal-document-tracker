import streamlit as st

from utils import (
    STATUS_LABELS,
    STATUS_MISSING,
    STATUS_RECEIVED,
    compute_relance_level,
    inject_base_css,
    kpi_card,
    load_tracker,
    relance_badge,
    save_tracker,
    status_badge,
)

st.set_page_config(page_title="Dashboard - DECIMAL", page_icon="📊", layout="wide")
inject_base_css()

st.title("📊 Dashboard")
st.caption(
    "Vue d'ensemble des documents attendus par client. Utilisez « Marquer comme reçu » "
    "pour un document arrivé par WhatsApp, email ou papier, ou « Signaler un problème » "
    "si un document reçu s'avère incorrect ou incomplet."
)

data = load_tracker()
clients = data.get("clients", [])

all_client_names = sorted(c["name"] for c in clients)
all_statuses = sorted(STATUS_LABELS.values())

col1, col2 = st.columns([2, 1])
with col1:
    client_filter = st.multiselect("Filtrer par client", options=all_client_names)
with col2:
    status_filter = st.multiselect("Filtrer par statut", options=all_statuses)

COLUMN_WIDTHS = [2.2, 1.6, 0.9, 1.2, 1.1, 1.5, 1.8]

total_rows = 0
missing_count = 0
received_count = 0
row_counter = 0

with st.container(key="dash_header"):
    header_cols = st.columns(COLUMN_WIDTHS)
    for col, label in zip(
        header_cols,
        ["Client", "Type de document", "Période", "Statut", "Échéance", "Niveau de relance", ""],
    ):
        col.markdown(f"**{label}**")

for i, client in enumerate(clients):
    if client_filter and client["name"] not in client_filter:
        continue

    docs = client["documents"]
    filtered_docs = [
        d for d in docs if not status_filter or STATUS_LABELS.get(d["status"], d["status"]) in status_filter
    ]
    if not filtered_docs:
        continue

    client_received = sum(1 for d in docs if d["status"] == STATUS_RECEIVED)
    client_total = len(docs)
    progress_ratio = client_received / client_total if client_total else 0

    with st.container(key=f"client_block_{i}"):
        st.markdown(
            f"**{client['name']}** — {client_received}/{client_total} documents reçus"
        )
        st.progress(progress_ratio)

        for doc in filtered_docs:
            total_rows += 1
            if doc["status"] == STATUS_RECEIVED:
                received_count += 1
            else:
                missing_count += 1

            parity = "even" if row_counter % 2 == 0 else "odd"
            with st.container(key=f"row_{parity}_{row_counter}"):
                row = st.columns(COLUMN_WIDTHS)
                row[0].write(client["name"])
                row[1].write(doc["type"])
                row[2].write(doc["period"])
                row[3].markdown(status_badge(doc["status"]), unsafe_allow_html=True)
                row[4].write(doc["deadline"])

                if doc["status"] == STATUS_MISSING:
                    relance_label, _ = compute_relance_level(doc["deadline"])
                    row[5].markdown(relance_badge(relance_label), unsafe_allow_html=True)
                    button_key = f"receive_{client['name']}_{doc['type']}_{doc['period']}"
                    if row[6].button("Marquer comme reçu", key=button_key, type="primary"):
                        doc["status"] = STATUS_RECEIVED
                        save_tracker(data)
                        st.rerun()
                else:
                    row[5].write("—")
                    report_key = f"report_{client['name']}_{doc['type']}_{doc['period']}"
                    if row[6].button("⚠️ Signaler un problème", key=report_key):
                        doc["status"] = STATUS_MISSING
                        save_tracker(data)
                        st.rerun()
            row_counter += 1

if total_rows == 0:
    st.info("Aucun document ne correspond aux filtres sélectionnés.")

st.divider()
col_a, col_b = st.columns(2)
with col_a:
    st.markdown(
        kpi_card("🔴", "Documents manquants (filtre actuel)", str(missing_count), "Documents à relancer selon les filtres appliqués ci-dessus."),
        unsafe_allow_html=True,
    )
with col_b:
    st.markdown(
        kpi_card("✅", "Documents reçus (filtre actuel)", str(received_count), "Documents déjà collectés selon les filtres appliqués ci-dessus."),
        unsafe_allow_html=True,
    )
