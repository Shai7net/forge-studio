"""LoRAs for the 4-bit MiniMax-H3, computed beside the packed weights.

ComfyUI's own loader folds a LoRA into each weight: it unpacks the 4-bit layer, adds the LoRA and packs it
again. The second rounding is as large as a light LoRA, which costs picture quality, and the repacking costs
minutes. Here the packed weights stay as they are: out = layer(x) + up(down(x)), in bf16, with the fused
kernels kept. The LoRA stays on the card while the model draws (0.3-0.6 GB; ComfyUI's dynamic memory makes the
room): sent block by block it waited behind the model's own weights on the bus and cost 1.3 s a step.

The few layers that are not packed (the time projections, the text refiner) are patched the normal way.

A pruned H3 keeps its time embedding as an 8-number curve, and FL2VA and Ref2VA each have their own. A LoRA
made for one is carried to the other by the linear map between the two curves (fitted to 1e-5), so nothing of
its time part is lost.
"""
import json
from pathlib import Path

PACKED = ('attn.qkv_proj', 'attn.out_proj', 'mlp.fc1', 'mlp.fc2')
TABLES = {'c02a6c11888297688c1e6278185ea1f947023acfc69f9003bbcdcec9a229a8e7': 'ref2va',
          'ac8727cdec52137c73878d004de5bd2a0e19227e8311e29ab3b68f328310e34e': 'fl2va'}
MAPS = Path(__file__).with_name('h3_curve_maps.json')


def lora_family(metadata, name=''):
    """Which H3 a LoRA was made for: 'fl2va', 'ref2va' or '' when the file does not say."""
    metadata = metadata or {}
    known = TABLES.get(str(metadata.get('pruned_table_sha256', '')))
    if known:
        return known
    for text in (metadata.get('adaln_curve_basis'), metadata.get('ss_base_model_version'),
                 metadata.get('base_model'), name):
        text = str(text or '').lower()
        if 'ref2v' in text:
            return 'ref2va'
        if 'fl2v' in text:
            return 'fl2va'
    return ''


def normalize(state):
    """Every naming a H3 LoRA comes in, as diffusion_model.<layer>.lora_A/lora_B."""
    out = {}
    for key, value in state.items():
        for old, new in (('.lora_down.', '.lora_A.'), ('.lora_up.', '.lora_B.'),
                         ('.lora_A.default.', '.lora_A.'), ('.lora_B.default.', '.lora_B.')):
            key = key.replace(old, new)
        if key.startswith('transformer.'):
            key = key[len('transformer.'):]
        if not key.startswith('diffusion_model.'):
            key = 'diffusion_model.' + key
        out[key] = value
    return out


def rebase_time(state, source, target, torch):
    """Carry the time projections of a pruned LoRA from one model's curve to the other's."""
    if not source or not target or source == target:
        return state
    maps = json.loads(MAPS.read_text(encoding='utf-8'))[f'{source}_to_{target}']
    slope = torch.tensor(maps['slope'], dtype=torch.float32)         # [8 target, 8 source]
    constant = torch.tensor(maps['constant'], dtype=torch.float32)   # [8 source]
    state = dict(state)
    for key in [k for k in state if '.adaln_proj.' in k and k.endswith('.lora_A.weight')]:
        stem = key[:-len('.lora_A.weight')]
        down, up = state[key].float(), state[stem + '.lora_B.weight'].float()
        if down.shape[1] != slope.shape[0]:
            continue
        alpha = state.get(stem + '.alpha')
        scale = 1.0 if alpha is None else float(alpha) / down.shape[0]
        state[key] = down @ slope.T
        shift = (up @ (down @ constant)) * scale
        state[stem + '.diff_b'] = state.get(stem + '.diff_b', torch.zeros_like(shift)).float() + shift
    return state


def split(state):
    """(what the packed layers need, what ComfyUI patches normally, what cannot be used)."""
    packed, plain, skipped = {}, {}, []
    for key, value in state.items():
        layer = key[len('diffusion_model.'):]
        parts = layer.split('.')
        if parts[0] == 'blocks' and '.'.join(parts[2:4]) in PACKED:
            packed.setdefault((int(parts[1]), '.'.join(parts[2:4])), {})['.'.join(parts[4:])] = value
        elif '.adaln_proj.' in layer and layer.endswith('lora_A.weight') and value.shape[1] != 8:
            skipped.append(layer)
        else:
            plain[key] = value
    for layer in skipped:                  # a full-size time projection does not fit the pruned curve
        stem = 'diffusion_model.' + layer[:-len('.lora_A.weight')]
        for end in ('.lora_B.weight', '.alpha', '.diff_b'):
            plain.pop(stem + end, None)
    return packed, plain, skipped


