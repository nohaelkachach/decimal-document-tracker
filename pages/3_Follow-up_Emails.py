import streamlit as st

from utils import (
    compute_relance_level,
    copy_button,
    generate_followup_email,
    get_groq_client,
    inject_base_css,
    load_tracker,
    relance_badge,
    render_email_card,
    worst_relance_level,
)

st.set_page_config(page_title="Follow-up Emails - DECIMAL", page_icon="✉️", layout="wide")
inject_base_css()

st.title("✉️ Follow-up Emails")
st.caption(
    "Les clients ayant des documents manquants sont listés ci-dessous. Ouvrez une section "
    "pour générer automatiquement son email de relance."
)

data = load_tracker()
clients = data.get("clients", [])

clients_with_missing = []
for client in clients:
    missing = [d for d in client["documents"] if d["status"] == "Missing"]
    if missing:
        clients_with_missing.append((client, missing))

if not clients_with_missing:
    st.success("Tous les clients sont à jour, aucune relance nécessaire ! 🎉")
else:
    st.write(f"**{len(clients_with_missing)} client(s)** ont des documents manquants.")

    for client, missing in clients_with_missing:
        overall_level = worst_relance_level(missing)

        with st.expander(f"📌 {client['name']} — {len(missing)} document(s) manquant(s)"):
            st.markdown(
                f"**Niveau de relance :** {relance_badge(overall_level)}",
                unsafe_allow_html=True,
            )
            st.write("**Documents manquants :**")
            for d in missing:
                doc_level, _ = compute_relance_level(d["deadline"])
                st.markdown(
                    f"- {d['type']} ({d['period']}) — échéance : {d['deadline']} — {relance_badge(doc_level)}",
                    unsafe_allow_html=True,
                )

            session_key = f"email_{client['name']}"
            missing_fingerprint = tuple(sorted((d["type"], d["period"], d["deadline"]) for d in missing))
            cached = st.session_state.get(session_key)

            if cached is None or cached["fingerprint"] != missing_fingerprint:
                with st.spinner(f"Génération de l'email de relance pour {client['name']}..."):
                    try:
                        groq_client = get_groq_client()
                        email_text = generate_followup_email(groq_client, client, missing)
                        st.session_state[session_key] = {
                            "fingerprint": missing_fingerprint,
                            "text": email_text,
                        }
                    except Exception as e:
                        st.error(f"Erreur lors de la génération : {e}")

            cached = st.session_state.get(session_key)
            if cached is not None and cached["fingerprint"] == missing_fingerprint:
                st.markdown("**✉️ Email de relance généré automatiquement :**")
                st.markdown(
                    render_email_card(client.get("email", ""), cached["text"]),
                    unsafe_allow_html=True,
                )
                copy_button(cached["text"], key=str(abs(hash(client["name"]))))
