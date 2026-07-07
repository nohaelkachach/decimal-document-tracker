import base64
import difflib
import html
import json
import os
import re
from datetime import date
from pathlib import Path

import fitz
import streamlit as st
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
TRACKER_PATH = BASE_DIR / "tracker.json"

GROQ_TEXT_MODEL = "llama-3.3-70b-versatile"
GROQ_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"

DOCUMENT_TYPES = ["Facture", "Relevé bancaire", "Fiche de paie"]

STATUS_RECEIVED = "Received"
STATUS_MISSING = "Missing"

STATUS_LABELS = {
    STATUS_RECEIVED: "Reçu ✅",
    STATUS_MISSING: "Manquant 🔴",
}

NAVY = "#1F3A5F"
GREEN = "#27AE60"
RED = "#E74C3C"
LIGHT_BG = "#F5F7FA"
SECONDARY_BG = "#F8F9FA"
BORDER_COLOR = "#E3E7ED"
TEXT_GRAY = "#333333"

STATUS_COLORS = {
    STATUS_RECEIVED: GREEN,
    STATUS_MISSING: RED,
}

STATUS_PILL_LABELS = {
    STATUS_RECEIVED: "Reçu",
    STATUS_MISSING: "Manquant",
}

DECIMAL_EMAIL = "contact@decimal.ma"

RELANCE_PREMIERE = "Première relance"
RELANCE_DEUXIEME = "Deuxième relance"
RELANCE_URGENT = "Urgent"
RELANCE_ESCALADE = "Dépassé — Escalade"

RELANCE_COLORS = {
    RELANCE_PREMIERE: "#2980B9",
    RELANCE_DEUXIEME: "#E67E22",
    RELANCE_URGENT: "#C0392B",
    RELANCE_ESCALADE: "#922B21",
}

RELANCE_SEVERITY = {
    RELANCE_PREMIERE: 0,
    RELANCE_DEUXIEME: 1,
    RELANCE_URGENT: 2,
    RELANCE_ESCALADE: 3,
}

RELANCE_TONE_INSTRUCTIONS = {
    RELANCE_PREMIERE: (
        "C'est une première relance : adopte un ton poli, courtois et bienveillant, "
        "comme une simple prise de contact amicale rappelant l'échéance à venir."
    ),
    RELANCE_DEUXIEME: (
        "C'est une deuxième relance : adopte un ton plus ferme et direct, rappelle que "
        "c'est déjà une seconde demande et insiste sur la nécessité d'agir rapidement."
    ),
    RELANCE_URGENT: (
        "L'échéance est imminente (moins de 2 jours) : adopte un ton urgent et pressant, "
        "insiste clairement sur le caractère critique du délai et demande une action immédiate."
    ),
    RELANCE_ESCALADE: (
        "L'échéance est dépassée : adopte un ton sérieux d'escalade, souligne que le retard "
        "peut impacter le traitement comptable et la conformité du dossier, et demande une "
        "régularisation immédiate."
    ),
}


def compute_relance_level(deadline_str: str, today: date | None = None) -> tuple[str, str]:
    """Return (label, hex_color) based on days remaining until the deadline."""
    today = today or date.today()
    try:
        deadline_date = date.fromisoformat(deadline_str)
    except ValueError:
        return "N/A", "#666666"

    days_remaining = (deadline_date - today).days
    if days_remaining > 5:
        level = RELANCE_PREMIERE
    elif days_remaining >= 2:
        level = RELANCE_DEUXIEME
    elif days_remaining >= 0:
        level = RELANCE_URGENT
    else:
        level = RELANCE_ESCALADE
    return level, RELANCE_COLORS[level]


def worst_relance_level(missing_docs: list[dict], today: date | None = None) -> str:
    levels = [compute_relance_level(d["deadline"], today)[0] for d in missing_docs]
    return max(levels, key=lambda level: RELANCE_SEVERITY.get(level, 0))


