"""MiniMax-H3 Ref2VA as a video editor: someone in a filmed shot becomes the person in a picture, or the place behind
them changes. The shot goes in twice: as <Video 1>, which the model watches, and as the latent it draws over, where a
mask says what may change. Everything outside the mask is the film itself.

A new place is drawn around the filmed people, and then the people alone are drawn again for a step or two with the
place held still around them, so that its light falls on them and their outline stays where it was filmed. The filmed
people then go back over these copies and take only the light from them (`lit`): the faces are the film's, the daylight
is new. (Drawn all at once, without a mask, the copies stood a few pixels away and hands and hems came out double.)

A long shot goes window by window; the latent frames two windows share are handed over, and all is decoded once."""
import numpy as np

FRAMES_OF_TOKEN = (1, 4, 4, 4, 4)  # how many frames one latent frame of H3's VAE holds


LONGEST = 124                      # frames in one go (5 s): what the model was trained on, and what fits 8 GB at 480p
LIGHT_SIGMAS = (1.0, 0.923, 0.8, 0.0)   # how far the people are drawn again in the new place's light
HISTORY, HISTORY_TOKENS = 22, 7    # what the next window takes over from the one before, in frames and latent frames


def grid(count):
    """The model's next length that holds `count` frames (17k + 5)."""
    return max(5, count + (5 - count) % 17)


def windows(count, longest=LONGEST):
    """[(first frame, length)] covering `count` frames. H3's VAE works in separate groups of 17 frames, so the last
    latent frames of one window are exactly the first ones of the next and can be handed over as they are."""
    longest = max(HISTORY + 17, grid(longest))
    out = [(0, grid(min(count, longest)))]
    while sum(out[-1]) < count:
        start = sum(out[-1]) - HISTORY
        out.append((start, min(longest, max(HISTORY + 17, grid(count - start)))))
    return out


def widen(mask, pixels):
    """N x H x W, 0..1. A square brush, as two passes."""
    import torch
    if pixels <= 0:
        return mask
    k = 2 * int(pixels) + 1
    pool = torch.nn.functional.max_pool2d
    return pool(pool(mask[:, None], (k, 1), 1, (pixels, 0)), (1, k), 1, (0, pixels))[:, 0]


def latent_mask(mask, frames_of_token=FRAMES_OF_TOKEN):
    """One mask per latent frame and 16-pixel cell: a cell may change when any of its pixels may, in any frame."""
    import torch
    out, at = [], 0
    while at < len(mask):
        n = frames_of_token[len(out) % len(frames_of_token)]
        out.append(mask[at:at + n].amax(0))
        at += n
    m = torch.stack(out)
    return torch.nn.functional.max_pool2d(m[:, None], 16, 16)[:, 0]


def smaller(frames, scale):
    """The shot as <Video 1>: at half size it still shows who moves how, for a quarter of the tokens every step."""
    import torch
    if scale >= 1:
        return frames
    size = [max(160, round(n * scale / 32) * 32) for n in frames.shape[1:3]]
    return torch.nn.functional.interpolate(frames.movedim(-1, 1), size, mode='area').movedim(1, -1)


def without_place(frames, person, scale):
    """The people alone on grey, for the model to watch when a picture shows the new place. As long as it saw the old
    place it drew that one again, whatever the words said about the picture (2026-12-12)."""
    people = widen((person > 40).float(), max(1, round(7 * scale)))
    people = blur(people[:, None], max(1.0, 3 * scale))[:, 0][..., None]
    return frames * people + 0.5 * (1 - people)


def blur(frames, sigma):
    """Gaussian blur of N x C x H x W. Past the edge of the picture the last pixel goes on: with nothing there a mask
    faded at the edge, and the model's copy showed in the two lowest rows of legs the frame cuts off (2026-12-22)."""
    import torch
    r = max(1, int(3 * sigma))
    k = torch.exp(-torch.arange(-r, r + 1, device=frames.device, dtype=torch.float32) ** 2 / (2 * sigma ** 2))
    k = (k / k.sum()).view(1, 1, 1, -1).expand(frames.shape[1], 1, 1, -1)
    conv, pad = torch.nn.functional.conv2d, torch.nn.functional.pad
    frames = conv(pad(frames, (r, r, 0, 0), mode='replicate'), k, groups=frames.shape[1])
    return conv(pad(frames, (0, 0, r, r), mode='replicate'), k.transpose(2, 3), groups=frames.shape[1])


