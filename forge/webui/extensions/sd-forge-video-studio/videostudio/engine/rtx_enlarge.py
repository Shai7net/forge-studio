"""RTX Video Super Resolution for the engines: `python rtx_enlarge.py width height new_width new_height mode`, raw RGB
frames in on stdin, larger ones out on stdout.

A process of its own, run with Forge's Python: NVIDIA's `nvidia-vfx` package is there (Forge's RTX upscaler uses it),
and the engines have other Python versions, which its compiled part does not load in.
"""

import os
import sys


def main():
    width, height, new_width, new_height = (int(x) for x in sys.argv[1:5])
    mode = sys.argv[5] if len(sys.argv) > 5 else "HIGHBITRATE_ULTRA"
    frames_out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # whatever a library prints must not land between the pictures
    import numpy as np
    import torch
    from nvvfx import VideoSuperRes  # after torch: both bring CUDA runtime libraries
    effect = VideoSuperRes(quality=getattr(VideoSuperRes.QualityLevel, mode))
    wide, tall = -(-new_width // 8) * 8, -(-new_height // 8) * 8  # the effect makes multiples of 8
    effect.output_width, effect.output_height = wide, tall
    effect.load()
    size = width * height * 3
    with torch.inference_mode():
        while True:
            data = sys.stdin.buffer.read(size)
            if len(data) < size:
                break
            frame = torch.from_numpy(np.frombuffer(data, np.uint8).copy()).cuda().view(height, width, 3)
            big = torch.from_dlpack(effect.run(frame.permute(2, 0, 1).float().div(255).contiguous()).image).clone()
            if (wide, tall) != (new_width, new_height):
                big = torch.nn.functional.interpolate(big[None].float(), (new_height, new_width), mode="bicubic",
                                                      antialias=True, align_corners=False)[0]
            big = big.clamp(0, 1).mul(255).round().byte().permute(1, 2, 0).contiguous()
            frames_out.write(big.cpu().numpy().tobytes())
    frames_out.flush()


if __name__ == "__main__":
    main()
