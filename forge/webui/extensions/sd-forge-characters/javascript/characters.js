// Characters: helpers shared by the tab's page scripts (characters-app.js, characters-board.js).

function charactersHebrew() {
    return document.documentElement.classList.contains("hebrew-ui-active");
}

// Opens a tab of a gr.Tabs by its id (as Video Studio does: the top tab buttons may be moved into folders).
function charactersOpenTab(tabsId, id) {
    const tabs = (window.gradio_config && window.gradio_config.components || []).find(
        (c) => c.type === "tabs" && c.props && c.props.elem_id === tabsId);
    if (!tabs || !tabs.instance) return false;
    tabs.props.selected = id;
    tabs.instance.$set({selected: id});
    return true;
}

// 🌍: the character's 3D model, kept in Simulation 360's "My objects" (forgecharacters/model3d.py), is stood in
// the world that is open there; with no world open it waits in "Plain shapes and my objects".
async function charactersSendToSim360(payload) {
    if (!payload) return [];
    let data;
    try {
        data = JSON.parse(payload);
    } catch (e) {
        return [];
    }
    const he = charactersHebrew();
    const E = window.Sim360 && window.Sim360.engine;
    if (!E) {
        alert(he ? "Simulation 360 לא מותקן." : "Simulation 360 is not installed.");
        return [];
    }
    charactersOpenTab("tabs", "sim360");
    try {
        // Simulation 360 opens its worlds when its tab is first shown: wait for them (at most 30 s)
        if (window.Sim360.ready) await Promise.race([window.Sim360.ready, new Promise((r) => setTimeout(r, 30000))]);
        await E.library();
        const world = E.name && E.world ? E.world() : null;
        if (world && world.file && !(E.jobs && E.jobs.size)) {
            await E.useKept({id: data.id, name: data.name});
            if (E.say) E.say(he ? `"${data.name}" עומד בעולם` : `"${data.name}" stands in the world`);
        } else {
            E.emit("objects");
            alert(he ? `"${data.name}" נשמר ב"האובייקטים שלי". פתחו פרויקט ועולם ב-Simulation 360 ולחצו עליו ב"Plain shapes and my objects".`
                     : `"${data.name}" is in "My objects". Open a project and a world in Simulation 360 and click it under "Plain shapes and my objects".`);
        }
    } catch (e) {
        alert((he ? "ההעברה ל-Simulation 360 נכשלה: " : "Could not send it to Simulation 360: ") + (e.message || e));
    }
    return [];
}

onUiLoaded(() => {
    const button = gradioApp().querySelector("#ch_to_sim360");
    if (button) {
        button.title = charactersHebrew() ? "שליחת המודל התלת-ממדי ל-Simulation 360" : "Send the 3D model to Simulation 360";
    }
});
