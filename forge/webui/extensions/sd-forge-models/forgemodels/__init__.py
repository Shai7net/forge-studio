"""Models: download the models Forge Studio knows from inside Forge, with one list and one Hugging Face token.

The list (installer/models.json) and the code that fetches a file (installer/download_models.py) belong to the
installer, so download-models.bat and this window always offer the same files and continue each other's downloads."""

import os

EXT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI_DIR = os.path.dirname(os.path.dirname(EXT_DIR))
ROOT_DIR = os.path.dirname(os.path.dirname(WEBUI_DIR))  # Forge Studio's folder (it holds forge/webui)
