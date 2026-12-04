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
    function lightbox(url, kind) {
        const close = () => back.remove();
        const media = kind === 'video' ? h('video', {src: url, controls: true, autoplay: true, class: 'ch-lb-media'})
            : h('img', {src: url, class: 'ch-lb-media'});
        const back = h('div', {class: 'ch-lightbox', onclick: (e) => { if (e.target === back) close(); }},
            media, h('button', {type: 'button', class: 'ch-lb-close', title: t('Close'), onclick: close}, '✕'));
        document.addEventListener('keydown', function esc(e) { if (e.key === 'Escape') { close(); document.removeEventListener('keydown', esc, true); } }, true);
        document.body.append(back);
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
    };
    function available(target) {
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
    function videoModel() {
        if (typeof videoStudioModel === 'function') return videoStudioModel() || '';
        const m = app().querySelector('#vs_model input');
        return m ? m.value : '';
    }
    const isLtx = () => /\bLTX\b/.test(videoModel());

    window.CH = {t, he, h, api, q, toast, lightbox, send, available, TARGETS, videoModel, isLtx, HE};

    // ------------------------------------------------------------------ the main view and the library

    const S = {chars: [], projects: [], filter: {project: '', q: ''}, view: null, sheets: [], pick: 0, lastNonce: ''};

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
            S.sheets = d.sheets || [];
            S.pick = Math.max(0, S.sheets.length - 1);
            if (S.sheets.length) { S.view = {type: 'sheets'}; render(); }
        } catch (e) { /* not ours */ }
    }

    function current() {
        // what the view shows: {url, name, character, id?}
        if (S.view && S.view.type === 'sheets' && S.sheets[S.pick]) {
            const s = S.sheets[S.pick];
            return {url: s.url, name: (s.character && s.character.name) || t('Unsaved sheet'), character: s.character || {}, seed: s.seed};
        }
        if (S.view && S.view.type === 'character') return {url: S.view.c.sheet, name: S.view.c.name, character: S.view.c.character, id: S.view.c.id, seed: S.view.c.seed};
        return null;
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
    }

    function viewCard() {
        const cur = current();
        if (!cur) return h('div', {class: 'ch-card ch-view empty'}, h('div', {class: 'ch-empty'}, t('Nothing to show yet: create a character on the left, or choose one below.')));
        const img = h('img', {src: cur.url, class: 'ch-view-img', title: t('Click: view large') + ' · ' + t('Drag onto any picture box, or onto a shot'),
            draggable: 'true', 'data-ws-media': cur.url, 'data-ws-kind': 'image', 'data-ws-name': (cur.name || 'character') + '.png',
            onclick: () => lightbox(cur.url, 'image'),
            ondragstart: (e) => { e.dataTransfer.setData('application/x-forge-studio-url', new URL(cur.url, location.href).href); if (cur.id) e.dataTransfer.setData('application/x-ch-character', cur.id); }});
        const parts = [h('div', {class: 'ch-view-stage'}, img)];
        if (S.view.type === 'sheets') {
            parts.push(h('div', {class: 'ch-view-head'}, h('b', {}, t('Sheets drawn')), ' · ', t('Choose the best one, name it and save it')));
            if (S.sheets.length > 1) parts.push(h('div', {class: 'ch-sheet-row'}, ...S.sheets.map((s, i) =>
                h('button', {type: 'button', class: 'ch-sheet-pick' + (i === S.pick ? ' on' : ''), onclick: () => { S.pick = i; render(); }},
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
        parts.push(sendBar(cur));
        return h('div', {class: 'ch-card ch-view'}, ...parts);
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
                if (video && cur.id) {
                    if (words.value.trim()) toast(t('Writing the video prompt…'));
                    prompt = (await api('write_video', {id: cur.id, idea: words.value, ltx: isLtx()})).prompt;
                } else if (words.value.trim()) prompt = words.value.trim();
                await send(target, [{url: cur.url, name: cur.name}], prompt);
                toast(t('Sent') + ' → ' + t(TARGETS[target].label), 'ok');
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
        h('img', {src: c.sheet, loading: 'lazy', draggable: 'false'}), h('span', {class: 'ch-tile-name'}, c.name), h('span', {class: 'ch-tile-proj'}, c.project)))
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
        setInterval(pollResults, 700);
        // the language switch redraws the words (only it: other classes come and go, a drag among them)
        let lang = he();
        new MutationObserver(() => { if (he() !== lang) { lang = he(); render(); } }).observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    });
    onUiUpdate(() => { if (!started && app().querySelector('#ch_app')) { started = true; loadLibrary(); setInterval(pollResults, 700); } });
})();
