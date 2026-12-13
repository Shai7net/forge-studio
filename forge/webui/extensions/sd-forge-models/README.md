# sd-forge-models

**⬇ Models**: get a model from inside Forge Studio. The button sits beside the checkpoint at the top of the page (and
in the quick settings of the tabs that show them).

- Every model with what it is for, its size, its files with their sources and licenses, and whether it is here.
- One press downloads it: progress, speed, time left. *Stop* keeps what came down, *Go on* continues from there.
  Several models wait in a queue.
- Says plainly what is wrong: no room on the disk (checked before starting), no connection, a token that is not
  accepted, a license that is not accepted yet.
- **Gated models** (FLUX 3, Ideogram 4.6): the steps with their links, and one field for the Hugging Face token. The
  token is checked at once, kept in Hugging Face's own token file on this computer (so one token serves every model),
  sent to huggingface.co only, and never given back to the page. *Forget it* deletes it.
- Models that run in an environment of their own (FIBO 2.0, Ideogram 4.6) get it set up after the files.
- A new checkpoint, VAE or LoRA is in Forge's lists as soon as it is here, without a restart.
- Other tabs show a small card in the place where a missing model is needed.

## How it is made

There is one list and one downloader: `installer/models.json` and `installer/download_models.py`, the same two files
`install.bat` and `download-models.bat` use. This extension is a window over them, so every download is resumable and
checked against its sha256 either way. Big files come through aria2c when it is there (the installer brings it), and
through Python when it is not. aria2c gets a file's own signed link, never the token.

| File | What it does |
|---|---|
| `forgemodels/catalog.py` | the list, what is here, what is missing, room on the disk |
| `forgemodels/jobs.py` | the queue: one model at a time, progress, stop, errors in plain kinds |
| `forgemodels/runtimes.py` | the separate environments of FIBO 2.0 and Ideogram 4.6 |
| `scripts/forge_models.py` | the addresses `GET /forge-models/state`, `POST /forge-models/start`, `stop`, `token`, `forget` |
| `javascript/forge-models.js` | the window, the button and the cards |

A card in another tab is one line of HTML; it is empty while the model is here:

```html
<div class="fm-card" data-group="flux3" data-unless="ideogram" data-why="It draws the characters and their sheets."></div>
```

## Tests

`webui/venv/Scripts/python.exe -X utf8 tests/test_models.py` runs against a small fake Hugging Face on this computer
(`tests/fake_hub.py`); nothing is downloaded from the internet and the saved token is not touched.