def load_tracker() -> dict:
    with open(TRACKER_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_tracker(data: dict) -> None:
    with open(TRACKER_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


@st.cache_resource(show_spinner=False)
def get_groq_client() -> Groq:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY est introuvable. Vérifiez votre fichier .env.")
    return Groq(api_key=api_key)


def pdf_first_page_to_png(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc.load_page(0)
    pixmap = page.get_pixmap(dpi=200)
    return pixmap.tobytes("png")


def classify_document(groq_client: Groq, prompt: str, file_bytes: bytes, mime_type: str) -> str:
    if mime_type == "application/pdf":
        image_bytes = pdf_first_page_to_png(file_bytes)
        image_mime = "image/png"
    else:
        image_bytes = file_bytes
        image_mime = mime_type

    b64_data = base64.b64encode(image_bytes).decode("utf-8")
    response = groq_client.chat.completions.create(
        model=GROQ_VISION_MODEL,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64_data}"}},
                ],
            }
        ],
    )
    return response.choices[0].message.content


def match_client(name_guess: str, clients: list[dict]) -> dict | None:
    if not name_guess:
        return None
    names = [c["name"] for c in clients]
    matches = difflib.get_close_matches(name_guess, names, n=1, cutoff=0.4)
    if matches:
        return next(c for c in clients if c["name"] == matches[0])
    lowered = name_guess.lower()
    for c in clients:
        if c["name"].lower() in lowered or lowered in c["name"].lower():
            return c
    return None


def match_document_type(type_guess: str) -> str | None:
    if not type_guess:
        return None
    t = type_guess.lower()
    if any(k in t for k in ["facture", "invoice", "bill"]):
        return "Facture"
    if any(k in t for k in ["relevé", "releve", "bank statement", "banque", "statement"]):
        return "Relevé bancaire"
    if any(k in t for k in ["fiche de paie", "payslip", "paie", "salary", "bulletin"]):
        return "Fiche de paie"
    return None


def normalize_period(period_guess: str) -> str | None:
    if not period_guess:
        return None
    match = re.search(r"(20\d{2})[-/](\d{1,2})", period_guess)
    if match:
        year, month = match.groups()
        return f"{year}-{int(month):02d}"
    months = {
        "janvier": 1, "february": 2, "février": 2, "fevrier": 2, "march": 3, "mars": 3,
        "april": 4, "avril": 4, "may": 5, "mai": 5, "june": 6, "juin": 6,
        "july": 7, "juillet": 7, "august": 8, "août": 8, "aout": 8,
        "september": 9, "septembre": 9, "october": 10, "octobre": 10,
        "november": 11, "novembre": 11, "december": 12, "décembre": 12, "decembre": 12,
        "january": 1,
    }
    t = period_guess.lower()
    year_match = re.search(r"20\d{2}", t)
    year = year_match.group(0) if year_match else None
    if year:
        for name, num in months.items():
            if name in t:
                return f"{year}-{num:02d}"
    return None


