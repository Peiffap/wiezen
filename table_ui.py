"""Compose both Streamlit components with the same local table renderer."""

from pathlib import Path

import streamlit as st

import rules

_ROOT = Path(__file__).parent
MODE_STYLE = _ROOT / "mode.css"


def live_view(view):
    """Keep the full record for advice and replay, send only the two visible tricks."""
    records = view["records"]
    start = max(0, len(records) // 4 - 1) * 4
    return dict(
        view,
        records=records[start:],
        target=rules.TARGETS.get(view.get("contract")),
        trump_card=records[0][1]
        if records and view.get("contract") in ("Troel", "Troela")
        else None,
    )


def table_component(name, asset, element):
    def source(extension):
        return "\n".join(
            (_ROOT / f"{stem}.{extension}").read_text() for stem in ("table", asset)
        )

    return st.components.v2.component(
        name,
        html=f'<div id="{element}"></div>',
        css=MODE_STYLE.read_text() + source("css"),
        js=source("js"),
    )
