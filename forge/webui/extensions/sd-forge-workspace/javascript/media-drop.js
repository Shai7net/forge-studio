/* Forge Workspace: drag a picture or a video from the Recent strip (or a result, a gallery picture, the timeline bar's
 * chip) onto any picture or video box of the interface: img2img and its sub-tabs (Sketch, Inpaint, Expand ...),
 * ControlNet units, Extras, Video Studio (Image to Video, Ingredients, Replace a character), PNG Info, FIBO/FLUX
 * references and so on. Gradio's boxes only take files dropped from a folder, so the drop is caught here, the file is
 * fetched and put into the box's own file input (the same way Gradio's own upload does it).
 *
 * - While something is dragged, every box that can take it is outlined; the one under the pointer says so.
 * - A box that already holds a picture is replaced; a video or file box is cleared first (its file input is gone
 *   while it holds something).
 * - A video dropped on a picture box gives its first frame (with Shift held: its last frame).
 * - Held over a tab's name for a moment, the tab opens (drag from txt2img's strip into img2img or Video Studio).
 * - Files dragged in from a folder are left to Gradio, as before.
 */
(function () {
    'use strict';
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const he = () => document.documentElement.classList.contains('hebrew-ui-active');
    const STR = {
        drop: ['Drop here', 'שחרר כאן'], frame: ['Drop here: its first frame (Shift: the last)', 'שחרר כאן: הפריים הראשון (Shift: האחרון)'],
        failed: ['Could not put it in: ', 'לא הצלחתי להכניס: '],
    };
    const t = (k) => STR[k][he() ? 1 : 0];
    const BOXES = '.block.gradio-image, .block.gradio-video, .block.gradio-file';
    const IMAGE_EXT = /\.(png|jpe?g|webp|gif|bmp)(\?|#|$)/i;
    const VIDEO_EXT = /\.(mp4|webm|mov|mkv|m4v)(\?|#|$)/i;
    const MIME = {png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif', bmp: 'image/bmp',
        mp4: 'video/mp4', webm: 'video/webm', mov: 'video/quicktime', mkv: 'video/x-matroska', m4v: 'video/x-m4v'};

    let drag = null;          // {url, kind: 'image'|'video', name} while one of ours is dragged
    let hover = null, tabTimer = null, tabButton = null;

    // ------------------------------------------------------------------ what is dragged

    function nameOf(url) {
        try {
            const u = new URL(url, location.href);
            const f = u.pathname.match(/\/file=(.*)$/);
            const path = decodeURIComponent(f ? f[1] : u.pathname);
            return path.split(/[\\/]/).pop() || 'picture.png';
        } catch (e) { return 'picture.png'; }
    }
    function kindOf(url, fallback) {
        if (/^data:video\//.test(url) || VIDEO_EXT.test(url)) return 'video';
        if (/^data:image\//.test(url) || IMAGE_EXT.test(url)) return 'image';
        return fallback || null;
    }
    // the page's own media only (a /file= or data: picture of this Forge), never another site's
    function ours(url) {
        if (!url) return false;
        if (/^data:(image|video)\//.test(url)) return true;
        try { return new URL(url, location.href).origin === location.origin; } catch (e) { return false; }
    }
    function sourceOf(el) {
        if (!el || !el.closest) return null;
        const item = el.closest('[data-ws-media]');
        if (item) return {url: item.dataset.wsMedia, kind: item.dataset.wsKind || kindOf(item.dataset.wsMedia), name: item.dataset.wsName || nameOf(item.dataset.wsMedia)};
        const chip = el.closest('.fs-peek-chip');
        if (chip && chip.dataset.url) return {url: chip.dataset.url, kind: kindOf(chip.dataset.url, chip.querySelector('video') ? 'video' : 'image'), name: nameOf(chip.dataset.url)};
        if (el.tagName === 'IMG' || el.tagName === 'VIDEO') {
            const url = el.currentSrc || el.src;
            if (!ours(url)) return null;
            return {url, kind: el.tagName === 'VIDEO' ? 'video' : kindOf(url, 'image'), name: nameOf(url)};
        }
        return null;
    }

    // ------------------------------------------------------------------ where it can go

    const visible = (el) => !!(el && el.offsetParent !== null && el.getClientRects().length);
    function clearButton(box) {
        return [...box.querySelectorAll('button[aria-label]')].find((b) => /^(clear|נקה)$/i.test(b.getAttribute('aria-label') || ''));
    }
    function accepts(accept, mime, name) {
        if (!accept) return true;
        return accept.split(',').map((s) => s.trim().toLowerCase()).filter(Boolean).some((a) =>
            a === 'file/*' || a === '*' || (a.startsWith('.') ? name.toLowerCase().endsWith(a) : a.endsWith('/*') ? mime.startsWith(a.slice(0, -1)) : a === mime));
    }
    function mimeOf(d) {
        const m = d.url.match(/^data:([^;,]+)/);
        if (m) return m[1];
        const ext = (d.name.split('.').pop() || '').toLowerCase();
        return MIME[ext] || (d.kind === 'video' ? 'video/mp4' : 'image/png');
    }
    /* what the box would take: 'file' (as it is), 'frame' (a video's frame into a picture box), or null */
    function takes(box, d) {
        if (!box || box.classList.contains('hidden') || !visible(box) || !d) return null;
        const input = box.querySelector('input[type=file]');
        // a box that only shows (a result): no file input and nothing to clear
        if (!input && !clearButton(box)) return null;
        const isImage = box.classList.contains('gradio-image'), isVideo = box.classList.contains('gradio-video');
        if (isImage) return d.kind === 'image' ? 'file' : 'frame';
        if (isVideo) return d.kind === 'video' ? 'file' : null;
        // a file box: by what it says it accepts (when it holds files its input is gone: then pictures and videos)
        return !input || accepts(input.accept, mimeOf(d), d.name) ? 'file' : null;
    }
    const boxAt = (el) => (el && el.closest ? el.closest(BOXES) : null);

    function mark() {
        unmark();
        if (!drag) return;
        document.documentElement.classList.add('ws-media-dragging');
        app().querySelectorAll(BOXES).forEach((box) => { if (takes(box, drag)) box.classList.add('ws-drop-ok'); });
    }
    function unmark() {
        document.documentElement.classList.remove('ws-media-dragging');
        app().querySelectorAll('.ws-drop-ok, .ws-drop-hover').forEach((b) => { b.classList.remove('ws-drop-ok', 'ws-drop-hover'); b.removeAttribute('data-ws-drop'); });
        hover = null;
    }
    function setHover(box, how) {
        if (hover === box) return;
        if (hover) { hover.classList.remove('ws-drop-hover'); hover.removeAttribute('data-ws-drop'); }
        hover = box;
        if (box) { box.classList.add('ws-drop-hover'); box.setAttribute('data-ws-drop', t(how === 'frame' ? 'frame' : 'drop')); }
    }

    // ------------------------------------------------------------------ putting it in

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    async function waitFor(test, ms = 4000) {
        const end = Date.now() + ms;
        while (Date.now() < end) { if (test()) return true; await sleep(60); }
        return false;
    }
    /* a frame of a video as a PNG: the first one, or the last */
    function frameOf(url, last) {
        return new Promise((resolve, reject) => {
            const v = document.createElement('video');
            v.muted = true; v.preload = 'auto'; v.crossOrigin = 'anonymous';
            const fail = () => reject(new Error('the video could not be read'));
            v.addEventListener('error', fail, {once: true});
            v.addEventListener('loadedmetadata', () => { v.currentTime = last ? Math.max(0, v.duration - 0.05) : 0.001; }, {once: true});
            v.addEventListener('seeked', () => {
                const c = document.createElement('canvas');
                c.width = v.videoWidth; c.height = v.videoHeight;
                c.getContext('2d').drawImage(v, 0, 0);
                c.toBlob((b) => (b ? resolve(b) : fail()), 'image/png');
                v.removeAttribute('src'); v.load();
            }, {once: true});
            v.src = url;
        });
    }
    async function put(box, d, how, last) {
        let blob, name = d.name, type;
        if (how === 'frame') {
            blob = await frameOf(d.url, last);
            name = name.replace(/\.[^.]+$/, '') + (last ? '-last' : '-first') + '.png';
            type = 'image/png';
        } else {
            const r = await fetch(d.url);
            if (!r.ok) throw new Error('HTTP ' + r.status);
            blob = await r.blob();
            type = blob.type && blob.type !== 'application/octet-stream' ? blob.type : mimeOf(d);
        }
        const transfer = new DataTransfer();
        transfer.items.add(new File([blob], name, {type}));
        let input = box.querySelector('input[type=file]');
        if (!input) {
            // a video or file box that holds something: cleared first, then its file input is back
            const clear = clearButton(box);
            if (clear) { clear.click(); await waitFor(() => !!box.querySelector('input[type=file]')); }
            input = box.querySelector('input[type=file]');
        }
        if (!input) throw new Error('this box does not take files');
        input.value = '';
        input.files = transfer.files;
        input.dispatchEvent(new Event('change', {bubbles: true, composed: true}));
        box.classList.add('ws-drop-done');
        setTimeout(() => box.classList.remove('ws-drop-done'), 900);
    }

    // a short note at the bottom of the page (an alert would stop the page)
    function toast(text) {
        const n = document.createElement('div');
        n.className = 'ws-drop-toast';
        n.textContent = text;
        document.body.append(n);
        setTimeout(() => n.remove(), 5000);
    }

    // ------------------------------------------------------------------ the drag

    document.addEventListener('dragstart', (e) => {
        drag = sourceOf(e.target);
        if (!drag || !drag.kind) { drag = null; return; }
        // other places that take a dragged URL (Forge Studio's timeline) take it as before
        setTimeout(mark, 0);
    }, true);

    const done = () => { drag = null; clearTimeout(tabTimer); tabButton = null; unmark(); };
    document.addEventListener('dragend', done, true);

    document.addEventListener('dragover', (e) => {
        if (!drag) return;
        // held over a tab's name: that tab opens, and what can take it there is outlined
        const tab = e.target.closest && e.target.closest('.tab-nav button');
        if (tab !== tabButton) {
            clearTimeout(tabTimer);
            tabButton = tab;
            if (tab && !tab.classList.contains('selected')) tabTimer = setTimeout(() => { tab.click(); setTimeout(mark, 350); }, 550);
        }
        const box = boxAt(e.target);
        const how = takes(box, drag);
        if (!how) { setHover(null); return; }
        e.preventDefault();
        e.stopPropagation();
        e.dataTransfer.dropEffect = 'copy';
        setHover(box, how);
    }, true);

    document.addEventListener('drop', (e) => {
        if (!drag) return;
        const box = boxAt(e.target);
        const how = takes(box, drag);
        if (!how) return;
        // Gradio's own drop would look for files and find none
        e.preventDefault();
        e.stopPropagation();
        const d = drag, last = e.shiftKey;
        done();
        put(box, d, how, last).catch((err) => {
            console.error('Forge Workspace drop:', err);
            toast(t('failed') + (err && err.message || err));
        });
    }, true);

    window.forgeMediaDrop = {put, takes};
})();
