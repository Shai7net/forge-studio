// Run the real shared checkpoint defaults and Ideogram browser scripts together.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const components = [];
function add(id, value) {
    const props = {elem_id: id, value};
    const component = {props, instance: {$set: update => Object.assign(props, update)}};
    components.push(component);
    return component;
}
const checkpoint = add('setting_sd_model_checkpoint', 'SD 1.5');
for (const tab of ['txt2img', 'img2img']) {
    add(tab + '_styles', ['LCM shortcut']);
    add(tab + '_prompt', 'A subject');
    add(tab + '_neg_prompt', '');
    add(tab + '_sampling', 'LCM');
    add(tab + '_steps', 8);
    add(tab + '_cfg_scale', 1.5);
    add(tab + '_width', 512);
    add(tab + '_height', 512);
}
add('img2img_denoising_strength', 0.6);

const values = new Map();
const callbacks = [];
const timeouts = [];
const polls = [];
const title = 'Ideogram 4.6 Dev (INT8) [065b12b2cc]';
const ctx = {
    window: {gradio_config: {components}, opts: {ideogram46_auto_defaults: true}},
    document: {body: {classList: {toggle() {}}}, getElementById: () => null, querySelectorAll: () => []},
    localStorage: {
        getItem: key => values.has(key) ? values.get(key) : null,
        setItem: (key, value) => values.set(key, value),
        removeItem: key => values.delete(key),
    },
    onUiLoaded: fn => callbacks.push(fn),
    onUiUpdate: () => {},
    setTimeout: fn => { timeouts.push(fn); },
    setInterval: fn => { polls.push(fn); },
    fetch: async url => ({ok: true, json: async () => {
        if (url.includes('/forge-workflow/family')) return {family: url.includes('Ideogram') ? 'ideogram' : 'sd1'};
        if (url.includes('/forge-workflow/catalog')) return {loras: [{name: 'LCM_SD15', alias: 'LCM_SD15', family: 'sd1'}],
            styles: {'LCM shortcut': {prompt: '<lora:LCM_SD15:1>'}}};
        return {models: [{title, defaults: {sampler: 'Euler', steps: 12, cfg: 1, width: 1024, height: 1024}}]};
    }}),
    console,
};
vm.createContext(ctx);
const shared = path.resolve(__dirname, '../../forge-tab-presets/javascript/model-defaults.js');
const workflow = path.resolve(__dirname, '../../forge-tab-presets/javascript/workflow-assists.js');
const ideogram = path.resolve(__dirname, '../javascript/ideogram46.js');
vm.runInContext(fs.readFileSync(shared, 'utf8'), ctx);
vm.runInContext(fs.readFileSync(ideogram, 'utf8'), ctx);
vm.runInContext(fs.readFileSync(workflow, 'utf8'), ctx);

async function tickAll() {
    for (const fn of polls) await fn();
}

(async () => {
    for (const fn of callbacks) await fn();
    timeouts.forEach(fn => fn());
    await ctx.window.modelDefaults.refresh();
    await new Promise(resolve => setImmediate(resolve));
    await tickAll();

    checkpoint.props.value = title;
    await tickAll();
    await tickAll(); // LCM polling must not overwrite the Ideogram preset later.
    for (const tab of ['txt2img', 'img2img']) {
        const get = field => components.find(c => c.props.elem_id === tab + '_' + field).props.value;
        assert.equal(get('sampling'), 'Euler');
        assert.equal(get('steps'), 12);
        assert.equal(get('cfg_scale'), 1);
        assert.equal(get('width'), 1024);
        assert.equal(get('height'), 1024);
    }
    assert.deepEqual(Array.from(components.find(c => c.props.elem_id === 'txt2img_styles').props.value), []);
    assert.equal(ctx.window.forgeWorkflow.state().family, 'ideogram');
    assert.equal(components.find(c => c.props.elem_id === 'img2img_denoising_strength').props.value, 1);

    checkpoint.props.value = 'SD 1.5';
    await tickAll();
    for (const tab of ['txt2img', 'img2img']) {
        const get = field => components.find(c => c.props.elem_id === tab + '_' + field).props.value;
        assert.equal(get('sampling'), 'LCM');
        assert.equal(get('steps'), 8);
        assert.equal(get('cfg_scale'), 1.5);
        assert.equal(get('width'), 512);
        assert.equal(get('height'), 512);
    }
    assert.equal(components.find(c => c.props.elem_id === 'img2img_denoising_strength').props.value, 0.6);
    console.log('Ideogram automatic sampling defaults and SD restoration passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
