"""Dialogue: a scene's talking shots as rows. Each row is a face (a picture or a video) and how it speaks:
words written as text (a voice is made, then the lips), the user's own recording (the lips), or the user's own face
video (LivePortrait copies the acting and its sound). Every row is made by one lip engine chosen for that face,
never a mix: FaceFusion EdTalk for human faces, Wav2Lip for animals and cartoons, MuseTalk, LivePortrait.
The rows can be made one by one or all together, and joined into the scene.
"""

import os

NAME = "Dialogue"
EXT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEBUI_DIR = os.path.dirname(os.path.dirname(EXT_DIR))
HOME_DIR = os.path.dirname(os.path.dirname(WEBUI_DIR))  # the folder that holds forge/ (and facefusion/)
ROOT = os.path.join(WEBUI_DIR, "output", "dialogue")
