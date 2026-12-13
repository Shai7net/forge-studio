"""The writer's logic without the model: targets, cleaning answers, and what is learned from ratings.

  venv\\Scripts\\python.exe extensions\\hebrew-translator\\tests\\test_prompt_writer.py   (or with pytest)
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import prompt_writer  # noqa: E402
from prompt_writer import memory as pmem, styles  # noqa: E402


def test_targets():
    assert styles.target_for('fs_effects', 'flux') == 'mmaudio'
    assert styles.target_for('fs_music', 'sdxl') == 'ace_music'
    assert styles.target_for("txt2img_prompt", "sd15") == "sd15"
    assert styles.target_for("img2img_prompt", "sdxl", "juggernautXL_v9.safetensors") == "sdxl"
    assert styles.target_for("txt2img_prompt", "sdxl", "ponyDiffusionV6XL.safetensors") == "pony"
    assert styles.target_for("txt2img_prompt", "sdxl", "waiNSFWIllustrious_v140.safetensors") == "booru"
    assert styles.target_for("txt2img_prompt", "flux", "flux3-image-klein") == "flux"
    assert styles.target_for("txt2img_neg_prompt", "flux") == "negative"
    assert styles.target_for("vs_prompt", "sd15", "", "t2v") == "wan_t2v"
    assert styles.target_for("vs_prompt", "sd15", "", "i2v") == "wan_i2v"
    assert styles.target_for("vs_part2", "sd15", "", "i2v") == "wan_i2v"
    assert styles.target_for("txt2img_prompt", "fibo", "FIBO 2.0 Dev (INT8) [063dd39739]") == "fibo"
    assert styles.target_for("img2img_prompt", "fibo", "FIBO 2.0 Dev (INT8) [063dd39739]") == "fibo_edit"
    assert styles.target_for("txt2img_prompt", "fibo", "FIBO 2.0 Edit Turbo (INT8) [1f6fa7c499]") == "fibo_edit"
    assert styles.target_for("txt2img_neg_prompt", "fibo") == "negative"
    assert set(styles.TARGETS) == set(styles.GUIDES) == set(styles.EXAMPLES) == set(styles.FAMILY)


def test_audio_prompts_describe_sound_in_any_language():
    for target in ('mmaudio', 'ace_music'):
        system, turns, user, tags = prompt_writer.compose('дождь по крыше', target)
        assert 'ANY language' in system
        assert 'audible details' in system
        assert user == 'дождь по крыше'
        assert turns and tags == []
    assert 'MMAudio' in styles.system_prompt('mmaudio')
    assert 'ACE-Step' in styles.system_prompt('ace_music')


def test_tidy():
    assert styles.tidy('"a cat, sitting"', "sd15") == "a cat, sitting"
    assert styles.tidy("Prompt: a cat", "flux") == "a cat"
    # the two-line answer: the meaning is shown to the user, the prompt goes into the box
    two = "Meaning: A fox in the snow.\nPrompt: A red fox stands in deep snow."
    assert styles.parse(two) == ("A fox in the snow.", "A red fox stands in deep snow.")
    assert styles.tidy(two, "flux") == "A red fox stands in deep snow."
    assert styles.parse("Meaning: A fox.\nA red fox, snow")[1] == "A red fox, snow"
    assert styles.parse("just a prompt") == ("", "just a prompt")
    # FIBO's caption: JSON across lines (or in a code fence) comes back as valid, readable JSON
    fibo = 'Meaning: A fox.\nPrompt: ```json\n{"short_description": "A fox in snow.",\n "objects": []}\n```'
    assert json.loads(styles.tidy(fibo, "fibo")) == {"short_description": "A fox in snow.", "objects": []}
    try:
        styles.tidy("Prompt: a fox in snow", "fibo")
        raise AssertionError("plain text must not pass as a FIBO caption")
    except ValueError:
        pass
    assert json.loads(styles.example("fibo")[1].split("Prompt: ", 1)[1])["style_medium"] == "photograph"
    # a weight that lost its brackets gets them back; correct ones and times are left alone
    assert styles.tidy("fox in snow:1.2, forest", "sd15") == "(fox in snow:1.2), forest"
    assert styles.tidy("(fox:1.2), at 10:30, forest", "sd15") == "(fox:1.2), at 10:30, forest"
    assert styles.tidy("A fox.\nIt runs.", "flux") == "A fox. It runs."
    assert styles.tidy("a fox\nsnow", "sd15") == "a fox, snow"
    # the user's LoRA tags always come back unchanged
    text, tags = styles.split_tags("שועל בשלג <lora:LCM_SD15:1> ")
    assert text == "שועל בשלג" and tags == ["<lora:LCM_SD15:1>"]
    assert styles.tidy("a fox in snow", "sd15", tags) == "a fox in snow <lora:LCM_SD15:1>"
    assert styles.tidy("a fox <lora:LCM_SD15:1>", "sd15", tags) == "a fox <lora:LCM_SD15:1>"


def test_similarity():
    assert pmem.similarity("נחש מצייר ציור", "נחש מצייר ציור") > 0.99
    assert pmem.similarity("נחש מצייר ציור", "הנחש מצייר ציור יפה") > 0.6
    assert pmem.similarity("נחש מצייר ציור", "סבתא מבשלת קוסקוס") < 0.1


def test_learning(tmp_path):
    mem = pmem.Memory(str(tmp_path / "learned.json"))
    # nothing learned yet: the built-in example, no notes
    examples, notes, avoid, words = mem.lessons("נחש מצייר ציור", "sd15")
    assert examples == [styles.example("sd15")] and notes == [] and avoid == [] and words == []
    assert examples[0][1].startswith("Meaning: A red-haired girl") and "\nPrompt: a red-haired girl" in examples[0][1]

    a = mem.rate("דרקון ישן על ערימת זהב", "sd15", "a dragon", "(sleeping dragon:1.2), gold", 1,
                 meaning="A dragon sleeps on a pile of gold.")
    mem.rate("ינשוף קורא ספר", "sd15", "an owl", "(owl reading:1.2), library", 1)
    mem.rate("נחש בשמש", "flux", "A snake.", "A snake basks in the sun.", 1)  # another family: not an example
    bad = mem.rate("נחש מצייר ציור", "sd15", "a snake, masterpiece", "", -1)
    mem.note(bad["id"], "בלי masterpiece")
    examples, notes, avoid, words = mem.lessons("נחש מצייר ציור", "sd15")
    assert [e[1] for e in examples] == ["Meaning: A dragon sleeps on a pile of gold.\nPrompt: (sleeping dragon:1.2), gold",
                                        "Prompt: (owl reading:1.2), library"]
    assert notes == ["בלי masterpiece"]
    assert avoid == ["a snake, masterpiece"]

    # rating the same entry again changes it instead of adding one; the 👍 keeps the corrected text
    again = mem.rate("דרקון ישן על ערימת זהב", "sd15", "a dragon", "(sleeping dragon:1.3), gold", 1, entry_id=a["id"])
    assert again["id"] == a["id"] and again["final"] == "(sleeping dragon:1.3), gold"
    assert mem.counts() == {"liked": 3, "disliked": 1}

    # kept on disk, and forgotten on request
    mem2 = pmem.Memory(str(tmp_path / "learned.json"))
    assert len(mem2.listing()) == 4
    assert mem2.forget(bad["id"]) and mem2.counts() == {"liked": 3, "disliked": 0}


def test_words(tmp_path):
    assert pmem.glossary_pairs("צב = turtle; ג'חנון = jachnun") == [("צב", "turtle"), ("ג'חנון", "jachnun")]
    assert pmem.glossary_pairs("קצר יותר") == [] and pmem.glossary_pairs("turtle = צב") == []
    assert pmem.mentions("הצב מטפס על עץ", "צב") and pmem.mentions("והצב", "צב")
    assert not pmem.mentions("צבע אדום", "צב") and not pmem.mentions("מצב רוח", "צב")
    assert pmem.mentions("חייל בתחנה מרכזית", "תחנה מרכזית") and pmem.mentions("ובג'חנון", "ג'חנון")

    mem = pmem.Memory(str(tmp_path / "learned.json"))
    bad = mem.rate("הצב מטפס על עץ", "flux", "A deer climbs.", "", -1)
    mem.note(bad["id"], "צב = turtle")
    mixed = mem.rate("סבתא מבשלת ג'חנון", "sd15", "challah", "", -1)
    mem.note(mixed["id"], "ג'חנון = jachnun\nקצר יותר")
    # a word lesson reaches every target whose request has the word, and only those
    *_, words = mem.lessons("צב קטן בים", "wan_t2v")
    assert words == [("צב", "turtle")]
    assert mem.lessons("צבע אדום", "wan_t2v")[3] == []
    examples, notes, avoid, words = mem.lessons("ג'חנון עם ביצה", "sd15")
    assert words == [("ג'חנון", "jachnun")] and notes == ["ג'חנון = jachnun\nקצר יותר"]
    # a note that is only word lessons is not repeated as a general note
    assert mem.lessons("צב", "flux")[1] == []
    system, *_ = prompt_writer.compose("צב קטן", "flux", mem)
    assert "- צב = turtle" in system


def test_compose(tmp_path):
    mem = pmem.Memory(str(tmp_path / "learned.json"))
    system, turns, user, tags = prompt_writer.compose("נחש מצייר ציור <lora:x:0.8>", "wan_t2v", mem, "Faithful")
    assert user == "נחש מצייר ציור" and tags == ["<lora:x:0.8>"]
    assert "Wan 2.2" in system and styles.CREATIVITY["Faithful"] in system and "Meaning:" in system
    assert turns == [styles.example("wan_t2v")]
    # a negative prompt never gets enriched
    system, *_ = prompt_writer.compose("טשטוש", "negative", mem, "Creative")
    assert styles.CREATIVITY["Faithful"] in system and styles.CREATIVITY["Creative"] not in system


def test_broken_file_is_kept(tmp_path):
    path = tmp_path / "learned.json"
    path.write_text("{not json", encoding="utf8")
    mem = pmem.Memory(str(path))
    assert mem.listing() == []
    assert any(p.name.startswith("learned.json.broken-") for p in tmp_path.iterdir())


def test_characters_targets():
    """sd-forge-characters' fields, and Video Studio's Ingredients sub-tab."""
    assert styles.target_for("ch_character", "flux") == "character"
    assert styles.target_for("ch_video", "flux") == "wan_ingredients"
    assert styles.target_for("vs_prompt", "flux", "", "ingredients") == "wan_ingredients"
    assert styles.target_for("vs_prompt", "flux", "", "t2v") == "wan_t2v"
    answer = ('Meaning: a skater girl\nPrompt: ```json\n{"name": "Luna", "appearance": "A skater girl.", '
              '"extra": 1}\n```')
    value = json.loads(styles.tidy(answer, "character"))
    assert list(value) == list(styles.CHARACTER_KEYS) and value["name"] == "Luna" and value["style"] == ""
    try:
        styles.tidy('Prompt: {"name": "Luna"}', "character")
        raise AssertionError("a character without appearance must be refused")
    except ValueError:
        pass
    # Video Studio with an LTX model: LTX targets (long paragraph with the sound), every sub-tab
    assert styles.target_for("vs_prompt", "flux", "", "ltx:t2v") == "ltx_t2v"
    assert styles.target_for("vs_prompt", "flux", "", "ltx:i2v") == "ltx_i2v"
    assert styles.target_for("vs_prompt", "flux", "", "ltx:ltx_audio") == "ltx_i2v"
    assert styles.target_for("vs_prompt", "flux", "", "ltx:ingredients") == "ltx_ingredients"
    assert styles.target_for("vs_part2", "flux", "", "ltx:i2v") == "ltx_i2v"
    assert styles.target_for("ch_video", "flux", "", "ltx:ingredients") == "ltx_ingredients"
    assert styles.target_for("vs_part2", "flux", "", "i2v") == "wan_i2v"
    # Replace video has its own engines whatever video model is chosen
    assert styles.target_for("vs_prompt", "flux", "", "environment") == "video_place"
    assert styles.target_for("vs_prompt", "flux", "", "ltx:object") == "video_object"
    assert styles.target_for("vs_prompt", "flux", "", "replace") == "wan_replace"
    assert styles.target_for("vs_prompt", "flux", "", "ltx:replace") == "wan_replace"
    assert "no skirt" in styles.GUIDES["wan_replace"] and "waltz" in styles.GUIDES["wan_replace"]
    for target in ("character", "wan_ingredients", "ltx_t2v", "ltx_i2v", "ltx_ingredients", "wan_replace",
                   "video_place", "video_object"):
        assert styles.GUIDES[target] and styles.example(target) and styles.FAMILY[target]


def test_strength():
    """The slider under 🌐: 0.1 a literal translation (edits), 0.5 rich, 1 the writer's own ideas."""
    assert [styles.level(v) for v in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)] == [
        "Literal", "Literal", "Faithful", "Faithful", "Rich", "Rich", "Richer", "Richer", "Creative", "Creative"]
    assert styles.level("Faithful") == "Faithful" and styles.level("nonsense") == "Rich"
    assert styles.strength_value(5) == 1.0 and styles.strength_value(0) == 0.1 and styles.strength_value(None) == 0.5
    literal = styles.system_prompt("flux", 0.1)
    assert styles.CREATIVITY["Literal"] in literal and styles.CREATIVITY["Rich"] not in literal
    assert styles.CREATIVITY["Creative"] in styles.system_prompt("flux", 1.0)
    # a negative prompt is translated as it is whatever the strength
    assert styles.CREATIVITY["Creative"] not in styles.system_prompt("negative", 1.0)
    system, turns, user, tags = prompt_writer.compose("ילד עם בלון", "ideogram", None, 0.1, "16:9")
    assert "16:9" in system and styles.CREATIVITY["Literal"] in system and user == "ילד עם בלון"


