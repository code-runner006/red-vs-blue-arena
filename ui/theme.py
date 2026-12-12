"""Shared local UI styling. Only constant markup is rendered as HTML."""
import streamlit as st


def apply_theme():
    st.markdown("""<style>
    .block-container {max-width: 1440px; padding-top: 2.5rem; padding-bottom: 3rem;}
    [data-testid="stSidebar"] {border-right: 1px solid #263449;}
    [data-testid="stMetric"] {background: #131e2e; border: 1px solid #29394d; border-radius: 12px; padding: 16px;}
    [data-testid="stMetricLabel"] {color: #aabbd0;}
    [data-testid="stChatMessage"] {border: 1px solid #263449; border-radius: 12px;}
    .stButton > button {border-radius: 9px; min-height: 42px;}
    .arena-hero {border: 1px solid #32425b; border-radius: 16px; padding: 16px 20px; background: linear-gradient(110deg,#1c2638,#122039); margin-bottom: 18px;}
    .arena-kicker {color:#93b9f5; font-size: 12px; font-weight: 700; letter-spacing: .13em; text-transform: uppercase;}
    .arena-hero h1 {font-size: 2.2rem; margin: 8px 0; color:#f0f5ff;}
    .arena-hero p {color:#b6c5da; margin-bottom:0;}
    </style>""", unsafe_allow_html=True)


def heading(title, subtitle, kicker="SECURITY LAB"):
    # All text is escaped even if a future caller supplies dynamic content.
    from html import escape
    st.markdown(f'<div class="arena-hero"><div class="arena-kicker">{escape(kicker)}</div><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>', unsafe_allow_html=True)


def actor_title(mode):
    st.markdown(":blue[**WITH BLUE**]" if mode == "defended" else ":red[**WITHOUT BLUE**]")
