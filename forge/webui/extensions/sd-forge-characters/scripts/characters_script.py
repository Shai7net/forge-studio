"""Characters: the tab (forgecharacters/ui.py) and its routes (forgecharacters/api.py)."""

import os
import sys

EXT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if EXT_DIR not in sys.path:
    sys.path.insert(0, EXT_DIR)

from modules import script_callbacks  # noqa: E402

from forgecharacters import NAME, api, ui  # noqa: E402


def on_ui_tabs():
    return [(ui.build(), NAME, "characters")]


def on_app_started(demo, app):
    api.mount(app)


script_callbacks.on_ui_tabs(on_ui_tabs)
script_callbacks.on_app_started(on_app_started)