def test_json_cut_off_by_the_token_limit():
    """FIBO's caption stopped at 320 tokens: "Expecting ',' delimiter" (2026-12-11). Whatever was written whole
    is kept; a quote inside Hebrew words (צה"ל) and a line break inside a string are repaired."""
    full = styles.EXAMPLES["fibo"][1]
    for cut in (700, 701, 750, 900, len(full) - 3):
        value = json.loads(styles.tidy("Meaning: m\nPrompt: " + full[:cut], "fibo"))
        assert value["short_description"].startswith("A red-haired girl"), cut
    # the bookstore poster (2026-12-11): the writer put \' around the shop's name inside a JSON string
    value = styles.load_json_object(r'{"high_level_description": "A poster for a shop named \'דף חדש\', with a cat."}')
    assert value["high_level_description"] == "A poster for a shop named 'דף חדש', with a cat."
    # ... and a key with no value at the end of an element: "desc": "...", ""}
    value = styles.load_json_object(r'{"a": [{"type": "obj", "desc": "A cat on books.", ""}, '
                                    r'{"type": "text", "text": "דף חדש", "desc": "Title.",""}], "b": ["x", "y"]}')
    assert value == {"a": [{"type": "obj", "desc": "A cat on books."}, {"type": "text", "text": "דף חדש",
                                                                          "desc": "Title."}], "b": ["x", "y"]}
    value = styles.load_json_object('chat first {"a": "צה"ל בסיס", "b": "line\nbreak", "c": [1, 2')
    assert value["a"] == 'צה"ל בסיס' and value["b"] == "line\nbreak" and value["c"] == [1, 2]
    try:
        styles.load_json_object("no json here")
        raise AssertionError("an answer without JSON must be refused")
    except ValueError:
        pass


