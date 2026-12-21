"""Headless execution of the linked MiniMax-H3 FL2V 8 GB ComfyUI workflow."""
import gc
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import time

from . import h3_lora
from .pipeline import Cancelled, finish, mux_sound, swap_sound, write_outputs


def _package(name, source):
    source = Path(source)
    spec = importlib.util.spec_from_file_location(name, source,
                submodule_search_locations=[str(source.parent)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def backend(job):
    runtime = Path(job['comfy_runtime'])
    sys.path.insert(0, str(runtime))
    import comfy.options
    comfy.options.enable_args_parsing()
    sys.argv = ['forge-h3-worker', '--lowvram', '--fp16-vae', '--reserve-vram', '1.0',
                '--use-pytorch-cross-attention', '--preview-method', 'latent2rgb']
    dynamic = job.get('dynamic_vram', True) and _dynamic_vram_library()
    import torch
    import comfy.model_management
    import comfy.utils
    import folder_paths
    if dynamic:
        _dynamic_vram(comfy)
    comfy.utils.set_progress_bar_enabled(False)
    for key, paths in {
        'diffusion_models': [job['model']], 'unet': [job['model']],
        'text_encoders': [job['text_encoder']], 'clip': [job['text_encoder']],
        'vae': [job['vae']], 'clip_projections': [job['projection']],
    }.items():
        for path in paths:
            folder_paths.add_model_folder_path(key, str(Path(path).parent))
    custom = Path(job['h3_custom_runtime'])
    clipproj = _package('forge_h3_clipproj', custom / 'ComfyUI-ClipProj/__init__.py')
    spectrum = _package('forge_h3_spectrum', custom / 'ComfyUI-Spectrum-MiniMax-H3/__init__.py')
    return torch, comfy, clipproj.NODE_CLASS_MAPPINGS, spectrum.NODE_CLASS_MAPPINGS


def _dynamic_vram_library():
    """ComfyUI's dynamic memory has to hook in before torch loads; its server does this, a headless run must too."""
    try:
        import comfy_aimdo.control
        try:
            comfy_aimdo.control.init(simple_vram_headroom=2**30, nvml_pressure=True)
        except TypeError:
            comfy_aimdo.control.init()
        return True
    except Exception as error:
        print(f'dynamic VRAM is off: {error}', flush=True)
        return False


def _dynamic_vram(comfy):
    """Without it the text encoder runs on the CPU (31 s instead of 3) and a model is pinned whole before its first
    step. With it, layers go from the disk to the card as they are needed. False: the older, slower way."""
    try:
        import comfy_aimdo.control
        import comfy.memory_management
        import comfy.model_patcher
        devices = [d.index for d in comfy.model_management.get_all_torch_devices()]
        try:
            ready = comfy_aimdo.control.init_devices((index, 0) for index in devices)
        except TypeError:
            ready = comfy_aimdo.control.init_devices(iter(devices))
        if ready:
            comfy_aimdo.control.set_log_warning()
            comfy.model_patcher.CoreModelPatcher = comfy.model_patcher.ModelPatcherDynamic
            comfy.memory_management.aimdo_enabled = True
            patient_reads(comfy.memory_management)
        return bool(ready)
    except Exception as error:
        print(f'dynamic VRAM is off: {error}', flush=True)
        return False


def patient_reads(memory, wait=time.sleep):
    """The weights are read from the model file straight to the card, many large pieces at once. With two Forges open
    Windows refused some of them ("insufficient system resources", error 1450) and the whole video was lost
    (2026-12-12): such a piece is asked for once more, and then goes the ordinary way (False: ComfyUI copies it from
    the mapped file). `memory`: comfy.memory_management."""
    fast = memory.read_tensor_file_slice_into
    if getattr(fast, 'patient', False):
        return
    told = []

    def read_tensor_file_slice_into(tensor, destination, stream=None, destination2=None):
        for pause in (0.3, None):
            try:
                return fast(tensor, destination, stream=stream, destination2=destination2)
            except RuntimeError as error:
                if not told:
                    print(f'the fast read of the model file was refused ({error}): reading it the ordinary way', flush=True)
                    told.append(1)
                if pause:
                    wait(pause)
        return False

    read_tensor_file_slice_into.patient = True
    memory.read_tensor_file_slice_into = read_tensor_file_slice_into


def settle(comfy):
    """What ComfyUI's server does after every node when its dynamic memory is on."""
    import comfy.memory_management
    if not comfy.memory_management.aimdo_enabled:
        return
    import comfy.model_prefetch
    import comfy_aimdo.model_vbar
    comfy.model_prefetch.cleanup_prefetch_queues()
    comfy.model_management.reset_cast_buffers()
    comfy_aimdo.model_vbar.vbars_reset_watermark_limits()


def project_on_card(clip, comfy):
    """ClipProj works where the text encoder's result lies, and ComfyUI hands that over in RAM: its two large fp16
    layers then take 6 s on the processor instead of a few hundredths on the card."""
    stage = clip.cond_stage_model
    encoder = getattr(stage, getattr(stage, 'clip', 'qwen3vl_4b'), None)
    if encoder is None or getattr(encoder, '_forge_on_card', False):
        return
    encode = encoder.encode_token_weights

    def encode_token_weights(*args, **kwargs):
        out = encode(*args, **kwargs)
        return (out[0].to(comfy.model_management.get_torch_device()),) + tuple(out[1:])

    encoder.encode_token_weights = encode_token_weights
    encoder._forge_on_card = True


PEAK = {'bytes': 0}


def unload(comfy, torch):
    settle(comfy)
    comfy.model_management.unload_all_models()
    gc.collect()
    comfy.model_management.soft_empty_cache()
    torch.cuda.empty_cache()


def generate(job, emit):
    started = time.monotonic()
    cancel_file = Path(job['cancel_file']) if job.get('cancel_file') else None
    stopped = threading.Event()

    def check():
        if cancel_file and cancel_file.exists():
            raise Cancelled()

    def report(stage, progress=None, **extra):
        check()
        event = dict(stage=stage, elapsed=round(time.monotonic() - started, 1), **extra)
        if progress is not None:
            event['progress'] = min(1.0, max(0.0, float(progress)))
        emit(event)

    report('start', 0)
    torch, comfy, clipproj, spectrum = backend(job)
    if not torch.cuda.is_available():
        raise RuntimeError('MiniMax-H3 requires a CUDA GPU in this worker.')

    def watch_cancel():
        while not stopped.wait(0.2):
            # what the card holds, everyone's together: PyTorch's own counter does not see the dynamic memory
            free, total = torch.cuda.mem_get_info()
            PEAK['bytes'] = max(PEAK['bytes'], total - free)
            if cancel_file and cancel_file.exists():
                comfy.model_management.interrupt_current_processing(True)
                return

    thread = threading.Thread(target=watch_cancel, daemon=True)
    thread.start()
    try:
        with torch.inference_mode():
            if job.get('h3_edit'):
                from . import h3_edit
                return h3_edit.run(job, torch, comfy, clipproj, spectrum, report)
            return run(job, torch, comfy, clipproj, spectrum, report)
    except comfy.model_management.InterruptProcessingException:
        raise Cancelled()
    except Exception:
        check()
        raise
    finally:
        stopped.set()
        comfy.model_management.interrupt_current_processing(False)


def load_text(job, comfy, clipproj, report):
    import nodes
    report('text', 0, note='Qwen3-VL 4B INT8 + ClipProj')
    clip = nodes.CLIPLoader().load_clip(Path(job['text_encoder']).name, 'krea2')[0]
    clip = clipproj['ClipProjApply']().apply(clip, Path(job['projection']).name)[0]
    project_on_card(clip, comfy)
    return clip, nodes.VAELoader().load_vae(Path(job['vae']).name)[0]


def load_model(job, torch, comfy, spectrum, report):
    import nodes
    from comfy_extras.nodes_minimax_h3 import MiniMaxH3SigmaShift
    from comfy_extras.nodes_model_advanced import ModelAttentionBackend
    report('loading', 0, note='MiniMax-H3 W4A8 with low-VRAM offload')
    model = nodes.UNETLoader().load_unet(Path(job['model']).name, 'default')[0]
    model, loras = h3_lora.apply(model, job.get('h3_loras'), job.get('h3_family', 'fl2va'), torch, comfy,
                                 lambda text: report('loading', 0.5, note=text))
    model = ModelAttentionBackend.execute(model, job['attention']).result[0]
    model = MiniMaxH3SigmaShift.execute(model, job['shift'], job['audio_shift']).result[0]
    if job.get('spectrum', True):
        model = spectrum['SpectrumApplyMiniMaxH3']().apply(
            model, True, 0.5, 1, 0.1, 2.0, 0.75, 1, 1, 8, False,
            'system_ram', True, False, False, True, 0.0, 'system_ram', 'off', 0.65,
            False, False, 'coordinate_rls', 'hard_clip', 0.4, 'no_attenuation', 'balanced')[0]
    report('loading', 1)
    return model, loras


def run(job, torch, comfy, clipproj, spectrum, report):
    import numpy as np
    from PIL import Image, ImageOps
    import nodes
    from comfy_extras.nodes_custom_sampler import (BasicGuider, BasicScheduler, KSamplerSelect,
                                                    RandomNoise, SamplerCustomAdvanced)
    from comfy_extras.nodes_minimax_h3 import MiniMaxH3ImageToVideo

    parts = job.get('parts') or [dict(start_image=job.get('start_image'), end_image=job.get('end_image'),
                                     prompt=job['prompt'])]
    if len(parts) > 5:
        raise ValueError('MiniMax-H3 supports at most six pictures (five joined parts) per job.')

    width, height, frames = job['width'], job['height'], job['frames']

    def pixels(path):
        if not path:
            return None
        with Image.open(path) as source:
            image = ImageOps.fit(source.convert('RGB'), (width, height), method=Image.Resampling.LANCZOS)
            return torch.from_numpy(np.asarray(image).astype(np.float32) / 255)[None]

    clip, vae = load_text(job, comfy, clipproj, report)
    prepared = []
    for index, part in enumerate(parts):
        positive, latent = MiniMaxH3ImageToVideo.execute(
            clip, vae, part.get('prompt') or job['prompt'], width, height, frames,
            pixels(part.get('start_image')), pixels(part.get('end_image'))).result
        prepared.append((positive, latent))
        report('text', (index + 1) / len(parts), note=f'part {index + 1} of {len(parts)}')
    del clip
    unload(comfy, torch)

    model, loras = load_model(job, torch, comfy, spectrum, report)

    pieces = []
    previous_hook = comfy.utils.PROGRESS_BAR_HOOK
    try:
        for index, (positive, latent) in enumerate(prepared):
            noise = RandomNoise.execute(int(job['seed']) + index).result[0]
            guider = BasicGuider.execute(model, positive).result[0]
            sampler = KSamplerSelect.execute(job.get('sampler') or 'euler').result[0]
            sigmas = BasicScheduler.execute(model, job.get('scheduler') or 'simple', int(job['steps']), 1.0).result[0]

            def hook(value, total, preview=None, **_kwargs):
                report('sampling', (index + value / max(total, 1)) / len(parts),
                       step=int(value), steps=int(total), note=f'part {index + 1} of {len(parts)}')

            comfy.utils.set_progress_bar_global_hook(hook)
            report('sampling', index / len(parts), note=f'part {index + 1} of {len(parts)}')
            sampled = SamplerCustomAdvanced.execute(noise, guider, sampler, sigmas, latent).result[0]
            del guider, latent
            unload(comfy, torch)
            report('decode', index / len(parts))
            images = nodes.VAEDecode().decode(vae, sampled)[0]
            if not torch.isfinite(images).all() or not len(images):
                raise RuntimeError('MiniMax-H3 did not produce valid video frames.')
            array = images.float().clamp(0, 1).mul(255).round().byte().cpu().numpy()
            preview_path = Path(job.get('work_dir') or job['output_dir']) / 'h3-decoded-preview.png'
            Image.fromarray(array[len(array) // 2]).save(preview_path)
            report('decode', (index + 1) / len(parts), preview=str(preview_path), preview_key=100 + index)
            pieces.append(array if index == 0 else array[1:])
            del positive, sampled, images
            unload(comfy, torch)
    finally:
        comfy.utils.set_progress_bar_global_hook(previous_hook)

    del model, vae, prepared
    unload(comfy, torch)
    output = np.concatenate(pieces)
    return save(job, output, loras, torch, report)


def save(job, output, loras, torch, report):
    """Smooth motion, enlargement, the film's own sound, the files and what made them."""
    base_frames, base_fps = len(output), int(job.get('fps', 24))
    output = finish(job, output, torch.device('cuda'), report)
    job['frames'] = len(output)
    result = write_outputs(job, output, report)
    if job.get('keep_sound'):
        with_sound = result['video'][:-4] + '-sound.mp4'
        if mux_sound(result['video'], job['driving_video'], job.get('start', 0.0), base_frames / base_fps, with_sound):
            swap_sound(with_sound, result['video'])
    meta_path = Path(result['video']).with_suffix('.json')
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    meta.update(backend='h3', native_audio=False, base_frames=base_frames, base_fps=base_fps,
                model=Path(job['model']).name, workflow_revision=job.get('workflow_revision'), loras=loras,
                comfy_runtime_revision='8a98ecf5864433064809ac1f2b52ccbf8b444471',
                peak_vram_gb=round(PEAK['bytes'] / 2**30, 2))
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    report('done', 1, **result)
    return result
