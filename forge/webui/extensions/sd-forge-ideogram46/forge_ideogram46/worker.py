"""One Ideogram 4.6 inference job per process; exits to release CUDA."""

import argparse
from dataclasses import asdict
import json
import logging
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from forge_ideogram46 import COMFY_DIR, IDEOGRAM_NODE_DIR  # noqa: E402
from forge_ideogram46.contracts import Generation  # noqa: E402


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def load_backend(cpu=False):
    sys.path.insert(0, str(COMFY_DIR))
    import comfy.options
    comfy.options.enable_args_parsing()
    sys.argv = ["ideogram46-worker", "--cpu"] if cpu else [
        "ideogram46-worker", "--lowvram", "--disable-dynamic-vram",
        "--use-pytorch-cross-attention", "--reserve-vram", "1.0", "--bf16-vae"]
    import torch
    import comfy.sd
    import comfy.utils
    import comfy.model_management
    import comfy.sample
    import comfy.samplers
    sys.path.insert(0, str(IDEOGRAM_NODE_DIR))
    from ideogram46.registry import register
    register()
    from ideogram46.nodes import Ideogram46Conditioning, Ideogram46Snapback
    from ideogram46.sampling import ideogram46_sigmas
    return torch, comfy, Ideogram46Conditioning, Ideogram46Snapback, ideogram46_sigmas


def pil_tensor(torch, image, mode="RGB"):
    import numpy as np
    arr = np.asarray(image.convert(mode)).astype("float32") / 255.0
    return torch.from_numpy(arr)[None]


