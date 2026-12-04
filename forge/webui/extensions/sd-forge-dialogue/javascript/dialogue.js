/* Dialogue: a scene's talking shots as rows (dialogue/api.py). A row = a face (picture or video: dropped, from the
 * Recent strip or from My characters) + how it speaks: 📝 words (a voice is made, then the lips), 🎤 my recording
 * (the lips), 🎭 my face acting (LivePortrait copies it with its sound). Each row has its lip engine (Auto picks
 * EdTalk for a human face, Wav2Lip for a creature), its own ▶ Generate, and its takes; "Generate all" makes every
 * row in turn, and the chosen takes are joined into the scene and sent to the editor's timeline.
 */
(function () {
    'use strict';
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const he = () => document.documentElement.classList.contains('hebrew-ui-active');
    const HE = {
        'Dialogue': 'דיאלוג', 'Dialogue project': 'פרויקט דיאלוג', '+ New dialogue': '+ דיאלוג חדש', 'Name of the dialogue': 'שם הדיאלוג',
        'Rename': 'שינוי שם', 'Delete': 'מחיקה', 'Create': 'יצירה', 'Cancel': 'ביטול',
        'No dialogue yet: make the first one.': 'עוד אין דיאלוג: צור את הראשון.',
        'Delete the dialogue "{0}"? It moves to the _trash folder (nothing is erased).': 'למחוק את הדיאלוג "{0}"? הוא יעבור ל-_trash (שום דבר לא נמחק לגמרי).',
        'Face': 'פנים', 'Drop a picture or a video, or click': 'גרור תמונה או וידאו, או לחץ', 'My characters': 'הדמויות שלי',
        '📝 Words': '📝 טקסט', '🎤 My recording': '🎤 ההקלטה שלי', '🎭 My face acting': '🎭 הפנים שלי משחקות',
        'What the character says (any language)': 'מה הדמות אומרת (בכל שפה)', 'Voice': 'קול', 'Language': 'שפה',
        'Emotion': 'רגש', 'Voice sample to copy (5-15 s)': 'דוגמת קול להעתקה (5-15 שנ\')',
        'The recording (a file, or record it)': 'ההקלטה (קובץ, או להקליט)', '● Record': '● הקלטה', '■ Stop': '■ עצירה',
        'Your face saying the line (a file, or the camera)': 'הפנים שלך אומרות את השורה (קובץ, או מצלמה)', '● Camera': '● מצלמה',
        'What moves': 'מה זז', 'Expression': 'הבעה', 'Lips only': 'שפתיים בלבד', 'Expression and head': 'הבעה וראש',
        'Lips': 'שפתיים', 'Auto (by the face)': 'אוטומטי (לפי הפנים)', 'EdTalk: human faces, sharp': 'EdTalk: פנים אנושיות, חד',
        'Wav2Lip: animals and cartoons': 'Wav2Lip: חיות ודמויות מצוירות', 'MuseTalk': 'MuseTalk',
        'Face type': 'סוג פנים', 'Human': 'אנושי', 'Animal / creature': 'חיה / יצור', 'Face polish': 'ליטוש פנים',
        'Auto': 'אוטומטי', 'On': 'פועל', 'Off': 'כבוי', 'More': 'עוד', '▶ Generate': '▶ ג\'נרט', '■ Stop': '■ עצירה',
        '+ Add a row': '+ הוסף שורה', 'Generate all': 'ג\'נרט הכל', 'Stop all': 'עצור הכל', 'Preview': 'תצוגה',
        'Takes': 'טייקים', '🎞 Join the scene': '🎞 חיבור הסצנה', '→ Editor timeline': '→ ציר הזמן של העורך',
        'The whole scene': 'הסצנה כולה', 'Make a row to see it here': 'צור שורה כדי לראות אותה כאן',
        'waiting': 'ממתין', 'Duplicate (same face and voice)': 'שכפול (אותם פנים וקול)', 'Remove the row': 'הסרת השורה',
        'Drag to reorder': 'גרירה לשינוי סדר', 'Done': 'מוכן', 'Joined': 'הסצנה חוברה', 'Sent to the timeline': 'נשלח לציר הזמן',
        'Forge Studio is not installed': 'Forge Studio לא מותקן', 'Engine': 'מנוע', 'missing': 'חסר',
        'Choose a character': 'בחר דמות', 'Camera recording: look at it and say the line': 'הקלטת מצלמה: הסתכל עליה ואמור את השורה',
        'Chosen for the scene': 'נבחר לסצנה', 'Use this take in the scene': 'להשתמש בטייק הזה בסצנה', 'Remove the take': 'הסרת הטייק',
        'Not installed: ': 'לא מותקן: ',
        '✂ Cut': '✂ חיתוך', 'from': 'מ-', 'to': 'עד', 'of {0} s': 'מתוך {0} שנ׳', 'Speech starts at': 'הדיבור מתחיל ב-',
        's': 'שנ׳', 'The video': 'הווידאו', 'The words': 'הדיבור', 'about': 'בערך',
        'Drag the words to where they are said in the video': 'גרור את הדיבור למקום שבו הוא נאמר בווידאו',
        'Joining the rows into one scene…': 'מחבר את השורות לסצנה אחת…', 'The scene is ready': 'הסצנה מוכנה',
        'Added to "{0}", row {1}': 'נוסף ל-"{0}", שורה {1}',
        'Play the part that is kept': 'נגן את הקטע שנשאר', 'Pause': 'השהיה',
        'Drag the green circle to where it starts and the blue one to where it ends': 'גרור את העיגול הירוק למקום שבו הקטע מתחיל ואת הכחול למקום שבו הוא נגמר',
        'Start': 'התחלה', 'End': 'סוף', '{0} s kept': 'נשארות {0} שנ׳', '📂 Another file': '📂 קובץ אחר',
        'Reading the sound…': 'קורא את הקול…', '🎬 The scene': '🎬 הסצנה',
        'Row {0}': 'שורה {0}', 'Row {0} of {1}': 'שורה {0} מתוך {1}', 'about {0} left': 'נשארו בערך {0}',
        'working out the time left…': 'מחשב כמה זמן נשאר…', 'The scene: all the rows in one video': 'הסצנה: כל השורות בווידאו אחד',
        '⤓ Download': '⤓ הורדה', 'No scene yet: Generate all makes it': 'עוד אין סצנה: "ג\'נרט הכל" יוצר אותה',
        'One shot, several people: each says their own parts': 'שוט אחד, כמה דמויות: כל אחת אומרת את הקטעים שלה',
        'Finding the faces…': 'מזהה את הפנים…', 'Multi-dialogue': 'מולטי דיאלוג', '{0} people found': 'נמצאו {0} דמויות',
        'Person {0}: pick, then click the parts they say': 'דמות {0}: בחר אותה, ואז לחץ על הקטעים שהיא אומרת',
        'Pick a person, then click the parts they say': 'בחר דמות, ואז לחץ על הקטעים שהיא אומרת',
        'Find the faces again': 'זהה את הפנים מחדש', 'The sound the shot came with, quieter, under the words': 'הסאונד המקורי של השוט, חלש יותר, מתחת לדיבור',
        "The shot's own sound": 'הסאונד של השוט', 'Add a recording': 'הוסף הקלטה', 'Add words': 'הוסף טקסט',
        'Cut the part at the white line into two (a long recording becomes the turns of the dialogue)': 'חתוך את הקטע בקו הלבן לשניים (הקלטה ארוכה הופכת לתורות של הדיאלוג)',
        'Put the white line inside a recording first': 'קודם שים את הקו הלבן בתוך הקלטה', 'Split at the line': 'חתוך בקו',
        'Remove the part': 'הסר את הקטע', 'Click a part to set its words, its cut and where it starts': 'לחץ על קטע כדי לקבוע את הטקסט, החיתוך ואיפה הוא מתחיל',
        'Person {0}': 'דמות {0}', 'Part {0}': 'קטע {0}', 'said by': 'אומרת:', 'Starts at': 'מתחיל ב-',
        'What this person says (any language)': 'מה הדמות הזו אומרת (בכל שפה)', 'Making the voice…': 'מייצר את הקול…',
        'Make the voice again': 'צור את הקול מחדש', 'Make the voice': 'צור את הקול', '{0} s': '{0} שנ׳',
        'No voice yet: it is made now, or on Generate': 'עוד אין קול: הוא נוצר עכשיו, או בג׳נרט',
        'Play the parts with the shot': 'נגן את הקטעים יחד עם השוט', 'The picture': 'התמונה',
        'Drag to move it; drag its ends to cut it; click to choose it': 'גרור כדי להזיז; גרור את הקצוות כדי לחתוך; לחץ כדי לבחור',
        'words': 'טקסט', '👥 The shot': '👥 השוט',
        'Add face acting': 'הוסף משחק פנים', 'A video of your face saying the part: its expression and lips go onto the person, its sound is the part': 'וידאו של הפנים שלך אומרות את הקטע: ההבעה והשפתיים עוברות לדמות, והסאונד שלו הוא הקטע',
        'Face acting': 'משחק פנים', 'Start the cut where the face rests (mouth closed): the acting is copied from that moment on': 'התחל את החיתוך ברגע שהפנים במנוחה (פה סגור): המשחק מועתק ביחס לרגע הזה', 'Camera recording: look at it and say the part': 'הקלטת מצלמה: הסתכל עליה ואמור את הקטע',
    };
    const t = (s, ...a) => { let o = he() && HE[s] ? HE[s] : s; a.forEach((v, i) => { o = o.split('{' + i + '}').join(v); }); return o; };
    const h = (tag, attrs, ...kids) => {
        const e = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs || {})) {
            if (v == null || v === false) continue;
            if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
            else if (k === 'class') e.className = v;
            else if (k === 'value') e.value = v;
            else e.setAttribute(k, v === true ? '' : v);
        }
        for (const c of kids.flat()) if (c != null && c !== false) e.append(c);
        return e;
    };
    async function api(path, body, method) {
        const opts = body instanceof FormData ? {method: 'POST', body}
            : body !== undefined ? {method: method || 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
        const r = await fetch('./dialogue/api/' + path, opts);
        let d = {};
        try { d = await r.json(); } catch (e) { /* empty */ }
        if (!r.ok || d.error) throw new Error(d.error || d.detail || ('HTTP ' + r.status));
        return d;
    }
    const q = (o) => Object.entries(o).map(([k, v]) => k + '=' + encodeURIComponent(v == null ? '' : v)).join('&');
    function toast(text, kind) {
        const n = h('div', {class: 'dlg-toast' + (kind ? ' ' + kind : '')}, text);
        document.body.append(n);
        setTimeout(() => n.remove(), kind === 'error' ? 7000 : 3000);
    }

    const D = {projects: [], project: '', data: null, have: null, sel: null, preview: null, timer: null, rec: null};
    const LS = 'dlg-project';

    // ------------------------------------------------------------------ loading

    async function refresh(keepSel) {
        try { D.projects = (await api('projects')).projects; } catch (e) { D.projects = []; }
        if (!D.project) { try { D.project = localStorage.getItem(LS) || ''; } catch (e) { /* private */ } }
        if (!D.projects.includes(D.project)) D.project = D.projects[0] || '';
        if (!D.have) { try { D.have = await api('available'); } catch (e) { D.have = {}; } }
        D.data = null;
        if (D.project) {
            try { D.data = await api('project?' + q({name: D.project})); } catch (e) { toast(e.message, 'error'); }
            try { localStorage.setItem(LS, D.project); } catch (e) { /* private */ }
        }
        if (D.data && !(keepSel && D.data.lines.some((l) => l.id === D.sel))) D.sel = D.data.lines.length ? D.data.lines[0].id : null;
        if (D.data) {
            // a Generate all that still runs (the page was opened again): its frog comes back
            try {
                const st = await api('status?' + q({project: D.project}));
                if (['waiting', 'joining'].includes(st.scene && st.scene.state)) {
                    D.joining = true; D.view = 'scene'; D.sceneState = st.scene.state;
                    if (!D.all) D.all = {ids: D.data.lines.map((l) => l.id), started: Date.now()};
                }
            } catch (e) { /* not now */ }
        }
        render();
        poll();
    }
    async function reload() {
        if (!D.project) return;
        try { D.data = await api('project?' + q({name: D.project})); } catch (e) { return; }
        render();
        poll();
    }
    function busy() { return D.data && (D.joining || D.data.lines.some((l) => ['queued', 'running'].includes(l.job && l.job.state))); }
    function poll() {
        clearTimeout(D.timer);
        if (!busy()) return;
        D.timer = setTimeout(async () => {
            try {
                const st = await api('status?' + q({project: D.project}));
                const s = st.jobs;
                if (D.joining && st.scene) {
                    if (st.scene.state === 'joining' && !D.joinNote) { D.joinNote = true; toast(t('Joining the rows into one scene…')); }
                    D.sceneState = st.scene.state;
                    if (st.scene.state === 'done') { D.joining = false; D.joinNote = false; D.all = null; D.view = 'scene'; D.preview = null; toast(t('The scene is ready'), 'ok'); await reload(); return; }
                    if (st.scene.state === 'error') { D.joining = false; D.joinNote = false; D.all = null; toast(st.scene.error, 'error'); }
                    if (!st.scene.state) { D.joining = false; D.all = null; }
                }
                let finished = false;
                for (const l of D.data.lines) {
                    const now = s[l.id];
                    if (!now) continue;
                    if (['queued', 'running'].includes(l.job.state) && ['done', 'error', 'idle'].includes(now.state)) {
                        finished = true;
                        // a shot made: its take is shown (the shot's player stops)
                        if (now.state === 'done' && l.multi && l.id === D.sel && D.view === 'shot' && !D.all) { stopShot(); D.view = 'row'; }
                    }
                    l.job = now;
                }
                if (finished) { await reload(); return; }
                paintJobs();
            } catch (e) { /* next time */ }
            poll();
        }, 1500);
    }
    async function update(line, fields) {
        Object.assign(line, fields);
        try { await api('line/update', {project: D.project, id: line.id, fields}); } catch (e) { toast(e.message, 'error'); }
    }
    // what is typed but not yet saved (a text box saves on leaving it) goes in before a row is made
    async function flush() {
        for (const box of app().querySelectorAll('#dlg_app textarea[data-keep^="text-"]')) {
            const line = D.data.lines.find((l) => 'text-' + l.id === box.dataset.keep);
            if (line && (line.text || '') !== box.value) await update(line, {text: box.value});
        }
        for (const box of app().querySelectorAll('#dlg_app textarea[data-keep^="ptext-"]')) {
            for (const line of D.data.lines) {
                const p = (line.parts || []).find((x) => 'ptext-' + x.id === box.dataset.keep);
                if (p && (p.text || '') !== box.value) { p.text = box.value; await saveParts(line); }
            }
        }
    }
    async function sendFile(line, field, {file, url, character, name}) {
        const f = new FormData();
        f.append('project', D.project); f.append('id', line.id); f.append('field', field);
        if (file) f.append('file', file, name || file.name || 'file');
        if (url) f.append('url', url);
        if (character) f.append('character', character);
        if (name) f.append('name', name);
        try { const d = await api('line/file', f); if (d.part) D.part = d.part.id; await reload(); } catch (e) { toast(e.message, 'error'); }
    }

    // ------------------------------------------------------------------ drawing

    function render() {
        const root = app().querySelector('#dlg_app');
        if (!root) return;
        root.dir = he() ? 'rtl' : 'ltr';
        const focus = document.activeElement && root.contains(document.activeElement) ? document.activeElement.dataset.keep : null;
        root.replaceChildren(top(), D.data ? h('div', {class: 'dlg-body'}, rowsPane(), previewPane())
            : h('div', {class: 'dlg-empty'}, t('No dialogue yet: make the first one.')));
        if (focus) { const el = root.querySelector(`[data-keep="${focus}"]`); if (el) { el.focus(); if (el.setSelectionRange && el.value) el.setSelectionRange(el.value.length, el.value.length); } }
    }

    function top() {
        const sel = h('select', {class: 'dlg-input', onchange: (e) => { D.project = e.target.value; refresh(); }},
            ...D.projects.map((p) => h('option', {value: p, selected: p === D.project}, p)));
        const missing = D.have ? [['facefusion', 'FaceFusion'], ['voices', 'Chatterbox'], ['liveportrait', 'LivePortrait']].filter(([k]) => !D.have[k]).map(([, n]) => n) : [];
        return h('div', {class: 'dlg-top'}, h('b', {}, '🎙 ' + t('Dialogue')),
            D.projects.length ? h('label', {class: 'dlg-proj'}, t('Dialogue project'), sel) : null,
            h('button', {type: 'button', class: 'dlg-btn primary', onclick: newProject}, t('+ New dialogue')),
            D.project ? h('button', {type: 'button', class: 'dlg-btn small', onclick: async () => {
                const name = prompt(t('Rename'), D.project);
                if (!name || name === D.project) return;
                try { D.project = (await api('project/rename', {project: D.project, name})).project; refresh(); } catch (e) { toast(e.message, 'error'); }
            }}, '✎ ' + t('Rename')) : null,
            D.project ? h('button', {type: 'button', class: 'dlg-btn small danger', onclick: async () => {
                if (!confirm(t('Delete the dialogue "{0}"? It moves to the _trash folder (nothing is erased).', D.project))) return;
                try { await api('project/trash', {project: D.project}); D.project = ''; refresh(); } catch (e) { toast(e.message, 'error'); }
            }}, '🗑 ' + t('Delete')) : null,
            missing.length ? h('span', {class: 'dlg-warn'}, t('Not installed: ') + missing.join(', ')) : null);
    }

    async function newProject() {
        const name = prompt(t('Name of the dialogue'), '');
        if (!name) return;
        try { D.project = (await api('project', {name})).project; refresh(); } catch (e) { toast(e.message, 'error'); }
    }

    function rowsPane() {
        const list = h('div', {class: 'dlg-rows'}, ...D.data.lines.map(row));
        const all = h('button', {type: 'button', class: 'dlg-btn big go', onclick: async () => {
            if (busy()) { await api('cancel', {project: D.project}); D.joining = false; D.all = null; reload(); return; }
            try {
                await flush();
                const ids = D.data.lines.map((l) => l.id);
                await api('make', {project: D.project, ids, join: true});
                D.joining = true; D.all = {ids, started: Date.now()}; D.view = 'scene'; D.preview = null; D.sceneState = 'waiting';
                await reload();
            } catch (e) { toast(e.message, 'error'); }
        }}, busy() ? t('Stop all') : t('Generate all'));
        return h('div', {class: 'dlg-left'}, list,
            h('button', {type: 'button', class: 'dlg-add', onclick: async () => {
                const last = D.data.lines[D.data.lines.length - 1];
                try { const d = await api('line/add', {project: D.project, after: last && last.id}); D.sel = d.line.id; await reload(); } catch (e) { toast(e.message, 'error'); }
            }}, t('+ Add a row')), h('div', {class: 'dlg-allrow'}, all));
    }

    function row(line) {
        const card = h('div', {class: 'dlg-row' + (line.id === D.sel ? ' on' : ''), 'data-id': line.id,
            onclick: (e) => { if (D.sel !== line.id && !e.target.closest('button, input, textarea, select, video, audio, .dlg-wave')) { D.sel = line.id; D.preview = null; D.view = line.multi && line.shot && !line.takes.length ? 'shot' : 'row'; render(); } }});
        // reorder by dragging the number
        const num = h('div', {class: 'dlg-num', draggable: 'true', title: t('Drag to reorder'),
            ondragstart: (e) => { e.dataTransfer.setData('application/x-dlg-row', line.id); }}, String(line.number));
        card.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('application/x-dlg-row')) { e.preventDefault(); card.classList.add('drop'); } });
        card.addEventListener('dragleave', () => card.classList.remove('drop'));
        card.addEventListener('drop', async (e) => {
            const from = e.dataTransfer.getData('application/x-dlg-row');
            card.classList.remove('drop');
            if (!from || from === line.id) return;
            e.preventDefault();
            const order = D.data.lines.map((l) => l.id).filter((i) => i !== from);
            order.splice(order.indexOf(line.id), 0, from);
            try { await api('line/reorder', {project: D.project, order}); reload(); } catch (err) { toast(err.message, 'error'); }
        });
        card.append(num, faceBox(line), h('div', {class: 'dlg-mid'}, line.multi ? multiBody(line) : [modeTabs(line), modeBody(line)], multiToggle(line)), side(line));
        return card;
    }

    // a box that takes a file: dropped from a folder, from the Recent strip or a result, a character, or a click
    function dropBox(line, field, accept, label, content) {
        const input = h('input', {type: 'file', accept, style: 'display:none', onchange: (e) => { if (e.target.files[0]) sendFile(line, field, {file: e.target.files[0]}); }});
        const box = h('div', {class: 'dlg-drop', title: label, onclick: (e) => { if (!e.target.closest('button, video, audio, .dlg-wave')) input.click(); }}, content, input);
        box.pick = () => input.click();
        box.addEventListener('dragover', (e) => {
            const ty = e.dataTransfer.types;
            if (ty.includes('Files') || ty.includes('application/x-forge-studio-url') || ty.includes('application/x-ch-character') || ty.includes('text/uri-list')) {
                e.preventDefault(); e.stopPropagation(); box.classList.add('drop');
            }
        });
        box.addEventListener('dragleave', () => box.classList.remove('drop'));
        box.addEventListener('drop', (e) => {
            box.classList.remove('drop');
            const character = e.dataTransfer.getData('application/x-ch-character');
            const url = e.dataTransfer.getData('application/x-forge-studio-url') || (e.dataTransfer.getData('text/uri-list') || '').split('\n')[0];
            const file = e.dataTransfer.files && e.dataTransfer.files[0];
            if (!character && !url && !file) return;
            e.preventDefault(); e.stopPropagation();
            if (character && field === 'face') sendFile(line, field, {character});
            else if (file) sendFile(line, field, {file});
            else if (url) sendFile(line, field, {url});
        });
        return box;
    }

    function media(url, kind, cls) {
        if (!url) return null;
        if (kind === 'video') return h('video', {src: url, class: cls, muted: true, loop: true, preload: 'metadata', onmouseenter: (e) => e.target.play().catch(() => null), onmouseleave: (e) => e.target.pause()});
        if (kind === 'audio') return h('audio', {src: url, controls: true, class: cls});
        return h('img', {src: url, class: cls, draggable: 'false'});
    }

    function faceBox(line) {
        const content = line.multi && line.shot ? shotThumb(line) : line.face_url ? media(line.face_url, line.face_kind, 'dlg-face-media') : h('span', {class: 'dlg-hint'}, '🙂 ' + t('Drop a picture or a video, or click'));
        return h('div', {class: 'dlg-face'}, dropBox(line, 'face', 'image/*,video/*', t('Face'), content),
            h('button', {type: 'button', class: 'dlg-link', onclick: (e) => characterPicker(e.currentTarget, line)}, '🎭 ' + t('My characters')),
            line.face_kind === 'video' ? cutFields(line, 'face') : null);
    }

    // 🎤 the recording as a waveform. ▶ plays the part that is kept; the green circle is where it starts and the blue
    // one where it ends (both dragged); the white line is where it plays (a click on the wave moves it). Time runs
    // left to right in both languages, like every media timeline. The sound is held outside the page's elements, so
    // a redraw of the row does not stop it.
    const BUFS = {};
    function bufferOf(url) {
        if (!BUFS[url]) BUFS[url] = (async () => new OfflineAudioContext(1, 2, 44100).decodeAudioData(await (await fetch(url)).arrayBuffer()))();
        return BUFS[url];
    }
    const PEAKS = {};
    const PLAY = {audio: null, key: null, out: 0, raf: 0};
    function peaksOf(url) {
        if (!PEAKS[url]) {
            PEAKS[url] = (async () => {
                const buf = await bufferOf(url);
                const N = 700, out = new Float32Array(N);
                const chans = Array.from({length: buf.numberOfChannels}, (_, c) => buf.getChannelData(c));
                const step = Math.max(1, Math.floor(buf.length / N)), stride = Math.max(1, Math.floor(step / 64));
                let top = 0;
                for (let i = 0; i < N; i++) {
                    let m = 0;
                    for (let j = i * step; j < Math.min(buf.length, (i + 1) * step); j += stride) for (const ch of chans) { const v = Math.abs(ch[j]); if (v > m) m = v; }
                    out[i] = m; if (m > top) top = m;
                }
                if (top > 0) for (let i = 0; i < N; i++) out[i] /= top;
                return out;
            })();
        }
        return PEAKS[url];
    }
    function playKey(line, field) { return line.id + ':' + field; }
    function stopPlay() {
        if (PLAY.audio) PLAY.audio.pause();
        cancelAnimationFrame(PLAY.raf);
        PLAY.audio = null; PLAY.key = null;
        paintPlay();
    }
    // the ▶ buttons and white lines on the page follow the sound (found again after every redraw)
    function paintPlay() {
        for (const w of app().querySelectorAll('#dlg_app .dlg-wave')) {
            const mine = PLAY.key === w.dataset.key && PLAY.audio;
            const btn = w.querySelector('.dlg-play');
            const playing = !!(mine && !PLAY.audio.paused);
            if (btn.dataset.on !== String(playing)) { btn.dataset.on = String(playing); btn.textContent = playing ? '❚❚' : '▶'; btn.title = playing ? t('Pause') : t('Play the part that is kept'); }
            const head = w.querySelector('.dlg-wave-head');
            const total = +w.dataset.total;
            const at = mine ? PLAY.audio.currentTime : +(w.dataset.head || w.dataset.in || 0);
            head.style.left = (100 * at / total).toFixed(3) + '%';
            const clock = w.querySelector('.dlg-wave-at');
            if (clock) clock.textContent = at.toFixed(2);
        }
    }
    function tick() {
        if (!PLAY.audio) return;
        if (PLAY.audio.currentTime >= PLAY.out - 0.01 || PLAY.audio.ended) {
            const w = app().querySelector(`#dlg_app .dlg-wave[data-key="${PLAY.key}"]`);
            PLAY.audio.pause();
            PLAY.audio.currentTime = w ? +w.dataset.in : 0;
            if (w) w.dataset.head = w.dataset.in;
            paintPlay();
            return;
        }
        paintPlay();
        PLAY.raf = requestAnimationFrame(tick);
    }
    function waveCut(line, field, box) {
        const url = line[field + '_url'];
        const total = +line[field + '_seconds'] || 0;
        const key = playKey(line, field);
        const wrap = h('div', {class: 'dlg-wave', dir: 'ltr', 'data-key': key});
        if (!total) { wrap.append(h('span', {class: 'dlg-hint'}, t('Reading the sound…'))); return wrap; }
        let a = Math.max(0, Math.min(total, +line[field + '_in'] || 0));
        let b = line[field + '_out'] == null ? total : Math.max(a + 0.1, Math.min(total, +line[field + '_out']));
        wrap.dataset.total = String(total); wrap.dataset.in = String(a);
        const pct = (v) => (100 * v / total).toFixed(3) + '%';
        const canvas = h('canvas', {class: 'dlg-wave-canvas'});
        const shadeL = h('div', {class: 'dlg-wave-shade', style: 'left:0'});
        const shadeR = h('div', {class: 'dlg-wave-shade', style: 'right:0'});
        const head = h('div', {class: 'dlg-wave-head'});
        const wave = h('div', {class: 'dlg-wave-box', title: t('Play the part that is kept')}, canvas, shadeL, shadeR, head);
        const sel = h('div', {class: 'dlg-rail-sel'});
        const knobA = h('span', {class: 'dlg-knob in', title: t('Start')});
        const knobB = h('span', {class: 'dlg-knob out', title: t('End')});
        const rail = h('div', {class: 'dlg-rail', title: t('Drag the green circle to where it starts and the blue one to where it ends')}, h('div', {class: 'dlg-rail-line'}), sel, knobA, knobB);
        const kept = h('span', {class: 'dlg-wave-kept'});
        const times = h('div', {class: 'dlg-wave-times'},
            h('span', {class: 'dlg-wave-a'}), h('span', {}, '▸ ', h('b', {class: 'dlg-wave-at'}, a.toFixed(2)), ' ' + t('s')), kept, h('span', {class: 'dlg-wave-b'}),
            h('button', {type: 'button', class: 'dlg-link', onclick: () => box.pick()}, t('📂 Another file')));
        let peaks = null;
        const draw = () => {
            const r = canvas.getBoundingClientRect();
            if (!r.width) return;
            const dpr = window.devicePixelRatio || 1;
            canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
            const g = canvas.getContext('2d');
            g.clearRect(0, 0, canvas.width, canvas.height);
            if (!peaks) return;
            const n = peaks.length, bw = canvas.width / n, mid = canvas.height / 2;
            for (let i = 0; i < n; i++) {
                const tm = (i + 0.5) / n * total;
                g.fillStyle = tm >= a && tm <= b ? '#22b8e6' : '#3a4654';
                const hgt = Math.max(1, peaks[i] * (canvas.height * 0.92));
                g.fillRect(i * bw, mid - hgt / 2, Math.max(1, bw - 0.6), hgt);
            }
        };
        const layout = () => {
            shadeL.style.width = pct(a); shadeR.style.width = pct(total - b);
            sel.style.left = pct(a); sel.style.width = pct(b - a);
            knobA.style.left = pct(a); knobB.style.left = pct(b);
            times.querySelector('.dlg-wave-a').textContent = t('Start') + ' ' + a.toFixed(2);
            times.querySelector('.dlg-wave-b').textContent = t('End') + ' ' + b.toFixed(2);
            kept.textContent = t('{0} s kept', (b - a).toFixed(2));
            wrap.dataset.in = String(a);
            if (!(PLAY.key === key && PLAY.audio) && (!wrap.dataset.head || +wrap.dataset.head < a || +wrap.dataset.head > b)) wrap.dataset.head = String(a);
            if (PLAY.key === key) PLAY.out = b;
            for (const [k, v] of [[field + '_in', a], [field + '_out', b]]) {
                const inp = app().querySelector(`#dlg_app input[data-cut="${k}-${line.id}"]`);
                if (inp && document.activeElement !== inp) inp.value = v.toFixed(2);
            }
            draw();
            paintPlay();
        };
        const play = h('button', {type: 'button', class: 'dlg-play', 'data-on': 'false', title: t('Play the part that is kept'), onclick: () => {
            if (PLAY.key === key && PLAY.audio) {
                if (PLAY.audio.paused) { PLAY.audio.play().catch(() => null); PLAY.raf = requestAnimationFrame(tick); } else { PLAY.audio.pause(); }
                paintPlay();
                return;
            }
            stopPlay();
            const au = new Audio(url);
            const from = +wrap.dataset.head >= a && +wrap.dataset.head < b - 0.05 ? +wrap.dataset.head : a;
            au.addEventListener('loadedmetadata', () => { au.currentTime = from; }, {once: true});
            Object.assign(PLAY, {audio: au, key, out: b});
            au.play().then(() => { PLAY.raf = requestAnimationFrame(tick); paintPlay(); }).catch((e) => { toast(e.message, 'error'); stopPlay(); });
        }}, '▶');
        // a click on the wave puts the white line there (and plays on from there when it plays)
        wave.addEventListener('pointerdown', (e) => {
            const r = wave.getBoundingClientRect();
            const at = Math.max(0, Math.min(total, (e.clientX - r.left) / r.width * total));
            wrap.dataset.head = String(at);
            if (PLAY.key === key && PLAY.audio) { PLAY.audio.currentTime = at; if (at < a || at >= b) PLAY.audio.pause(); }
            paintPlay();
        });
        const dragKnob = (knob, which) => knob.addEventListener('pointerdown', (e) => {
            e.preventDefault(); e.stopPropagation();
            knob.setPointerCapture(e.pointerId);
            knob.classList.add('on');
            const r = rail.getBoundingClientRect();
            const move = (ev) => {
                const at = Math.round(Math.max(0, Math.min(total, (ev.clientX - r.left) / r.width * total)) * 20) / 20;
                if (which === 'a') a = Math.min(at, b - 0.1); else b = Math.max(at, a + 0.1);
                if (which === 'a') wrap.dataset.head = String(a);
                if (PLAY.key === key && PLAY.audio && which === 'a') PLAY.audio.currentTime = a;
                layout();
            };
            const up = async () => {
                knob.removeEventListener('pointermove', move); knob.removeEventListener('pointerup', up); knob.removeEventListener('pointercancel', up);
                knob.classList.remove('on');
                await update(line, {[field + '_in']: a > 0.001 ? a : null, [field + '_out']: b < total - 0.001 ? b : null});
                render();
            };
            knob.addEventListener('pointermove', move); knob.addEventListener('pointerup', up); knob.addEventListener('pointercancel', up);
        });
        dragKnob(knobA, 'a'); dragKnob(knobB, 'b');
        wrap.append(play, h('div', {class: 'dlg-wave-main'}, wave, rail, times));
        requestAnimationFrame(layout);
        peaksOf(url).then((p) => { peaks = p; draw(); }).catch(() => { wave.classList.add('nowave'); });
        new ResizeObserver(() => draw()).observe(canvas);
        return wrap;
    }

    // ✂ from–to of a video or a recording (empty = from the start / to the end)
    function cutFields(line, field) {
        const total = line[field + '_seconds'];
        if (!total) return null;
        const num = (key, ph) => h('input', {type: 'number', class: 'dlg-input dlg-num-in', min: '0', max: String(total), step: '0.1', placeholder: ph, 'data-cut': key + '-' + line.id,
            value: line[key] == null ? '' : String(line[key]),
            onchange: async (e) => { const v = e.target.value === '' ? null : Math.max(0, Math.min(total, +e.target.value)); await update(line, {[key]: v}); render(); }});
        return h('div', {class: 'dlg-cut'}, h('span', {}, t('✂ Cut')), t('from'), num(field + '_in', '0'), t('to'), num(field + '_out', String(total)),
            h('span', {class: 'dlg-hint'}, t('of {0} s', total)));
    }

    // where the words fall inside the face's video: the video's length, and the words as a block that is dragged
    function timing(line) {
        const faceLen = line.face_kind === 'video' && line.face_seconds ? (line.face_out == null ? line.face_seconds : line.face_out) - (line.face_in || 0) : 0;
        let said = 0, guess = false;
        if (line.mode === 'audio' && line.audio_seconds) said = (line.audio_out == null ? line.audio_seconds : line.audio_out) - (line.audio_in || 0);
        if (line.mode === 'text') { said = Math.max(1, (line.text || '').trim().length / 14); guess = true; }
        const start = +line.speech_start || 0;
        const total = Math.max(faceLen, start + said + 0.25, 1);
        const pct = (v) => (100 * v / total).toFixed(2) + '%';
        const startBox = h('input', {type: 'number', class: 'dlg-input dlg-num-in', min: '0', step: '0.1', value: String(start),
            onchange: async (e) => { await update(line, {speech_start: Math.max(0, +e.target.value || 0)}); render(); }});
        const block = h('div', {class: 'dlg-words', style: `inset-inline-start:${pct(start)};width:${pct(said || 0.5)}`, title: t('Drag the words to where they are said in the video')},
            (guess ? '~' : '') + t('The words'));
        const track = h('div', {class: 'dlg-track'}, faceLen ? h('div', {class: 'dlg-vid', style: `width:${pct(faceLen)}`}, t('The video')) : null, block);
        block.addEventListener('pointerdown', (e) => {
            e.preventDefault();
            const r = track.getBoundingClientRect(), x0 = e.clientX, s0 = start;
            const rtl = getComputedStyle(track).direction === 'rtl';
            let now = s0;
            const move = (ev) => {
                const dx = (rtl ? x0 - ev.clientX : ev.clientX - x0) / r.width * total;
                now = Math.max(0, Math.round((s0 + dx) * 10) / 10);
                block.style.insetInlineStart = pct(now);
                startBox.value = String(now);
            };
            const up = async () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); await update(line, {speech_start: now}); render(); };
            window.addEventListener('pointermove', move);
            window.addEventListener('pointerup', up);
        });
        return h('div', {class: 'dlg-timing'}, h('div', {class: 'dlg-line'}, h('span', {}, '🕑 ' + t('Speech starts at')), startBox, h('span', {class: 'dlg-hint'},
            t('s') + (faceLen ? ' · ' + t('of {0} s', faceLen.toFixed(1)) : '') + (guess ? ' · ' + t('about') + ' ' + said.toFixed(1) + ' ' + t('s') : ''))), track);
    }

    // ------------------------------------------------------------------ 👥 multi-dialogue
    // One shot, several people. "👥 Multi-dialogue" finds the people of the shot (each gets a colour: yellow, red,
    // green...). Every part of speech (a recording or words) lies on the shot's timeline in the colour of the person
    // who says it: pick a person, then click the parts they say. ▶ plays the parts with the shot itself (in the
    // preview, the faces framed in their colours), so it is seen before anything is made that every part falls
    // where its mouth should move. Generate makes each person's lips on their own face only.
    const PART_KEYS = ['id', 'person', 'kind', 'file', 'in', 'out', 'start', 'text', 'voice', 'language', 'emotion', 'voiced', 'seconds', 'region'];
    const newId = () => Math.random().toString(16).slice(2, 10);
    const personOf = (line, id) => ((line.shot && line.shot.people) || []).find((p) => p.id === id);
    const colorOf = (line, id) => (personOf(line, id) || {}).color || '#64748b';
    const numberOf = (id) => String(id || '').replace(/^p/, '');
    function partLen(p) {
        if (p.kind === 'text' && !(p.url && p.voiced === voiceKey(p))) return Math.max(1, (p.text || '').trim().length / 14);
        const all = +p.seconds || 0;
        return Math.max(0.1, (p.out == null ? all : +p.out) - (+p.in || 0));
    }
    // a words part with no voice chosen speaks as the shot's person looks: a woman's voice, a man's (as jobs.default_voice)
    function defaultVoice(line, p, voices) {
        const want = {F: 'woman', M: 'man'}[(personOf(line, p.person) || {}).sex];
        return voices.find((v) => want && new RegExp('\\b' + want + '\\b', 'i').test(v)) || voices[0];
    }
    function voiceKey(p) { return [p.text, p.voice, p.language, p.emotion].map((v) => (v == null ? '' : String(v))).join('|'); }
    function shotLen(line) {
        if (line.face_kind !== 'video' || !line.face_seconds) return 0;
        return (line.face_out == null ? line.face_seconds : line.face_out) - (line.face_in || 0);
    }
    function laneTotal(line) {
        const ends = (line.parts || []).map((p) => (+p.start || 0) + partLen(p));
        return Math.max(shotLen(line), Math.max(0, ...ends) + 0.5, 2);
    }
    // a person's face box at `t` seconds of the ORIGINAL video (as faces.box_at)
    function boxAt(person, t, rate) {
        const B = person.boxes || [];
        const known = [];
        B.forEach((b, i) => { if (b) known.push(i); });
        if (!known.length) return null;
        const x = t * rate;
        if (x <= known[0]) return B[known[0]];
        if (x >= known[known.length - 1]) return B[known[known.length - 1]];
        const i = Math.floor(x), a = B[i], b = B[Math.min(i + 1, B.length - 1)];
        if (!a || !b) return a || b;
        const u = x - i;
        return a.map((v, k) => (1 - u) * v + u * b[k]);
    }
    async function saveParts(line) {
        const parts = (line.parts || []).map((p) => Object.fromEntries(PART_KEYS.filter((k) => k in p).map((k) => [k, p[k]])));
        await update(line, {parts});
    }
    const partAt = (line, at) => (line.parts || []).find((p) => at > p.start + 0.02 && at < p.start + partLen(p) - 0.02);

    function multiToggle(line) {
        if (!line.face_url) return null;
        const finding = D.finding === line.id;
        return h('button', {type: 'button', class: 'dlg-multi-toggle' + (line.multi ? ' on' : ''), disabled: finding,
            title: t('One shot, several people: each says their own parts'), onclick: async () => {
                if (line.multi) { await update(line, {multi: false}); stopShot(); reload(); return; }
                if (line.shot) { await update(line, {multi: true}); D.view = 'shot'; D.sel = line.id; reload(); return; }
                await findPeople(line);
            }}, finding ? '⏳ ' + t('Finding the faces…') : '👥 ' + t('Multi-dialogue') + (line.multi ? ' ✓' : ''));
    }
    async function findPeople(line) {
        D.finding = line.id; render();
        try {
            const d = await api('faces', {project: D.project, id: line.id});
            toast(t('{0} people found', d.people), 'ok');
            D.sel = line.id; D.view = 'shot'; D.preview = null;
        } catch (e) { toast(e.message, 'error'); }
        D.finding = null;
        await reload();
    }

    // the row's face box in multi mode: the frame where the people are seen, each framed in their colour
    function shotThumb(line) {
        const S = line.shot;
        const wrap = h('div', {class: 'dlg-shot-thumb', style: `aspect-ratio:${S.w}/${S.h}`}, h('img', {src: S.frame_url, draggable: 'false'}));
        for (const p of S.people) {
            const b = boxAt(p, S.frame_t, S.rate);
            if (!b) continue;
            wrap.append(h('span', {class: 'dlg-shot-box', style: `--c:${p.color};left:${100 * b[0] / S.w}%;top:${100 * b[1] / S.h}%;width:${100 * b[2] / S.w}%;height:${100 * b[3] / S.h}%`}));
        }
        return wrap;
    }

    function multiBody(line) {
        const S = line.shot;
        if (!S) return h('div', {class: 'dlg-hint'}, t('Finding the faces…'));
        const sel = (line.parts || []).find((p) => p.id === D.part);
        const chips = h('div', {class: 'dlg-people'},
            ...S.people.map((p) => h('button', {type: 'button', class: 'dlg-person' + (D.brush === p.id ? ' on' : ''), style: `--c:${p.color}`,
                title: t('Person {0}: pick, then click the parts they say', numberOf(p.id)),
                onclick: async () => {
                    D.brush = D.brush === p.id ? null : p.id;
                    if (sel && D.brush && sel.person !== D.brush) { sel.person = D.brush; await saveParts(line); }
                    render();
                }}, h('img', {src: p.thumb_url, draggable: 'false'}), h('b', {}, numberOf(p.id)))),
            h('span', {class: 'dlg-hint'}, t('Pick a person, then click the parts they say')),
            h('button', {type: 'button', class: 'dlg-link', onclick: () => findPeople(line)}, '↻ ' + t('Find the faces again')),
            h('label', {class: 'dlg-keep', title: t('The sound the shot came with, quieter, under the words')},
                h('input', {type: 'checkbox', checked: line.keep_sound !== false, onchange: (e) => update(line, {keep_sound: e.target.checked})}), '🔈 ' + t('The shot\'s own sound')));
        const add = dropBox(line, 'part', 'audio/*,video/*', t('Add a recording'), h('span', {}, '📂 ' + t('Add a recording')));
        add.classList.add('dlg-addpart');
        const act = dropBox(line, 'part_acting', 'video/*', t('A video of your face saying the part: its expression and lips go onto the person, its sound is the part'), h('span', {}, '🎭 ' + t('Add face acting')));
        act.classList.add('dlg-addpart');
        const cam = recordButton(line, 'part_acting', true);
        cam.title = t('Camera recording: look at it and say the part');
        const tools = h('div', {class: 'dlg-line dlg-parttools'}, add, recordButton(line, 'part', false), act, cam,
            h('button', {type: 'button', class: 'dlg-btn small', onclick: async () => {
                const people = S.people.map((p) => p.id);
                const last = (line.parts || []).slice().sort((a, b) => a.start - b.start).pop();
                const person = D.brush || (last ? people[(people.indexOf(last.person) + 1) % people.length] : people[0]);
                const p = {id: newId(), person, kind: 'text', file: null, in: null, out: null, start: Math.round(((last ? last.start + partLen(last) + 0.2 : 0)) * 100) / 100,
                    text: '', voice: '', language: 'Hebrew', emotion: 0.5, voiced: null, seconds: null};
                line.parts = (line.parts || []).concat([p]);
                D.part = p.id;
                await saveParts(line); render();
                const box = app().querySelector(`#dlg_app [data-keep="ptext-${p.id}"]`);
                if (box) box.focus();
            }}, '📝 ' + t('Add words')),
            h('button', {type: 'button', class: 'dlg-btn small', title: t('Cut the part at the white line into two (a long recording becomes the turns of the dialogue)'), onclick: async () => {
                const at = Math.round((SHOT.id === line.id ? SHOT.at : 0) * 100) / 100;
                const p = (sel && at > sel.start && at < sel.start + partLen(sel)) ? sel : partAt(line, at);
                if (!p || p.kind === 'text') { toast(t('Put the white line inside a recording first'), 'error'); return; }
                const cutAt = (+p.in || 0) + (at - p.start);
                const people = S.people.map((x) => x.id);
                const q = Object.assign({}, p, {id: newId(), in: cutAt, start: at, person: people[(people.indexOf(p.person) + 1) % people.length]});
                p.out = cutAt;
                line.parts.splice(line.parts.indexOf(p) + 1, 0, q);
                D.part = q.id;
                await saveParts(line); reload();
            }}, '✂ ' + t('Split at the line')),
            sel ? h('button', {type: 'button', class: 'dlg-btn small danger', onclick: async () => {
                line.parts = line.parts.filter((p) => p !== sel); D.part = null; await saveParts(line); reload();
            }}, '🗑 ' + t('Remove the part')) : null);
        return h('div', {class: 'dlg-body-text dlg-multi'}, chips, shotLane(line), tools, sel ? partBox(line, sel) : h('div', {class: 'dlg-hint'}, t('Click a part to set its words, its cut and where it starts')));
    }

    // the selected part: who says it, its words (and voice) or its cut, and where it starts
    function partBox(line, p) {
        const n = (line.parts || []).indexOf(p) + 1;
        const num = (key, val, cls, max) => h('input', {type: 'number', class: 'dlg-input dlg-num-in', min: '0', step: '0.05', max: max == null ? null : String(max), value: val == null ? '' : (+val).toFixed(2),
            onchange: async (e) => { const v = e.target.value === '' ? null : Math.max(0, +e.target.value); p[key] = key === 'start' ? (v || 0) : v; await saveParts(line); render(); }});
        const who = h('span', {class: 'dlg-partwho'}, ...line.shot.people.map((x) => h('button', {type: 'button', class: 'dlg-dot' + (p.person === x.id ? ' on' : ''), style: `--c:${x.color}`, title: t('Person {0}', numberOf(x.id)),
            onclick: async () => { p.person = x.id; await saveParts(line); render(); }}, numberOf(x.id))));
        const rows = [h('div', {class: 'dlg-line'}, h('b', {}, t('Part {0}', n)), t('said by'), who,
            h('span', {}, '🕑 ' + t('Starts at')), num('start', p.start), h('span', {class: 'dlg-hint'}, t('s')))];
        if (p.kind === 'text') {
            const text = h('textarea', {class: 'dlg-input dlg-text', rows: 2, dir: 'auto', 'data-keep': 'ptext-' + p.id, placeholder: t('What this person says (any language)'),
                onchange: async (e) => { p.text = e.target.value; await saveParts(line); render(); }});
            text.value = p.text || '';
            const voices = ((D.have && D.have.voice_choices) || []).filter((v) => !D.have || v !== D.have.clone);
            const voice = h('select', {class: 'dlg-input', onchange: async (e) => { p.voice = e.target.value; await saveParts(line); render(); }},
                ...voices.map((v) => h('option', {value: v, selected: v === (voices.includes(p.voice) ? p.voice : defaultVoice(line, p, voices))}, v)));
            const langs = (D.have && D.have.languages) || ['Hebrew', 'English'];
            const lang = h('select', {class: 'dlg-input', onchange: async (e) => { p.language = e.target.value; await saveParts(line); render(); }},
                ...langs.map((v) => h('option', {value: v, selected: v === (p.language || 'Hebrew')}, v)));
            const voiced = p.url && p.voiced === voiceKey(p);
            const making = D.voicing === p.id;
            rows.push(text, h('div', {class: 'dlg-line'}, h('label', {}, t('Voice'), voice), h('label', {}, t('Language'), lang),
                h('button', {type: 'button', class: 'dlg-btn small' + (voiced ? '' : ' primary'), disabled: making, onclick: async () => {
                    await flush();
                    D.voicing = p.id; render();
                    try { await api('part/voice', {project: D.project, id: line.id, part: p.id}); } catch (e) { toast(e.message, 'error'); }
                    D.voicing = null; reload();
                }}, making ? '⏳ ' + t('Making the voice…') : voiced ? '↻ ' + t('Make the voice again') : '🗣 ' + t('Make the voice')),
                h('span', {class: 'dlg-hint'}, voiced ? t('{0} s', partLen(p).toFixed(2)) : t('No voice yet: it is made now, or on Generate'))));
        } else if (p.seconds) {
            if (p.kind === 'acting') {
                const region = h('select', {class: 'dlg-input', onchange: async (e) => { p.region = e.target.value; await saveParts(line); }},
                    ...[['exp', 'Expression'], ['lip', 'Lips only'], ['all', 'Expression and head']].map(([v, l]) => h('option', {value: v, selected: v === (p.region || 'exp')}, t(l))));
                rows.push(h('div', {class: 'dlg-line dlg-actline'}, p.url ? h('div', {class: 'dlg-part-actbox'}, h('video', {src: p.url, class: 'dlg-part-act', muted: true, loop: true, preload: 'metadata',
                    onmouseenter: (e) => e.target.play().catch(() => null), onmouseleave: (e) => e.target.pause()})) : null,
                h('span', {}, '🎭 ' + t('Face acting')), h('label', {}, t('What moves'), region),
                h('span', {class: 'dlg-hint'}, t('Start the cut where the face rests (mouth closed): the acting is copied from that moment on'))));
            }
            rows.push(h('div', {class: 'dlg-cut'}, h('span', {}, t('✂ Cut')), t('from'), num('in', p.in == null ? 0 : p.in, null, p.seconds), t('to'),
                num('out', p.out == null ? p.seconds : p.out, null, p.seconds), h('span', {class: 'dlg-hint'}, t('of {0} s', (+p.seconds).toFixed(1)))));
        }
        return h('div', {class: 'dlg-partbox', style: `--c:${colorOf(line, p.person)}`}, ...rows);
    }

    // the shot's timeline: the video, the parts in their people's colours (moved by dragging, cut at their ends),
    // the white line where it plays
    function shotLane(line) {
        const total = D.laneFix && D.laneFix.id === line.id ? D.laneFix.total : laneTotal(line);
        const pct = (v) => (100 * v / total).toFixed(3) + '%';
        const vlen = shotLen(line);
        const wrap = h('div', {class: 'dlg-mwave', dir: 'ltr', 'data-shot': line.id, 'data-total': String(total)});
        const play = h('button', {type: 'button', class: 'dlg-play', 'data-on': 'false', title: t('Play the parts with the shot'), onclick: () => toggleShot(line)}, '▶');
        const vid = h('div', {class: 'dlg-mvid', style: `width:${pct(vlen || total)}`}, vlen ? '🎬 ' + t('The video') + ' ' + vlen.toFixed(1) + ' ' + t('s') : '🖼 ' + t('The picture'));
        const lane = h('div', {class: 'dlg-mlane'});
        for (const p of line.parts || []) {
            const len = partLen(p), c = colorOf(line, p.person);
            const voiced = p.kind !== 'text' || (p.url && p.voiced === voiceKey(p));
            const canvas = h('canvas', {class: 'dlg-part-wave'});
            const block = h('div', {class: 'dlg-part' + (p.id === D.part ? ' on' : '') + (voiced ? '' : ' unvoiced'), 'data-part': p.id,
                style: `--c:${c};left:${pct(p.start)};width:${pct(len)}`, title: t('Drag to move it; drag its ends to cut it; click to choose it')},
                canvas, h('span', {class: 'dlg-part-tag'}, numberOf(p.person) + (p.kind === 'acting' ? ' 🎭' : '')), p.kind === 'text' ? h('span', {class: 'dlg-part-words'}, (voiced ? '' : '~ ') + ((p.text || '').trim().slice(0, 40) || t('words'))) : null);
            lane.append(block);
            if (p.url && voiced) {
                bufferOf(p.url).then((buf) => drawPart(canvas, buf, +p.in || 0, len, c)).catch(() => null);
            }
        }
        const head = h('div', {class: 'dlg-wave-head'});
        const ruler = h('div', {class: 'dlg-ruler'});
        const step = total > 30 ? 5 : total > 12 ? 2 : 1;
        for (let s = 0; s <= total + 0.001; s += step) ruler.append(h('span', {style: `left:${pct(s)}`}, s + ''));
        const box = h('div', {class: 'dlg-mbox'}, vid, lane, head);
        const times = h('div', {class: 'dlg-wave-times'}, h('span', {}, '▸ ', h('b', {class: 'dlg-wave-at'}, (SHOT.id === line.id ? SHOT.at : 0).toFixed(2)), ' ' + t('s')),
            h('span', {class: 'dlg-hint'}, t('of {0} s', total.toFixed(1))));
        // drag a part (move / cut its ends), click it (choose it, and paint it with the picked person), click the
        // empty lane (the white line goes there)
        box.addEventListener('pointerdown', (e) => {
            const r = box.getBoundingClientRect();
            const secAt = (x) => Math.max(0, Math.min(total, (x - r.left) / r.width * total));
            const block = e.target.closest('.dlg-part');
            if (!block) { seekShot(line, secAt(e.clientX)); return; }
            e.preventDefault();
            const p = line.parts.find((x) => x.id === block.dataset.part);
            const br = block.getBoundingClientRect();
            const edge = Math.min(8, br.width / 4);
            const mode = p.kind !== 'text' && e.clientX - br.left < edge ? 'in' : p.kind !== 'text' && br.right - e.clientX < edge ? 'out' : 'move';
            const x0 = e.clientX, s0 = +p.start || 0, in0 = +p.in || 0, out0 = p.out == null ? +p.seconds : +p.out;
            let moved = false;
            D.laneFix = {id: line.id, total};
            try { box.setPointerCapture(e.pointerId); } catch (err) { /* a pen or a touch that ended already */ }
            const move = (ev) => {
                const dx = (ev.clientX - x0) / r.width * total;
                if (Math.abs(ev.clientX - x0) > 3) moved = true;
                if (!moved) return;
                const q = (v) => Math.round(v * 20) / 20;
                if (mode === 'move') p.start = Math.max(0, q(s0 + dx));
                else if (mode === 'in') { const v = Math.max(0, Math.min(out0 - 0.1, q(in0 + dx))); p.in = v > 0.001 ? v : null; p.start = Math.max(0, s0 + (v - in0)); }
                else { const v = Math.max(in0 + 0.1, Math.min(+p.seconds, q(out0 + dx))); p.out = v < +p.seconds - 0.001 ? v : null; }
                const len = partLen(p);
                block.style.left = pct(p.start); block.style.width = pct(len);
                if (mode !== 'move' && p.url) bufferOf(p.url).then((buf) => drawPart(block.querySelector('canvas'), buf, +p.in || 0, len, colorOf(line, p.person))).catch(() => null);
            };
            const up = async () => {
                box.removeEventListener('pointermove', move); box.removeEventListener('pointerup', up); box.removeEventListener('pointercancel', up);
                D.laneFix = null;
                if (!moved) {
                    D.part = p.id;
                    if (D.brush && p.person !== D.brush) { p.person = D.brush; await saveParts(line); }
                    render();
                    return;
                }
                await saveParts(line);
                render();
            };
            box.addEventListener('pointermove', move); box.addEventListener('pointerup', up); box.addEventListener('pointercancel', up);
        });
        wrap.append(play, h('div', {class: 'dlg-wave-main'}, box, ruler, times));
        requestAnimationFrame(paintShot);
        return wrap;
    }
    function drawPart(canvas, buf, from, len, color) {
        const r = canvas.getBoundingClientRect();
        if (!r.width) { requestAnimationFrame(() => { if (canvas.isConnected) drawPart(canvas, buf, from, len, color); }); return; }
        const dpr = window.devicePixelRatio || 1;
        canvas.width = Math.round(r.width * dpr); canvas.height = Math.round(r.height * dpr);
        const g = canvas.getContext('2d');
        const chans = Array.from({length: buf.numberOfChannels}, (_, c) => buf.getChannelData(c));
        const a = Math.floor(from * buf.sampleRate), b = Math.min(buf.length, Math.floor((from + len) * buf.sampleRate));
        const bars = Math.max(1, Math.floor(canvas.width / (2 * dpr))), step = Math.max(1, Math.floor((b - a) / bars)), stride = Math.max(1, Math.floor(step / 48));
        const peaks = new Float32Array(bars);
        let top = 0;
        for (let i = 0; i < bars; i++) {
            let m = 0;
            for (let j = a + i * step; j < Math.min(b, a + (i + 1) * step); j += stride) for (const ch of chans) { const v = Math.abs(ch[j]); if (v > m) m = v; }
            peaks[i] = m; if (m > top) top = m;
        }
        g.clearRect(0, 0, canvas.width, canvas.height);
        g.fillStyle = color;
        const bw = canvas.width / bars, mid = canvas.height / 2;
        for (let i = 0; i < bars; i++) {
            const hh = Math.max(1, (top ? peaks[i] / top : 0) * canvas.height * 0.86);
            g.fillRect(i * bw, mid - hh / 2, Math.max(1, bw - dpr * 0.6), hh);
        }
    }

    // ▶ the parts with the shot: the sound through Web Audio (each part started where it lies), the shot in the
    // preview following the same clock, the people framed in their colours (the one speaking, brighter)
    const SHOT = {id: null, playing: false, at: 0, ctx: null, nodes: [], raf: 0, c0: 0, t0: 0, line: null};
    const SHOTEL = {};
    let ACTX = null;
    function shotPlayer(line) {
        let el = SHOTEL[line.id];
        const src = line.face_url;
        if (!el || el.src !== src) {
            const vid = line.face_kind === 'video' ? h('video', {src, preload: 'auto', playsinline: true, class: 'dlg-shot-media'}) : h('img', {src, class: 'dlg-shot-media'});
            if (vid.tagName === 'VIDEO') vid.addEventListener('loadedmetadata', () => { vid.currentTime = (+line.face_in || 0) + (SHOT.id === line.id ? Math.min(SHOT.at, shotLen(line)) : 0); paintShot(); });
            const over = h('canvas', {class: 'dlg-shot-over'});
            const wrap = h('div', {class: 'dlg-screen dlg-shot', onclick: () => toggleShot(SHOT.line && SHOT.line.id === line.id ? SHOT.line : line)}, vid, over);
            new ResizeObserver(() => paintShot()).observe(wrap);
            el = SHOTEL[line.id] = {wrap, vid, over, src};
        }
        if (line.shot) el.wrap.style.aspectRatio = line.shot.w + '/' + line.shot.h;
        if (SHOT.id !== line.id && !SHOT.playing) { SHOT.id = line.id; SHOT.line = line; SHOT.at = 0; }
        if (SHOT.id === line.id) SHOT.line = line;
        requestAnimationFrame(paintShot);
        return el.wrap;
    }
    function shotNow() { return SHOT.playing ? SHOT.t0 + (SHOT.ctx.currentTime - SHOT.c0) : SHOT.at; }
    function stopNodes() { for (const n of SHOT.nodes) { try { n.stop(); } catch (e) { /* done */ } } SHOT.nodes = []; }
    function stopShot() {
        if (!SHOT.playing) return;
        SHOT.at = shotNow(); SHOT.playing = false;
        stopNodes(); cancelAnimationFrame(SHOT.raf);
        const el = SHOTEL[SHOT.id];
        if (el && el.vid.tagName === 'VIDEO') el.vid.pause();
        paintShot();
    }
    async function toggleShot(line) {
        if (SHOT.playing && SHOT.id === line.id) { stopShot(); return; }
        stopShot(); stopPlay();
        if (SHOT.id !== line.id) SHOT.at = 0;
        SHOT.id = line.id; SHOT.line = line;
        if (D.view !== 'shot' || D.sel !== line.id || D.preview) { D.sel = line.id; D.view = 'shot'; D.preview = null; render(); }
        await startShot(line, SHOT.at >= laneTotal(line) - 0.05 ? 0 : SHOT.at);
    }
    async function startShot(line, from) {
        try {
            if (!ACTX) ACTX = new (window.AudioContext || window.webkitAudioContext)();
            await ACTX.resume();
            const parts = (line.parts || []).filter((p) => p.url && (p.kind !== 'text' || p.voiced === voiceKey(p)));
            const bufs = await Promise.all(parts.map((p) => bufferOf(p.url).catch(() => null)));
            stopNodes();
            const c0 = ACTX.currentTime + 0.08;
            parts.forEach((p, i) => {
                const buf = bufs[i];
                if (!buf) return;
                const len = partLen(p), s = +p.start || 0;
                if (s + len <= from) return;
                const skip = Math.max(0, from - s);
                const node = ACTX.createBufferSource();
                node.buffer = buf;
                node.connect(ACTX.destination);
                node.start(c0 + Math.max(0, s - from), (+p.in || 0) + skip, len - skip);
                SHOT.nodes.push(node);
            });
            Object.assign(SHOT, {ctx: ACTX, c0, t0: from, playing: true, total: laneTotal(line)});
            const el = SHOTEL[line.id];
            if (el && el.vid.tagName === 'VIDEO') {
                el.vid.muted = line.keep_sound === false; el.vid.volume = 0.5;
                el.vid.currentTime = (+line.face_in || 0) + Math.min(from, shotLen(line));
                if (from < shotLen(line)) el.vid.play().catch(() => null);
            }
            cancelAnimationFrame(SHOT.raf);
            SHOT.raf = requestAnimationFrame(shotTick);
        } catch (e) { toast(e.message, 'error'); }
    }
    function shotTick() {
        if (!SHOT.playing) return;
        const now = shotNow(), line = SHOT.line;
        if (now >= SHOT.total) { stopShot(); SHOT.at = 0; const el = SHOTEL[line.id]; if (el && el.vid.tagName === 'VIDEO') el.vid.currentTime = +line.face_in || 0; paintShot(); return; }
        const el = SHOTEL[line.id];
        if (el && el.vid.tagName === 'VIDEO') {
            const len = shotLen(line), v = el.vid;
            if (now < len) {
                if (v.paused) v.play().catch(() => null);
                if (Math.abs(v.currentTime - (+line.face_in || 0) - now) > 0.12) v.currentTime = (+line.face_in || 0) + now;
            } else if (!v.paused) v.pause();   // the speech runs on: the shot holds its last frame, as the take will
        }
        paintShot();
        SHOT.raf = requestAnimationFrame(shotTick);
    }
    function seekShot(line, at) {
        const playing = SHOT.playing && SHOT.id === line.id;
        stopShot();
        SHOT.id = line.id; SHOT.line = line; SHOT.at = at;
        const el = SHOTEL[line.id];
        if (el && el.vid.tagName === 'VIDEO') el.vid.currentTime = (+line.face_in || 0) + Math.min(at, shotLen(line));
        if (playing) startShot(line, at); else paintShot();
    }
    function paintShot() {
        const line = SHOT.line;
        const now = shotNow();
        for (const w of app().querySelectorAll('#dlg_app .dlg-mwave')) {
            const mine = w.dataset.shot === SHOT.id;
            const at = mine ? now : 0, total = +w.dataset.total;
            const head = w.querySelector('.dlg-wave-head');
            if (head) head.style.left = (100 * Math.min(at, total) / total).toFixed(3) + '%';
            const clock = w.querySelector('.dlg-wave-at');
            if (clock) clock.textContent = at.toFixed(2);
            const btn = w.querySelector('.dlg-play');
            const on = String(mine && SHOT.playing);
            if (btn && btn.dataset.on !== on) { btn.dataset.on = on; btn.textContent = on === 'true' ? '❚❚' : '▶'; }
            for (const b of w.querySelectorAll('.dlg-part')) {
                const p = line && mine && line.parts.find((x) => x.id === b.dataset.part);
                b.classList.toggle('speaking', !!(p && SHOT.playing && now >= p.start && now < p.start + partLen(p)));
            }
        }
        // the people framed in the preview
        if (!line || !line.shot) return;
        const el = SHOTEL[line.id];
        if (!el || !el.wrap.isConnected) return;
        const S = line.shot, c = el.over, box = el.wrap.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        c.width = Math.round(box.width * dpr); c.height = Math.round(box.height * dpr);
        const g = c.getContext('2d');
        g.clearRect(0, 0, c.width, c.height);
        g.direction = 'ltr';   // the tag reads "1 🔊" in Hebrew too
        const scale = Math.min(box.width / S.w, box.height / S.h);
        const ox = (box.width - S.w * scale) / 2, oy = (box.height - S.h * scale) / 2;
        const t0 = (+line.face_in || 0) + Math.min(now, shotLen(line) || 0);
        const speaking = new Set((line.parts || []).filter((p) => now >= p.start && now < p.start + partLen(p)).map((p) => p.person));
        for (const p of S.people) {
            const b = boxAt(p, line.face_kind === 'video' ? t0 : S.frame_t, S.rate);
            if (!b) continue;
            const on = speaking.has(p.id) && (SHOT.playing || SHOT.at > 0);
            const x = (ox + b[0] * scale) * dpr, y = (oy + b[1] * scale) * dpr, w = b[2] * scale * dpr, hh = b[3] * scale * dpr;
            g.globalAlpha = on ? 1 : 0.75;
            g.strokeStyle = p.color; g.lineWidth = (on ? 4 : 2) * dpr;
            if (on) { g.shadowColor = p.color; g.shadowBlur = 14 * dpr; }
            g.strokeRect(x, y, w, hh);
            g.shadowBlur = 0;
            const tag = numberOf(p.id) + (on ? ' 🔊' : '');
            g.font = `bold ${13 * dpr}px system-ui, sans-serif`;
            const tw = g.measureText(tag).width + 10 * dpr;
            g.fillStyle = p.color; g.fillRect(x, y - 20 * dpr, tw, 20 * dpr);
            g.fillStyle = '#0b0f19'; g.fillText(tag, x + 5 * dpr, y - 6 * dpr);
        }
        g.globalAlpha = 1;
    }

    function modeTabs(line) {
        const tab = (m, label) => h('button', {type: 'button', class: 'dlg-tab' + (line.mode === m ? ' on' : ''), onclick: async () => { await update(line, {mode: m}); reload(); }}, t(label));
        return h('div', {class: 'dlg-tabs'}, tab('text', '📝 Words'), tab('audio', '🎤 My recording'), tab('acting', '🎭 My face acting'));
    }

    function modeBody(line) {
        if (line.mode === 'text') {
            const text = h('textarea', {class: 'dlg-input dlg-text', rows: 2, dir: 'auto', 'data-keep': 'text-' + line.id, placeholder: t('What the character says (any language)'),
                onchange: (e) => update(line, {text: e.target.value})});
            text.value = line.text || '';
            const voices = (D.have && D.have.voice_choices) || [];
            const voice = h('select', {class: 'dlg-input', onchange: async (e) => { await update(line, {voice: e.target.value}); reload(); }},
                ...voices.map((v) => h('option', {value: v, selected: v === (line.voice || voices[0])}, v)));
            const langs = (D.have && D.have.languages) || ['Hebrew', 'English'];
            const lang = h('select', {class: 'dlg-input', onchange: (e) => update(line, {language: e.target.value})},
                ...langs.map((v) => h('option', {value: v, selected: v === (line.language || 'Hebrew')}, v)));
            const emo = h('input', {type: 'range', min: '0.25', max: '1.5', step: '0.05', value: String(line.emotion || 0.5), class: 'dlg-range',
                onchange: (e) => update(line, {emotion: +e.target.value})});
            const cloning = D.have && (line.voice || voices[0]) === D.have.clone;
            return h('div', {class: 'dlg-body-text'}, text, h('div', {class: 'dlg-line'},
                h('label', {}, t('Voice'), voice), h('label', {}, t('Language'), lang), h('label', {class: 'dlg-emo'}, t('Emotion'), emo)),
            cloning ? h('div', {class: 'dlg-line'}, h('span', {class: 'dlg-hint'}, t('Voice sample to copy (5-15 s)')),
                dropBox(line, 'sample', 'audio/*,video/*', t('Voice sample to copy (5-15 s)'), media(line.sample_url, 'audio', 'dlg-audio') || h('span', {class: 'dlg-hint'}, '🎙')),
                recordButton(line, 'sample', false)) : null, timing(line));
        }
        if (line.mode === 'audio') {
            const slot = h('div', {class: 'dlg-wave-slot'});
            const box = dropBox(line, 'audio', 'audio/*,video/*', t('The recording (a file, or record it)'),
                line.audio_url ? slot : h('span', {class: 'dlg-hint'}, '🎤 ' + t('The recording (a file, or record it)')));
            if (line.audio_url) slot.append(waveCut(line, 'audio', box));
            return h('div', {class: 'dlg-body-text'}, h('div', {class: 'dlg-line dlg-wave-line'}, box, recordButton(line, 'audio', false)),
                cutFields(line, 'audio'), timing(line));
        }
        const region = h('select', {class: 'dlg-input', onchange: (e) => update(line, {region: e.target.value})},
            ...[['exp', 'Expression'], ['lip', 'Lips only'], ['all', 'Expression and head']].map(([v, l]) => h('option', {value: v, selected: v === (line.region || 'exp')}, t(l))));
        return h('div', {class: 'dlg-body-text'}, h('div', {class: 'dlg-line'}, dropBox(line, 'acting', 'video/*', t('Your face saying the line (a file, or the camera)'),
            media(line.acting_url, line.acting_url ? 'video' : null, 'dlg-act') || h('span', {class: 'dlg-hint'}, '🎭 ' + t('Your face saying the line (a file, or the camera)'))),
        recordButton(line, 'acting', true), h('label', {}, t('What moves'), region)), cutFields(line, 'acting'));
    }

    // the microphone (or the camera with sound) straight into the row
    function recordButton(line, field, video) {
        const rec = D.rec && D.rec.id === line.id && D.rec.field === field;
        return h('button', {type: 'button', class: 'dlg-btn small rec' + (rec ? ' on' : ''), title: video ? t('Camera recording: look at it and say the line') : '',
            onclick: async () => {
                if (rec) { D.rec.recorder.stop(); return; }
                try {
                    const stream = await navigator.mediaDevices.getUserMedia(video ? {audio: true, video: {width: 640, height: 640}} : {audio: true});
                    const chunks = [];
                    const recorder = new MediaRecorder(stream);
                    recorder.ondataavailable = (e) => chunks.push(e.data);
                    recorder.onstop = () => {
                        stream.getTracks().forEach((tr) => tr.stop());
                        const blob = new Blob(chunks, {type: recorder.mimeType});
                        D.rec = null;
                        sendFile(line, field, {file: new File([blob], `${field}-${Date.now()}.webm`, {type: blob.type})});
                    };
                    D.rec = {id: line.id, field, recorder};
                    recorder.start();
                    render();
                } catch (e) { toast(e.message, 'error'); }
            }}, rec ? t('■ Stop') : (video ? t('● Camera') : t('● Record')));
    }

    function side(line) {
        const lips = h('select', {class: 'dlg-input', disabled: line.mode === 'acting' && !line.multi, onchange: async (e) => { await update(line, {lips: e.target.value}); reload(); }},
            ...[['auto', 'Auto (by the face)'], ['edtalk', 'EdTalk: human faces, sharp'], ['wav2lip', 'Wav2Lip: animals and cartoons'], ['musetalk', 'MuseTalk']]
                .map(([v, l]) => h('option', {value: v, selected: v === (line.lips || 'auto')}, t(l))));
        const ftype = h('select', {class: 'dlg-input', onchange: async (e) => { await update(line, {face_type: e.target.value}); reload(); }},
            ...[['human', 'Human'], ['creature', 'Animal / creature']].map(([v, l]) => h('option', {value: v, selected: v === line.face_type}, t(l))));
        const polish = h('select', {class: 'dlg-input', onchange: (e) => update(line, {polish: e.target.value})},
            ...[['auto', 'Auto'], ['on', 'On'], ['off', 'Off']].map(([v, l]) => h('option', {value: v, selected: v === (line.polish || 'auto')}, t(l))));
        const engines = {edtalk: 'EdTalk', wav2lip: 'Wav2Lip', musetalk: 'MuseTalk', liveportrait: 'LivePortrait'};
        const j = line.job || {};
        const running = ['queued', 'running'].includes(j.state);
        const go = h('button', {type: 'button', class: 'dlg-btn go', onclick: async () => {
            if (running) { await api('cancel', {project: D.project}); reload(); return; }
            D.sel = line.id;
            try { await flush(); await api('make', {project: D.project, ids: [line.id]}); await reload(); } catch (e) { toast(e.message, 'error'); }
        }}, running ? t('■ Stop') : t('▶ Generate'));
        return h('div', {class: 'dlg-side'},
            h('label', {}, t('Lips'), lips), h('div', {class: 'dlg-engine'}, t('Engine') + ': ' + engines[line.engine]),
            h('details', {class: 'dlg-more'}, h('summary', {}, t('More')), h('label', {}, t('Face type'), ftype), h('label', {}, t('Face polish'), polish),
                h('div', {class: 'dlg-rowtools'},
                    h('button', {type: 'button', class: 'dlg-btn small', title: t('Duplicate (same face and voice)'), onclick: async () => {
                        try { const d = await api('line/add', {project: D.project, after: line.id, copy: line.id}); D.sel = d.line.id; reload(); } catch (e) { toast(e.message, 'error'); }
                    }}, '⧉'),
                    h('button', {type: 'button', class: 'dlg-btn small danger', title: t('Remove the row'), onclick: async () => {
                        try { await api('line/remove', {project: D.project, id: line.id}); reload(); } catch (e) { toast(e.message, 'error'); }
                    }}, '🗑'))),
            go, h('div', {class: 'dlg-job', 'data-job': line.id}, jobText(line)));
    }
    function jobText(line) {
        const j = line.job || {};
        if (j.state === 'error') return h('span', {class: 'dlg-err'}, j.error || 'error');
        if (j.state === 'queued') return h('span', {}, t('waiting'));
        if (j.state === 'running') return h('div', {}, h('div', {class: 'dlg-bar'}, h('i', {style: `width:${Math.round((j.progress || 0) * 100)}%`})), h('span', {class: 'dlg-hint'}, j.note || ''));
        if (line.takes && line.takes.length) return h('span', {class: 'dlg-ok'}, `✓ ${line.takes.length} · ${(line.takes.find((x) => x.file === line.chosen) || {}).engine || ''}`);
        return null;
    }
    function paintJobs() {
        for (const line of D.data.lines) {
            const el = app().querySelector(`#dlg_app [data-job="${line.id}"]`);
            if (el) el.replaceChildren(...[jobText(line)].filter(Boolean));
        }
        paintFrog();
    }

    // "Generate all": the frog (as in Video Studio) over the window, the share done, the time left and the row made now
    // The engines tell their progress seldom (FaceFusion: once at the start of the lips, then nothing until the end),
    // so the frog counts in seconds: each row is expected to take the time a row of its kind usually takes here
    // (RTX 3070 8 GB, measured 2026-11-30/12-01: EdTalk ~45 s and Wav2Lip ~25 s for 3-5 s of speech, a voice ~40 s
    // more), and once a row is done that expectation is scaled by how fast this PC really was. The share is the time
    // spent over the time spent plus the time left, so it moves steadily and never goes back.
    function usualSeconds(l) {
        if (l.multi) {   // every part: its lips (a face square, as fast as a short row) and a voice for new words
            const per = {edtalk: 45, wav2lip: 25, musetalk: 75}[l.engine] || 45;
            return 15 + (l.parts || []).reduce((n, p) => n + (p.kind === 'acting' ? 30 : per) * Math.max(0.6, partLen(p) / 5) + (p.kind === 'text' && !(p.url && p.voiced === voiceKey(p)) ? 40 : 0), 0);
        }
        const said = l.mode === 'audio' && l.audio_seconds ? (l.audio_out == null ? l.audio_seconds : l.audio_out) - (l.audio_in || 0)
            : l.mode === 'acting' && l.acting_seconds ? (l.acting_out == null ? l.acting_seconds : l.acting_out) - (l.acting_in || 0) : 5;
        return ({edtalk: 45, wav2lip: 25, musetalk: 75, liveportrait: 30}[l.engine] || 45) * Math.max(1, said / 5) + (l.mode === 'text' ? 40 : 0);
    }
    function allProgress() {
        const A = D.all;
        A.seen = A.seen || {}; A.end = A.end || {};
        const ids = A.ids || [], n = ids.length || 1, now = Date.now();
        const rows = ids.map((id) => D.data.lines.find((x) => x.id === id)).filter(Boolean);
        let expDone = 0, actDone = 0, cur = null, at = 0;
        rows.forEach((l, i) => {
            const st = l.job && l.job.state;
            if (st === 'running') { if (!A.seen[l.id]) A.seen[l.id] = now; cur = l; at = i + 1; }
            if (['done', 'error', 'idle'].includes(st) && !A.end[l.id]) A.end[l.id] = now;
            if (A.end[l.id] && A.seen[l.id]) { expDone += usualSeconds(l); actDone += (A.end[l.id] - A.seen[l.id]) / 1000; }
        });
        const k = expDone > 0 ? Math.min(3, Math.max(0.33, actDone / expDone)) : 1;
        let left = 2;  // joining the rows: a second or two
        rows.forEach((l) => {
            const st = l.job && l.job.state;
            if (st === 'running') { const want = k * usualSeconds(l); left += Math.max(want * 0.06, want - (now - A.seen[l.id]) / 1000); }
            else if (st === 'queued') left += k * usualSeconds(l);
        });
        const joining = D.sceneState === 'joining';
        if (joining) left = 1;
        const spent = (now - A.started) / 1000;
        A.max = Math.max(A.max || 0, Math.min(0.99, spent / (spent + left)));
        const engines = {edtalk: 'EdTalk', wav2lip: 'Wav2Lip', musetalk: 'MuseTalk', liveportrait: 'LivePortrait'};
        let stage = t('waiting');
        if (joining) stage = t('Joining the rows into one scene…');
        else if (cur) stage = [t('Row {0} of {1}', at, n), engines[cur.engine], cur.job.note].filter(Boolean).join(' · ');
        return {share: A.max, left, spent, stage};
    }
    function clock(sec) { sec = Math.max(1, Math.round(sec)); const m = Math.floor(sec / 60), x = sec % 60; return m ? `${m}:${String(x).padStart(2, '0')}` : `${x} ${t('s')}`; }
    function paintFrog() {
        const el = app().querySelector('#dlg_app .dlg-loader');
        if (!el || !D.all) return;
        const {share, left, spent, stage} = allProgress();
        const put = (sel, text) => { const x = el.querySelector(sel); if (x.textContent !== text) x.textContent = text; };
        put('.dlg-loader-pct', Math.round(share * 100) + '%');
        put('.dlg-loader-left', spent > 2 ? t('about {0} left', clock(left)) : t('working out the time left…'));
        put('.dlg-loader-stage', stage);
        // between two answers of the server the numbers keep moving
        clearTimeout(D.frogTimer);
        if (D.all) D.frogTimer = setTimeout(paintFrog, 1000);
    }

    function previewPane() {
        const line = D.data.lines.find((l) => l.id === D.sel);
        const sceneView = D.view === 'scene' && !D.preview;
        const shotView = !sceneView && D.view === 'shot' && !D.preview && line && line.multi && line.shot && !D.all;
        if (!shotView) stopShot();
        let url = D.preview;
        if (!url && sceneView && !D.all) url = D.data.scene;  // while a new scene is made the old one is not shown
        if (!url && !sceneView && !shotView && line) { const tk = line.takes.find((x) => x.file === line.chosen); url = tk && tk.url; }
        const video = shotView ? shotPlayer(line) : url ? h('video', {src: url, controls: true, autoplay: false, class: 'dlg-screen'})
            : h('div', {class: 'dlg-screen empty'}, D.all ? '' : sceneView ? t('No scene yet: Generate all makes it') : t('Make a row to see it here'));
        const loader = D.all ? h('div', {class: 'dlg-loader hebrew-ui-skip'}, h('div', {class: 'dlg-loader-frog'}, '🐸'),
            h('div', {class: 'dlg-loader-pct'}), h('div', {class: 'dlg-loader-left'}), h('div', {class: 'dlg-loader-stage'})) : null;
        const screen = h('div', {class: 'dlg-stage'}, video, loader);
        const cur = sceneView ? 'scene' : shotView ? 'shot' : 'row';
        const viewTab = (v, label) => h('button', {type: 'button', class: 'dlg-tab' + (v === cur ? ' on' : ''),
            onclick: () => { D.view = v; D.preview = null; render(); }}, label);
        const head = h('div', {class: 'dlg-viewtabs'}, viewTab('scene', t('🎬 The scene')), line ? viewTab('row', t('Row {0}', line.number)) : null,
            line && line.multi && line.shot ? viewTab('shot', t('👥 The shot')) : null);
        const sceneNote = sceneView && D.data.scene && !D.all ? h('div', {class: 'dlg-scene-note'}, h('span', {}, t('The scene: all the rows in one video')),
            h('a', {class: 'dlg-link', href: D.data.scene, download: (D.project || 'scene') + '.mp4'}, t('⤓ Download'))) : null;
        const takes = line && line.takes.length ? h('div', {class: 'dlg-takes'}, h('b', {}, t('Takes')),
            h('div', {class: 'dlg-take-row'}, ...line.takes.slice().reverse().map((tk) => h('div', {class: 'dlg-take' + (tk.file === line.chosen ? ' on' : '')},
                h('video', {src: tk.url, muted: true, preload: 'metadata', onclick: () => { D.preview = tk.url; render(); }}),
                h('div', {class: 'dlg-take-tools'},
                    h('button', {type: 'button', title: tk.file === line.chosen ? t('Chosen for the scene') : t('Use this take in the scene'), class: tk.file === line.chosen ? 'on' : '',
                        onclick: async () => { try { await api('choose', {project: D.project, id: line.id, take: tk.file}); D.preview = tk.url; reload(); } catch (e) { toast(e.message, 'error'); } }}, '★'),
                    h('span', {}, tk.engine.split(' ')[1] || tk.engine),
                    h('button', {type: 'button', title: t('Remove the take'), onclick: async () => { try { await api('take/remove', {project: D.project, id: line.id, take: tk.file}); D.preview = null; reload(); } catch (e) { toast(e.message, 'error'); } }}, '✕')))))) : null;
        const join = h('button', {type: 'button', class: 'dlg-btn', onclick: async (e) => {
            e.currentTarget.disabled = true;
            try { const d = await api('scene', {project: D.project}); D.preview = null; D.view = 'scene'; D.data.scene = d.url; toast(t('Joined'), 'ok'); render(); } catch (err) { toast(err.message, 'error'); }
            e.target.disabled = false;
        }}, t('🎞 Join the scene'));
        const toEditor = h('button', {type: 'button', class: 'dlg-btn', disabled: !D.data.scene, onclick: () => {
            const FS = window.ForgeStudio;
            if (!FS || !FS.send) { toast(t('Forge Studio is not installed'), 'error'); return; }
            FS.send([new URL(D.data.scene, location.href).href]);
            toast(t('Sent to the timeline'), 'ok');
        }}, t('→ Editor timeline'));
        const pane = h('div', {class: 'dlg-right'}, h('div', {class: 'dlg-sticky'}, head, screen, sceneNote, sceneView ? null : takes,
            h('div', {class: 'dlg-line'}, join, toEditor)));
        if (D.all) requestAnimationFrame(paintFrog);
        return pane;
    }

    // My characters (sd-forge-characters): the sheet becomes the face, and a creature gets Wav2Lip by itself
    async function characterPicker(anchor, line) {
        document.querySelectorAll('.dlg-menu').forEach((m) => m.remove());
        let chars = [];
        try { chars = (await (await fetch('./characters/api/library')).json()).characters || []; } catch (e) { /* not installed */ }
        const menu = h('div', {class: 'dlg-menu'}, h('b', {}, t('Choose a character')),
            h('div', {class: 'dlg-menu-grid'}, ...chars.map((c) => h('button', {type: 'button', class: 'dlg-menu-item', title: c.name + ' · ' + c.project,
                onclick: () => { menu.remove(); sendFile(line, 'face', {character: c.id}); }}, h('img', {src: c.sheet, loading: 'lazy'}), h('span', {}, c.name)))));
        const r = anchor.getBoundingClientRect();
        menu.style.top = (r.bottom + window.scrollY + 4) + 'px';
        menu.style.left = Math.max(8, Math.min(r.left + window.scrollX, window.innerWidth - 420)) + 'px';
        document.body.append(menu);
        setTimeout(() => document.addEventListener('click', function off(e) { if (!menu.contains(e.target)) { menu.remove(); document.removeEventListener('click', off, true); } }, true), 0);
    }

    // 👄 from another tab: a picture or a video (or a character) becomes the face of the next row of the dialogue
    async function send({url, character}) {
        let project = D.project;
        if (!project) { try { project = localStorage.getItem(LS) || ''; } catch (e) { /* private */ } }
        try {
            const r = await fetch('./dialogue/api/send', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({url: url ? new URL(url, location.href).href : '', character: character || '', project})});
            const d = await r.json();
            if (!r.ok || d.error) throw new Error(d.error || ('HTTP ' + r.status));
            D.project = d.project;
            try { localStorage.setItem(LS, d.project); } catch (e) { /* private */ }
            toast(t('Added to "{0}", row {1}', d.project, d.row), 'ok');
            if (started) refresh(true);
            return d;
        } catch (e) { toast(e.message, 'error'); return null; }
    }
    window.DLG = {refresh, send, D, t};
    let started = false;
    const begin = () => {
        if (started || !app().querySelector('#dlg_app')) return;
        started = true;
        refresh();
        let lang = he();
        new MutationObserver(() => { if (he() !== lang) { lang = he(); render(); } }).observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    };
    onUiLoaded(begin);
    onUiUpdate(begin);
})();
