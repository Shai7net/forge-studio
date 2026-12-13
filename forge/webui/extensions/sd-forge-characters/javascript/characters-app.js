/* Characters: the main view (one place that shows the sheets just drawn and the character chosen), the library under
 * it, and the sends (Ingredients to Video, Image to Video, FIBO / FLUX 3 native controls, img2img, Inpaint, a shot of
 * the storyboard). Also the shared core the storyboard uses (window.CH): words, elements, the API, the sender.
 *
 * The create column on the left stays Gradio (forgecharacters/ui.py): its sheets arrive in the hidden
 * #ch_results_json box; "Draw new versions" and the 3D part go back through hidden boxes (#ch_selected + buttons).
 */
(function () {
    'use strict';
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const he = () => document.documentElement.classList.contains('hebrew-ui-active');
    const HE = {
        'Sheets drawn': 'גיליונות שצוירו', 'Choose the best one, name it and save it': 'בחר את הטוב, תן שם ושמור',
        'Name': 'שם', 'Project': 'פרויקט', '💾 Save to my characters': '💾 שמירה לדמויות שלי',
        'Save changes': 'שמירת שינויים', '✏️ Draw new versions': '✏️ ציור גרסאות חדשות', '🗑 Delete': '🗑 מחיקה',
        'Send to': 'שליחה אל', '🎬 Ingredients to Video': '🎬 Ingredients to Video', '🖼 Image to Video': '🖼 Image to Video',
        '🧩 FIBO / FLUX 3 native': '🧩 FIBO / FLUX 3 native', '🖌 img2img': '🖌 img2img', '🩹 Inpaint': '🩹 Inpaint',
        '🗂 Add to a shot…': '🗂 הוספה לשוט…', '👄 Dialogue': '👄 דיאלוג',
        '🔁 Replace a character': '🔁 Replace a character', '{0} views': '{0} תצוגות',
        'What it does in the video (optional, any language)': 'מה הדמות עושה בווידאו (לא חובה, בכל שפה)',
        'My characters': 'הדמויות שלי', 'All projects': 'כל הפרויקטים', 'Search': 'חיפוש',
        'Look again': 'רענון', 'No characters yet: create one on the left.': 'עוד אין דמויות: צור אחת משמאל.',
        'Nothing to show yet: create a character on the left, or choose one below.':
            'עוד אין מה להציג: צור דמות משמאל, או בחר אחת למטה.',
        'Saved': 'נשמר', 'Deleted (moved to _trash)': 'נמחק (הועבר ל-_trash)',
        'Delete "{0}"? It moves to the _trash folder (nothing is erased).': 'למחוק את "{0}"? הדמות תעבור ל-_trash (שום דבר לא נמחק לגמרי).',
        'Writing the video prompt…': 'כותב את הפרומפט לווידאו…', 'Sending…': 'שולח…', 'Sent': 'נשלח',
        'Could not send: ': 'השליחה נכשלה: ', 'Not installed here': 'לא מותקן כאן',
        'seed': 'seed', 'Unsaved sheet': 'גיליון שלא נשמר', 'Click: view large': 'לחיצה: תצוגה גדולה',
        'Drag onto any picture box, or onto a shot': 'אפשר לגרור לכל תיבת תמונה, או לשוט',
        'Choose a shot': 'בחר שוט', 'Added to {0}': 'נוסף ל-{0}', 'No storyboard projects yet: make one in 🎬 Storyboard.':
            'עוד אין פרויקטים בלוח: צור אחד ב-🎬 Storyboard.',
        'The sheet goes in; your words become its prompt.': 'הגיליון נכנס, והמילים שלך הופכות לפרומפט.',
        'Close': 'סגירה', '3D model': 'מודל תלת-ממדי',
        'Whole sheet': 'הגיליון כולו', 'Previous view': 'התצוגה הקודמת', 'Next view': 'התצוגה הבאה',
        '⤢ Full size': '⤢ גודל מלא', '⬇ Download': '⬇ הורדה', '🔍 Make HD views': '🔍 יצירת תצוגות HD',
        '✨ Add new detail': '✨ הוספת פרטים חדשים', 'HD views': 'תצוגות HD', 'HD + new detail': 'HD + פרטים חדשים',
        'Drawn views': 'תצוגות מצוירות', '🎨 Draw the views': '🎨 ציור התצוגות', '🎨 Draw them again': '🎨 ציור מחדש',
        'Each view drawn on its own, full size': 'כל תצוגה מצוירת בפני עצמה, בגודל מלא',
        'Every view of the character, large: ◀ ▶, the arrow keys or a swipe': 'כל תצוגה של הדמות, בגדול: ◀ ▶, החצים במקלדת או החלקה',
        'Making the HD views…': 'יוצר תצוגות HD…', 'Drawn by {0}': 'צויר ב-{0}',
        'Describe the character on the left (any language) or give a picture of it.': 'תאר את הדמות משמאל (בכל שפה) או תן תמונה שלה.',
        'Choose who draws: FLUX 3 Klein or Ideogram 4.6.': 'בחר מי מצייר: FLUX 3 Klein או Ideogram 4.6.',
        'Press ✨ Create: every sheet comes with HD views of each pose.': 'לחץ ✨ Create: כל גיליון מגיע עם תצוגות HD של כל תנוחה.',
        'Save it, then send it to video, img2img or a storyboard shot.': 'שמור אותו, ואז שלח לווידאו, ל-img2img או לשוט בלוח.',
        'Waiting…': 'ממתין…', 'about {0} left': 'נשארו בערך {0}', 'working out the time left…': 'מחשב כמה זמן נשאר…',
    };
    const t = (s, ...a) => { let o = he() && HE[s] ? HE[s] : s; a.forEach((v, i) => { o = o.split('{' + i + '}').join(v); }); return o; };
    const h = (tag, attrs, ...kids) => {
        const e = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs || {})) {
            if (v == null || v === false) continue;
            if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
            else if (k === 'class') e.className = v;
            else if (k === 'text') e.textContent = v;
            else if (k === 'value') e.value = v;
            else e.setAttribute(k, v === true ? '' : v);
        }
        for (const c of kids.flat()) if (c != null && c !== false) e.append(c);
        return e;
    };
    async function api(path, body, method) {
        const opts = body instanceof FormData ? {method: 'POST', body}
            : body !== undefined ? {method: method || 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
        const r = await fetch('./characters/api/' + path, opts);
        let d = {};
        try { d = await r.json(); } catch (e) { /* empty */ }
        if (!r.ok || d.error) throw new Error(d.error || d.detail || ('HTTP ' + r.status));
        return d;
    }
    const q = (o) => Object.entries(o).map(([k, v]) => k + '=' + encodeURIComponent(v == null ? '' : v)).join('&');
    function toast(text, kind) {
        const n = h('div', {class: 'ch-toast' + (kind ? ' ' + kind : '')}, text);
        document.body.append(n);
        setTimeout(() => n.remove(), kind === 'error' ? 7000 : 3500);
    }
    /* a picture (or a video) full size; `list` [{url, label}] + `index`: ◀ ▶ and the arrow keys go through them */
    function lightbox(url, kind, list, index) {
        const items = list && list.length ? list : [{url, label: ''}];
        let i = Math.max(0, Math.min(items.length - 1, index || 0));
        const close = () => { back.remove(); document.removeEventListener('keydown', keys, true); };
        const media = kind === 'video' ? h('video', {src: url, controls: true, autoplay: true, class: 'ch-lb-media'})
            : h('img', {src: items[i].url, class: 'ch-lb-media'});
        const caption = h('div', {class: 'ch-lb-caption'});
        const show = () => {
            if (kind === 'video') return;
            media.src = items[i].url;
            caption.textContent = items.length > 1 ? `${count(i + 1, items.length)} · ${items[i].label || ''}` : (items[i].label || '');
        };
        const go = (d) => { i = (i + d + items.length) % items.length; show(); };
        const keys = (e) => {
            if (e.key === 'Escape') { e.preventDefault(); close(); }
            else if (items.length > 1 && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
                e.preventDefault(); e.stopPropagation(); go((e.key === 'ArrowRight') !== rtl() ? 1 : -1);
            }
        };
        const nav = items.length > 1 ? [
            h('button', {type: 'button', class: 'ch-lb-nav left', onclick: (e) => { e.stopPropagation(); go(rtl() ? 1 : -1); }}, '‹'),
            h('button', {type: 'button', class: 'ch-lb-nav right', onclick: (e) => { e.stopPropagation(); go(rtl() ? -1 : 1); }}, '›')] : [];
        const back = h('div', {class: 'ch-lightbox', onclick: (e) => { if (e.target === back) close(); }},
            media, ...nav, caption, h('button', {type: 'button', class: 'ch-lb-close', title: t('Close'), onclick: close}, '✕'));
        swipe(media, go);
        document.addEventListener('keydown', keys, true);
        document.body.append(back);
        show();
    }
    const rtl = () => he();
    /* "3 / 20" stays in that order inside a right-to-left line */
    const count = (i, n) => `\u2066${i} / ${n}\u2069`;
    /* a view's name (templates/pose-sheet.json) in the page's language */
    const VIEWS_HE = [[/^Face close-up$/, 'תקריב פנים'], [/^Face ¾$/, 'פנים ¾'], [/^Face profile$/, 'פנים בפרופיל'],
        [/^Body · front$/, 'גוף · מלפנים'], [/^Body · side$/, 'גוף · מהצד'], [/^Body · back$/, 'גוף · מאחור'],
        [/^From above$/, 'מלמעלה'], [/^From below$/, 'מלמטה'], [/^Front$/, 'מלפנים'], [/^Side$/, 'מהצד'], [/^Back$/, 'מאחור'], [/^Close-up$/, 'תקריב'],
        [/^View (\d+)$/, 'תצוגה $1'], [/^Head (\d+)/, 'ראש $1'], [/left profile$/, 'פרופיל שמאל'], [/right profile$/, 'פרופיל ימין'],
        [/¾ left$/, '¾ שמאל'], [/¾ right$/, '¾ ימין'], [/· front$/, '· מלפנים']];
    function viewLabel(label) {
        if (!he() || !label) return label || '';
        let out = label;
        for (const [re, to] of VIEWS_HE) out = out.replace(re, to);
        return out;
    }
    /* a swipe on a touch screen (or a drag with the mouse) of more than 40 px: the next or the previous view */
    function swipe(el, go) {
        let x0 = null;
        el.addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse') x0 = e.clientX; });
        el.addEventListener('pointerup', (e) => {
            if (x0 == null) return;
            const dx = e.clientX - x0; x0 = null;
            if (Math.abs(dx) > 40) go((dx < 0) !== rtl() ? 1 : -1);
        });
    }

    // ------------------------------------------------------------------ the sender

    const comps = () => (window.gradio_config && window.gradio_config.components) || [];
    const comp = (id) => comps().find((c) => c.props && c.props.elem_id === id);
    function setComp(c, props) { if (c && c.instance) { Object.assign(c.props, props); c.instance.$set(props); } }
    const TARGETS = {
        ingredients: {label: '🎬 Ingredients to Video', prompt: 'vs_prompt', many: 4},
        i2v: {label: '🖼 Image to Video', prompt: 'vs_prompt', many: 6},
        native: {label: '🧩 FIBO / FLUX 3 native', prompt: 'txt2img_prompt', many: 4},
        img2img: {label: '🖌 img2img', prompt: 'img2img_prompt', many: 1},
        inpaint: {label: '🩹 Inpaint', prompt: 'img2img_prompt', many: 1},
        replace: {label: '🔁 Replace a character', prompt: 'vs_prompt', many: 1},
    };
    function available(target) {
        if (target === 'replace') return !!(comp('vs_rep_char') && comp('vs_rep_views'));
        const share = window.forgeFrameShare;
        const d = share && share.destinations.find((x) => x.id === target);
        return !!(d && d.fields.every((id) => comp(id)));
    }
    async function asPng(url) {
        const blob = await (await fetch(url)).blob();
        const bmp = await createImageBitmap(blob);
        const c = document.createElement('canvas');
        c.width = bmp.width; c.height = bmp.height;
        c.getContext('2d').drawImage(bmp, 0, 0);
        return c.toDataURL('image/png');
    }
    function setPrompt(id, text) {
        const box = app().querySelector(`#${id} textarea`);
        if (!box || !text) return;
        box.value = text;
        if (typeof updateInput === 'function') updateInput(box);
    }
    /* pictures [{url, name}] into `target` (its slots emptied first: the shot's pictures, in order), and the prompt */
    async function send(target, pictures, prompt) {
        const share = window.forgeFrameShare;
        if (!available(target)) throw new Error(t('Not installed here'));
        const dest = share.destinations.find((x) => x.id === target);
        const list = pictures.slice(0, TARGETS[target].many);
        if (!list.length) throw new Error('no picture');
        if (TARGETS[target].many > 1) for (const id of dest.fields) setComp(comp(id), {value: null});
        await new Promise((r) => setTimeout(r, 60));
        for (const p of list) await share.send(await asPng(p.url), target);
        setPrompt(TARGETS[target].prompt, prompt);
        if (target === 'ingredients') {
            // the first frame drawn by FLUX 3 Klein from the pictures keeps faces and style (as Characters always did)
            const way = app().querySelector('#vs_ingredients_method input[value^="First frame"]');
            if (way && !way.checked) way.click();
        }
        return list.length;
    }
    function openTab(id, value) {
        const c = comps().find((x) => x.type === 'tabs' && x.props && x.props.elem_id === id);
        setComp(c, {selected: value});
    }
    /* Video Studio's Replace a character: the whole-body front view as the picture, and every view of the character
       with it, so that each part of the video gets the one that matches the way the person faces */
    async function sendReplace(cur, prompt) {
        if (!available('replace')) throw new Error(t('Not installed here'));
        const views = (cur.views && cur.views.views) || [];
        const front = views.find((v) => v.name === 'body-front') || views.find((v) => v.name === 'front');
        setComp(comp('vs_rep_char'), {value: await asPng(front ? front.url : cur.sheet || cur.url), value_is_output: true});
        const body = views.filter((v) => /^(body-)?(front|side|back)$/.test(v.name));
        setComp(comp('vs_rep_views'), {value: body.length ? JSON.stringify({name: cur.name || '', views: body.map((v) => ({name: v.name, url: v.url}))}) : ''});
        setPrompt('vs_prompt', prompt || (cur.character && cur.character.appearance) || '');
        openTab('tabs', 'video_studio');
        if (typeof videoStudioOpenMode === 'function') videoStudioOpenMode('replace'); else openTab('vs_mode_tabs', 'replace');
        if (typeof window.videoStudioSyncControls === 'function') window.videoStudioSyncControls();
        return body.length;
    }
    function videoModel() {
        if (typeof videoStudioModel === 'function') return videoStudioModel() || '';
        const m = app().querySelector('#vs_model input');
        return m ? m.value : '';
    }
    const isLtx = () => /\bLTX\b/.test(videoModel());

    window.CH = {t, he, h, api, q, toast, lightbox, send, sendReplace, available, TARGETS, videoModel, isLtx, HE};

    // ------------------------------------------------------------------ the main view and the library

    const S = {chars: [], projects: [], filter: {project: '', q: ''}, view: null, sheets: [], pick: 0, lastNonce: '',
        vi: 0, viewsNonce: '', clicked: 0};

    async function loadLibrary(selectId) {
        try {
            const d = await api('library?' + q({project: S.filter.project, q: S.filter.q}));
            S.chars = d.characters; S.projects = d.projects;
        } catch (e) { S.chars = []; }
        if (selectId) {
            const c = S.chars.find((x) => x.id === selectId);
            if (c) S.view = {type: 'character', c};
        }
        render();
    }

    function choose(c) {
        S.view = {type: 'character', c};
        S.vi = 0;
        // the 3D part and "Draw new versions" read the chosen character from the hidden box
        const box = app().querySelector('#ch_selected textarea, #ch_selected input');
        if (box) { box.value = c.id; if (typeof updateInput === 'function') updateInput(box); }
        const go = app().querySelector('#ch_sel_go');
        if (go) go.click();
        render();
    }

    function pollResults() {
        const box = app().querySelector('#ch_results_json textarea, #ch_results_json input');
        if (!box || !box.value || box.value === S.lastNonce) return;
        S.lastNonce = box.value;
        try {
            const d = JSON.parse(box.value);
            const before = S.sheets.length;
            S.sheets = d.sheets || [];
            if (S.sheets.length !== before) { S.pick = Math.max(0, S.sheets.length - 1); S.vi = 0; }
            if (S.sheets.length) { S.view = {type: 'sheets'}; render(); }
        } catch (e) { /* not ours */ }
    }

    function current() {
        // what the view shows: {url, name, character, id?}
        if (S.view && S.view.type === 'sheets' && S.sheets[S.pick]) {
            const s = S.sheets[S.pick];
            return {url: s.url, name: (s.character && s.character.name) || t('Unsaved sheet'), character: s.character || {}, seed: s.seed,
                views: s.views, model: s.model, work: s};
        }
        if (S.view && S.view.type === 'character') return {url: S.view.c.sheet, name: S.view.c.name, character: S.view.c.character, id: S.view.c.id, seed: S.view.c.seed,
            views: S.view.c.views, model: S.view.c.model};
        return null;
    }
    /* what ◀ ▶ go through: the whole sheet, then each HD view. url: what the view shows; big: the large picture */
    function viewsOf(cur) {
        const v = cur.views;
        const list = [{name: 'sheet', label: t('Whole sheet'), url: cur.url, big: (v && v.sheet) || cur.url}];
        if (v) for (const x of v.views) list.push({name: x.name, label: viewLabel(x.label), url: x.url, big: x.url});
        return list;
    }
    function shown(cur) {
        const list = viewsOf(cur);
        S.vi = Math.max(0, Math.min(list.length - 1, S.vi));
        return {list, item: list[S.vi]};
    }
    function stepView(d) {
        const cur = current();
        if (!cur) return;
        const n = viewsOf(cur).length;
        if (n < 2) return;
        S.vi = (S.vi + d + n) % n;
        render();
    }

    const lastProject = () => { try { return localStorage.getItem('ch-last-project') || ''; } catch (e) { return ''; } };
    function projectList(id, value) {
        return h('datalist', {id}, ...S.projects.map((p) => h('option', {value: p})));
    }

    function render() {
        const root = app().querySelector('#ch_app');
        if (!root) return;
        root.dir = he() ? 'rtl' : 'ltr';
        root.replaceChildren(viewCard(), libraryCard());
        paintLoader();
    }
    function tick() { pollResults(); pollViews(); paintLoader(); }
    function visible() { const r = app().querySelector('#ch_app'); return !!(r && r.offsetParent); }
    document.addEventListener('keydown', (e) => {
        if (!visible() || document.querySelector('.ch-lightbox') || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
        const el = document.activeElement;
        if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return;
        const cur = current();
        if (!cur || viewsOf(cur).length < 2) return;
        e.preventDefault();
        stepView((e.key === 'ArrowRight') !== rtl() ? 1 : -1);
    });
    document.addEventListener('click', (e) => {
        if (e.target.closest && e.target.closest('#ch_create')) S.clicked = Date.now();
    }, true);

    function emptyView() {
        const steps = ['Describe the character on the left (any language) or give a picture of it.',
            'Choose who draws: FLUX 3 Klein or Ideogram 4.6.',
            'Press ✨ Create: every sheet comes with HD views of each pose.',
            'Save it, then send it to video, img2img or a storyboard shot.'];
        return h('div', {class: 'ch-card ch-view empty'}, h('div', {class: 'ch-view-stage ch-empty-stage'},
            h('div', {class: 'ch-empty-art'}, '🎭'),
            h('ol', {class: 'ch-steps'}, ...steps.map((s) => h('li', {}, t(s))))));
    }

    function viewCard() {
        const cur = current();
        if (!cur) return emptyView();
        const {list, item} = shown(cur);
        const img = h('img', {src: item.url, class: 'ch-view-img', title: t('Click: view large') + ' · ' + t('Drag onto any picture box, or onto a shot'),
            draggable: 'true', 'data-ws-media': item.big, 'data-ws-kind': 'image', 'data-ws-name': (cur.name || 'character') + (item.name === 'sheet' ? '' : ' ' + item.name) + '.png',
            onclick: () => lightbox(item.big, 'image', list.map((x) => ({url: x.big, label: x.label})), S.vi),
            ondragstart: (e) => { e.dataTransfer.setData('application/x-forge-studio-url', new URL(item.big, location.href).href); if (cur.id && item.name === 'sheet') e.dataTransfer.setData('application/x-ch-character', cur.id); }});
        const stage = h('div', {class: 'ch-view-stage'}, img);
        if (list.length > 1) {
            stage.append(
                h('button', {type: 'button', class: 'ch-nav left', title: t(rtl() ? 'Next view' : 'Previous view'), onclick: () => stepView(rtl() ? 1 : -1)}, '‹'),
                h('button', {type: 'button', class: 'ch-nav right', title: t(rtl() ? 'Previous view' : 'Next view'), onclick: () => stepView(rtl() ? -1 : 1)}, '›'),
                h('div', {class: 'ch-view-badge'}, `${count(S.vi + 1, list.length)} · ${item.label}`));
            swipe(img, stepView);
        }
        const tools = h('div', {class: 'ch-view-tools'},
            (S.vi > 0 && cur.views && cur.views.model) || cur.model ? h('span', {class: 'ch-chip'}, t('Drawn by {0}', S.vi > 0 && cur.views && cur.views.model ? cur.views.model : cur.model)) : null,
            cur.views ? h('span', {class: 'ch-chip hd'}, t(cur.views.mode === 'HD + new detail' ? 'HD + new detail' : cur.views.mode === 'Drawn views' ? 'Drawn views' : 'HD views')) : null,
            h('span', {class: 'ch-grow'}),
            h('button', {type: 'button', class: 'ch-btn small', title: t('Each view drawn on its own, full size'), onclick: () => askViews(cur, 'Drawn views')},
                t(cur.views && cur.views.mode === 'Drawn views' ? '🎨 Draw them again' : '🎨 Draw the views')),
            !cur.views ? h('button', {type: 'button', class: 'ch-btn small', onclick: () => askViews(cur, 'HD')}, t('🔍 Make HD views')) : null,
            cur.views && cur.views.mode === 'HD' ? h('button', {type: 'button', class: 'ch-btn small', onclick: () => askViews(cur, 'HD + new detail')}, t('✨ Add new detail')) : null,
            h('button', {type: 'button', class: 'ch-btn small', onclick: () => lightbox(item.big, 'image', list.map((x) => ({url: x.big, label: x.label})), S.vi)}, t('⤢ Full size')),
            h('a', {class: 'ch-btn small', href: item.big.split('?')[0], download: (cur.name || 'character') + (item.name === 'sheet' ? '' : ' ' + item.name) + '.png'}, t('⬇ Download')));
        const parts = [stage, tools];
        if (list.length > 1) parts.push(h('div', {class: 'ch-strip', title: t('Every view of the character, large: ◀ ▶, the arrow keys or a swipe')},
            ...list.map((x, i) => h('button', {type: 'button', class: 'ch-strip-item' + (i === S.vi ? ' on' : ''), title: x.label,
                onclick: () => { S.vi = i; render(); }}, h('img', {src: x.url, loading: 'lazy', draggable: 'false'}), h('span', {}, x.label)))));
        if (S.view.type === 'sheets') {
            parts.push(h('div', {class: 'ch-view-head'}, h('b', {}, t('Sheets drawn')), ' · ', t('Choose the best one, name it and save it')));
            if (S.sheets.length > 1) parts.push(h('div', {class: 'ch-sheet-row'}, ...S.sheets.map((s, i) =>
                h('button', {type: 'button', class: 'ch-sheet-pick' + (i === S.pick ? ' on' : ''), onclick: () => { S.pick = i; S.vi = 0; render(); }},
                    h('img', {src: s.url}), h('span', {}, t('seed') + ' ' + s.seed)))));
            const name = h('input', {class: 'ch-input', value: cur.character.name || '', placeholder: t('Name')});
            const proj = h('input', {class: 'ch-input', list: 'ch_projects_dl', value: S.filter.project || lastProject() || (S.projects[0] || 'General'), placeholder: t('Project')});
            parts.push(h('div', {class: 'ch-form'}, h('label', {}, t('Name'), name), h('label', {}, t('Project'), proj, projectList('ch_projects_dl')),
                h('button', {type: 'button', class: 'ch-btn primary', onclick: async (e) => {
                    e.target.disabled = true;
                    try {
                        const d = await api('save', {work: S.sheets[S.pick], name: name.value, project: proj.value});
                        try { localStorage.setItem('ch-last-project', proj.value); } catch (x) { /* private window */ }
                        toast(t('Saved') + ': ' + d.id, 'ok');
                        S.sheets = [];
                        await loadLibrary(d.id);
                        choose(d.character);
                    } catch (err) { toast(err.message, 'error'); e.target.disabled = false; }
                }}, t('💾 Save to my characters'))));
        } else {
            const c = S.view.c;
            const name = h('input', {class: 'ch-input', value: c.name});
            const proj = h('input', {class: 'ch-input', list: 'ch_projects_dl', value: c.project});
            parts.push(h('div', {class: 'ch-view-head'}, h('b', {}, c.name), ' · ', c.project, c.summary ? h('div', {class: 'ch-sub'}, c.summary) : null,
                c.style ? h('div', {class: 'ch-sub dim'}, c.style + (c.seed != null ? ' · seed ' + c.seed : '')) : null));
            parts.push(h('div', {class: 'ch-form'}, h('label', {}, t('Name'), name), h('label', {}, t('Project'), proj, projectList('ch_projects_dl')),
                h('button', {type: 'button', class: 'ch-btn', onclick: async () => {
                    try { const d = await api('rename', {id: c.id, name: name.value, project: proj.value}); toast(t('Saved'), 'ok'); await loadLibrary(d.id); }
                    catch (err) { toast(err.message, 'error'); }
                }}, t('Save changes')),
                h('button', {type: 'button', class: 'ch-btn', onclick: () => { const go = app().querySelector('#ch_edit_go'); if (go) go.click(); }}, t('✏️ Draw new versions')),
                h('button', {type: 'button', class: 'ch-btn danger', onclick: async () => {
                    if (!confirm(t('Delete "{0}"? It moves to the _trash folder (nothing is erased).', c.name))) return;
                    try { await api('trash', {id: c.id}); toast(t('Deleted (moved to _trash)'), 'ok'); S.view = null; await loadLibrary(); }
                    catch (err) { toast(err.message, 'error'); }
                }}, t('🗑 Delete'))));
        }
        parts.push(sendBar(Object.assign({}, cur, {url: item.big, name: cur.name + (item.name === 'sheet' ? '' : ' · ' + item.label), whole: item.name === 'sheet'})));
        return h('div', {class: 'ch-card ch-view'}, ...parts);
    }

    /* 🔍 / ✨: the HD views of the sheet shown (the left column's job, with the frog) */
    function askViews(cur, mode) {
        const box = app().querySelector('#ch_views_target textarea, #ch_views_target input');
        const go = app().querySelector('#ch_views_go');
        if (!box || !go) return;
        const target = cur.id ? {id: cur.id} : {work: cur.work.path, template: cur.work.template, character: cur.work.character,
            reference: cur.work.reference, references: cur.work.references};
        if (mode) target.mode = mode;
        box.value = JSON.stringify(target);
        if (typeof updateInput === 'function') updateInput(box);
        S.clicked = Date.now();
        go.click();
    }
    function pollViews() {
        const box = app().querySelector('#ch_views_json textarea, #ch_views_json input');
        if (!box || !box.value || box.value === S.viewsNonce) return;
        S.viewsNonce = box.value;
        let d;
        try { d = JSON.parse(box.value); } catch (e) { return; }
        if (!d.views || !d.target) return;
        const views = {mode: d.mode, model: d.model, sheet: d.sheet, views: d.views};
        if (d.target.id) {
            for (const c of S.chars) if (c.id === d.target.id) c.views = views;
            if (S.view && S.view.c && S.view.c.id === d.target.id) S.view.c.views = views;
        } else if (d.target.work) {
            for (const s of S.sheets) if (s.path === d.target.work) s.views = views;
        }
        render();
    }

    /* the stage in Hebrew: the dictionary's line, or one of the lines with numbers */
    const STAGES_HE = [
        [/^New detail: view (\d+) of (\d+)$/, 'פרטים חדשים: תצוגה $1 מתוך $2'],
        [/^HD views: (\d+) of (\d+)$/, 'תצוגות HD: ‏$1 מתוך $2'],
        [/^(FLUX 3 Klein|Ideogram 4\.6) draws sheet (\d+) of (\d+)$/, '$1 מצייר גיליון $2 מתוך $3'],
        [/^Ideogram 4\.6 draws view (\d+) of (\d+)$/, 'Ideogram 4.6 מצייר תצוגה $1 מתוך $2'],
        [/^Drawing view (\d+) of (\d+)$/, 'מצייר תצוגה $1 מתוך $2'],
        [/^Drawing (\d+) views of the character…$/, 'מצייר $1 תצוגות של הדמות…'],
        [/^Drawing 1 view of the character…$/, 'מצייר תצוגה אחת של הדמות…'],
    ];
    function stageHe(label) {
        const dict = window.hebrewUiDictionary && window.hebrewUiDictionary.texts;
        if (dict && dict[label]) return dict[label];
        for (const [re, he] of STAGES_HE) if (re.test(label)) return label.replace(re, he);
        return label;
    }

    /* while the left column works: the frog over the view, the share done and the time left; Stop in Create's place */
    function paintLoader() {
        const box = app().querySelector('#ch_info .ch-status');
        const busy = !!(box && box.dataset.stage === 'busy') || (Date.now() - S.clicked < 4000 && !(box && box.dataset.stage === 'done'));
        const main = app().querySelector('#ch_main');
        if (main) main.classList.toggle('ch-running', busy);
        const view = app().querySelector('#ch_app .ch-view');
        if (!view) return;
        let el = view.querySelector('.ch-loader');
        if (!busy) { if (el) el.remove(); return; }
        if (!el) {
            el = h('div', {class: 'ch-loader hebrew-ui-skip'}, h('div', {class: 'ch-loader-frog'}, '🐸'), h('div', {class: 'ch-loader-pct'}),
                h('div', {class: 'ch-loader-left'}), h('div', {class: 'ch-loader-stage'}));
            view.append(el);
        }
        const put = (sel, text) => { const n = el.querySelector(sel); if (n.textContent !== text) n.textContent = text; };
        const pct = box && box.dataset.pct;
        put('.ch-loader-pct', pct != null && pct !== '' ? pct + '%' : '');
        const left = box && box.dataset.left;
        put('.ch-loader-left', pct ? (left ? t('about {0} left', left) : t('working out the time left…')) : '');
        const label = (box && (box.dataset.label || box.textContent)) || t('Waiting…');
        put('.ch-loader-stage', he() ? stageHe(label) : label);
    }

    function sendBar(cur) {
        const words = h('textarea', {class: 'ch-input ch-words', rows: 2, placeholder: t('What it does in the video (optional, any language)')});
        const note = h('div', {class: 'ch-sub dim'}, t('The sheet goes in; your words become its prompt.'));
        const go = (target) => async (e) => {
            const btn = e.currentTarget;
            btn.disabled = true;
            try {
                let prompt = '';
                const video = target === 'ingredients' || target === 'i2v';
                if (video && cur.id && cur.whole) {
                    if (words.value.trim()) toast(t('Writing the video prompt…'));
                    prompt = (await api('write_video', {id: cur.id, idea: words.value, ltx: isLtx()})).prompt;
                } else if (words.value.trim()) prompt = words.value.trim();
                if (target === 'replace') {
                    const n = await sendReplace(cur, prompt);
                    toast(t('Sent') + ' → ' + t(TARGETS[target].label) + (n > 1 ? ' · ' + t('{0} views', n) : ''), 'ok');
                } else {
                    await send(target, [{url: cur.url, name: cur.name}], prompt);
                    toast(t('Sent') + ' → ' + t(TARGETS[target].label), 'ok');
                }
            } catch (err) { toast(t('Could not send: ') + err.message, 'error'); }
            btn.disabled = false;
        };
        const buttons = Object.keys(TARGETS).map((k) => h('button', {type: 'button', class: 'ch-btn send', disabled: !available(k), onclick: go(k)}, t(TARGETS[k].label)));
        const shot = h('button', {type: 'button', class: 'ch-btn send', onclick: (e) => shotPicker(e.currentTarget, cur)}, t('🗂 Add to a shot…'));
        const dialogue = window.DLG ? h('button', {type: 'button', class: 'ch-btn send', onclick: () => window.DLG.send(cur.id ? {character: cur.id} : {url: cur.url})}, t('👄 Dialogue')) : null;
        return h('div', {class: 'ch-send'}, h('div', {class: 'ch-send-title'}, t('Send to')), words, h('div', {class: 'ch-send-row'}, ...buttons, shot, dialogue), note);
    }

    /* a menu of the storyboard's folders: the character (or picture) goes into the one clicked */
    async function shotPicker(anchor, cur) {
        document.querySelectorAll('.ch-menu').forEach((m) => m.remove());
        let projects = [];
        try { projects = (await api('board/projects')).projects; } catch (e) { /* none */ }
        const menu = h('div', {class: 'ch-menu'});
        if (!projects.length) menu.append(h('div', {class: 'ch-sub'}, t('No storyboard projects yet: make one in 🎬 Storyboard.')));
        for (const p of projects) {
            let tree;
            try { tree = await api('board/tree?' + q({project: p})); } catch (e) { continue; }
            const walk = (n, depth) => {
                menu.append(h('button', {type: 'button', class: 'ch-menu-item', style: `padding-inline-start:${8 + depth * 14}px`, onclick: async () => {
                    menu.remove();
                    const f = new FormData();
                    f.append('project', p); f.append('path', n.path); f.append('role', 'assets');
                    if (cur.id) f.append('character', cur.id); else f.append('url', cur.url);
                    f.append('label', cur.name || '');
                    try { await api('board/add', f); toast(t('Added to {0}', p + (n.path ? ' › ' + n.path.replace(/\//g, ' › ') : '')), 'ok'); window.CHBoard && window.CHBoard.refresh(); }
                    catch (err) { toast(err.message, 'error'); }
                }}, (depth ? '' : '📁 ') + n.name));
                n.children.forEach((k) => walk(k, depth + 1));
            };
            walk(tree, 0);
        }
        const r = anchor.getBoundingClientRect();
        menu.style.top = (r.bottom + window.scrollY + 4) + 'px';
        menu.style.left = Math.max(8, Math.min(r.left + window.scrollX, window.innerWidth - 300)) + 'px';
        document.body.append(menu);
        setTimeout(() => document.addEventListener('click', function off(e) { if (!menu.contains(e.target)) { menu.remove(); document.removeEventListener('click', off, true); } }, true), 0);
    }

    function libraryCard() {
        const sel = h('select', {class: 'ch-input', onchange: (e) => { S.filter.project = e.target.value; loadLibrary(); }},
            h('option', {value: ''}, t('All projects')), ...S.projects.map((p) => h('option', {value: p, selected: p === S.filter.project}, p)));
        const search = h('input', {class: 'ch-input', placeholder: t('Search'), value: S.filter.q,
            onkeydown: (e) => { if (e.key === 'Enter') { S.filter.q = e.target.value; loadLibrary(); } }});
        const grid = h('div', {class: 'ch-grid'}, ...(S.chars.length ? S.chars.map((c) => h('button', {type: 'button',
            class: 'ch-tile' + (S.view && S.view.type === 'character' && S.view.c.id === c.id ? ' on' : ''), title: c.name + ' · ' + c.project,
            draggable: 'true', 'data-ws-media': c.sheet, 'data-ws-kind': 'image', 'data-ws-name': c.name + '.png',
            ondragstart: (e) => { e.dataTransfer.setData('application/x-ch-character', c.id); e.dataTransfer.setData('application/x-forge-studio-url', new URL(c.sheet, location.href).href); e.dataTransfer.effectAllowed = 'copy'; },
            onclick: () => choose(c)},
        h('img', {src: c.sheet, loading: 'lazy', draggable: 'false'}), c.views ? h('span', {class: 'ch-tile-hd'}, 'HD') : null,
        h('span', {class: 'ch-tile-name'}, c.name), h('span', {class: 'ch-tile-proj'}, c.project)))
            : [h('div', {class: 'ch-empty'}, t('No characters yet: create one on the left.'))]));
        return h('div', {class: 'ch-card ch-library'}, h('div', {class: 'ch-lib-head'}, h('b', {}, t('My characters')), sel, search,
            h('button', {type: 'button', class: 'ch-btn', title: t('Look again'), onclick: () => { S.filter.q = search.value; loadLibrary(); }}, '⟳')), grid);
    }

    window.CHApp = {refresh: () => loadLibrary(S.view && S.view.c && S.view.c.id), chars: () => S.chars};

    let started = false;
    onUiLoaded(() => {
        if (!app().querySelector('#ch_app')) return;
        started = true;
        loadLibrary();
        setInterval(tick, 700);
        // the language switch redraws the words (only it: other classes come and go, a drag among them)
        let lang = he();
        new MutationObserver(() => { if (he() !== lang) { lang = he(); render(); } }).observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    });
    onUiUpdate(() => { if (!started && app().querySelector('#ch_app')) { started = true; loadLibrary(); setInterval(tick, 700); } });
})();
