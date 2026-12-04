/* 👄 on the other tabs: the picture or video shown there becomes the face of the next row of the Dialogue tab
 * (dialogue.js: window.DLG.send), in the order sent. On the result buttons of txt2img, img2img and Extras, and under
 * Video Studio's video. Characters, the Storyboard and the Recent viewer call window.DLG.send themselves.
 */
(function () {
    'use strict';
    const app = () => (typeof gradioApp === 'function' ? gradioApp() : document);
    const he = () => document.documentElement.classList.contains('hebrew-ui-active');
    const title = () => (he() ? 'שליחה לדיאלוג (השורה הבאה)' : 'Send to Dialogue (the next row)');

    // the result shown: a video first (AnimateDiff lists a GIF and its MP4), else the big picture, else the chosen one
    function galleryMedia(id) {
        const g = app().querySelector('#' + id);
        if (!g) return null;
        const vid = [...g.querySelectorAll('img, video')].map((e) => e.currentSrc || e.src).find((u) => /\.(mp4|webm|mov)(\?|$)/i.test(u || ''));
        if (vid) return vid;
        const img = g.querySelector('.preview img, img.preview') || g.querySelector('.thumbnail-item.selected img') || g.querySelector('.thumbnail-item img');
        return img && img.src && !img.src.startsWith('data:') ? img.src : null;
    }
    function videoMedia(id) {
        const v = [...app().querySelectorAll(`#${id} video`)].filter((x) => x.currentSrc || x.src).pop();
        return v ? (v.currentSrc || v.src) : null;
    }
    function button(get, cls) {
        return Object.assign(document.createElement('button'), {
            type: 'button', className: cls, textContent: '👄', title: title(),
            onclick: (e) => {
                e.preventDefault();
                const url = get();
                if (!url) return;
                if (window.DLG && window.DLG.send) window.DLG.send({url});
            }});
    }
    function place() {
        for (const tab of ['txt2img', 'img2img', 'extras']) {
            const row = app().querySelector('#image_buttons_' + tab);
            if (row && !row.querySelector('.dlg-send')) row.append(button(() => galleryMedia(tab + '_gallery'), 'lg secondary gradio-button tool dlg-send hebrew-ui-skip'));
        }
        const vs = app().querySelector('#vs_actions');
        if (vs && !vs.querySelector('.dlg-send')) vs.append(button(() => videoMedia('vs_video'), 'lg secondary gradio-button tool dlg-send hebrew-ui-skip'));
        app().querySelectorAll('.dlg-send').forEach((b) => { b.title = title(); });
    }
    onUiLoaded(place);
    onUiUpdate(() => { if (!app().querySelector('#image_buttons_txt2img .dlg-send')) place(); });
})();