def test_ideogram():
    """Ideogram 4.6: txt2img gets the official caption, img2img the instruction caption, in the verifier's key
    order; the words to draw stay in their language."""
    assert styles.target_for("txt2img_prompt", "ideogram") == "ideogram"
    assert styles.target_for("img2img_prompt", "ideogram") == "ideogram_edit"
    assert styles.target_for("img2img_neg_prompt", "ideogram") == "negative"
    for target in ("ideogram", "ideogram_edit"):
        assert target in styles.JSON_TARGETS and styles.GUIDES[target] and styles.FAMILY[target]
        styles.tidy(styles.example(target)[1], target)  # the built-in example is valid
    caption = json.loads(styles.tidy(
        'Prompt: {"compositional_deconstruction": {"elements": [{"desc": "a cat", "type": "obj", '
        '"bbox": [900, 800, 100, 100]}, {"type": "text", "text": "חתול", "desc": "red sign"}], "background": "room"}, '
        '"style_description": {"photo": "35mm", "medium": "photograph", "lighting": "day", "aesthetics": "calm", '
        '"art_style": "x", "color_palette": ["#abc", "ff0000"]}, "high_level_description": "A cat.", '
        '"aspect_ratio": "1:1"}', "ideogram"))
    assert list(caption) == ["high_level_description", "style_description", "compositional_deconstruction"]
    assert list(caption["style_description"]) == ["aesthetics", "lighting", "photo", "medium", "color_palette"]
    assert caption["style_description"]["color_palette"] == ["#AABBCC", "#FF0000"]
    cat, sign = caption["compositional_deconstruction"]["elements"]
    assert list(cat) == ["type", "bbox", "desc"] and cat["bbox"] == [100, 100, 900, 800]
    assert list(sign) == ["type", "text", "desc"] and sign["text"] == "חתול"
    art = json.loads(styles.tidy('{"high_level_description": "A logo", "style_description": {"medium": '
                                 '"graphic_design", "art_style": "flat", "lighting": "even", "aesthetics": "clean"}, '
                                 '"compositional_deconstruction": {"background": "white", "elements": []}}', "ideogram"))
    assert list(art["style_description"]) == ["aesthetics", "lighting", "medium", "art_style"]
    edit = json.loads(styles.tidy(
        'Prompt: {"target_canvas": {"aspect_ratio": "1:1"}, "instruction_caption": {"style_that_stay_the_same": [], '
        '"high_level_instruction": "The same man with dark skin", "content_change_instructions": [{"desc": '
        '"Change the fair-skinned man from image 1 into a Black man.", "type": '
        '"character_reference:character_modify"}]}}', "ideogram_edit"))
    assert list(edit) == ["instruction_caption"]
    assert list(edit["instruction_caption"]) == ["high_level_instruction"] + list(styles.EDIT_LISTS)
    assert edit["instruction_caption"]["content_change_instructions"][0]["type"] == "character_reference:character_modify"
    # the bookstore poster of 2026-12-11, as Gemma wrote it: the cat and the books glued into one object, and the
    # shop's name only in the description
    source = 'כרזה לחנות ספרים קטנה בשם "דף חדש", חתול ג׳ינג׳י ישן על ערימת ספרים, ולמטה כתוב "פתוח כל יום"'
    books = json.loads(styles.tidy(
        '{"high_level_description":"A poster for a small bookstore named \'דף חדש\', with a ginger cat.",'
        '"compositional_deconstruction":{"background":"A street.","elements":[{"type":"obj","bbox":[200,200,800,800],'
        '"desc":"A ginger cat on books.","type":"obj","bbox":[250,250,750,750],"desc":"A stack of books."},'
        '{"type":"text","bbox":[880,350,950,650],"text":"פתוח כל יום","desc":"Small text at the bottom."}]}}',
        "ideogram", aspect="1:1", source=source))
    found = books["compositional_deconstruction"]["elements"]
    assert [e["desc"] for e in found[:3]] == ["A ginger cat on books.", "A stack of books.", "Small text at the bottom."]
    assert found[3]["type"] == "text" and found[3]["text"] == "דף חדש" and len(found) == 4
    assert styles.quoted('שלט "צה"ל לנצח" ליד ב"דף חדש"') == ['צה"ל לנצח', "דף חדש"]
    # a quoted style the writer translated is not a word to draw
    assert styles.missing_words('בסגנון "ציור שמן"', {"high_level_description": "An oil painting.",
                                                       "compositional_deconstruction": {"elements": []}}) == []
    # the poster of 2026-12-11: the headline's box came as [x1, y1, x2, y2], a tall strip on the left
    poster = json.loads(styles.tidy(
        '{"high_level_description": "A jazz poster", "compositional_deconstruction": {"background": "sea", '
        '"elements": [{"type": "text", "bbox": [250, 150, 750, 300], "text": "ג׳אז על הים", "desc": "Curved '
        'script text in white across the upper middle section."}, {"type": "text", "bbox": [750, 250, 850, 750], '
        '"text": "14-16 באוגוסט", "desc": "Small text centered near the bottom edge."}, {"type": "obj", "bbox": '
        '[300, 300, 700, 700], "desc": "A golden trumpet in the center."}]}}', "ideogram", aspect="2:3"))
    title, date, trumpet = (e["bbox"] for e in poster["compositional_deconstruction"]["elements"])
    # the date is "Small text": its 10%-tall box shrinks to a small line (_text_box), still centered at the bottom;
    # the trumpet, touching the title, moves 15 down to leave a gap (_clear_of_text)
    assert title == [150, 250, 300, 750] and date == [783, 250, 817, 750] and trumpet == [315, 300, 715, 700]
    # the lighthouse edit of 2026-12-11 at strength 0.1: no person in the user's words, yet "the woman from image 1"
    snow = json.loads(styles.tidy(
        '{"instruction_caption":{"high_level_instruction":"Change the rain in image 1 to snow","content_change_'
        'instructions":[{"type":"background_variation","desc":"Change the rain in image 1 to falling snow."}],'
        '"content_that_stay_the_same":[{"type":"character_reference:character_same","desc":"The woman from image 1: '
        'her face, hair, pose and place in the frame."},{"type":"background_reference","desc":"The cliff of image 1."}],'
        '"style_change_instructions":[],"style_that_stay_the_same":[]}}', "ideogram_edit",
        source="Make it snow instead of rain. Keep everything else the same."))["instruction_caption"]
    assert [e["type"] for e in snow["content_that_stay_the_same"]] == ["background_reference", "layout_reference"]
    # a person the user did name stays
    coat = json.loads(styles.tidy(
        '{"instruction_caption":{"high_level_instruction":"The old man from image 1 in a red raincoat",'
        '"content_change_instructions":[{"type":"object_reference:object_modify","desc":"Change the raincoat of the '
        'old man in image 1 to red."}],"content_that_stay_the_same":[{"type":"character_reference:character_same",'
        '"desc":"The old man from image 1."}]}}', "ideogram_edit", source="תצבע את המעיל של הזקן באדום"))
    assert coat["instruction_caption"]["content_that_stay_the_same"] == [
        {"type": "character_reference:character_same", "desc": "The old man from image 1."}]
    # the film poster of 2026-12-11 (16:9): "a big title at the top" came 5% tall and 10% wide, "a small line at the
    # bottom" a narrow strip in the left corner
    film = {"high_level_description": "A film poster", "compositional_deconstruction": {"background": "sea", "elements": [
        {"type": "obj", "bbox": [100, 100, 400, 400], "desc": "A tall lighthouse."},
        {"type": "text", "bbox": [50, 50, 100, 150], "text": "THE LAST KEEPER",
         "desc": "A big, elegant serif title positioned at the top of the poster."},
        {"type": "text", "bbox": [800, 50, 900, 100], "text": "IN CINEMAS THIS WINTER",
         "desc": "A small line of text positioned at the bottom of the poster."},
        {"type": "text", "bbox": [100, 700, 160, 950], "text": "12.24", "desc": "Small date in the bottom right corner."}]}}
    for aspect in ("16:9", "21:9", "1:1", "2:3"):
        lighthouse, title, line, date = json.loads(styles.tidy(json.dumps(film), "ideogram", aspect=aspect))[
            "compositional_deconstruction"]["elements"]
        ratio = styles._ratio(aspect)
        # the lighthouse stands tall below the title, on the left where the writer put it
        y1, x1, y2, x2 = lighthouse["bbox"]
        assert y1 >= title["bbox"][2] and x2 <= 500, aspect
        assert (x2 - x1) / ((y2 - y1) * ratio) < 0.5, aspect  # narrower than half its height, in pixels
        held = lambda e: (e["bbox"][3] - e["bbox"][1]) >= 0.8 * len(e["text"]) * styles.GLYPH * (
            e["bbox"][2] - e["bbox"][0]) * ratio  # wide enough for its letters
        assert all(held(e) for e in (title, line, date)), aspect
        assert title["bbox"][2] <= 260 and abs(title["bbox"][1] + title["bbox"][3] - 1000) <= 2, aspect  # top, centered
        assert line["bbox"][0] >= 780 and line["bbox"][2] - line["bbox"][0] < title["bbox"][2] - title["bbox"][0]
        assert date["bbox"][0] >= 780 and date["bbox"][3] >= 900, aspect  # moved down, kept on the right
    # a thing goes to the side its desc names, its size kept; "in his right hand" is not a place
    things = json.loads(styles.tidy(json.dumps({"high_level_description": "A banner", "compositional_deconstruction": {
        "background": "a table", "elements": [
            {"type": "obj", "bbox": [650, 250, 950, 750], "desc": "A cup of coffee on the right side of the table."},
            {"type": "obj", "bbox": [200, 300, 900, 600], "desc": "An old man holding a lantern in his right hand."},
            {"type": "obj", "bbox": [100, 100, 300, 300], "desc": "A small seagull in the bottom right corner."}]}}),
        "ideogram", aspect="21:9"))["compositional_deconstruction"]["elements"]
    # (the cup's box fits "right side" better with its axes swapped, so _oriented already turned it)
    cup, man, gull = (e["bbox"] for e in things)
    assert cup == [250, 650, 750, 950] and gull == [760, 760, 960, 960]
    assert man[1] + man[3] == 900 and man[2] == 900  # made a standing person's shape, but not moved right
    # the keeper stood on the bottom line of the film poster: he moves up off it; a picture behind a title stays
    keeper, line, sky, title = json.loads(styles.tidy(json.dumps({"high_level_description": "A poster",
        "compositional_deconstruction": {"background": "sea", "elements": [
            {"type": "obj", "bbox": [700, 500, 900, 600], "desc": "A small figure of an old keeper."},
            {"type": "text", "bbox": [875, 308, 925, 692], "text": "IN CINEMAS THIS WINTER", "desc": "A small line at the bottom."},
            {"type": "obj", "bbox": [50, 100, 450, 900], "desc": "A wide stormy sky."},
            {"type": "text", "bbox": [100, 100, 250, 900], "text": "THE LAST KEEPER", "desc": "A big title at the top."}]}}),
        "ideogram", aspect="16:9"))["compositional_deconstruction"]["elements"]
    y1, x1, y2, x2 = keeper["bbox"]
    assert y2 <= line["bbox"][0] and (x2 - x1) / ((y2 - y1) * styles._ratio("16:9")) < 0.5  # off the line, standing
    assert sky["bbox"] == [50, 100, 450, 900]
    # things in their own shape and size on a wide picture (2026-12-11): the writer's boxes are square in its numbers
    def pixels(box, aspect):
        y1, x1, y2, x2 = box
        return (x2 - x1) / ((y2 - y1) * styles._ratio(aspect)), (x2 - x1) * (y2 - y1) / 1e6
    scene = {"high_level_description": "A rainy street at night with a woman and a red car", "compositional_deconstruction": {
        "background": "a street", "elements": [
            {"type": "obj", "bbox": [300, 400, 700, 600], "desc": "A woman standing under an umbrella, in a long coat."},
            {"type": "obj", "bbox": [500, 50, 900, 250], "desc": "A red vintage car parked by the curb."},
            {"type": "obj", "bbox": [100, 700, 300, 900], "desc": "A huge full moon over the roofs."},
            {"type": "obj", "bbox": [200, 50, 800, 550], "desc": "A distant bird flying."},
            {"type": "obj", "bbox": [100, 100, 300, 900], "desc": "A wide band of storm clouds."},
            {"type": "obj", "bbox": [600, 600, 700, 700], "desc": "A man sitting on a bench, reading."}]}}
    woman, car, moon, bird, clouds, sitting = (e["bbox"] for e in json.loads(styles.tidy(json.dumps(scene), "ideogram",
                                               aspect="16:9"))["compositional_deconstruction"]["elements"])
    assert 0.3 < pixels(woman, "16:9")[0] < 0.5 and abs(woman[2] - 700) <= 10  # tall, her feet where they were
    assert pixels(woman, "16:9")[1] >= 0.099  # the main subject: at least a tenth of the picture
    assert 1.8 < pixels(car, "16:9")[0] < 2.6  # long and low
    assert pixels(moon, "16:9")[1] >= 0.149 and 0.8 < pixels(moon, "16:9")[0] < 1.25  # "huge": 15%, round
    assert pixels(bird, "16:9")[1] <= 0.026  # "distant": small
    assert clouds == [100, 100, 300, 900]  # a thing without a known shape keeps the writer's box
    assert 0.6 < pixels(sitting, "16:9")[0] < 0.95  # sitting: wider than standing
    # a box already in the thing's shape is left alone, and the first word of the desc names the thing
    assert json.loads(styles.tidy(json.dumps({"high_level_description": "A cup", "compositional_deconstruction": {
        "background": "a table", "elements": [{"type": "obj", "bbox": [350, 350, 650, 700],
                                               "desc": "A cup of coffee on a wooden table."}]}}), "ideogram",
        aspect="1:1"))["compositional_deconstruction"]["elements"][0]["bbox"] == [350, 350, 650, 700]
    assert styles._shape_of("A small figure of an old lighthouse keeper")[1] == "figure"
    assert styles._shape_of("A cup of coffee on a wooden table")[1] == "cup"
    assert styles._shape_of("A manhole cover")[0] is None
    tall_title = (lambda b: b[2] - b[0])(json.loads(styles.tidy(json.dumps(film), "ideogram", aspect="16:9"))[
        "compositional_deconstruction"]["elements"][1]["bbox"])
    assert 120 <= tall_title <= 200  # 12-20% of a wide picture's height
    for broken, target in (('{"style_description": {}}', "ideogram"), ('{"instruction_caption": {}}', "ideogram_edit")):
        try:
            styles.tidy(broken, target)
            raise AssertionError(f"an empty {target} caption must be refused")
        except ValueError:
            pass


def test_the_log_folder_is_made(tmp_path):
    """A new installation has no data/ folder (it is not in the repository): the writer makes it, and a log that
    cannot be written does not stop it."""
    import subprocess
    from prompt_writer import llama
    path = tmp_path / "not" / "there" / "llama-server.log"
    writer = llama.LlamaWriter("llama-server", "model.gguf", str(path))
    for line in ("one", "two"):
        with writer._open_log() as log:
            log.write(line)
    assert path.read_text(encoding="utf8") == "onetwo"
    (tmp_path / "file").write_text("", encoding="utf8")
    blocked = llama.LlamaWriter("llama-server", "model.gguf", str(tmp_path / "file" / "llama-server.log"))
    assert blocked._open_log() == subprocess.DEVNULL
    assert llama.LlamaWriter("llama-server", "model.gguf")._open_log() == subprocess.DEVNULL


if __name__ == "__main__":  # Forge's venv has no pytest
    import inspect
    import pathlib
    import tempfile

    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            with tempfile.TemporaryDirectory() as tmp:
                fn(*([pathlib.Path(tmp)] if inspect.signature(fn).parameters else []))
            print(f"ok  {name}")
