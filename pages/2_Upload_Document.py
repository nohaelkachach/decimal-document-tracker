import streamlit as st

from utils import (
    DOCUMENT_TYPES,
    STATUS_LABELS,
    STATUS_RECEIVED,
    classify_document,
    extract_json,
    get_groq_client,
    inject_base_css,
    kpi_card,
    load_tracker,
    match_client,
    match_document_type,
    normalize_period,
    save_tracker,
)

st.set_page_config(page_title="Upload Document - DECIMAL", page_icon="📤", layout="wide")
inject_base_css()

st.title("📤 Upload Document")
st.caption("Déposez un document reçu d'un client : l'IA l'identifie et met à jour le suivi.")

data = load_tracker()
clients = data.get("clients", [])
client_names = [c["name"] for c in clients]

if "last_confirmation" in st.session_state:
    conf = st.session_state["last_confirmation"]
    with st.container(key="card_upload_success"):
        st.success("✅ Document identifié par l'IA et enregistré avec succès dans le suivi DECIMAL !")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown(
                kpi_card("📄", "Type de document", conf["document_type"], "", value_font_size="22px"),
                unsafe_allow_html=True,
            )
        with c2:
            st.markdown(
                kpi_card("🏢", "Client", conf["client_name"], "", value_font_size="22px"),
                unsafe_allow_html=True,
            )
        with c3:
            st.markdown(
                kpi_card("📅", "Période couverte", conf["period"], "", value_font_size="22px"),
                unsafe_allow_html=True,
            )
        st.markdown(
            f"**Statut mis à jour dans le tableau de suivi :** ce document est désormais "
            f"marqué comme **Reçu ✅** (échéance initiale : {conf['deadline']})."
        )

uploaded_file = st.file_uploader("Choisissez un fichier (PDF ou image)", type=["pdf", "png", "jpg", "jpeg"])

if uploaded_file is not None:
    if uploaded_file.type.startswith("image/"):
        st.image(uploaded_file, caption=uploaded_file.name, width=300)
    else:
        st.info(f"Fichier PDF sélectionné : {uploaded_file.name}")

    if st.button("🔍 Analyser avec l'IA", type="primary"):
        st.session_state.pop("last_confirmation", None)
        with st.spinner("Analyse du document en cours..."):
            try:
                groq_client = get_groq_client()
                prompt = f"""Tu es un assistant pour un cabinet comptable marocain nommé DECIMAL.
Voici la liste des clients suivis : {", ".join(client_names)}.
Voici les types de documents possibles : {", ".join(DOCUMENT_TYPES)}.

Analyse le document ci-joint et réponds UNIQUEMENT avec un objet JSON valide,
sans texte additionnel, au format suivant :

{{
  "document_type": "type du document (facture, relevé bancaire ou fiche de paie)",
  "client_name": "nom du client le plus probable parmi la liste fournie",
  "period": "période couverte par le document au format AAAA-MM",
  "summary": "une phrase résumant ce que tu as observé dans le document"
}}
"""
                response_text = classify_document(
                    groq_client, prompt, uploaded_file.getvalue(), uploaded_file.type
                )
                result = extract_json(response_text)
                if result is None:
                    st.error("Impossible d'interpréter la réponse de l'IA.")
                    st.text(response_text)
                else:
                    st.session_state["last_analysis"] = result
            except Exception as e:
                st.error(f"Erreur lors de l'analyse : {e}")

if "last_analysis" in st.session_state:
    result = st.session_state["last_analysis"]

    st.subheader("🤖 Résultat de la classification par l'IA")
    with st.container(key="card_classification"):
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown(
                kpi_card("📄", "Type de document détecté", result.get("document_type", "?"), "", value_font_size="22px"),
                unsafe_allow_html=True,
            )
        with c2:
            st.markdown(
                kpi_card("🏢", "Client identifié", result.get("client_name", "?"), "", value_font_size="22px"),
                unsafe_allow_html=True,
            )
        with c3:
            detected_period = normalize_period(result.get("period", "")) or result.get("period", "?")
            st.markdown(
                kpi_card("📅", "Période détectée", detected_period, "", value_font_size="22px"),
                unsafe_allow_html=True,
            )
        if result.get("summary"):
            st.info(f"💡 {result['summary']}")

    st.markdown("**Vérifiez et corrigez si nécessaire avant de mettre à jour le suivi :**")

    guessed_client = match_client(result.get("client_name", ""), clients)
    guessed_type = match_document_type(result.get("document_type", "")) or DOCUMENT_TYPES[0]
    guessed_period = normalize_period(result.get("period", "")) or ""

    col1, col2, col3 = st.columns(3)
    with col1:
        selected_client_name = st.selectbox(
            "Client",
            options=client_names,
            index=client_names.index(guessed_client["name"]) if guessed_client else 0,
        )
    with col2:
        selected_type = st.selectbox(
            "Type de document",
            options=DOCUMENT_TYPES,
            index=DOCUMENT_TYPES.index(guessed_type) if guessed_type in DOCUMENT_TYPES else 0,
        )
    with col3:
        selected_period = st.text_input(
            "Période (AAAA-MM)",
            value=guessed_period,
            help="Corrigez si nécessaire — format attendu : AAAA-MM (ex : 2026-06).",
        )

    if st.button("✅ Confirmer et marquer comme reçu", type="primary"):
        selected_client = next(c for c in clients if c["name"] == selected_client_name)
        normalized_period = normalize_period(selected_period) or selected_period

        target_doc = next(
            (d for d in selected_client["documents"] if d["type"] == selected_type and d["period"] == normalized_period),
            None,
        )

        if target_doc is None:
            same_type_docs = [d for d in selected_client["documents"] if d["type"] == selected_type]
            if same_type_docs:
                available = ", ".join(
                    f"{d['period']} ({STATUS_LABELS.get(d['status'], d['status'])})" for d in same_type_docs
                )
                st.error(
                    f"Aucun document **{selected_type}** pour la période **{normalized_period}** n'existe dans le "
                    f"suivi de **{selected_client_name}**. Périodes disponibles pour ce type de document chez ce "
                    f"client : {available}. Corrigez la période ci-dessus pour qu'elle corresponde à l'une de ces "
                    f"valeurs, ou vérifiez le client et le type sélectionnés."
                )
            else:
                st.error(
                    f"**{selected_client_name}** n'a aucun document de type **{selected_type}** dans le suivi. "
                    f"Vérifiez le client et le type sélectionnés ci-dessus."
                )
        else:
            target_doc["status"] = STATUS_RECEIVED
            save_tracker(data)
            st.session_state["last_confirmation"] = {
                "document_type": selected_type,
                "client_name": selected_client_name,
                "period": normalized_period,
                "deadline": target_doc["deadline"],
            }
            del st.session_state["last_analysis"]
            st.rerun()