def low(values, weight, sigma):
    """What `values` (N x C x H x W) are around each pixel, over `sigma` pixels, counting only where `weight` is."""
    return blur(values * weight, sigma) / (blur(weight, sigma) + 1e-3)


def floats(frames):
    """Frames as the models want them, 0..1. A whole film waits as bytes: as floats, 30 s are 4 GB of RAM."""
    return frames if frames.is_floating_point() else frames.float() / 255


def is_light(change):
    """1 where `change` (N x 3 x H x W, log) can be light on one and the same thing, 0 where the two show different
    things: the copy stands up to ten pixels away, and brown cloth against blue trousers turned the hem of a filmed
    coat blue (2026-12-12). Light changes brightness a lot and colour, over a short distance, only a little."""
    import torch
    brightness = change.mean(1, keepdim=True)
    colour = (change - brightness).abs().amax(1, keepdim=True)
    return torch.exp(-(brightness / 0.8) ** 2 - (colour / 0.25) ** 2)


def new_light(film, drawn, inside, spread, cuts=(), steady=8, cell=4):
    """How the light on the people changed, over large areas, as a small picture per frame (1/`cell` of the size) that
    moves slowly: drawn in a few steps, it wavers a little from one second to the next."""
    import torch
    small = torch.nn.functional.avg_pool2d
    maps = []
    for i in range(0, len(film), 16):
        w = small(inside[i:i + 16, None].cuda(), cell)
        a, b = (small((floats(x[i:i + 16].cuda()).movedim(-1, 1) + 0.03).log() * inside[i:i + 16, None].cuda(), cell) / (w + 1e-3)
                for x in (film, drawn))
        around = low(b - a, w, spread / cell)
        maps.append(low(b - a, w * is_light(b - a - around), spread / cell))
    maps = torch.cat(maps)
    t = torch.arange(len(maps), device=maps.device)
    shot = sum(((t >= int(c)).long() for c in cuts), torch.zeros_like(t))
    near = torch.exp(-(t[:, None] - t[None]).float() ** 2 / (2 * steady ** 2)) * (shot[:, None] == shot[None])
    return torch.einsum('ts,schw->tchw', near / near.sum(1, keepdim=True), maps)


def lit(film, drawn, inside, light, spread):
    """The filmed people (N x H x W x 3, 0..1) in the light their drawn copies stand in. `light`: new_light() of these
    frames. Over `spread` pixels and more it is light and follows the drawing; everything finer is the film's.
    `inside`: where the two can be compared, the people without their faces: a face takes only the broad light (a drawn
    face a few pixels off left bright streaks on the filmed one)."""
    import torch
    a, b = ((x.movedim(-1, 1) + 0.03).log() for x in (film, drawn))
    w = inside[:, None]
    broad = torch.nn.functional.interpolate(light, a.shape[-2:], mode='bilinear')
    w = w * is_light(low(b - a - broad, w, 2))
    near = blur(w, spread)
    sure = (near / (blur((film.sum(-1) >= 0).float()[:, None], spread) + 1e-3) * 4).clamp(0, 1)
    change = broad + 0.8 * sure * (low(b - a, w, spread) - low(b - a, w, 4 * spread))
    return ((a + change.clamp(-1.2, 1.8)).exp() - 0.03).clamp(0, 1).movedim(1, -1)


