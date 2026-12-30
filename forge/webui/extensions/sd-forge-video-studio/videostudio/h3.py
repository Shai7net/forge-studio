"""MiniMax-H3 FL2V assets and the fixed 8 GB workflow contract."""
import json
import math
import os
from pathlib import Path

from . import HOME_DIR, MODELS_DIR, WEBUI_DIR

COMFY_REVISION = '8a98ecf5864433064809ac1f2b52ccbf8b444471'
CLIPPROJ_REVISION = 'c01ba8fb8f41b4f2094dbd0b185cdc238fb6134c'
SPECTRUM_REVISION = '7df883bb2361b7884ad789e97effd1dc37c8963a'
WORKFLOW_REVISION = 'ea4ff39a99eb9b599ed361f874231d5fb33ad691'
H3_HOME = Path(HOME_DIR) / 'h3'


def asset(repo, revision, filename, size, sha256, folder=''):
    """`folder`: where the file lies in its repository. A LoRA goes to h3/loras, anything else to h3."""
    place = 'h3/loras/' if 'turbo' in filename or 'swap' in filename else 'h3/'
    return dict(path=place + filename, size=size, sha256=sha256,
                url=f'https://huggingface.co/{repo}/resolve/{revision}/{folder}{filename}')


ASSETS = {
    'h3_model': asset('starsfriday/MiniMax-H3-w4a8', '2a5ad5871296af3506fda7c5edd571612253cedb',
        'minimax_h3_fl2va_pruned_w4a8_mixed.safetensors', 12540858008,
        '29d0a0e4be82dacdc4a5849bf756c2b32d34131f7a18f9aac754e16a2e215eb5'),
    'h3_text': asset('Stick9190/qwen3vl_4b_int8_convrot', 'd9449494156acb47a84c68777d78bd8d9d5df97d',
        'qwen3vl_4b_int8_convrot.safetensors', 5374169456,
        'ebbb3efdf4a6e1b766e32f6dc4fa92af9530edede0968c070b3e604aeca413aa'),
    'h3_vae': asset('Kijai/MiniMax-H3-experimental', 'c2e7b89b1800123c49a0f620a1932c01d8952256',
        'minimax_h3_video_vae_int8_convrot.safetensors', 3171670912,
        '9bb2d96f218c76babd85e0611b85ca8fb330a90546c01a0005e8a58a59593410'),
    'h3_projection': asset('NicoLab28/ClipProj-MiniMax-H3', '2ebdbcdc27a29a9607efdb221a9afcb9a0cdd808',
        'mmh3-4b-ClipProj-v3-mlp.safetensors', 503434368,
        'feef06ef3b9aede3b1f3331b71eebbc873e21a867d73bcf40ea2c0b007270693'),
    'h3_fusion': asset('lightx2v/Minimax-H3-Turbo-Fusion', '660ce29d8082a504bc14bf6b7299e60441c05633',
        'minimax_h3_ref2v_turbo_fusion_8step_v1.0_lite_r32_pruned_comfyui.safetensors', 818925468,
        '425d1c1c105effdb04c360a235710d36e6cf0680b51d40c132d48f8ad422ef72', 'pruned/'),
    'h3_turbo': asset('Kijai/MiniMax-H3_comfy', '01187b7590c2b2d9a4317ad35570604b7f3e8267',
        'minimax_h3_fl2v_turbo_8step_v1.2_768p_pruned_avg_rank_24_bf16.safetensors', 335604966,
        '77f19effc5f42df09431a3041daf326a53fa5850ea8407d82f1c235933d394fb', 'loras/'),
    'h3_ref_model': asset('starsfriday/MiniMax-H3-w4a8', '2a5ad5871296af3506fda7c5edd571612253cedb',
        'minimax_h3_ref2va_pruned_w4a8_mixed.safetensors', 12540858008,
        'daf6a8227ac3f37065bcce6bdb9c9a96ff0d4c0ce9cf790c5a7e1d1c94f692e0'),
    'h3_swap': asset('akatz-ai/MiniMax-H3-Character-Swap-LoRA', '96ea3407b230b6f7df71c58c70e31df96bd7e533',
        'h3_character_swap_v1.5.safetensors', 155110792,
        '8f2c3c3eba161df8d0c6099598b4730f641f5ce01e04cd16d2427cff8a35218f'),
}

