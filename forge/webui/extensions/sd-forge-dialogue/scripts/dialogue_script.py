"""Dialogue: the tab (a page of its own, javascript/dialogue.js) and its routes (dialogue/api.py)."""

import os
import sys

EXT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if EXT_DIR not in sys.path:
    sys.path.insert(0, EXT_DIR)

import gradio as gr  # noqa: E402
from modules import script_callbacks  # noqa: E402

from dialogue import NAME, api  # noqa: E402


def on_ui_tabs():
    with gr.Blocks(analytics_enabled=False) as tab:
        # the Recent strip (sd-forge-workspace viewer.js) goes after the anchor: drag from it into any row
        gr.HTML('<div id="dlg_recent_anchor"></div><div id="dlg_app" class="dlg-app"></div>')
    return [(tab, NAME, "dialogue")]


def on_app_started(demo, app):
    api.mount(app)


script_callbacks.on_ui_tabs(on_ui_tabs)
script_callbacks.on_app_started(on_app_started)
