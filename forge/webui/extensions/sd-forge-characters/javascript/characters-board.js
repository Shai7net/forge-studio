/* Characters → 🎬 Storyboard: projects of folders inside folders (episodes, scenes, shots, any names). A folder holds
 * what happens in it (any language), the camera, its pictures (characters from the library, a location, anything
 * dropped in) and the results made from them. "Send" puts the pictures, in their order, and a prompt written for the
 * place into Ingredients to Video, Image to Video, FIBO / FLUX 3 native controls, img2img or Inpaint; a bar then
 * follows the work there and keeps each new result in the shot. The chosen result of every shot, in the board's
 * order, goes to Forge Studio's timeline in one press. Storage: forgecharacters/board.py (plain folders).
 */
(function () {
    'use strict';
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const C = () => window.CH;
    Object.assign((window.CH && window.CH.HE) || {}, {});
    const HE = {
        'Project': 'פרויקט', '+ New project': '+ פרויקט חדש', 'Name of the project': 'שם הפרויקט',
        'A film: scenes, each with shots': 'סרט: סצנות, ובכל אחת שוטים',
        'A series: episodes → scenes → shots': 'סדרה: פרקים ← סצנות ← שוטים', 'Empty: I make the folders': 'ריק: אני יוצר את התיקיות',
        'Create': 'יצירה', 'Cancel': 'ביטול', 'Rename': 'שינוי שם', 'Duplicate': 'שכפול', 'Delete': 'מחיקה',
        'Delete "{0}" and everything in it? It moves to the _trash folder (nothing is erased).':
            'למחוק את "{0}" וכל מה שבתוכו? זה יעבור ל-_trash (שום דבר לא נמחק לגמרי).',
        'New name': 'שם חדש', 'episode': 'פרק', 'scene': 'סצנה', 'shot': 'שוט', 'folder': 'תיקייה', 'project': 'פרויקט',
        '+ Episode': '+ פרק', '+ Scene': '+ סצנה', '+ Shot': '+ שוט', '+ Folder': '+ תיקייה',
        'No project yet: make the first one.': 'עוד אין פרויקט: צור את הראשון.',
        'What happens here (any language)': 'מה קורה כאן (בכל שפה)',
        'e.g. The crocodile doctor and the detective dog argue in a restaurant': 'למשל: התנין הרופא והכלב הבלש מתווכחים במסעדה',
        'Camera': 'מצלמה', 'Pictures (they go in this order: picture 1, 2, 3…)': 'תמונות (נכנסות בסדר הזה: תמונה 1, 2, 3…)',
        '+ Character': '+ דמות', '+ Picture': '+ תמונה', 'Cast of {0}': 'הדמויות של {0}',
        'Drop pictures here: from Recent, results, the library or your folders': 'גרור לכאן תמונות: מ"אחרונים", מתוצאות, מהספרייה או מהתיקיות שלך',
        'Prompt for the send (written from your words; you can change it)': 'הפרומפט לשליחה (נכתב מהמילים שלך; אפשר לשנות)',
        '🌐 Write it for': '🌐 כתוב אותו עבור', 'Send the pictures and the prompt to': 'שליחת התמונות והפרומפט אל',
        'Results': 'תוצאות', 'Nothing made yet: send the shot, and what you make there comes back here.':
            'עוד לא נוצר כלום: שלח את השוט, ומה שתיצור שם יחזור לכאן.',
        'Chosen for the timeline': 'נבחר לציר הזמן', 'Choose for the timeline': 'בחירה לציר הזמן',
        'To the editor timeline': 'לציר הזמן של העורך', 'Remove': 'הסרה', 'Next shot starts from its last frame': 'השוט הבא מתחיל מהפריים האחרון',
        '🎞 Chosen results to the editor timeline, in order': '🎞 התוצאות הנבחרות לציר הזמן של העורך, לפי הסדר',
        'Writing the prompt…': 'כותב את הפרומפט…', 'Write what happens first': 'כתוב קודם מה קורה',
        'Sent to {0}: results come back to the shot': 'נשלח ל-{0}: התוצאות יחזרו לשוט', 'No pictures in this folder yet': 'עוד אין תמונות בתיקייה',
        'Working on': 'עובד על', 'Keep new results here': 'לשמור כאן תוצאות חדשות', '⤓ Keep the one shown': '⤓ שמירת המוצג',
        '↩ Back to the board': '↩ חזרה ללוח', 'Kept in {0}': 'נשמר ב-{0}', 'Nothing in the timeline list': 'אין תוצאות נבחרות',
        '{0} sent to the timeline': '{0} נשלחו לציר הזמן', 'Forge Studio is not installed': 'Forge Studio לא מותקן',
        'Storyboard': 'לוח תכנון', 'Open': 'פתיחה', 'pictures': 'תמונות', 'results': 'תוצאות', 'Saved': 'נשמר',
        'Added to the next shot: {0}': 'נוסף לשוט הבא: {0}', 'Drag to reorder; drop on a folder in the tree to move it': 'גרירה לשינוי סדר; שחרור על תיקייה בעץ מעביר אליה',
        'idea': 'רעיון', 'ready': 'מוכן', 'sent': 'נשלח', 'done': 'יש תוצאה', 'Rename the project': 'שינוי שם הפרויקט',
        'Wide': 'רחב', 'Medium': 'בינוני', 'Close-up': 'תקריב', 'Extreme close-up': 'תקריב קיצוני', 'Over the shoulder': 'מעבר לכתף',
        'POV': 'נקודת מבט', 'Low angle': 'זווית נמוכה', 'High angle': 'זווית גבוהה', 'Aerial': 'רחפן', 'Tracking': 'מעקב',
        'Notes, pictures and sends of this {0} itself': 'הערות, תמונות ושליחה ברמת ה{0}', 'My characters': 'הדמויות שלי',
        'Push-in': 'התקרבות', 'To the Dialogue tab': 'ללשונית הדיאלוג', 'Orbit': 'סיבוב', 'Handheld': 'מצלמת יד', 'Static': 'סטטית',
    };
    const he = () => document.documentElement.classList.contains('hebrew-ui-active');
    const t = (s, ...a) => { let o = he() && HE[s] ? HE[s] : (C() ? C().t(s) : s); a.forEach((v, i) => { o = o.split('{' + i + '}').join(v); }); return o; };
    const h = (...a) => C().h(...a);
    const api = (...a) => C().api(...a);
    const q = (o) => C().q(o);
    const toast = (...a) => C().toast(...a);
    const ICON = {project: '🗂️', episode: '📺', scene: '🎞️', shot: '🎬', folder: '📁'};
    const KIND_ADD = {project: 'scene', episode: 'scene', scene: 'shot', shot: 'shot', folder: 'shot'};
    const CAMERA = [['wide', 'Wide'], ['medium', 'Medium'], ['close', 'Close-up'], ['extreme', 'Extreme close-up'], ['ots', 'Over the shoulder'],
        ['pov', 'POV'], ['low', 'Low angle'], ['high', 'High angle'], ['aerial', 'Aerial'], ['tracking', 'Tracking'], ['pushin', 'Push-in'],
        ['orbit', 'Orbit'], ['handheld', 'Handheld'], ['static', 'Static']];
    const LS = 'ch-board-place';

    const B = {projects: [], project: '', tree: null, path: '', node: null, open: new Set(), cast: [], target: 'ingredients'};
    try { Object.assign(B, JSON.parse(localStorage.getItem(LS) || '{}')); B.open = new Set(B.openList || []); } catch (e) { /* first time */ }
    const remember = () => { try { localStorage.setItem(LS, JSON.stringify({project: B.project, path: B.path, target: B.target, openList: [...B.open]})); } catch (e) { /* private window */ } };

    // ------------------------------------------------------------------ loading

    async function refresh(keepNode) {
        try { B.projects = (await api('board/projects')).projects; } catch (e) { B.projects = []; }
        if (!B.projects.includes(B.project)) { B.project = B.projects[0] || ''; B.path = ''; }
        B.tree = null; B.node = null;
        if (B.project) {
            try { B.tree = await api('board/tree?' + q({project: B.project})); } catch (e) { B.tree = null; }
            if (!find(B.tree, B.path)) B.path = '';
            try { B.node = await api('board/node?' + q({project: B.project, path: B.path})); } catch (e) { B.node = null; }
            try { B.cast = (await api('library?' + q({project: B.project}))).characters; } catch (e) { B.cast = []; }
            if (!B.cast.length) { try { B.cast = (await api('library')).characters; } catch (e) { /* none */ } }
        }
        remember();
        render();
    }
    function find(n, path) {
        if (!n) return null;
        if (n.path === path) return n;
        for (const k of n.children) { const f = find(k, path); if (f) return f; }
        return null;
    }
    async function go(path) {
        B.path = path;
        path.split('/').reduce((acc, p) => { const next = acc ? acc + '/' + p : p; if (next !== path) B.open.add(next); return next; }, '');
        try { B.node = await api('board/node?' + q({project: B.project, path})); } catch (e) { toast(e.message, 'error'); }
        remember();
        render();
    }
    async function reloadNode() {
        try { B.tree = await api('board/tree?' + q({project: B.project})); } catch (e) { /* keep */ }
        try { B.node = await api('board/node?' + q({project: B.project, path: B.path})); } catch (e) { /* keep */ }
        render();
    }

    // ------------------------------------------------------------------ drawing

    function render() {
        const root = app().querySelector('#ch_board');
        if (!root || !C()) return;
        root.dir = he() ? 'rtl' : 'ltr';
        const focus = document.activeElement && root.contains(document.activeElement) ? document.activeElement.dataset.keep : null;
        root.replaceChildren(topBar(), B.project ? h('div', {class: 'chb-body'}, treePane(), mainPane()) : h('div', {class: 'ch-empty chb-first'}, t('No project yet: make the first one.')));
        if (focus) { const el = root.querySelector(`[data-keep="${focus}"]`); if (el) el.focus(); }
    }

    function topBar() {
        const sel = h('select', {class: 'ch-input', onchange: (e) => { B.project = e.target.value; B.path = ''; refresh(); }},
            ...B.projects.map((p) => h('option', {value: p, selected: p === B.project}, p)));
        return h('div', {class: 'chb-top'}, h('b', {}, '🎬 ' + t('Storyboard')), B.projects.length ? h('label', {class: 'chb-proj'}, t('Project'), sel) : null,
            h('button', {type: 'button', class: 'ch-btn primary', onclick: newProject}, t('+ New project')),
            B.project ? h('button', {type: 'button', class: 'ch-btn', title: t('Rename the project'), onclick: async () => {
                const name = prompt(t('New name'), B.project);
                if (!name || name === B.project) return;
                try { B.project = (await api('board/project/rename', {project: B.project, name})).project; refresh(); } catch (e) { toast(e.message, 'error'); }
            }}, '✎') : null);
    }

    function newProject() {
        document.querySelectorAll('.chb-dialog').forEach((d) => d.remove());
        const name = h('input', {class: 'ch-input', placeholder: t('Name of the project')});
        const choice = (v, label, on) => h('label', {class: 'chb-radio'}, h('input', {type: 'radio', name: 'chb-tpl', value: v, checked: on}), ' ', t(label));
        const back = h('div', {class: 'chb-dialog'}, h('div', {class: 'chb-dialog-box'}, h('b', {}, t('+ New project')), name,
            choice('film', 'A film: scenes, each with shots', true), choice('series', 'A series: episodes → scenes → shots'), choice('empty', 'Empty: I make the folders'),
            h('div', {class: 'ch-send-row'}, h('button', {type: 'button', class: 'ch-btn primary', onclick: async () => {
                const tpl = back.querySelector('input[name=chb-tpl]:checked').value;
                try { B.project = (await api('board/project', {name: name.value, template: tpl})).project; B.path = ''; back.remove(); refresh(); }
                catch (e) { toast(e.message, 'error'); }
            }}, t('Create')), h('button', {type: 'button', class: 'ch-btn', onclick: () => back.remove()}, t('Cancel')))));
        document.body.append(back);
        name.focus();
    }

    // the tree of folders
    function treePane() {
        const list = h('div', {class: 'chb-tree'});
        const row = (n, depth) => {
            const kids = n.children.length;
            const open = !n.path || B.open.has(n.path);
            const item = h('div', {class: 'chb-node' + (n.path === B.path ? ' on' : ''), style: `padding-inline-start:${6 + depth * 14}px`,
                draggable: n.path ? 'true' : 'false', 'data-path': n.path,
                onclick: () => go(n.path),
                ondragstart: (e) => { e.dataTransfer.setData('application/x-ch-folder', n.path); e.dataTransfer.effectAllowed = 'move'; },
                ondragover: (e) => { if (e.dataTransfer.types.includes('application/x-ch-folder')) { e.preventDefault(); item.classList.add('drop'); } },
                ondragleave: () => item.classList.remove('drop'),
                ondrop: async (e) => {
                    const from = e.dataTransfer.getData('application/x-ch-folder');
                    item.classList.remove('drop');
                    if (!from || from === n.path) return;
                    e.preventDefault();
                    try { const d = await api('board/move', {project: B.project, path: from, parent: n.path}); if (B.path === from || B.path.startsWith(from + '/')) B.path = d.path; B.open.add(n.path); refresh(); }
                    catch (err) { toast(err.message, 'error'); }
                }},
            kids ? h('span', {class: 'chb-twisty', onclick: (e) => { e.stopPropagation(); if (B.open.has(n.path)) B.open.delete(n.path); else B.open.add(n.path); remember(); render(); }}, open ? '▾' : (he() ? '◂' : '▸')) : h('span', {class: 'chb-twisty'}),
            h('span', {class: 'chb-dot ' + n.status, title: t(n.status)}), h('span', {class: 'chb-icon'}, ICON[n.kind] || '📁'), h('span', {class: 'chb-name'}, n.name),
            n.results ? h('span', {class: 'chb-count'}, n.results) : null);
            list.append(item);
            if (open) n.children.forEach((k) => row(k, depth + 1));
        };
        if (B.tree) row(B.tree, 0);
        return h('div', {class: 'chb-side ch-card'}, list, h('div', {class: 'ch-sub dim chb-hint'}, t('Drag to reorder; drop on a folder in the tree to move it')));
    }

    function mainPane() {
        const n = B.node;
        if (!n) return h('div', {class: 'chb-main'});
        const crumbs = h('div', {class: 'chb-crumbs'});
        const parts = n.path ? n.path.split('/') : [];
        crumbs.append(h('a', {href: '#', onclick: (e) => { e.preventDefault(); go(''); }}, ICON.project + ' ' + B.project));
        parts.forEach((p, i) => { const path = parts.slice(0, i + 1).join('/'); crumbs.append(h('span', {class: 'chb-sep'}, he() ? ' ‹ ' : ' › '), h('a', {href: '#', onclick: (e) => { e.preventDefault(); go(path); }}, p)); });
        const childKind = KIND_ADD[n.kind] || 'shot';
        const add = (kind) => async () => {
            try { const d = await api('board/folder', {project: B.project, parent: n.path, kind}); B.open.add(n.path); await refresh(); toast(d.path, 'ok'); }
            catch (e) { toast(e.message, 'error'); }
        };
        const tools = h('div', {class: 'chb-tools'},
            h('button', {type: 'button', class: 'ch-btn primary', onclick: add(childKind)}, t('+ ' + cap(childKind))),
            ...['episode', 'scene', 'shot', 'folder'].filter((k) => k !== childKind).map((k) => h('button', {type: 'button', class: 'ch-btn small', onclick: add(k)}, t('+ ' + cap(k)))),
            n.path ? h('button', {type: 'button', class: 'ch-btn small', onclick: async () => {
                const name = prompt(t('New name'), n.name);
                if (!name || name === n.name) return;
                try { B.path = (await api('board/rename', {project: B.project, path: n.path, name})).path; refresh(); } catch (e) { toast(e.message, 'error'); }
            }}, '✎ ' + t('Rename')) : null,
            n.path ? h('button', {type: 'button', class: 'ch-btn small', onclick: async () => {
                try { B.path = (await api('board/duplicate', {project: B.project, path: n.path})).path; refresh(); } catch (e) { toast(e.message, 'error'); }
            }}, '⧉ ' + t('Duplicate')) : null,
            h('button', {type: 'button', class: 'ch-btn small danger', onclick: async () => {
                if (!confirm(t('Delete "{0}" and everything in it? It moves to the _trash folder (nothing is erased).', n.name))) return;
                try { await api('board/trash', {project: B.project, path: n.path}); B.path = n.path.split('/').slice(0, -1).join('/'); refresh(); } catch (e) { toast(e.message, 'error'); }
            }}, '🗑 ' + t('Delete')));
        const node = find(B.tree, n.path);
        const out = [crumbs, h('div', {class: 'chb-title'}, h('span', {}, (ICON[n.kind] || '📁') + ' ' + n.name), h('span', {class: 'chb-kind'}, t(n.kind))), tools];
        if (node && node.children.length) {
            out.push(board(node));
            const own = h('details', {class: 'chb-own', open: !!(n.note || n.assets.length || n.results.length)},
                h('summary', {}, t('Notes, pictures and sends of this {0} itself', t(n.kind))), work(n));
            out.push(own);
        } else out.push(work(n));
        return h('div', {class: 'chb-main'}, ...out);
    }
    const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

    // the folders inside, as storyboard cards (drag to reorder)
    function board(node) {
        const grid = h('div', {class: 'chb-cards'});
        node.children.forEach((k, i) => {
            const card = h('div', {class: 'chb-card', draggable: 'true', title: k.note || k.name,
                onclick: () => go(k.path),
                ondragstart: (e) => { e.dataTransfer.setData('application/x-ch-folder', k.path); e.dataTransfer.setData('application/x-ch-order', String(i)); },
                ondragover: (e) => { if (e.dataTransfer.types.includes('application/x-ch-order')) { e.preventDefault(); card.classList.add('drop'); } },
                ondragleave: () => card.classList.remove('drop'),
                ondrop: async (e) => {
                    card.classList.remove('drop');
                    const from = +e.dataTransfer.getData('application/x-ch-order');
                    if (!e.dataTransfer.types.includes('application/x-ch-order') || from === i) return;
                    e.preventDefault();
                    const order = node.children.map((c) => c.name);
                    const [m] = order.splice(from, 1);
                    order.splice(i, 0, m);
                    try { await api('board/reorder', {project: B.project, parent: node.path, order}); refresh(); } catch (err) { toast(err.message, 'error'); }
                }},
            h('div', {class: 'chb-thumb'}, k.thumb ? (k.thumb.kind === 'video' ? h('video', {src: k.thumb.url, muted: true, preload: 'metadata',
                onmouseenter: (e) => e.target.play().catch(() => null), onmouseleave: (e) => { e.target.pause(); }}) : h('img', {src: k.thumb.url, loading: 'lazy', draggable: 'false'}))
                : h('span', {class: 'chb-noimg'}, ICON[k.kind] || '📁'), h('span', {class: 'chb-num'}, String(i + 1))),
            h('div', {class: 'chb-card-name'}, h('span', {class: 'chb-dot ' + k.status}), k.name),
            k.note ? h('div', {class: 'chb-card-note'}, k.note) : null,
            h('div', {class: 'chb-card-meta'}, `${k.assets} ${t('pictures')} · ${k.results} ${t('results')}` + (k.children.length ? ` · ${k.children.length} ${t(k.children[0].kind)}` : '')));
            grid.append(card);
        });
        return h('div', {class: 'ch-card chb-board'}, grid,
            h('button', {type: 'button', class: 'ch-btn', onclick: () => toTimeline(node.path)}, t('🎞 Chosen results to the editor timeline, in order')));
    }

    // what happens, the camera, the pictures, the prompt, the sends and the results of the open folder
    function work(n) {
        let saveTimer = null;
        const save = (fields) => { clearTimeout(saveTimer); saveTimer = setTimeout(() => api('board/update', Object.assign({project: B.project, path: n.path}, fields)).then(() => { Object.assign(n, fields); }).catch((e) => toast(e.message, 'error')), 500); };
        const note = h('textarea', {class: 'ch-input chb-note', rows: 3, dir: 'auto', 'data-keep': 'note', placeholder: t('e.g. The crocodile doctor and the detective dog argue in a restaurant'),
            oninput: (e) => save({note: e.target.value})}, n.note || '');
        note.value = n.note || '';
        const chips = h('div', {class: 'chb-chips'}, ...CAMERA.map(([k, label]) => h('button', {type: 'button', class: 'chb-chip' + (n.camera.includes(k) ? ' on' : ''),
            onclick: (e) => { const on = n.camera.includes(k); n.camera = on ? n.camera.filter((x) => x !== k) : n.camera.concat(k); e.target.classList.toggle('on', !on); save({camera: n.camera}); }}, t(label))));
        const promptBox = h('textarea', {class: 'ch-input', rows: 3, dir: 'auto', 'data-keep': 'prompt', oninput: (e) => save({prompt: e.target.value})});
        promptBox.value = n.prompt || '';
        const targetSel = h('select', {class: 'ch-input chb-target', onchange: (e) => { B.target = e.target.value; remember(); }},
            ...Object.keys(C().TARGETS).map((k) => h('option', {value: k, selected: k === B.target, disabled: !C().available(k)}, t(C().TARGETS[k].label))));
        const write = h('button', {type: 'button', class: 'ch-btn', onclick: async (e) => {
            e.currentTarget.disabled = true;
            try { promptBox.value = await writePrompt(n, B.target, note.value); } catch (err) { toast(err.message, 'error'); }
            e.target.disabled = false;
        }}, t('🌐 Write it for'));
        const sends = h('div', {class: 'ch-send-row'}, ...Object.keys(C().TARGETS).map((k) => h('button', {type: 'button', class: 'ch-btn send', disabled: !C().available(k),
            onclick: async (e) => {
                const btn = e.currentTarget;
                btn.disabled = true;
                try { await sendShot(n, k, note.value, promptBox); } catch (err) { toast(err.message, 'error'); }
                btn.disabled = false;
            }}, t(C().TARGETS[k].label))));
        return h('div', {class: 'ch-card chb-work'},
            h('div', {class: 'chb-label'}, t('What happens here (any language)')), note,
            h('div', {class: 'chb-label'}, t('Camera')), chips,
            h('div', {class: 'chb-label'}, t('Pictures (they go in this order: picture 1, 2, 3…)')), assets(n), cast(n),
            h('div', {class: 'chb-label'}, t('Prompt for the send (written from your words; you can change it)')), promptBox,
            h('div', {class: 'ch-send-row'}, write, targetSel),
            h('div', {class: 'chb-label'}, t('Send the pictures and the prompt to')), sends,
            h('div', {class: 'chb-label'}, t('Results')), results(n));
    }

    function dropZone(el, role, n) {
        el.addEventListener('dragover', (e) => {
            const ty = e.dataTransfer.types;
            if (ty.includes('Files') || ty.includes('application/x-ch-character') || ty.includes('application/x-forge-studio-url') || ty.includes('text/uri-list')) {
                if (ty.includes('application/x-ch-asset') && role === 'assets') return;
                e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; el.classList.add('drop');
            }
        });
        el.addEventListener('dragleave', () => el.classList.remove('drop'));
        el.addEventListener('drop', async (e) => {
            const ty = e.dataTransfer.types;
            if (ty.includes('application/x-ch-asset')) return;
            el.classList.remove('drop');
            const character = e.dataTransfer.getData('application/x-ch-character');
            const url = e.dataTransfer.getData('application/x-forge-studio-url') || (e.dataTransfer.getData('text/uri-list') || '').split('\n')[0];
            const files = [...(e.dataTransfer.files || [])];
            if (!character && !url && !files.length) return;
            e.preventDefault(); e.stopPropagation();
            try {
                if (character && role === 'assets') await addTo(n, role, {character});
                else if (files.length) for (const f of files) await addTo(n, role, {file: f});
                else if (url) await addTo(n, role, {url});
                reloadNode();
            } catch (err) { toast(err.message, 'error'); }
        });
    }
    async function addTo(n, role, {character, url, file, label, path}) {
        const f = new FormData();
        f.append('project', B.project); f.append('path', path != null ? path : n.path); f.append('role', role);
        if (character) f.append('character', character);
        if (url) {
            f.append('url', url);
            // a URL the server cannot read as a file (a data: picture, another place): the page sends the file itself
            if (!/file=|\/forge-studio\/media\//.test(url)) {
                const blob = await (await fetch(url)).blob();
                f.append('file', new File([blob], (label || 'picture') + (blob.type.includes('video') ? '.mp4' : '.png'), {type: blob.type}));
            }
        }
        if (file) f.append('file', file, file.name);
        if (label) f.append('label', label);
        return api('board/add', f);
    }

    function assets(n) {
        const row = h('div', {class: 'chb-assets'});
        n.assets.forEach((a, i) => {
            const label = h('input', {class: 'chb-asset-label', dir: 'auto', value: a.label, title: a.label,
                onchange: (e) => api('board/assets', {project: B.project, path: n.path, labels: {[a.file]: e.target.value}}).then(reloadNode).catch((err) => toast(err.message, 'error'))});
            const tile = h('div', {class: 'chb-asset', draggable: 'true',
                ondragstart: (e) => { e.dataTransfer.setData('application/x-ch-asset', String(i)); e.dataTransfer.setData('application/x-forge-studio-url', new URL(a.url, location.href).href); },
                ondragover: (e) => { if (e.dataTransfer.types.includes('application/x-ch-asset')) { e.preventDefault(); tile.classList.add('drop'); } },
                ondragleave: () => tile.classList.remove('drop'),
                ondrop: async (e) => {
                    tile.classList.remove('drop');
                    if (!e.dataTransfer.types.includes('application/x-ch-asset')) return;
                    e.preventDefault(); e.stopPropagation();
                    const from = +e.dataTransfer.getData('application/x-ch-asset');
                    const order = n.assets.map((x) => x.file);
                    const [m] = order.splice(from, 1);
                    order.splice(i, 0, m);
                    try { await api('board/assets', {project: B.project, path: n.path, order}); reloadNode(); } catch (err) { toast(err.message, 'error'); }
                }},
            h('span', {class: 'chb-num'}, String(i + 1)),
            h('img', {src: a.url, loading: 'lazy', draggable: 'false', onclick: () => C().lightbox(a.url, a.kind)}),
            h('button', {type: 'button', class: 'chb-x', title: t('Remove'), onclick: async () => {
                try { await api('board/remove', {project: B.project, path: n.path, role: 'assets', file: a.file}); reloadNode(); } catch (err) { toast(err.message, 'error'); }
            }}, '✕'), label);
            row.append(tile);
        });
        const file = h('input', {type: 'file', accept: 'image/*', multiple: true, style: 'display:none', onchange: async (e) => {
            for (const f of e.target.files) { try { await addTo(n, 'assets', {file: f}); } catch (err) { toast(err.message, 'error'); } }
            reloadNode();
        }});
        row.append(h('button', {type: 'button', class: 'chb-add', onclick: () => file.click()}, t('+ Picture')), file);
        const zone = h('div', {class: 'chb-drop'}, row, h('div', {class: 'ch-sub dim'}, t('Drop pictures here: from Recent, results, the library or your folders')));
        dropZone(zone, 'assets', n);
        return zone;
    }

    function cast(n) {
        if (!B.cast.length) return null;
        const own = B.cast[0].project === B.project;
        return h('div', {class: 'chb-cast'}, h('span', {class: 'ch-sub'}, t('+ Character') + ' · ' + (own ? t('Cast of {0}', B.project) : t('My characters'))),
            h('div', {class: 'chb-cast-row'}, ...B.cast.map((c) => h('button', {type: 'button', class: 'chb-cast-item', title: c.name, draggable: 'true',
                ondragstart: (e) => { e.dataTransfer.setData('application/x-ch-character', c.id); e.dataTransfer.setData('application/x-forge-studio-url', new URL(c.sheet, location.href).href); },
                onclick: async () => { try { await addTo(n, 'assets', {character: c.id}); reloadNode(); } catch (err) { toast(err.message, 'error'); } }},
            h('img', {src: c.sheet, loading: 'lazy', draggable: 'false'}), h('span', {}, c.name)))));
    }

    function results(n) {
        const grid = h('div', {class: 'chb-results'});
        if (!n.results.length) grid.append(h('div', {class: 'ch-sub dim'}, t('Nothing made yet: send the shot, and what you make there comes back here.')));
        for (const r of n.results) {
            const media = r.kind === 'video' ? h('video', {src: r.url, muted: true, loop: true, preload: 'metadata', onmouseenter: (e) => e.target.play().catch(() => null), onmouseleave: (e) => e.target.pause()})
                : h('img', {src: r.url, loading: 'lazy', draggable: 'false'});
            media.addEventListener('click', () => C().lightbox(r.url, r.kind));
            grid.append(h('div', {class: 'chb-result' + (r.chosen ? ' chosen' : ''), draggable: 'true', 'data-ws-media': r.url, 'data-ws-kind': r.kind, 'data-ws-name': r.file,
                ondragstart: (e) => { e.dataTransfer.setData('application/x-forge-studio-url', new URL(r.url, location.href).href); }},
            media,
            h('div', {class: 'chb-result-tools'},
                h('button', {type: 'button', title: r.chosen ? t('Chosen for the timeline') : t('Choose for the timeline'), class: r.chosen ? 'on' : '',
                    onclick: async () => { try { await api('board/choose', {project: B.project, path: n.path, file: r.file}); reloadNode(); } catch (e) { toast(e.message, 'error'); } }}, '★'),
                h('button', {type: 'button', title: t('To the editor timeline'), onclick: () => sendToEditor([new URL(r.url, location.href).href])}, '🎞'),
                window.DLG ? h('button', {type: 'button', title: t('To the Dialogue tab'), onclick: () => window.DLG.send({url: r.url})}, '👄') : null,
                r.kind === 'video' ? h('button', {type: 'button', title: t('Next shot starts from its last frame'), onclick: () => nextFromLast(n, r)}, '⤵') : null,
                h('button', {type: 'button', title: t('Remove'), onclick: async () => {
                    try { await api('board/remove', {project: B.project, path: n.path, role: 'results', file: r.file}); reloadNode(); } catch (e) { toast(e.message, 'error'); }
                }}, '✕'))));
        }
        const zone = h('div', {class: 'chb-drop'}, grid);
        dropZone(zone, 'results', n);
        return zone;
    }

    // ------------------------------------------------------------------ writing and sending

    function videoMode(target) {
        if (target !== 'ingredients' && target !== 'i2v') return '';
        return (C().isLtx() ? 'ltx:' : '') + target;
    }
    async function writePrompt(n, target, words) {
        if (!String(words || '').trim()) throw new Error(t('Write what happens first'));
        toast(t('Writing the prompt…'));
        const d = await api('board/write', {project: B.project, path: n.path, target, idea: words, video_mode: videoMode(target)});
        n.prompt = d.prompt;
        return d.prompt;
    }
    async function sendShot(n, target, words, promptBox) {
        const pictures = n.assets.filter((a) => a.kind === 'image').map((a) => ({url: a.url, name: a.label}));
        if (!pictures.length) throw new Error(t('No pictures in this folder yet'));
        let prompt = promptBox.value.trim();
        if (!prompt && String(words || '').trim()) { prompt = await writePrompt(n, target, words); promptBox.value = prompt; }
        await C().send(target, pictures, prompt);
        api('board/sent', {project: B.project, path: n.path, target}).catch(() => null);
        follow.start({project: B.project, path: n.path, name: n.name, target});
        toast(t('Sent to {0}: results come back to the shot', t(C().TARGETS[target].label)), 'ok');
    }

    function sendToEditor(urls) {
        const FS = window.ForgeStudio;
        if (!FS || !FS.send) { toast(t('Forge Studio is not installed'), 'error'); return; }
        FS.send(urls);
    }
    async function toTimeline(path) {
        try {
            const d = await api('board/timeline?' + q({project: B.project, path}));
            if (!d.paths.length) { toast(t('Nothing in the timeline list'), 'error'); return; }
            sendToEditor(d.paths);
            toast(t('{0} sent to the timeline', d.paths.length), 'ok');
        } catch (e) { toast(e.message, 'error'); }
    }

    /* a video's last frame becomes the first picture of the next folder (made when there is none) */
    async function nextFromLast(n, r) {
        try {
            const blob = await new Promise((resolve, reject) => {
                const v = document.createElement('video');
                v.muted = true; v.preload = 'auto';
                v.onerror = () => reject(new Error('the video could not be read'));
                v.onloadedmetadata = () => { v.currentTime = Math.max(0, v.duration - 0.05); };
                v.onseeked = () => { const c = document.createElement('canvas'); c.width = v.videoWidth; c.height = v.videoHeight; c.getContext('2d').drawImage(v, 0, 0); c.toBlob(resolve, 'image/png'); };
                v.src = r.url;
            });
            const parentPath = n.path.split('/').slice(0, -1).join('/');
            const parent = find(B.tree, parentPath);
            const siblings = parent ? parent.children : [];
            const at = siblings.findIndex((s) => s.path === n.path);
            let next = siblings[at + 1];
            let nextPath = next ? next.path : (await api('board/folder', {project: B.project, parent: parentPath, kind: n.kind === 'project' ? 'shot' : n.kind})).path;
            await addTo(n, 'assets', {file: new File([blob], `${n.name} - last frame.png`, {type: 'image/png'}), label: `${n.name} (last frame)`, path: nextPath});
            toast(t('Added to the next shot: {0}', nextPath), 'ok');
            await refresh();
        } catch (e) { toast(e.message, 'error'); }
    }

    // ------------------------------------------------------------------ the bar that follows a sent shot

    const follow = (() => {
        let F = null, bar = null, timer = null;
        const srcs = () => {
            const pick = (sel) => [...app().querySelectorAll(sel)].filter((m) => !m.closest('.livePreview')).map((m) => m.currentSrc || m.src)
                .filter((s) => s && !s.startsWith('data:') && !s.startsWith('blob:'));
            if (!F) return [];
            if (F.target === 'ingredients' || F.target === 'i2v') return pick('#vs_video video');
            if (F.target === 'native') return pick('#txt2img_gallery img');
            return pick('#img2img_gallery img');
        };
        const stem = (u) => decodeURIComponent(String(u).split('?')[0].split('/').pop() || '').replace(/-sound(?=\.[^.]+$)/, '');
        async function keep(src, quiet) {
            if (!F) return;
            try {
                // Video Studio shows the silent clip, then its copy with sound: the copy replaces the one kept
                if (F.last && /-sound\.[^.]+$/i.test(decodeURIComponent(src)) && stem(src) === stem(F.last.src)) {
                    await api('board/remove', {project: F.project, path: F.path, role: 'results', file: F.last.file}).catch(() => null);
                }
                const d = await addTo(null, 'results', {url: new URL(src, location.href).href, path: F.path});
                F.last = {src, file: d.file};
                if (!quiet) toast(t('Kept in {0}', F.name), 'ok');
                if (B.project === F.project && B.path === F.path) reloadNode();
            } catch (e) { toast(e.message, 'error'); }
        }
        function draw() {
            if (bar) bar.remove();
            if (!F) return;
            const auto = h('input', {type: 'checkbox', checked: F.auto, onchange: (e) => { F.auto = e.target.checked; }});
            bar = h('div', {class: 'chb-follow', dir: he() ? 'rtl' : 'ltr'},
                h('span', {}, '🎬 ' + t('Working on') + ': ', h('b', {}, F.project + ' › ' + (F.path || '').replace(/\//g, ' › '))),
                h('label', {}, auto, ' ', t('Keep new results here')),
                h('button', {type: 'button', class: 'ch-btn small', onclick: () => { const s = srcs(); if (s.length) keep(s[s.length - 1]); }}, t('⤓ Keep the one shown')),
                h('button', {type: 'button', class: 'ch-btn small', onclick: () => { charactersOpenTab('tabs', 'characters'); charactersOpenTab('ch_tabs', 'board'); B.project = F.project; go(F.path); }}, t('↩ Back to the board')),
                h('button', {type: 'button', class: 'ch-btn small', onclick: stop}, '✕'));
            document.body.append(bar);
        }
        function start(shot) {
            F = Object.assign({auto: true, seen: new Set(), last: null}, shot);
            setTimeout(() => { if (F) srcs().forEach((s) => F.seen.add(s)); }, 0);
            draw();
            clearInterval(timer);
            timer = setInterval(() => {
                if (!F) return;
                for (const s of srcs()) {
                    if (F.seen.has(s)) continue;
                    F.seen.add(s);
                    if (F.auto) keep(s);
                }
            }, 2000);
        }
        function stop() { F = null; clearInterval(timer); if (bar) bar.remove(); bar = null; }
        return {start, stop};
    })();

    window.CHBoard = {refresh: () => refresh(), go};

    let started = false;
    const begin = () => {
        if (started || !app().querySelector('#ch_board') || !window.CH) return;
        started = true;
        refresh();
        let lang = he();
        new MutationObserver(() => { if (he() !== lang) { lang = he(); render(); } }).observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    };
    onUiLoaded(begin);
    onUiUpdate(begin);
})();