# SeedVR2 3B (ByteDance-Seed/SeedVR2-3B, Apache-2.0, as Comfy-Org repacked it for ComfyUI's own nodes: int8 ConvRot,
# with the two prompt embeddings ComfyUI requires in the file; numz's fp8 file has no embeddings and does not load).
# Draws the new place again at the finished size (Replace the environment). Not needed for MiniMax-H3 itself.
_SEEDVR2 = 'https://huggingface.co/Comfy-Org/SeedVR2/resolve/a31b4bb015e3c4c5e0f518cfbe071c808e3929ce/'
SEEDVR2 = {
    'seedvr2_model': dict(path='seedvr2/seedvr2_3b_int8_convrot.safetensors', size=3458259704,
                          sha256='c3dec8bcc5916843a8a858572970597462e1f2dc598d6dfd818f6cd40f53a157',
                          url=_SEEDVR2 + 'diffusion_models/seedvr2_3b_int8_convrot.safetensors'),
    'seedvr2_vae': dict(path='seedvr2/seedvr2_ema_vae_fp16.safetensors', size=501324814,
                        sha256='20678548f420d98d26f11442d3528f8b8c94e57ee046ef93dbb7633da8612ca1',
                        url=_SEEDVR2 + 'vae/seedvr2_ema_vae_fp16.safetensors'),
    # LaMa (Suvorov et al., Apache-2.0) paints the model's copies of the people out of the place, engine/place_comp.py
    # filler(). The same file the Cleaner extension keeps; its copy is used when it is here (replace.lama_file).
    'big_lama': dict(path='lama/big-lama.safetensors', size=496800380,
                     sha256='f8fcaae73ca8a96e463bf29c7583ea84a3c99075cb58ff90ceed6816243a1f09',
                     url='https://huggingface.co/anyisalin/big-lama/resolve/77454256cf9ba493b3ddda9cc62afdc575872c65/big-lama.safetensors'),
}

_COMMON = dict(family='h3', model='h3_model', text_encoder='h3_text', vae='h3_vae', projection='h3_projection',
               shift=12.0, cfg=1.0)
PRESETS = {
    # steps, and the turbo LoRA that makes so few of them enough. Spectrum skips about half of the 20 steps; a turbo
    # model has none to spare. Same picture and seed, 480x864, 124 frames: 8 steps 197 s, 4 steps 127 s, 20 steps 259 s.
    'MiniMax-H3 Turbo Fusion · 8 steps · 8 GB': dict(_COMMON, steps=8, lora='h3_fusion'),
    'MiniMax-H3 Turbo · 4 steps · 8 GB (fastest)': dict(_COMMON, steps=4, lora='h3_turbo'),
    'MiniMax-H3 FL2V · W4A8 · 8 GB': dict(_COMMON, steps=20, spectrum=True),
}
DEFAULT_PRESET = next(iter(PRESETS))
BUILT_IN_LORAS = ('h3_fusion', 'h3_turbo', 'h3_swap')
QUALITY = {
    # the area: the Shape decides which way round (608x352 landscape, 352x608 portrait, ...)
    'MiniMax-H3 · fast (about 350p, the workflow default)': 608 * 352,
    'MiniMax-H3 · sharper (about 480p, tested on 8 GB)': 480 * 864,
}
DEFAULT_QUALITY = next(iter(QUALITY))


def is_h3(preset):
    return preset in PRESETS


def asset_keys(preset):
    lora = PRESETS.get(preset, {}).get('lora')
    return ['h3_model', 'h3_text', 'h3_vae', 'h3_projection'] + ([lora] if lora else [])