def run(job_path):
    import numpy as np
    from PIL import Image, ImageOps, PngImagePlugin

    job_path = Path(job_path).resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    request = Generation(**job["request"])
    references = [Image.open(path).convert("RGB") for path in job.get("references", [])]
    mask = Image.open(job["mask"]).convert("L") if job.get("mask") else None
    request = request.validated(references, mask)
    output = Path(job["output_dir"])
    output.mkdir(parents=True, exist_ok=True)
    progress_path = job_path.parent / "progress.json"
    started = time.monotonic()

    def progress(stage, **extra):
        write_json(progress_path, {"stage": stage, **extra})

    progress("loading")
    torch, comfy, conditioning_node, snapback_node, sigma_fn = load_backend()
    if not torch.cuda.is_available():
        raise RuntimeError("Ideogram 4.6 requires a CUDA GPU in this runtime")
    torch.cuda.reset_peak_memory_stats()
    parts = job["components"]
    with torch.inference_mode():
        model = comfy.sd.load_diffusion_model(parts["model"])
        if model is None:
            raise RuntimeError("The selected file is not a supported Ideogram 4.6 diffusion model")
        clip = comfy.sd.load_clip(
            ckpt_paths=[parts["text_encoder"]], clip_type=comfy.sd.CLIPType.IDEOGRAM4,
            model_options={"load_device": torch.device("cuda"), "offload_device": torch.device("cpu")})
        vae = comfy.sd.VAE(sd=comfy.utils.load_torch_file(parts["vae"], safe_load=True))
        for lora in job.get("loras", []):
            weights = comfy.utils.load_torch_file(lora["path"], safe_load=True)
            adapted, _ = comfy.sd.load_lora_for_models(model, clip, weights, lora["weight"], 0.0)
            if sum(map(len, adapted.patches.values())) <= sum(map(len, model.patches.values())):
                raise ValueError(f"This LoRA has no Ideogram 4.6 layers: {Path(lora['path']).name}")
            model = adapted

        progress("encoding")
        image_inputs = {f"image_{i + 1}": pil_tensor(torch, image) for i, image in enumerate(references)}

        def encode(prompt, width, height, size_from):
            return conditioning_node.execute(
                clip=clip, prompt=prompt, width=width, height=height,
                size_from=size_from, batch_size=1, vae=vae,
                prompt_strength=request.prompt_strength, reference_strength=request.reference_strength,
                **image_inputs).result

        # several pictures with their own prompts and sizes, the model loaded once (Characters' drawn views)
        items = job.get("items") or []
        count = len(items) or request.count
        positive, latent, width, height = encode(
            items[0]["prompt"] if items else request.prompt, int(items[0]["width"]) if items else request.width,
            int(items[0]["height"]) if items else request.height, "width/height" if items else request.size_from)

        # Optional classic img2img strength: the official reference-edit path uses 1.0
        # and an empty latent. Lower values start from the first reference's VAE latent.
        if references and request.denoise < 1.0 and not items:
            # cropped to the picture's shape, not stretched (a square photo into 16:9)
            source = ImageOps.fit(references[0], (width, height), Image.Resampling.LANCZOS)
            latent = {"samples": vae.encode(pil_tensor(torch, source))}

        sigmas = sigma_fn(request.steps, width, height, 1.25, 2.25, 0.25, False, request.denoise)
        sampler = comfy.samplers.sampler_object("euler")
        results = []
        prompt = request.prompt
        for index in range(count):
            seed = (job["seed"] + index) % 2**32
            if items and index:
                progress("encoding", image=index + 1, count=count)
                positive, latent, width, height = encode(items[index]["prompt"], int(items[index]["width"]),
                                                         int(items[index]["height"]), "width/height")
                sigmas = sigma_fn(request.steps, width, height, 1.25, 2.25, 0.25, False, request.denoise)
            if items:
                prompt = items[index]["prompt"]
            noise = comfy.sample.prepare_noise(latent["samples"], seed)

            def callback(step, x0, x, total):
                progress("sampling", image=index + 1, count=count, step=step + 1, steps=total)

            progress("sampling", image=index + 1, count=count, step=0, steps=request.steps)
            samples = comfy.sample.sample_custom(
                model, noise, 1.0, sampler, sigmas, positive, positive, latent["samples"],
                callback=callback, seed=seed)
            progress("decoding", image=index + 1)
            decoded = vae.decode_tiled(samples, tile_x=64, tile_y=64, overlap=16)
            edited_area = None
            first = references[0] if references else None
            # Snapback restores the reference's pixels where nothing changed: only when the picture has the
            # reference's shape. It is given the reference at the picture's size, so the result stays the size set
            # in Width / Height (with a full-size reference Snapback would enlarge it to the reference's size).
            if first is not None and abs(first.width * height - first.height * width) > 0.01 * first.height * width:
                if index == 0:
                    logging.info("Ideogram 4.6: the picture's shape %dx%d is not image 1's %dx%d; Snapback is off",
                                 width, height, first.width, first.height)
                first = None
            if first is not None:
                if first.size != (width, height):
                    first = first.resize((width, height), Image.Resampling.LANCZOS)
                mask_tensor = pil_tensor(torch, mask, "L")[:, :, :, 0] if mask is not None else None
                snapped = snapback_node.execute(
                    image=decoded, reference=pil_tensor(torch, first), enabled=request.snapback,
                    change_threshold=request.change_threshold, blur=request.blur, feather=request.feather,
                    shade_match=request.shade_match, mask=mask_tensor).result
                decoded, edited_area = snapped
            arr = decoded[0].float().clamp(0, 1).mul(255).round().byte().cpu().numpy()
            image = Image.fromarray(arr)
            metadata = {**asdict(request), "prompt": prompt, "count": count, "seed": seed,
                        "width": image.width, "height": image.height,
                        "cfg": 1.0, "sampler": "euler", "scheduler": "V4_6_TURBO_12",
                        "mu": 1.25, "std": 2.25, "alpha": 0.25,
                        "references": len(references), "masked": mask is not None,
                        "loras": [{"name": Path(x["path"]).name, "weight": x["weight"]}
                                  for x in job.get("loras", [])]}
            if edited_area is not None:
                metadata["edited_area_fraction"] = round(float(edited_area[0].mean()), 6)
            pnginfo = PngImagePlugin.PngInfo()
            pnginfo.add_text("ideogram46", json.dumps(metadata, ensure_ascii=False))
            pnginfo.add_text(
                "parameters", f"{request.source_prompt}\nSteps: {request.steps}, Sampler: Euler, CFG scale: 1, "
                f"Seed: {seed}, Size: {image.width}x{image.height}, Model: Ideogram 4.6 Dev INT8")
            filename = output / f"{job_path.parent.name}-{index + 1:02d}.png"
            image.save(filename, pnginfo=pnginfo)
            results.append({"path": str(filename), "metadata": metadata})
        response = {"images": results, "elapsed_seconds": round(time.monotonic() - started, 2),
                    "peak_cuda_gb": round(torch.cuda.max_memory_allocated() / 2**30, 3)}
        write_json(job_path.parent / "result.json", response)
        progress("done", **response)
        return response


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--job")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        torch, comfy, conditioning, snapback, sigmas = load_backend(cpu=True)
        probe = sigmas(12, 1024, 1024)
        print(json.dumps({"ready": True, "torch": torch.__version__, "cuda": torch.cuda.is_available(),
                          "ideogram4_clip": hasattr(comfy.sd.CLIPType, "IDEOGRAM4"),
                          "conditioning": conditioning.__name__, "snapback": snapback.__name__,
                          "schedule_points": len(probe), "sigma_first": float(probe[0]),
                          "sigma_last": float(probe[-1])}))
    elif args.job:
        run(args.job)
    else:
        parser.error("Provide --job or --check")


if __name__ == "__main__":
    main()
