/* The real checkpoint selector moves between the Generate columns; its loading state moves with it. */
(function () {
    'use strict';
    const T = text => window.hebrewUi?.isActive() ? window.hebrewUi.lookup(text) || text : text;
    const labels = {loading:'Loading checkpoint…',ready:'Checkpoint ready',error:'Checkpoint failed to load',
                    idle:'Checkpoint is not loaded',unknown:'Checkpoint status unavailable'};
    let control = null, wanted = '', pending = false, report = null, fetching = false, remoteTimer = null;
    const app = () => typeof gradioApp === 'function' ? gradioApp() : document;
    function selection() {
        const choices = (window.gradio_config?.components || []).filter(c => c.props?.elem_id === 'setting_sd_model_checkpoint');
        const real = choices.find(c => c.props.label === 'Stable Diffusion checkpoint') || choices.find(c => c.props.value);
        if (typeof real?.props.value === 'string') return real.props.value;
        const input = control?.querySelector('input');
        return input && input !== document.activeElement ? input.value : wanted;
    }
    function stateFor(status, selected, changing) {
        if (!status) return changing ? 'loading' : 'unknown';
        const matches = !selected || (status.aliases || [status.selected]).includes(selected);
        if (!matches) return changing ? 'loading' : 'unknown';
        if (changing && status.state === 'idle' && status.target !== status.selected) return 'loading';
        return labels[status.state] ? status.state : 'unknown';
    }
    function attribute(el, name, value) { if (el.getAttribute(name) !== value) el.setAttribute(name, value); }
    function text(el, value) {
        if (el && el.textContent !== value) el.textContent = value;
    }
    function render() {
        if (!control?.isConnected) return;
        const state = stateFor(report, wanted, pending), host = control.closest('.ws-ckpt');
        attribute(control, 'aria-busy', String(state === 'loading'));
        if (!host) return;
        attribute(host, 'data-model-state', state);
        attribute(host, 'title', T(labels[state]));
        text(host.querySelector('.ws-ckpt-title'), T('Checkpoint model'));
        let status = host.querySelector('.ws-ckpt-status');
        if (!status) {
            status = document.createElement('span');
            status.className = 'ws-ckpt-status hebrew-ui-skip';
            status.setAttribute('role', 'status');
            status.setAttribute('aria-live', 'polite');
            host.append(status);
        }
        text(status, T(labels[state]));
    }
    function schedule(delay) { clearTimeout(remoteTimer); remoteTimer = setTimeout(refresh, delay); }
    async function refresh() {
        if (!control || fetching) return;
        if (document.hidden) { schedule(5000); return; }
        fetching = true;
        const abort = new AbortController(), timeout = setTimeout(() => abort.abort(), 8000);
        try {
            const response = await fetch('/forge-workspace/checkpoint-status', {cache:'no-store',signal:abort.signal});
            if (!response.ok) throw Error('Checkpoint status unavailable');
            report = await response.json();
            const state = stateFor(report, wanted, pending);
            if (state === 'ready' || state === 'error') pending = false;
        } catch (_) {
            report = {state:'unknown',selected:wanted,aliases:[wanted]};
        } finally {
            clearTimeout(timeout);fetching = false;render();
            schedule(stateFor(report,wanted,pending) === 'loading' ? 400 : 5000);
        }
    }
    function tick() {
        if (!control?.isConnected || document.hidden) return;
        const selected = selection();
        if (selected !== wanted) {
            wanted = selected;pending = true;report = null;schedule(0);
        }
        render();
    }
    let timer = null;
    window.forgeWorkspaceCheckpointStatus = {
        stateFor,
        bind(node) {
            if (!node) return;
            control = node;wanted = selection();
            if (!timer) timer = setInterval(tick,250);
            schedule(0);render();
        },
    };
    document.addEventListener('visibilitychange', () => { if (!document.hidden) { tick();schedule(0); } });
})();
