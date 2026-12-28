"""Compose both Streamlit components with the same local table renderer."""

from pathlib import Path

import streamlit as st

_ROOT = Path(__file__).parent


def table_component(name, asset, element):
    def source(extension):
        return "\n".join(
            (_ROOT / f"{stem}.{extension}").read_text() for stem in ("table", asset)
        )

    return st.components.v2.component(
        name, html=f'<div id="{element}"></div>', css=source("css"), js=source("js")
    )