def brought_over(film, drawn, people, scale, reach=13, cleaned=None):
    """`drawn` (N x H x W x 3) with every part of the people moved to where the film has it. The copy of a person can
    stand up to about ten pixels away: compared as it was, a button or the hem of a coat was two different things, the
    mix showed both, and the light took the blue of the trousers under the hem for its own (2026-12-12). One small
    move for each neighbourhood, the one that matches best inside the people's outline. Also returns N x H x W, 1 where
    the drawing itself shows the people. `cleaned(drawing N x 3 x H x W, there N x H x W)`, when given, is done to the
    drawing before it is moved: the model's light outline sits round its own copy, not round the filmed person."""
    import torch
    pool = torch.nn.functional.avg_pool2d
    a, b, w = (pool(x, 2) for x in (film.movedim(-1, 1), drawn.movedim(-1, 1), people[:, None].float()))
    box = 2 * max(2, round(10 * scale)) + 1

    def around(x):
        for _ in range(2):
            x = pool(x, box, 1, box // 2, count_include_pad=False)
        return x

    inside, reach = around(w) + 1e-3, max(1, round(reach * scale))
    least = moves = None
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            away = around((a - torch.roll(b, (dy, dx), (2, 3))).abs().mean(1, keepdim=True) * w) / inside
            away = away + 0.001 * (dy * dy + dx * dx) ** 0.5       # nothing to tell them apart: it did not move
            move = torch.tensor([dx, dy], dtype=away.dtype, device=away.device)[None, :, None, None]
            if least is None:
                least, moves = away, move.expand(len(a), 2, *a.shape[-2:]).clone()
                continue
            better = away < least
            least = torch.where(better, away, least)
            moves = torch.where(better, move, moves)
    height, width = film.shape[1:3]
    moves = torch.nn.functional.interpolate(around(moves * w) / inside, (height, width), mode='bilinear') * 2
    y, x = torch.meshgrid(torch.arange(height, device=a.device), torch.arange(width, device=a.device), indexing='ij')

    def taken(x_of, way):
        grid = torch.stack([(x + way * moves[:, 0] + 0.5) * 2 / width - 1, (y + way * moves[:, 1] + 0.5) * 2 / height - 1], -1)
        return torch.nn.functional.grid_sample(x_of, grid, padding_mode='border', align_corners=False)

    there = (taken(people[:, None].float(), 1)[:, 0] > 0.5).float()
    drawing = drawn.movedim(-1, 1)
    if cleaned is not None:
        drawing = cleaned(drawing, there)
    return taken(drawing, -1).movedim(1, -1), there


def film_share(people, face, filmed, drawn, moved, there, scale):
    """N x H x W: where the film shows and where the drawing does. The film holds the faces and the middle of the
    people; their outline is the drawing's, and so is what the matte took along by mistake (the old street between two
    legs), which looks nothing like the drawing there. `moved`, `there`: brought_over() of the drawing."""
    import torch
    body = (people > 0.5).float()
    inner, core, both = (1 - widen(1 - x, max(1, round(px * scale))) for x, px in ((body, 6), (body, 26), (there * body, 10)))
    agree, nearly = (1 - ((blur((filmed - x).abs().amax(-1)[:, None], 4 * scale)[:, 0] - least) / 0.15).clamp(0, 1)
                     for x, least in ((drawn, 0.10), (moved, 0.12)))
    share = torch.maximum(inner * torch.maximum(torch.maximum(core, both) * nearly, agree), face * (people > 0.5))
    return blur(share[:, None], max(1.0, 4 * scale))[:, 0]


def tile_of(length, smallest=256, largest=480, overlap=64, step=16):
    """The encoder's tile along one side: the size that covers it with the fewest pixels. The VAE's own 256 covers
    480x864 in 15 tiles, 2.4 times its area; 480x464 does it in two (2026-12-12: 24 -> 11.5 s for 56 frames)."""
    if length <= largest:
        return max(length, smallest)
    def cost(tile):
        return tile * -(-(length - overlap) // (tile - overlap))
    return min(range(smallest, largest + 1, step), key=lambda tile: (cost(tile), tile))


def encode(vae, pixels, room=5.5 * 2**30):
    """vae.encode with the tiles of tile_of() when the card has room for them (they take 4 GB, the small ones 1.2). The
    copy is 0.3 dB further from the film than with small tiles; the film itself goes back outside the mask."""
    import comfy.model_management
    model = getattr(vae, 'first_stage_model', None)
    split = getattr(model, 'split_tiles', None)
    if split is None or comfy.model_management.get_free_memory() < room:
        return vae.encode(pixels)

    def wide(length):
        own = model.tile_size
        model.tile_size = tile_of(length)
        try:
            return split(length)
        finally:
            model.tile_size = own

    model.split_tiles = wide
    try:
        return vae.encode(pixels)
    finally:
        del model.split_tiles


def place_enlarger(job, report, torch):
    """`enlarge(frames uint8)` for the drawn place: SeedVR2 draws it again at the finished size when the job has its
    files (job['seedvr2'], engine/seedvr2.py), else the Enlarge choice makes it bigger (None: it stays as drawn). If
    SeedVR2 fails (out of memory, a broken file), the Enlarge choice does it and the job goes on."""
    from . import place_comp, post, seedvr2
    up = job.get('upscale') or {}
    scale = float(up.get('scale', 1))
    sharp = job.get('seedvr2') or {}

    def enlarger(frames):
        if scale <= 1 or not post.can_enlarge(up.get('model')):
            return None
        return post.enlarge(frames, up['model'], scale, torch.device('cuda'),
                            lambda p: report('compose', 0.1 * p, note='the new place at the finished size'))

    def enlarge(frames):
        if not seedvr2.files_ready(sharp):
            return enlarger(frames)
        # the size the tab made the people's matte for (ui.finished_size): the Enlarge choice's, if it can run here
        by = scale if scale > 1 and post.can_enlarge(up.get('model')) else 1.0
        width, height = place_comp.finished_size(frames.shape[2], frames.shape[1], by)
        try:
            return seedvr2.enlarge(frames, width, height, sharp, lambda p, note='': report('sharpen', p, note=note),
                                   seed=int(job.get('seed', 0)))
        except Exception as error:  # noqa: BLE001 - any failure: the place is still made, as before
            print(f"SeedVR2 could not draw the place again ({type(error).__name__}: {error}); it is enlarged instead",
                  flush=True)
            try:
                import comfy.model_management as mm
                mm.unload_all_models()
                mm.soft_empty_cache()
            except ImportError:
                pass
            torch.cuda.empty_cache()
            return enlarger(frames)

    return enlarge


def place_picture(job, torch):
    """The place's picture, the job's first one (H x W x 3, 0..1), or None without one."""
    from PIL import Image
    pictures = job.get('reference_images') or []
    if not pictures:
        return None
    with Image.open(pictures[0]) as im:
        return torch.from_numpy(np.asarray(im.convert('RGB')).astype(np.float32) / 255)


def place_tone(picture, images, person, torch):
    """place_comp.tone_to() for the place's picture (place_picture); None without one."""
    from . import place_comp
    if picture is None:
        return None
    every = max(1, len(images) // 8)
    people = torch.from_numpy(person[::every].astype(np.float32) / 255)
    return place_comp.tone_to(images[::every].clamp(0, 1).cuda(), people.cuda(), picture.cuda())


def finish_place(job, data, video, images, person, face_area, report, torch):
    """A new place around the filmed people, at the finished size (place_comp.py): the drawing is enlarged on its own
    and the people come from the film itself, with the new light measured on their drawn copies (`lit`) and smoothed
    over a second. Returns uint8 frames; the job's enlargement is done."""
    from . import place_comp, post
    light = None
    picture = place_picture(job, torch)
    tone = place_tone(picture, images, person, torch)
    if job.get('people', 'lit') == 'lit':
        height, width = images.shape[1:3]
        matte = torch.from_numpy(person.astype(np.float32) / 255)
        face = torch.from_numpy(face_area.astype(np.float32))
        spread = 0.04 * min(width, height)
        compared = (1 - widen(1 - (matte > 0.5).float(), 1)) * (1 - widen(face, round(0.5 * spread)))
        light = new_light(video, images.clamp(0, 1), compared, 4 * spread, data['cuts'] if 'cuts' in data else (),
                          steady=place_comp.STEADY_SECONDS * int(job.get('fps', 24)))
        if tone is not None:   # the people get its mean only: by hue, as the place has it, skin came out yellow
            light = light + tone[2].clamp(-place_comp.MOST_TONE, place_comp.MOST_TONE).to(light)[None, :, None, None]
    if tone is not None:
        images = torch.cat([place_comp.toned(images[i:i + 16].clamp(0, 1).cuda(), tone).cpu()
                            for i in range(0, len(images), 16)])
    up = job.get('upscale') or {}
    scale = float(up.get('scale', 1))
    enlarge = place_enlarger(job, report, torch)

    def enlarge_by(frames, by):
        """The filmed people, when the video is smaller than the finished one."""
        if not post.can_enlarge(up.get('model')):
            return None
        return post.enlarge(frames, up['model'], by, torch.device('cuda'))

    def told(stage, progress, **extra):
        report('compose', 0.1 + 0.9 * progress, **extra)

    return place_comp.finish(job, data, images, told, enlarge, light, enlarge_by if scale > 1 else None, picture)


def run(job, torch, comfy, clipproj, spectrum, report):
    from PIL import Image
    import nodes
    from comfy.nested_tensor import NestedTensor
    from comfy_extras.nodes_custom_sampler import (BasicGuider, BasicScheduler, KSamplerSelect, RandomNoise,
                                                   SamplerCustomAdvanced)
    from comfy_extras.nodes_minimax_h3 import MiniMaxH3ReferenceToVideo
    from .h3_pipeline import load_model, load_text, save, unload

    data = np.load(job['prepared'])
    source = data['frames']
    count = len(source)
    plan = windows(count, int(job.get('window') or LONGEST))
    length = sum(plan[-1])
    height, width = source.shape[1:3]
    last = length - count             # the last window may be longer than the film: the last frame waits there

    def padded(frames):
        return torch.cat([frames, frames[-1:].expand(last, *frames.shape[1:])]) if last else frames

    video = torch.from_numpy(source)     # bytes; see floats()
    person, scale = data['person'], min(width, height) / 768
    face_area = data['face'] if 'face' in data else np.zeros_like(person)
    place, people = job['h3_edit'] == 'place', job.get('people', 'lit') if data['person'].any() else 'drawn'
    masked, mask, kept = not place or people != 'drawn', None, None
    if masked:
        if place:   # what may change is everything outside the people's outline
            mask = 1 - widen(torch.from_numpy((person > 40).astype(np.float32)), round(4 * scale))
        else:
            mask = widen(torch.from_numpy((person > 0).astype(np.float32)), round(int(job.get('mask_pixels', 64)) * scale))
        if job['h3_edit'] == 'object' and 'face' in data:
            kept = torch.from_numpy(data['face'].astype(np.float32))
            mask = mask * (1 - kept)

    def picture(path):
        with Image.open(path) as im:
            return torch.from_numpy(np.asarray(im.convert('RGB')).astype(np.float32) / 255)[None]

    clip, vae = load_text(job, comfy, clipproj, report)
    pictures = {f'ref_image_{i}': picture(p) for i, p in enumerate(job.get('reference_images') or [])}
    prepared, film = [], padded(video)
    hide = place and bool(pictures) and data['person'].any()
    shown = padded(torch.from_numpy(data['watch'])) if 'watch' in data else film
    # the film first, while the card is empty: once the text encoder is on it there is only room for small tiles
    filmed = [encode(vae, floats(film[start:start + size])) for start, size in plan] if masked else []
    for index, (start, size) in enumerate(plan):
        watched = floats(shown[start:start + size])
        if hide:
            watched = without_place(watched, padded(torch.from_numpy(person))[start:start + size], scale)
        positive, latent = MiniMaxH3ReferenceToVideo.execute(
            clip, job['prompt'], width, height, size, vae=vae, ref_images=pictures,
            ref_videos={'ref_video_0': smaller(watched, float(job.get('watch_scale') or 1))}).result
        drawn, sound = latent['samples'].unbind()
        cells = torch.ones((drawn.shape[2], *drawn.shape[3:]))
        if masked:
            drawn = filmed[index]
            cells = latent_mask(padded(mask)[start:start + size])
        bodies = None
        if place and people == 'lit':   # faces stay locked: they are the film's, and a drawn nose beside one is two
            bodies, faces = (latent_mask(padded(torch.from_numpy((x > 0).astype(np.float32)))[start:start + size])
                             for x in (person, face_area))
            bodies = bodies * (1 - faces)
        prepared.append((positive, drawn, sound, cells, bodies))
        report('text', (index + 1) / len(plan), note=f'part {index + 1} of {len(plan)}' if len(plan) > 1 else '')
    del clip, film, shown, filmed
    unload(comfy, torch)

    model, loras = load_model(job, torch, comfy, spectrum, report)
    sigmas = BasicScheduler.execute(model, job.get('scheduler') or 'simple', int(job['steps']), 1.0).result[0]
    sampler = KSamplerSelect.execute(job.get('sampler') or 'euler').result[0]
    relight = torch.tensor(job.get('light_sigmas') or LIGHT_SIGMAS, dtype=sigmas.dtype)
    every_step = len(sigmas) - 1 + (len(relight) - 1 if place and people == 'lit' else 0)
    previous, tokens = comfy.utils.PROGRESS_BAR_HOOK, []

    def sample(positive, video_latent, sound, cells, sigmas, seed):
        latent = {'samples': NestedTensor((video_latent, sound))}
        if cells is not None:
            latent['noise_mask'] = NestedTensor((cells[None, None], torch.ones_like(sound[:, :1])))
        return SamplerCustomAdvanced.execute(
            RandomNoise.execute(seed).result[0], BasicGuider.execute(model, positive).result[0], sampler, sigmas,
            latent).result[0]['samples'].unbind()[0].float().cpu()

    try:
        for index, (positive, drawn, sound, cells, bodies) in enumerate(prepared):
            part, before = f'part {index + 1} of {len(plan)}' if len(plan) > 1 else '', [0]

            def hook(value, total, preview=None, **_kwargs):
                step = before[0] + int(value)
                report('sampling', (index + step / every_step) / len(plan), step=step, steps=every_step, note=part)

            comfy.utils.set_progress_bar_global_hook(hook)
            report('sampling', index / len(plan), note=part)
            if tokens:
                drawn, cells = drawn.clone(), cells.clone()
                drawn[:, :, :HISTORY_TOKENS] = tokens[-1][:, :, -HISTORY_TOKENS:].to(drawn)
                cells[:HISTORY_TOKENS] = 0
            done = sample(positive, drawn, sound, cells if masked or tokens else None, sigmas, int(job['seed']) + index)
            if bodies is not None:
                if tokens:
                    bodies[:HISTORY_TOKENS] = 0
                before[0] = len(sigmas) - 1
                done = sample(positive, done.to(drawn), sound, bodies, relight, int(job['seed']) + 1000 + index)
            tokens.append(done)
    finally:
        comfy.utils.set_progress_bar_global_hook(previous)
    del model, prepared, positive, done
    unload(comfy, torch)
    report('decode', 0)
    whole = torch.cat([tokens[0]] + [t[:, :, HISTORY_TOKENS:] for t in tokens[1:]], dim=2)
    images = nodes.VAEDecode().decode(vae, {'samples': whole})[0].float().cpu()[:count]
    if not torch.isfinite(images).all() or len(images) != count:
        raise RuntimeError('MiniMax-H3 did not produce valid video frames.')
    del vae
    unload(comfy, torch)
    if job.get('drawn_out'):
        np.savez(job['drawn_out'], frames=images.clamp(0, 1).mul(255).round().byte().numpy())
    if place and people != 'drawn' and job.get('driving_video'):
        return save(dict(job, upscale=None), finish_place(job, data, video, images, person, face_area, report, torch),
                    loras, torch, report)
    output = np.empty_like(source)
    soft = max(1, round(12 * scale))
    if place and people != 'drawn':
        matte = torch.from_numpy(person.astype(np.float32) / 255)
        face = torch.from_numpy(face_area.astype(np.float32))
        spread = 0.04 * min(width, height)
    if place and people == 'lit':
        compared = (1 - widen(1 - (matte > 0.5).float(), 1)) * (1 - widen(face, round(0.5 * spread)))
        light = new_light(video, images.clamp(0, 1), compared, 4 * spread,
                          data['cuts'] if 'cuts' in data else ())
    for i in range(0, count, 16):      # a few frames at a time: a long film is gigabytes as floats
        frames = images[i:i + 16].clamp(0, 1)
        if place and people != 'drawn':
            film, drawn, alpha = floats(video[i:i + 16].cuda()), frames.cuda(), matte[i:i + 16].cuda()
            if people == 'lit':
                moved, there = brought_over(film, drawn, alpha > 0.5, scale)
                film = lit(film, moved, compared[i:i + 16].cuda(), light[i:i + 16], spread)
                alpha = film_share(alpha, face[i:i + 16].cuda(), film, drawn, moved, there, scale)
            frames = (film * alpha[..., None] + drawn * (1 - alpha[..., None])).cpu()
        elif not place:
            edge = torch.nn.functional.avg_pool2d(widen(mask[i:i + 16], soft)[:, None], 2 * soft + 1, 1, soft,
                                                  count_include_pad=False)[:, 0][..., None]
            if kept is not None:   # faces nobody painted over: the film's
                edge = edge * (1 - blur(kept[i:i + 16, None], max(1.0, 4 * scale))[:, 0][..., None])
            frames = frames * edge + floats(video[i:i + 16]) * (1 - edge)
        output[i:i + 16] = frames.mul(255).round().byte().numpy()
    del images, video
    report('decode', 1)
    return save(job, output, loras, torch, report)
