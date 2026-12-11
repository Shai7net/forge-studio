"""Validated, serializable request contract for the isolated worker."""

from dataclasses import dataclass, replace
import math


MAX_PIXELS = 4096 * 4096


def _number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a number")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True)
class Generation:
    mode: str
    prompt: str
    source_prompt: str
    width: int
    height: int
    steps: int = 12
    seed: int = -1
    count: int = 1
    size_from: str = "width/height"
    denoise: float = 1.0
    prompt_strength: float = 1.0
    reference_strength: float = 1.0
    snapback: bool = True
    change_threshold: float = 15.0
    blur: float = 8.0
    feather: float = 60.0
    shade_match: bool = True
    director_mode: str = "plain"

    def validated(self, references=(), mask=None):
        if self.mode not in {"generate", "edit"}:
            raise ValueError("Task must be generate or edit")
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("Ideogram 4.6 needs a prompt or Director caption")
        if self.mode == "edit" and not references:
            raise ValueError("Ideogram 4.6 editing needs at least one reference image")
        if len(references) > 5:
            raise ValueError("Ideogram 4.6 accepts at most five reference images")
        if mask is not None and not references:
            raise ValueError("A mask needs a reference image")
        width, height = int(self.width), int(self.height)
        if width % 16 or height % 16:
            raise ValueError("Width and height must be multiples of 16")
        if min(width, height) < 256 or max(width, height) > 8192:
            raise ValueError("Each output side must be between 256 and 8192 pixels")
        if width * height > MAX_PIXELS:
            raise ValueError("Ideogram 4.6 supports at most 4096 x 4096 pixels in total")
        if max(width, height) > 6 * min(width, height):
            raise ValueError("Ideogram 4.6 supports aspect ratios up to 6:1")
        if self.size_from not in {"first reference", "width/height"}:
            raise ValueError("Edit size must come from the first reference or width/height")
        steps = int(_number(self.steps, "Steps", 1, 200))
        seed = int(_number(self.seed, "Seed", -1, 2**32 - 1))
        count = int(_number(self.count, "Image count", 1, 16))
        denoise = float(_number(self.denoise, "Denoise", 0, 1))
        prompt_strength = float(_number(self.prompt_strength, "Prompt strength", 0, 3))
        reference_strength = float(_number(self.reference_strength, "Reference strength", 0, 3))
        threshold = float(_number(self.change_threshold, "Snapback change threshold", 0, 255))
        blur = float(_number(self.blur, "Snapback blur", 0, 64))
        feather = float(_number(self.feather, "Snapback feather", 0, 512))
        return replace(self, width=width, height=height, steps=steps, seed=seed, count=count,
                       denoise=denoise, prompt_strength=prompt_strength,
                       reference_strength=reference_strength, change_threshold=threshold,
                       blur=blur, feather=feather)