class Stack:
    """All LoRAs of one layer as a single down/up pair."""

    def __init__(self):
        self.down, self.up, self.on_card = [], [], None

    def add(self, parts, strength, torch):
        down, up = parts['lora_A.weight'], parts['lora_B.weight']
        alpha = parts.get('alpha')
        scale = strength * (1.0 if alpha is None else float(alpha) / down.shape[0])
        self.down.append(down.to(torch.float32) * scale)
        self.up.append(up.to(torch.float32))

    def close(self, torch):
        self.down = torch.cat(self.down, 0).to(torch.bfloat16)
        self.up = torch.cat(self.up, 1).T.contiguous().to(torch.bfloat16)
        return self

    def size(self):
        return self.down.nbytes + self.up.nbytes

    def to(self, device):
        self.on_card = (self.down.to(device), self.up.to(device))

    def release(self):
        self.on_card = None

    def add_to(self, out, x, torch):
        down, up = self.on_card
        flat, rows = out.view(-1, out.shape[-1]), x.reshape(-1, x.shape[-1]).to(down.dtype)
        if flat.dtype == up.dtype:
            flat.addmm_(torch.nn.functional.linear(rows, down), up)
        else:
            flat.add_(torch.nn.functional.linear(rows, down) @ up)
        return out


def hook(module, stacks, torch, ops, chunk=2048):
    """Replacements for one block's forwards; returns the undo."""
    undo = []

    def wrap(linear, stack):
        original = linear.forward

        def forward(x, *args, **kwargs):
            return stack.add_to(original(x, *args, **kwargs), x, torch)
        linear.forward = forward
        undo.append(lambda: linear.__dict__.pop('forward', None))

    for name in ('attn.qkv_proj', 'attn.out_proj', 'mlp.fc1'):
        if name in stacks:
            parent, child = name.split('.')
            wrap(getattr(getattr(module, parent), child), stacks[name])
    last = stacks.get('mlp.fc2')
    if last is not None:
        mlp = module.mlp

        def forward(x):
            h = mlp.fc1(x)
            out = ops.linear_input_act(mlp.fc2, h, 'swiglu')     # the fused kernel stays
            for start in range(0, h.shape[0], chunk):             # its input, a piece at a time
                rows = slice(start, start + chunk)
                last.add_to(out[rows], ops.INPUT_ACT_EAGER['swiglu'](h[rows]), torch)
            return out
        mlp.forward = forward
        undo.append(lambda: mlp.__dict__.pop('forward', None))
    return undo


def apply(model, loras, family, torch, comfy, note=lambda text: None):
    """model (a ComfyUI ModelPatcher) with the LoRAs on: [{'path':, 'strength':}]."""
    if not loras:
        return model, []
    from comfy.patcher_extension import PatcherInjection
    import comfy.lora
    import comfy.ops
    layers, used = {}, []
    model = model.clone()
    key_map = comfy.lora.model_lora_keys_unet(model.model, {})
    for entry in loras:
        path, strength = Path(entry['path']), float(entry.get('strength', 1.0))
        if not strength:
            continue
        state, metadata = comfy.utils.load_torch_file(str(path), safe_load=True, return_metadata=True)
        made_for = lora_family(metadata, path.name)
        packed, plain, skipped = split(rebase_time(normalize(state), made_for, family, torch))
        patches = comfy.lora.load_lora(plain, key_map, log_missing=False) if plain else {}
        if not packed and not patches:
            raise ValueError(f'{path.name} is not a MiniMax-H3 LoRA.')
        for key, parts in packed.items():
            if 'lora_A.weight' in parts and 'lora_B.weight' in parts:
                layers.setdefault(key, Stack()).add(parts, strength, torch)
        if patches:
            model.add_patches(patches, strength)
        used.append(dict(name=path.name, strength=strength, made_for=made_for or 'unknown',
                         carried_to=family if made_for and made_for != family else '', skipped=len(skipped)))
    blocks = {}
    for (index, name), stack in layers.items():
        blocks.setdefault(index, {})[name] = stack.close(torch)
    size = sum(s.size() for b in blocks.values() for s in b.values())
    note(f'{len(used)} LoRA(s), {size / 2**20:.0f} MB beside the packed weights')

    undo = []

    def inject(_patcher):
        if not undo:
            device = comfy.model_management.get_torch_device()
            for index, stacks in blocks.items():
                for stack in stacks.values():
                    stack.to(device)
                undo.extend(hook(_patcher.model.diffusion_model.blocks[index], stacks, torch, comfy.ops))

    def eject(_patcher):
        while undo:
            undo.pop()()
        for stacks in blocks.values():
            for stack in stacks.values():
                stack.release()
    model.set_injections('forge_h3_lora', [PatcherInjection(inject, eject)])
    return model, used