def extract_json(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def generate_followup_email(groq_client: Groq, client: dict, missing: list[dict]) -> str:
    missing_list = "\n".join(
        f"- {d['type']} (période : {d['period']}, échéance : {d['deadline']})" for d in missing
    )
    relance_level = worst_relance_level(missing)
    tone_instruction = RELANCE_TONE_INSTRUCTIONS[relance_level]
    prompt = f"""Tu es un(e) collaborateur(trice) du cabinet comptable marocain DECIMAL.
Rédige un email de relance professionnel en français, adressé nommément au client
"{client['name']}".

Niveau de relance actuel : {relance_level}.
{tone_instruction}

L'email doit :
- s'adresser au client par son nom, "{client['name']}"
- lister précisément, sous forme de puces, les documents manquants ci-dessous avec leurs échéances
- rappeler l'importance de recevoir ces documents rapidement pour le traitement comptable
- adopter le ton décrit ci-dessus selon le niveau de relance
- rester professionnel et concis
- se terminer par une formule de politesse et une signature "L'équipe DECIMAL"

Documents manquants :
{missing_list}

Réponds uniquement avec le texte de l'email (objet inclus en première ligne
sous la forme "Objet : ...").
"""
    response = groq_client.chat.completions.create(
        model=GROQ_TEXT_MODEL,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.choices[0].message.content.strip()


def format_time_saved(missing_count: int, minutes_per_doc: int = 15) -> str:
    total_minutes = missing_count * minutes_per_doc
    hours, minutes = divmod(total_minutes, 60)
    if hours and minutes:
        return f"{hours} h {minutes:02d} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


def copy_button(text: str, key: str, label: str = "📋 Copier l'email") -> None:
    with st.expander("📋 Copier le texte brut de l'email"):
        st.code(text, language=None)
    if st.button(label, key=f"copy_{key}"):
        st.toast("Email copié ! Utilisez l'icône ⧉ du bloc ci-dessus si besoin.", icon="✅")


def inject_base_css() -> None:
    st.markdown(
        f"""
        <style>
        [data-testid="stAppViewContainer"] {{
            color: {TEXT_GRAY};
        }}
        h1, h2, h3 {{ color: {NAVY}; }}

        [data-testid="stSidebar"] {{
            background-color: {NAVY} !important;
        }}
        [data-testid="stSidebar"] * {{
            color: #F5F7FA !important;
        }}
        [data-testid="stSidebarNav"] a[aria-current="page"] {{
            background-color: rgba(255,255,255,0.14);
            border-radius: 6px;
        }}
        [data-testid="stSidebarNav"] a:hover {{
            background-color: rgba(255,255,255,0.08);
            border-radius: 6px;
        }}

        /* Buttons */
        .stButton > button {{
            border-radius: 8px;
            font-weight: 600;
        }}
        [data-testid="stBaseButton-primary"] {{
            background-color: {NAVY} !important;
            color: #FFFFFF !important;
            border: none !important;
            border-radius: 8px !important;
        }}
        [data-testid="stBaseButton-primary"]:hover {{
            background-color: #16304D !important;
            color: #FFFFFF !important;
        }}
        [data-testid="stBaseButton-secondary"] {{
            background-color: {SECONDARY_BG} !important;
            color: {TEXT_GRAY} !important;
            border: 1px solid {BORDER_COLOR} !important;
            border-radius: 8px !important;
        }}
        [data-testid="stBaseButton-secondary"]:hover {{
            background-color: #EDEFF2 !important;
            border-color: {NAVY} !important;
            color: {NAVY} !important;
        }}

        /* Pill badges */
        .decimal-pill {{
            display: inline-block;
            padding: 3px 12px;
            border-radius: 999px;
            font-size: 12.5px;
            font-weight: 700;
            line-height: 1.7;
            white-space: nowrap;
        }}

        /* Generic white card (any container key prefixed "card_") */
        [class*="st-key-card_"] {{
            background-color: #FFFFFF;
            border: 1px solid {BORDER_COLOR};
            border-radius: 12px;
            box-shadow: 0 1px 3px rgba(15,35,60,0.06);
            padding: 18px 20px;
            margin-bottom: 14px;
        }}

        /* Dashboard table header */
        .st-key-dash_header [data-testid="stHorizontalBlock"] {{
            background-color: {NAVY};
            border-radius: 10px 10px 0 0;
            padding: 10px 2px;
        }}
        .st-key-dash_header [data-testid="stHorizontalBlock"] > div {{
            border-right: 1px solid rgba(255,255,255,0.18);
        }}
        .st-key-dash_header [data-testid="stHorizontalBlock"] p {{
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }}

        /* Dashboard per-client card */
        [class*="st-key-client_block_"] {{
            background-color: #FFFFFF;
            border: 1px solid {BORDER_COLOR};
            border-radius: 12px;
            box-shadow: 0 1px 3px rgba(15,35,60,0.06);
            padding: 14px 16px 6px 16px;
            margin-bottom: 14px;
        }}

        /* Dashboard alternating rows */
        [class*="st-key-row_even_"],
        [class*="st-key-row_odd_"] {{
            border-bottom: 1px solid {BORDER_COLOR};
            padding: 8px 2px;
            border-radius: 4px;
        }}
        [class*="st-key-row_even_"] {{ background-color: #FFFFFF; }}
        [class*="st-key-row_odd_"] {{ background-color: {SECONDARY_BG}; }}
        [class*="st-key-row_even_"] [data-testid="stHorizontalBlock"] > div,
        [class*="st-key-row_odd_"] [data-testid="stHorizontalBlock"] > div {{
            border-right: 1px solid {BORDER_COLOR};
            padding: 0 14px;
        }}
        [class*="st-key-row_even_"] [data-testid="stHorizontalBlock"] > div:last-child,
        [class*="st-key-row_odd_"] [data-testid="stHorizontalBlock"] > div:last-child {{
            border-right: none;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def pill_badge(label: str, bg_color: str, text_color: str = "#FFFFFF") -> str:
    return (
        f'<span class="decimal-pill" style="background-color:{bg_color}; color:{text_color};">'
        f"{label}</span>"
    )


def status_badge(status: str) -> str:
    color = STATUS_COLORS.get(status, "#666666")
    label = STATUS_PILL_LABELS.get(status, status)
    return pill_badge(label, color)


def relance_badge(level: str) -> str:
    color = RELANCE_COLORS.get(level, "#666666")
    return pill_badge(level, color)


def kpi_card(icon: str, label: str, value: str, caption: str, value_font_size: str = "32px") -> str:
    return f"""
    <div style="
        background:{SECONDARY_BG};
        border:1px solid {BORDER_COLOR};
        border-left:4px solid {NAVY};
        border-radius:12px;
        padding:18px 20px;
        box-shadow:0 1px 3px rgba(15,35,60,0.06);
        min-height:190px;
        box-sizing:border-box;
        display:flex;
        flex-direction:column;
        justify-content:space-between;
    ">
      <div>
        <div style="font-size:13px; color:#6B7280; font-weight:700; text-transform:uppercase; letter-spacing:0.03em;">
          {icon} {label}
        </div>
        <div style="font-size:{value_font_size}; font-weight:800; color:{NAVY}; margin:8px 0 6px 0; line-height:1.25; word-break:break-word;">
          {value}
        </div>
      </div>
      <div style="font-size:13px; color:#5B6472; line-height:1.4;">
        {caption}
      </div>
    </div>
    """


def parse_email_subject(text: str) -> tuple[str, str]:
    lines = text.strip().split("\n", 1)
    first_line = lines[0].strip()
    match = re.match(r"objet\s*:\s*(.+)", first_line, re.IGNORECASE)
    if match:
        subject = match.group(1).strip()
        body = lines[1].strip() if len(lines) > 1 else ""
    else:
        subject = "Rappel — documents comptables manquants"
        body = text.strip()
    return subject, body


def render_email_card(client_email: str, text: str) -> str:
    subject, body = parse_email_subject(text)
    safe_body = html.escape(body).replace("\n", "<br>")
    return f"""
    <div style="
        border:1px solid {BORDER_COLOR};
        border-radius:12px;
        overflow:hidden;
        box-shadow:0 1px 3px rgba(15,35,60,0.08);
        background:#FFFFFF;
        margin-bottom:10px;
    ">
      <div style="
          background:{LIGHT_BG};
          padding:14px 20px;
          border-bottom:1px solid {BORDER_COLOR};
          font-size:13.5px;
          color:{NAVY};
          line-height:1.8;
      ">
        <div><strong>De :</strong> {html.escape(DECIMAL_EMAIL)}</div>
        <div><strong>À :</strong> {html.escape(client_email)}</div>
        <div><strong>Objet :</strong> {html.escape(subject)}</div>
      </div>
      <div style="padding:20px; font-size:14.5px; color:{TEXT_GRAY}; line-height:1.7;">
        {safe_body}
      </div>
    </div>
    """
