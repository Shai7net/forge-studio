(function() {
    let models = [];
    let active = false;
    const KEY = 'forge-ideogram46-denoise';

    function component(id, props) {
        const c = window.gradio_config?.components?.find(c => c.props?.elem_id === id);
        if (!c) return null;
        if (props) {
            Object.assign(c.props, props);
            c.props.value_is_output = true;
            c.instance?.$set(props);
        }
        return c;
    }

    async function titles() {
        const response = await fetch('./ideogram46/checkpoints');
        models = (await response.json()).models || [];
        return models.map(m => m.title);
    }

    function selected(title) {
        const base = String(title || '').split(' [')[0];
        return models.find(m => m.title === title || m.title.split(' [')[0] === base);
    }

    function rememberDenoise() {
        const c = component('img2img_denoising_strength');
        if (c) localStorage.setItem(KEY, String(c.props.value));
    }

    function restoreDenoise() {
        const value = Number(localStorage.getItem(KEY));
        if (Number.isFinite(value)) component('img2img_denoising_strength', {value: value});
        localStorage.removeItem(KEY);
    }

    function shown(show) {
        document.body.classList.toggle('ideogram46-active', show);
        if (show && !active) {
            rememberDenoise();
            component('img2img_denoising_strength', {value: 1.0});
        } else if (!show && active) {
            restoreDenoise();
        }
        active = show;
    }

    onUiLoaded(function() {
        shown(false);
        if (!window.modelDefaults) return;
        window.modelDefaults.register({
            name: 'Ideogram 4.6',
            titles: titles,
            preset: function(title) {
                const model = selected(title);
                return model ? model.defaults : {sampler: 'Euler', steps: 12, cfg: 1, width: 1024, height: 1024};
            },
            enabled: function() { return !(window.opts && window.opts.ideogram46_auto_defaults === false); },
            shown: shown,
        });
    });
})();
