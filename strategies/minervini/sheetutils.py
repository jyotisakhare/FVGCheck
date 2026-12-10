# =========================================================
# GOOGLE SHEETS CONNECTION
# =========================================================
import streamlit as st
import pandas as pd
import gspread
import time

from google.oauth2.service_account import Credentials

from config import CONFIG
from symbol_loader import fetch_symbol
from portfolio import Portfolio


def _has_gcp_secret():
    try:
        return "gcp_service_account" in st.secrets
    except Exception:  # no secrets.toml at all
        return False


def connect_google_sheets():
    """Google Sheets client; stops the page with setup help if credentials are missing."""
    if not _has_gcp_secret():
        st.error(
            "Google Sheets credentials not found: `.streamlit/secrets.toml` has no "
            "`[gcp_service_account]` section.\n\n"
            "Add it (see `.streamlit/secrets.toml.example`): copy it from your Streamlit Cloud "
            "app's **Settings → Secrets**, or create a JSON key for the service account in "
            "Google Cloud Console and paste its fields. Start Streamlit from the repo root."
        )
        st.stop()
    return _connect_google_sheets()


@st.cache_resource
def _connect_google_sheets():

    scope = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive"
    ]

    credentials = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"],
        scopes=scope
    )

    client = gspread.authorize(credentials)

    return client

# =========================================================
# READ GOOGLE SHEET
# =========================================================
def read_sheet(sheet_name, gs_client):

    sheet = gs_client.open(sheet_name).sheet1

    data = sheet.get_all_records()

    df = pd.DataFrame(data)

    return df
