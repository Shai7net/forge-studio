// The result's button bar (under the picture of txt2img, img2img and Extras): one row of square buttons of one size.
// style.css dissolves the groups Gradio wraps the buttons in; here the Panorama and HakuImg accordions are marked so
// each shows as one square with its icon, its options dropping down as a small menu. A click elsewhere closes the
// menu, and so does a click on one of its buttons (the picture is sent, the menu has done its job).
(function () {
    'use strict';
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const KINDS = [[/panorama/i, 'pano', 'Panorama (360 viewer)'], [/haku/i, 'haku', 'HakuImg (layers and effects)']];

    function mark() {
        for (const bar of app().querySelectorAll('[id^="image_buttons_"].image-buttons')) {
            bar.classList.add('ws-bar');
            for (const acc of bar.querySelectorAll(':scope > .gradio-accordion:not(.ws-acc)')) {
                const label = acc.querySelector(':scope > .label-wrap');
                if (!label) continue;
                const kind = KINDS.find(([re]) => re.test(label.textContent || ''));
                if (!kind) continue;
                acc.classList.add('ws-acc', 'ws-acc-' + kind[1]);
                label.title = kind[2];
                label.setAttribute('role', 'button');
                label.setAttribute('aria-label', kind[2]);
                // Panorama's own script makes its box 100% wide while open; the square stays a square
                new MutationObserver(() => { if (acc.style.flex) acc.style.flex = ''; }).observe(acc, {attributes: true, attributeFilter: ['style']});
                acc.addEventListener('click', (e) => {
                    const b = e.target.closest('button');
                    if (b && !b.closest('.label-wrap') && label.classList.contains('open')) setTimeout(() => { if (label.classList.contains('open')) label.click(); }, 150);
                });
            }
        }
    }

    document.addEventListener('pointerdown', (e) => {
        for (const label of app().querySelectorAll('.ws-acc > .label-wrap.open')) {
            if (!label.parentElement.contains(e.target)) label.click();
        }
    }, true);

    let queued = false;
    const soon = () => { if (queued) return; queued = true; setTimeout(() => { queued = false; mark(); }, 300); };
    onUiLoaded(mark);
    onUiUpdate(soon);
})();
