/* img2img → Expand (Forge Studio): the shape tiles, where the picture stays, and a live preview, drawn into the tab
 * that modules/ui.py makes (#img2img_expand_tab). The choices go into two hidden fields that Generate reads
 * (#img2img_expand_ratio, #img2img_expand_anchor); the canvas and the mask are made on the server
 * (modules/img2img_expand.py), with the same plan as the preview here.
 */
(function () {
    'use strict';
    const RATIOS = ['1:1', '4:5', '3:4', '2:3', '9:16', '16:9', '3:2', '4:3', '21:9'];
    const ANCHORS = [['center', '◉', 'In the middle'], ['left', '⇤', 'On the left'], ['right', '⇥', 'On the right'],
        ['top', '⤒', 'At the top'], ['bottom', '⤓', 'At the bottom']];
    const HE = {
        'Shape': 'צורה', 'The picture stays': 'התמונה נשארת', 'In the middle': 'באמצע', 'On the left': 'משמאל',
        'On the right': 'מימין', 'At the top': 'למעלה', 'At the bottom': 'למטה',
        'Put a picture above, choose a shape and press Generate. The prompt says what is around it.':
            'שים תמונה למעלה, בחר צורה ולחץ Generate. בפרומפט כותבים מה יש מסביב.',
        'The picture already has this shape: choose another one, or give it extra room.':
            'לתמונה כבר יש את הצורה הזו: בחר אחרת, או תן לה מקום נוסף מסביב.',
        'Result: {0} × {1} (SDXL, FLUX), {2} × {3} (SD 1.5)':
            'התוצאה: ⁦{0} × {1}⁩ (⁦SDXL, FLUX⁩), ⁦{2} × {3}⁩ (⁦SD 1.5⁩)',
        'Square': 'ריבוע', 'Portrait': 'לאורך', 'Landscape': 'לרוחב', 'Wide': 'רחב',
    };
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const he = () => document.documentElement.classList.contains('hebrew-ui-active');
    const t = (s, ...a) => { let o = he() && HE[s] ? HE[s] : s; a.forEach((v, i) => { o = o.split('{' + i + '}').join(v); }); return o; };
    const kind = (r) => { const [a, b] = r.split(':').map(Number); return a === b ? 'Square' : a < b ? 'Portrait' : a / b > 2 ? 'Wide' : 'Landscape'; };
    const S = {ratio: '16:9', anchor: 'center', built: false};

    function field(id) { return app().querySelector('#' + id + ' textarea, #' + id + ' input'); }
    function setField(id, value) {
        const f = field(id);
        if (!f || f.value === value) return;
        f.value = value;
        if (typeof updateInput === 'function') updateInput(f);
    }

    // the same plan as modules/img2img_expand.py
    function plan(w, h, ratio, extra, anchor) {
        const [a, b] = ratio.split(':').map(Number), ar = a / b;
        const bw = w * (1 + 2 * extra), bh = h * (1 + 2 * extra);
        let W, H;
        if (bw / bh < ar) { W = bh * ar; H = bh; } else { W = bw; H = bw / ar; }
        W = Math.max(w, Math.round(W)); H = Math.max(h, Math.round(H));
        const mx = Math.round(w * extra), my = Math.round(h * extra);
        let x = Math.floor((W - w) / 2), y = Math.floor((H - h) / 2);
        if (anchor === 'left') x = Math.min(mx, W - w);
        else if (anchor === 'right') x = Math.max(W - w - mx, 0);
        else if (anchor === 'top') y = Math.min(my, H - h);
        else if (anchor === 'bottom') y = Math.max(H - h - my, 0);
        return {W, H, x, y};
    }
    function outputSize(W, H, area) {
        const k = Math.sqrt(Math.max(4096, area) / (W * H));
        return [Math.max(8, Math.round(W * k / 8) * 8), Math.max(8, Math.round(H * k / 8) * 8)];
    }

    function picture() {
        const img = app().querySelector('#img2img_expand_image img');
        return img && img.complete && img.naturalWidth ? img : null;
    }

    function build() {
        const box = app().querySelector('#img2img_expand_controls .ex-controls');
        if (!box || S.built) return !!box;
        S.built = true;
        S.ratio = (field('img2img_expand_ratio') || {}).value || '16:9';
        S.anchor = (field('img2img_expand_anchor') || {}).value || 'center';
        box.innerHTML = '';
        const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
        const left = el('div', 'ex-left'), right = el('div', 'ex-right');
        // the shapes, each a tile drawn at its own proportions
        const shapeTitle = el('div', 'ex-title'), tiles = el('div', 'ex-tiles');
        for (const r of RATIOS) {
            const [a, b] = r.split(':').map(Number), k = 38 / Math.max(a, b);
            const tile = el('button', 'ex-tile');
            tile.type = 'button';
            tile.dataset.ratio = r;
            tile.append(el('span', 'ex-frame'), el('span', 'ex-label', r));
            tile.firstChild.style.width = Math.round(a * k) + 'px';
            tile.firstChild.style.height = Math.round(b * k) + 'px';
            tile.addEventListener('click', () => { S.ratio = r; setField('img2img_expand_ratio', r); draw(); });
            tiles.append(tile);
        }
        // where the picture stays
        const anchorTitle = el('div', 'ex-title'), anchors = el('div', 'ex-anchors');
        for (const [id, icon] of ANCHORS) {
            const b = el('button', 'ex-anchor', icon);
            b.type = 'button';
            b.dataset.anchor = id;
            b.addEventListener('click', () => { S.anchor = id; setField('img2img_expand_anchor', id); draw(); });
            anchors.append(b);
        }
        left.append(shapeTitle, tiles, anchorTitle, anchors);
        // the preview: the picture inside the new frame, the area to draw hatched
        const canvas = el('canvas', 'ex-preview');
        canvas.width = 320; canvas.height = 220;
        const note = el('div', 'ex-note');
        right.append(canvas, note);
        box.append(left, right);
        S.ui = {shapeTitle, anchorTitle, tiles, anchors, canvas, note};
        // the picture, the extra-room slider and Width/Height change the preview
        const watch = (sel) => { const n = app().querySelector(sel); if (n) n.addEventListener('input', draw, true); };
        ['#img2img_expand_extra'].forEach(watch);
        const imgBox = app().querySelector('#img2img_expand_image');
        if (imgBox) new MutationObserver(() => setTimeout(draw, 60)).observe(imgBox, {childList: true, subtree: true, attributes: true, attributeFilter: ['src']});
        draw();
        return true;
    }

    function draw() {
        if (!S.ui) return;
        const {shapeTitle, anchorTitle, tiles, anchors, canvas, note} = S.ui;
        shapeTitle.textContent = t('Shape');
        anchorTitle.textContent = t('The picture stays');
        tiles.querySelectorAll('.ex-tile').forEach((b) => { b.classList.toggle('on', b.dataset.ratio === S.ratio); b.title = t(kind(b.dataset.ratio)) + ' ' + b.dataset.ratio; });
        const img = picture();
        const extraSlider = app().querySelector('#img2img_expand_extra input[type=number]');
        const extra = (extraSlider ? +extraSlider.value : 0) / 100;
        const c = canvas.getContext('2d');
        c.clearRect(0, 0, canvas.width, canvas.height);
        if (!img) {
            anchors.querySelectorAll('.ex-anchor').forEach((b) => { b.classList.toggle('on', b.dataset.anchor === S.anchor); b.disabled = false; b.title = t(ANCHORS.find((x) => x[0] === b.dataset.anchor)[2]); });
            note.textContent = t('Put a picture above, choose a shape and press Generate. The prompt says what is around it.');
            canvas.classList.add('empty');
            return;
        }
        canvas.classList.remove('empty');
        const w = img.naturalWidth, h = img.naturalHeight;
        const p = plan(w, h, S.ratio, extra, S.anchor);
        // an anchor only matters on the side that grows
        const growsX = p.W > w + 1, growsY = p.H > h + 1;
        anchors.querySelectorAll('.ex-anchor').forEach((b) => {
            const a = b.dataset.anchor, useful = a === 'center' || ((a === 'left' || a === 'right') && growsX) || ((a === 'top' || a === 'bottom') && growsY);
            b.disabled = !useful;
            b.classList.toggle('on', a === S.anchor);
            b.title = t(ANCHORS.find((x) => x[0] === a)[2]);
        });
        const k = Math.min((canvas.width - 16) / p.W, (canvas.height - 16) / p.H);
        const ox = (canvas.width - p.W * k) / 2, oy = (canvas.height - p.H * k) / 2;
        // the new area: hatched
        c.save();
        c.fillStyle = 'rgba(245,165,36,.16)';
        c.fillRect(ox, oy, p.W * k, p.H * k);
        c.beginPath();
        c.rect(ox, oy, p.W * k, p.H * k);
        c.clip();
        c.strokeStyle = 'rgba(245,165,36,.45)';
        c.lineWidth = 1;
        for (let i = -p.H * k; i < p.W * k; i += 9) { c.beginPath(); c.moveTo(ox + i, oy + p.H * k); c.lineTo(ox + i + p.H * k, oy); c.stroke(); }
        c.restore();
        c.drawImage(img, ox + p.x * k, oy + p.y * k, w * k, h * k);
        c.strokeStyle = '#f5a524';
        c.lineWidth = 2;
        c.strokeRect(ox + 1, oy + 1, p.W * k - 2, p.H * k - 2);
        if (!growsX && !growsY) {
            note.textContent = t('The picture already has this shape: choose another one, or give it extra room.');
            note.classList.add('warn');
            return;
        }
        note.classList.remove('warn');
        // the size follows the model (modules/img2img_expand.py: model_area)
        const [ow, oh] = outputSize(p.W, p.H, 1024 * 1024), [sw, sh] = outputSize(p.W, p.H, 640 * 640);
        note.textContent = t('Result: {0} × {1} (SDXL, FLUX), {2} × {3} (SD 1.5)', ow, oh, sw, sh);
    }

    onUiLoaded(() => { build(); });
    // the tab is drawn when first shown; the language switch redraws the words
    onUiUpdate(() => { if (!S.built) build(); });
    new MutationObserver(() => draw()).observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
})();
