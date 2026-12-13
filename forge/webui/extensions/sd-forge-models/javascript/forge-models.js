/* ⬇ Models: download the models from inside Forge.
 *
 * One window lists every model group of installer/models.json: what it is for, how much there is to fetch, where each
 * file goes and comes from. A press on Download fetches it in the background with a bar, the speed and the time left;
 * Stop keeps what is there and the next press goes on from it. Models whose makers ask for an account (FLUX 3,
 * Ideogram) open three steps with one field for the Hugging Face token, pasted once.
 *
 * Other tabs point here: window.forgeModels.open('flux3') opens the window on a group, and any
 * <div class="fm-card" data-group="flux3" data-unless="ideogram"></div> turns into a small "not installed yet" card
 * until that group (or one of data-unless) is here.
 *
 * Every text is English here; Hebrew and the other languages come from forge-hebrew-ui's dictionary. */
(function () {
    'use strict';
    const SECTIONS = ['Pictures', 'Video', 'Control', 'Helpers'];
    const TOKEN_PAGE = 'https://huggingface.co/settings/tokens/new?tokenType=read';
    let state = null, failed = '', dialog = null, timer = null, loading = false;
    let stepsFor = null;      // the group whose account steps are open
    let stepsNote = '';       // what went wrong with the last token
    let busy = '';            // the group a request is out for
    let spaceFor = null;      // {group, bytes, free}: there was no room for it
    const openFiles = new Set(), used = new Set();
    let seenDone = null;      // groups finished before this page looked

    // ------------------------------------------------------------------ words
    function T(text, ...values) {
        const ui = window.hebrewUi;
        let out = text;
        if (ui && ui.isActive()) out = (ui.language() === 'he' ? ui.lookup(text) : ui.text(text)) || text;
        return out.replace(/\{(\d)\}/g, (_, i) => values[+i]);
    }
    const rtl = () => !!(window.hebrewUi && window.hebrewUi.isActive() && window.hebrewUi.direction() === 'rtl');
    const GB = 2 ** 30, MB = 2 ** 20;
    const size = (n) => n >= 0.95 * GB ? `${(n / GB).toFixed(n < 9.95 * GB ? 1 : 0)} GB` : `${Math.max(1, Math.round(n / MB))} MB`;
    const exact = (n) => `${(n / GB).toFixed(2)} GB`;
    function clock(seconds) {
        const m = Math.round(seconds / 60);
        if (seconds < 60) return T('less than a minute left');
        if (m < 60) return T('about {0} min left', m);
        return T('about {0} h {1} min left', Math.floor(m / 60), m % 60);
    }
    function h(tag, attrs, ...kids) {
        const e = document.createElement(tag);
        for (const [k, v] of Object.entries(attrs || {})) {
            if (v == null || v === false) continue;
            if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
            else if (k === 'class') e.className = v;
            else e.setAttribute(k, v === true ? '' : v);
        }
        for (const c of kids.flat()) if (c != null && c !== false) e.append(c);
        return e;
    }
    const ltr = (text) => h('bdi', {dir: 'ltr'}, text);
    const link = (href, text) => h('a', {href, target: '_blank', rel: 'noopener noreferrer'}, text, ' ↗');

    // ------------------------------------------------------------------ the server
    async function ask(path, body) {
        const r = await fetch(`./forge-models/${path}`, body === undefined ? {cache: 'no-store'} : {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
        const data = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
        return data;
    }
    function take(next) {
        state = next;
        failed = '';
        if (seenDone === null) seenDone = new Set(next.done);
        for (const id of next.done) {
            if (seenDone.has(id)) continue;
            seenDone.add(id);
            arrived(id);
        }
        for (const id of [...seenDone]) if (!next.done.includes(id)) seenDone.delete(id);
    }
    async function refresh() {
        if (loading) return;
        loading = true;
        try { take(await ask('state')); } catch (e) { failed = e.message; }
        loading = false;
        draw();
        plan();
    }
    function plan() {
        clearTimeout(timer);
        const working = state && (state.now || state.waiting.length);
        if (working) timer = setTimeout(refresh, document.hidden ? 4000 : 1000);
        else if (failed && (dialog || !state)) timer = setTimeout(refresh, 5000);   // a page opened before Forge was ready
    }
    // the new files are in Forge's lists: the page's own lists read them again
    function arrived(id) {
        const g = state.groups.find((x) => x.id === id);
        if (g && g.checkpoint) gradioApp().querySelectorAll('#refresh_sd_model_checkpoint').forEach((b) => b.click());
        window.dispatchEvent(new CustomEvent('forge-models-installed', {detail: {group: id}}));
    }
    async function send(path, group, extra) {
        busy = group || path;
        draw();
        let answer = null;
        try {
            answer = await ask(path, {group, ...extra});
            take(answer.state);
        } catch (e) { failed = e.message; }
        busy = '';
        return answer;
    }
    async function download(id) {
        spaceFor = null;
        stepsNote = '';
        const answer = await send('start', id);
        if (answer && !answer.ok) {
            if (answer.need === 'space') spaceFor = {group: id, bytes: answer.bytes, free: answer.free};
            else if (answer.need === 'network') failed = T('Hugging Face did not answer. Check the connection and press again.');
            else {
                stepsFor = id;
                stepsNote = answer.need === 'license' ? 'license' : (state.token.saved ? 'token' : '');
            }
        } else if (answer) stepsFor = null;
        draw();
        plan();
        if (stepsFor === id) reveal(id);
    }
    async function saveToken(id, field) {
        const value = field.value.trim();
        if (!value) { field.focus(); return; }
        const answer = await send('token', id, {token: value});
        if (!answer) { draw(); return; }
        if (answer.ok) { await download(id); return; }
        stepsNote = answer.need === 'token' ? 'refused' : answer.need;
        draw();
        reveal(id);
    }
    async function stop(id) { await send('stop', id); draw(); plan(); }
    async function forget() { await send('forget'); draw(); }

    function useCheckpoint(g) {
        used.add(g.id);
        selectCheckpoint(g.checkpoint);
        close();
    }

    // ------------------------------------------------------------------ the window
    function chip(g) {
        const now = state.now && state.now.group === g.id;
        if (now) return h('span', {class: 'fm-chip work'}, T('Downloading'));
        if (state.waiting.includes(g.id)) return h('span', {class: 'fm-chip work'}, T('Waiting its turn'));
        if (g.installed) return h('span', {class: 'fm-chip ok'}, '✓ ', T('Ready'));
        if (g.begun || (g.files_here && !g.runtime_ready)) return h('span', {class: 'fm-chip part'}, T('Partly here'));
        return null;
    }
    function action(g) {
        const off = busy !== '';
        if ((state.now && state.now.group === g.id) || state.waiting.includes(g.id)) {
            const ending = state.now && state.now.group === g.id && state.now.phase === 'stopping';
            return h('button', {type: 'button', class: 'fm-btn', disabled: off || ending, onclick: () => stop(g.id)},
                T(ending ? 'Stopping…' : state.waiting.includes(g.id) ? 'Cancel' : 'Stop'));
        }
        if (g.installed) {
            return g.checkpoint && state.done.includes(g.id) && !used.has(g.id)
                ? h('button', {type: 'button', class: 'fm-btn main', onclick: () => useCheckpoint(g)}, T('Use it now')) : null;
        }
        if (stepsFor === g.id) return null;   // the steps hold the button now
        const left = g.left + g.runtime_bytes;
        return h('button', {type: 'button', class: 'fm-btn get', disabled: off, onclick: () => download(g.id)},
            T(busy === g.id ? 'Checking…' : g.files_here ? 'Set up' : g.begun ? 'Go on' : 'Download'), ' ', ltr(size(left)));
    }
    function progress(g) {
        const now = state.now;
        if (!now || now.group !== g.id) return null;
        const share = now.total ? Math.min(1, now.done / now.total) : 0;
        const begins = now.phase === 'start' && !now.done;   // between two files the numbers stay where they were
        const moves = now.phase === 'download' || (now.phase === 'start' && !begins);
        const open = now.phase === 'setup' || begins;
        const words = now.phase === 'setup' ? [T(now.file), ' · ', T('a few minutes')]
            : now.phase === 'check' ? [T('Checking the file'), ' ', ltr(now.file), ' ', ltr(`${Math.round((now.checked || 0) * 100)}%`)]
                : now.phase === 'stopping' ? [T('Stopping…')]
                    : begins ? [T('Starting…')]
                        : [ltr(`${exact(now.done)} / ${exact(now.total)}`), now.speed ? [' · ', ltr(`${(now.speed / MB).toFixed(1)} MB/s`)] : '',
                            now.left != null ? ' · ' + clock(now.left) : ''];
        return h('div', {class: 'fm-progress'},
            h('div', {class: 'fm-bar' + (open ? ' open' : ''), role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100,
                'aria-valuenow': open ? null : Math.round(share * 100), 'aria-label': T(g.name)},
            h('i', {style: open ? null : `width:${(share * 100).toFixed(1)}%`})),
            h('div', {class: 'fm-line'}, h('span', {}, ...words),
                moves ? h('b', {}, ltr(`${Math.floor(share * 100)}%`)) : null),
            moves && now.count > 1
                ? h('div', {class: 'fm-file'}, T('File {0} of {1}:', now.index, now.count), ' ', ltr(now.file)) : null);
    }
    function problem(g) {
        if (spaceFor && spaceFor.group === g.id) {
            return h('div', {class: 'fm-note bad'}, T('Not enough room on the disk: {0} are needed (with 2 GB to spare), {1} are free.',
                size(spaceFor.bytes), size(spaceFor.free)));
        }
        const p = state.problems[g.id];
        if (!p || stepsFor === g.id) return null;
        const words = {
            stopped: 'Stopped. What was downloaded stays, and the next press goes on from there.',
            network: 'The connection broke. What was downloaded stays: press again to go on.',
            space: 'The disk is full. Make room and press again to go on.',
            token: 'Hugging Face asked for a token: press the button again for the steps.',
            license: 'The license of this model is not accepted yet: press the button again for the steps.',
        }[p.kind];
        return h('div', {class: 'fm-note' + (p.kind === 'stopped' ? '' : ' bad')}, words ? T(words) : [T('It did not work:'), ' ', ltr(p.text)]);
    }
    function steps(g) {
        if (stepsFor !== g.id) return null;
        const saved = state.token.saved && stepsNote === 'license';
        const field = h('input', {type: 'password', class: 'fm-token', autocomplete: 'off', spellcheck: 'false', dir: 'ltr',
            placeholder: 'hf_…', 'aria-label': T('Hugging Face token')});
        field.addEventListener('keydown', (e) => { if (e.key === 'Enter') saveToken(g.id, field); });
        const note = {
            refused: 'Hugging Face did not accept this token. Copy it again: it starts with hf_',
            token: 'The saved token does not work any more. Make a new one.',
            license: 'Your token works. Only the license is missing: accept it on the model’s page.',
            network: 'Hugging Face did not answer. Check the connection and press again.',
        }[stepsNote];
        return h('div', {class: 'fm-steps'},
            h('p', {}, T('This model is free, but its maker gives it only to people who accept its license on Hugging Face (a free account). You do this once.')),
            note ? h('div', {class: 'fm-note bad', role: 'alert'}, T(note)) : null,
            h('ol', {},
                h('li', {class: saved ? 'next' : ''}, link(g.license_page, T('Open the model’s page')), ' ', T('and press “Agree and access repository”.')),
                saved ? null : h('li', {}, link(TOKEN_PAGE, T('Make a token')), ' ', T('give it any name, press “Create token”, then “Copy”.')),
                saved ? null : h('li', {}, T('Paste it here:'), h('div', {class: 'fm-row'}, field,
                    h('button', {type: 'button', class: 'fm-btn main', disabled: busy !== '', onclick: () => saveToken(g.id, field)},
                        T(busy ? 'Checking…' : 'Save and download'))))),
            saved ? h('div', {class: 'fm-row'},
                h('button', {type: 'button', class: 'fm-btn main', disabled: busy !== '', onclick: () => download(g.id)},
                    T(busy ? 'Checking…' : 'I accepted it: download')),
                h('button', {type: 'button', class: 'fm-btn quiet', onclick: () => { stepsNote = ''; draw(); reveal(g.id); }}, T('Use another token'))) : null,
            h('p', {class: 'fm-small'}, T('The token stays on this computer, and it is sent to huggingface.co only. All models that need one share it.')));
    }
    function files(g) {
        const open = openFiles.has(g.id);
        const line = h('button', {type: 'button', class: 'fm-more', 'aria-expanded': String(open),
            onclick: () => { open ? openFiles.delete(g.id) : openFiles.add(g.id); draw(); }},
        (open ? '▾ ' : '▸ ') + T('What it downloads'));
        if (!open) return line;
        return [line, h('div', {class: 'fm-files', dir: 'ltr'}, g.files.map((f) => h('div', {class: 'fm-f' + (f.here ? ' here' : '')},
            h('span', {class: 'fm-mark'}, f.here ? '✓' : '·'),
            h('span', {class: 'fm-dest', title: f.dest}, f.dest),
            h('span', {class: 'fm-size'}, f.bytes ? size(f.bytes) : '<1 MB'),
            h('span', {class: 'fm-from'}, f.license ? f.license + ' · ' : '', link(f.page, f.page.replace(/^https:\/\//, ''))))))];
    }
    function row(g) {
        return h('section', {class: 'fm-group' + (g.installed ? ' have' : ''), 'data-group': g.id},
            h('div', {class: 'fm-head'},
                h('div', {class: 'fm-what'}, h('div', {class: 'fm-name'}, T(g.name), ' ', chip(g)),
                    h('div', {class: 'fm-why'}, T(g.why))),
                h('div', {class: 'fm-do'}, action(g))),
            progress(g), problem(g),
            g.installed && g.then && state.done.includes(g.id) ? h('div', {class: 'fm-note good'}, T(g.then)) : null,
            steps(g), files(g));
    }
    function body() {
        if (!state) {
            return h('div', {class: 'fm-note' + (failed ? ' bad' : '')}, failed ? failed : T('Reading the list…'));
        }
        const out = [];
        if (failed) out.push(h('div', {class: 'fm-note bad', role: 'alert'}, failed));
        for (const s of SECTIONS) {
            const groups = state.groups.filter((g) => (SECTIONS.includes(g.section) ? g.section : 'Helpers') === s);
            if (groups.length) out.push(h('h3', {}, T(s)), ...groups.map(row));
        }
        out.push(h('p', {class: 'fm-small'}, T('LTX 2.3, MiniMax-H3 and the larger Wan files are downloaded in Video Studio, under Models.')));
        if (state.token.saved) {
            out.push(h('p', {class: 'fm-small'}, state.token.account
                ? T('Hugging Face token saved ({0}).', state.token.account) : T('A Hugging Face token is saved.'), ' ',
            h('button', {type: 'button', class: 'fm-btn quiet', disabled: busy !== '', onclick: forget}, T('Forget it'))));
        }
        return out;
    }
    let drawn = '';
    // what the window is made of, without the numbers that move every second
    function frame() {
        const ui = window.hebrewUi && window.hebrewUi.isActive() ? window.hebrewUi.language() : 'en';
        const now = state && state.now, id = now && now.group;
        const groups = state && state.groups.map((g) => g.id === id ? [g.id, g.files.map((f) => f.here)] : g);
        return JSON.stringify([groups, now && [id, now.phase === 'stopping'], state && [state.waiting, state.problems, state.done, state.token],
            failed, stepsFor, stepsNote, busy, spaceFor, [...openFiles], [...used], ui]);
    }
    function draw() {
        cards();
        buttons();
        if (!dialog) return;
        const look = frame();
        if (look === drawn) {
            // only the bar moves: the buttons stay the same elements, so a press on Stop is never lost
            const g = state && state.now && state.groups.find((x) => x.id === state.now.group);
            const bar = g && dialog.querySelector(`.fm-group[data-group="${g.id}"] .fm-progress`);
            if (bar) bar.replaceWith(progress(g));
            if (state) dialog.querySelector('.fm-free bdi')?.replaceChildren(size(state.free));
            return;
        }
        drawn = look;
        const box = dialog.querySelector('.fm-body');
        const old = box.querySelector('.fm-token');
        const typed = old ? old.value : '', focused = old && document.activeElement === old, at = box.scrollTop;
        const held = !focused && box.contains(document.activeElement) ? document.activeElement : null;
        const back = held && [held.closest('[data-group]')?.dataset.group, held.className];
        dialog.dir = rtl() ? 'rtl' : 'ltr';
        dialog.querySelector('.fm-title').textContent = T('Models');
        dialog.querySelector('.fm-free').replaceChildren(...(state ? [T('Free on the disk:'), ' ', ltr(size(state.free))] : []));
        dialog.querySelector('.fm-x').title = T('Close');
        box.replaceChildren(...[body()].flat());
        const field = box.querySelector('.fm-token');
        if (field && stepsNote !== 'refused') field.value = typed;
        if (field && focused) field.focus();
        if (back && back[0]) {
            box.querySelector(`[data-group="${back[0]}"] ${'.' + back[1].trim().split(/\s+/).join('.')}`)?.focus({preventScroll: true});
        }
        box.scrollTop = at;
    }
    function reveal(id) {
        requestAnimationFrame(() => {
            const el = dialog && dialog.querySelector(`.fm-group[data-group="${id}"]`);
            if (!el) return;
            el.scrollIntoView({block: 'nearest'});
            const field = el.querySelector('.fm-token');
            if (field) field.focus({preventScroll: true});
        });
    }
    let before = null;
    function close() {
        if (!dialog) return;
        dialog.parentElement.remove();
        dialog = null;
        drawn = '';
        stepsFor = null;
        stepsNote = '';
        spaceFor = null;
        document.removeEventListener('keydown', keys, true);
        if (before && before.isConnected) before.focus({preventScroll: true});
        before = null;
    }
    function keys(e) {
        if (!dialog) return;
        if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); close(); return; }
        if (e.key !== 'Tab') return;
        const all = [...dialog.querySelectorAll('button:not([disabled]), a[href], input')];
        const first = all[0], last = all[all.length - 1], inside = dialog.contains(document.activeElement);
        if (e.shiftKey && (document.activeElement === first || !inside)) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && (document.activeElement === last || !inside)) { e.preventDefault(); first.focus(); }
    }
    async function open(id) {
        if (!dialog) {
            before = document.activeElement;
            dialog = h('div', {class: 'fm-window hebrew-ui-skip', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'fm-title'},
                h('header', {}, h('h2', {class: 'fm-title', id: 'fm-title'}, ''), h('span', {class: 'fm-free'}),
                    h('button', {type: 'button', class: 'fm-x', 'aria-label': 'Close', onclick: close}, '✕')),
                h('div', {class: 'fm-body'}));
            const veil = h('div', {class: 'fm-veil hebrew-ui-skip', onmousedown: (e) => { if (e.target === veil) close(); }}, dialog);
            document.body.append(veil);
            document.addEventListener('keydown', keys, true);
            drawn = '';
            draw();
            dialog.querySelector('.fm-x').focus();
        }
        await refresh();
        if (!id || !dialog || !state) return;
        const el = dialog.querySelector(`.fm-group[data-group="${id}"]`);
        if (el) {
            el.scrollIntoView({block: 'center'});
            el.classList.add('look');
            setTimeout(() => el.classList.remove('look'), 1600);
        }
    }

    // ------------------------------------------------------------------ in the page: the button and the cards
    function working() {
        const now = state && state.now;
        return now && now.total && now.phase !== 'setup' ? Math.floor(100 * now.done / now.total) : null;
    }
    function buttons() {
        const share = working(), on = !!(state && state.now);
        const text = on ? `⬇ ${share == null ? '…' : share + '%'}` : '⬇ ' + T('Models');
        const homes = [...document.querySelectorAll('.ws-ckpt')];
        const bar = gradioApp().querySelector('#quicksettings');
        if (bar) homes.push(bar);
        for (const home of homes) {
            let b = home.querySelector(':scope > .fm-open');
            if (!b) {
                b = h('button', {type: 'button', class: 'fm-open hebrew-ui-skip', onclick: () => open()});
                home.append(b);
            }
            if (b.textContent !== text) b.textContent = text;
            const tip = T('Download more models');
            if (b.title !== tip) b.title = tip;
            b.classList.toggle('work', on);
        }
    }
    function cards() {
        for (const c of gradioApp().querySelectorAll('.fm-card')) {
            const g = state && state.groups.find((x) => x.id === c.dataset.group);
            const unless = (c.dataset.unless || '').split(',').filter(Boolean);
            const hide = !g || g.installed || state.groups.some((x) => unless.includes(x.id) && x.installed);
            c.classList.toggle('on', !hide);
            c.classList.add('hebrew-ui-skip');
            if (hide) { if (c.childElementCount) c.replaceChildren(); c.dataset.look = ''; continue; }
            const now = state.now && state.now.group === g.id, share = working();
            const look = [g.left, now, share, T('Models')].join('|');
            if (c.dataset.look === look) continue;
            c.dataset.look = look;
            c.dir = rtl() ? 'rtl' : 'ltr';
            c.replaceChildren(
                h('span', {class: 'fm-card-text'}, h('b', {}, T('{0} is not installed yet.', T(g.name))), ' ',
                    T(c.dataset.why || g.why)),
                h('button', {type: 'button', class: 'fm-btn main', onclick: () => open(g.id)},
                    now ? `⬇ ${share == null ? '…' : share + '%'}` : ['⬇ ', T('Get it'), ' ', ltr(size(g.left + g.runtime_bytes))]));
        }
    }

    window.forgeModels = {open, refresh, installed: (id) => !!(state && state.groups.find((g) => g.id === id && g.installed))};
    onUiLoaded(() => {
        refresh();
        let was = '';
        // the tabs move the checkpoint row about, and the language can change: a light look now and then
        setInterval(() => {
            if (document.hidden) return;
            const ui = window.hebrewUi && window.hebrewUi.isActive() ? window.hebrewUi.language() : 'en';
            const missing = [...document.querySelectorAll('.ws-ckpt')].some((e) => !e.querySelector(':scope > .fm-open'));
            if (ui !== was || missing) { was = ui; draw(); }
        }, 1000);
    });
})();