def loras():
    """The user's own MiniMax-H3 LoRAs (models/VideoStudio/h3/loras, models/Lora/h3). The turbo and swap ones this
    extension downloads are chosen by the model, not by hand."""
    roots = [Path(MODELS_DIR) / 'h3/loras', Path(WEBUI_DIR) / 'models/Lora/h3']
    own = {Path(ASSETS[key]['path']).name for key in BUILT_IN_LORAS}
    return sorted({str(p) for root in roots for p in root.rglob('*.safetensors') if p.name not in own},
                  key=str.casefold)


def path(key):
    return str(Path(MODELS_DIR) / ASSETS[key]['path'])


def runtime_paths():
    comfy = Path(WEBUI_DIR) / 'fibo2/runtime/ComfyUI'
    custom = H3_HOME / 'runtime'
    return comfy, custom


def python_executable():
    relative = 'Scripts/python.exe' if os.name == 'nt' else 'bin/python'
    return Path(WEBUI_DIR) / 'fibo2/env' / relative


def runtime_ready():
    comfy, custom = runtime_paths()
    try:
        ready = json.loads((H3_HOME / 'runtime-ready.json').read_text(encoding='utf-8'))
        fibo = json.loads((Path(WEBUI_DIR) / 'fibo2/runtime-ready.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, AttributeError):
        return False
    return (ready.get('comfy_revision') == COMFY_REVISION
            and ready.get('clipproj_revision') == CLIPPROJ_REVISION
            and ready.get('spectrum_revision') == SPECTRUM_REVISION
            and fibo.get('comfy_revision') == COMFY_REVISION
            and python_executable().is_file()
            and (comfy / 'comfy_extras/nodes_minimax_h3.py').is_file()
            and (custom / 'ComfyUI-ClipProj/clipproj_nodes.py').is_file()
            and (custom / 'ComfyUI-Spectrum-MiniMax-H3/comfyui_spectrum_h3/nodes.py').is_file())


def frames_for(seconds):
    seconds = float(seconds)
    if not math.isfinite(seconds) or not 0.2 <= seconds <= 15.0:
        raise ValueError('MiniMax-H3 length must be between 0.2 and 15 seconds per part.')
    frames = max(5, round(seconds * 24))
    return frames + (5 - frames % 17) % 17


def adapt_job(job, preset, quality, seconds):
    """Replace the Wan contract with the linked FL2V workflow's fixed schedule."""
    if any(item.get('family') != 'h3' for item in job.get('loras') or []):
        raise ValueError('Wan and LTX LoRAs cannot be loaded into MiniMax-H3. Clear the LoRA slots and tags first.')
    width, height = int(job['width']), int(job['height'])
    width, height = max(32, round(width / 32) * 32), max(32, round(height / 32) * 32)
    if width * height > max(QUALITY.values()):
        raise ValueError('The 8 GB MiniMax-H3 profile supports up to the tested 480x864 pixel area.')
    pr = PRESETS[preset]
    comfy, custom = runtime_paths()
    turbo = [dict(path=path(pr['lora']), strength=1.0)] if pr.get('lora') else []
    result = dict(job, backend='h3', model=path(pr['model']), text_encoder=path(pr['text_encoder']),
        vae=path(pr['vae']), projection=path(pr['projection']), width=width, height=height,
        frames=frames_for(seconds), fps=24, steps=pr['steps'], cfg=1.0, shift=12.0, audio_shift=3.0,
        sampler='euler', scheduler='simple', denoise=1.0, attention='comfy kitchen attention',
        spectrum=bool(pr.get('spectrum')), h3_family='fl2va',
        h3_loras=turbo + [dict(path=item['path'], strength=float(item['strength'])) for item in job.get('loras') or []],
        comfy_runtime=str(comfy), h3_custom_runtime=str(custom), native_audio=False,
        workflow_revision=WORKFLOW_REVISION)
    result.pop('experts', None)
    result['loras'] = []  # they are in h3_loras; this list is the Wan engine's
    result['negative'] = ''
    return result
