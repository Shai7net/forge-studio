"""What each model wants to read, and the instructions the writer gets for it.

A target is the kind of prompt to write: the field it goes into and the model behind it decide it (see
`target_for`). Everything here is plain text, so it can be read and tuned without touching the code.
"""

import re

TARGETS = {
    "sd15": "SD 1.5",
    "sdxl": "SDXL",
    "pony": "Pony (SDXL)",
    "booru": "Illustrious / anime (SDXL)",
    "flux": "FLUX",
    "wan_t2v": "Wan video, from text",
    "wan_i2v": "Wan video, from a picture",
    "fibo": "FIBO 2.0 (structured JSON)",
    "fibo_edit": "FIBO 2.0 edit",
    "ideogram": "Ideogram 4.6 (structured JSON)",
    "ideogram_edit": "Ideogram 4.6 edit (JSON instruction)",
    "negative": "Negative prompt",
    "character": "Character for a reference sheet (JSON)",
    "wan_replace": "Replace a character in a video",
    "video_place": "Replace the place of a video",
    "video_object": "Replace or add an object in a video",
    "first_frame": "The first frame of a video (FLUX)",
    "ltx_t2v": "LTX video, from text",
    "ltx_i2v": "LTX video, from a picture",
    "ltx_ingredients": "LTX video from ingredient pictures",
    "wan_ingredients": "Wan video from ingredient pictures",
    "mmaudio": "MMAudio sound effects",
    "ace_music": "ACE-Step instrumental music",
}

# targets that write alike: a liked example of one teaches the others in its family a little
FAMILY = {"sd15": "tags", "sdxl": "mixed", "pony": "booru", "booru": "booru", "flux": "prose",
          "wan_t2v": "video", "wan_i2v": "video", "fibo": "json", "fibo_edit": "edit", "negative": "negative",
          "character": "character", "wan_ingredients": "video", "mmaudio": "sound", "ace_music": "music",
          "ltx_t2v": "ltx", "ltx_i2v": "ltx", "ltx_ingredients": "ltx", "wan_replace": "replace",
          "video_place": "place", "video_object": "object",
          "first_frame": "prose", "ideogram": "ideogram", "ideogram_edit": "ideogram_edit"}

# targets whose answer is one JSON object (longer answers: they get more tokens and fewer learned examples)
JSON_TARGETS = ("fibo", "character", "ideogram", "ideogram_edit")

# How much the writer adds, from the strength slider under 🌐 (0.1 to 1). Each level covers up to its number.
CREATIVITY = {
    "Literal": "Translate the user's words literally and add NOTHING: no style, light, camera, quality or detail "
               "words they did not write, no new objects. An instruction stays an instruction in the same form "
               "(\"change the man's shirt to red\" becomes \"Change the man's shirt to red.\"). Ignore any word count "
               "given below: the prompt is as short as the user's words. In a JSON caption, include only the "
               "subjects, objects and text the user named, each with a short description.",
    "Faithful": "Add as little as possible: translate the idea into clear prompt English and add only the words "
                "the target model needs (for example its style and quality words). Invent nothing.",
    "Rich": "Make the idea concrete and visual: how the subject looks, what exactly happens, where, the light, the "
            "framing and the style. Add only details that serve the idea; no new characters, objects or story.",
    "Richer": "Make the idea vivid and complete: concrete looks, materials and colors, a deliberate composition, the "
              "light and the setting, and a few fitting details that make the scene believable (in a JSON caption: "
              "secondary objects and props that belong in this scene). Never change what the user asked for.",
    "Creative": "Turn the idea into a striking picture: choose a strong composition, lighting, setting and style "
                "that make it memorable, and add details that enrich it (in a JSON caption: populate the scene with "
                "believable secondary subjects, props and signs with real text, in the foreground, the middle and "
                "the background). Never change what the user asked for.",
}
LEVELS = ((0.2, "Literal"), (0.4, "Faithful"), (0.6, "Rich"), (0.8, "Richer"), (1.0, "Creative"))
LEVEL_STRENGTH = {"Literal": 0.1, "Faithful": 0.3, "Rich": 0.5, "Richer": 0.7, "Creative": 1.0}


def strength_value(creativity):
    """The strength (0.1 to 1) of a slider value or of a level's name ("Rich"); 0.5 when unknown."""
    if isinstance(creativity, str):
        if creativity in LEVEL_STRENGTH:
            return LEVEL_STRENGTH[creativity]
        try:
            creativity = float(creativity)
        except ValueError:
            return 0.5
    try:
        value = float(creativity)
    except (TypeError, ValueError):
        return 0.5
    return 0.5 if value != value else min(1.0, max(0.1, value))


def level(creativity):
    """The level's name for a strength or a name."""
    value = strength_value(creativity)
    return next(name for top, name in LEVELS if value <= top + 1e-9)

BASE = """You write prompts for AI image and video generators. The user describes an idea, usually in Hebrew (sometimes English or a mix). Understand it the way a native Hebrew speaker means it, including slang, idioms and words with two meanings, and write ONE prompt in English for the target model described below.

Rules:
- Keep everything the user asked for: the subject, the action, how many, colors, mood, place, style. Never drop a detail and never change the meaning.
- {creativity}
- If the user names a style (photo, anime, oil painting, 3D, Pixar...) keep it. If not, choose the style that suits the idea.
- Keep <lora:...> tags, (word:1.2) weights and English words the user wrote exactly as they are.
- Real people, brands and places keep their names, correctly spelled in English.

Answer in exactly two lines:
Meaning: a plain, literal English translation of the user's words, word by word, adding nothing (check each word: which animal, food, object or place it names).
Prompt: the prompt, built on that meaning. No quotes, no explanation, no Hebrew.

Target model: {target}
{guide}"""

GUIDES = {
    "mmaudio": "MMAudio makes sound effects. Translate any input language into concise natural English describing ONLY what is heard: the sound source, action, material, rhythm, distance, acoustic environment and timing, when specified. Preserve the requested sequence and number of events. Do not add music, speech, visual details, camera directions or unrelated sounds. One or two sentences, no quality tags.",
    "ace_music": "ACE-Step makes instrumental music. Translate any input language into a compact English music caption: genre, instruments, mood, tempo or BPM, rhythm, energy, texture and arrangement when specified. Preserve named instruments and requested changes. No camera directions, visual description, lyrics or vocals unless explicitly requested. Do not invent a new genre or instruments. One paragraph, under 70 words.",
    "sd15": """Stable Diffusion 1.5 reads short comma-separated phrases, and the first phrases matter most (about 75 tokens). Write 15 to 35 phrases on one line: the main subject and its action first, then details of the subject, the setting, the lighting, the camera and composition, the art style, and at the end a few quality words (masterpiece, best quality, highly detailed). No full sentences.""",
    "sdxl": """SDXL understands one short descriptive sentence followed by comma-separated details. Write one clear sentence about the subject and what it does, then 8 to 20 comma-separated details: setting, lighting, composition, style and a few quality words. One line, under 75 words.""",
    "pony": """A Pony Diffusion (SDXL) model trained on booru tags. Start with "score_9, score_8_up, score_7_up," then write comma-separated booru-style tags: the subject count (1girl, 1boy, 2girls, no humans...), the character's features, clothing, action and pose, the setting, the lighting, the framing (close-up, cowboy shot, full body...). One line, no sentences.""",
    "booru": """An Illustrious / NoobAI style anime model (SDXL) trained on booru tags. Start with "masterpiece, best quality," then comma-separated booru-style tags: the subject count (1girl, 1boy, solo, no humans...), features, clothing, action and pose, setting, lighting and framing. One line, no sentences.""",
    "flux": """FLUX reads natural language with a strong text encoder. Write 2 to 4 flowing sentences of plain descriptive English, 40 to 90 words: the subject and its action, how it looks, the setting, the light and the mood, then the camera or medium and the style. No tag lists, no weights, no quality words like "masterpiece". Text that must appear in the picture goes in double quotes.""",
    "wan_t2v": """Wan 2.2, a video model that makes a 5 second clip from text. Write one paragraph of 50 to 110 words in the present tense describing ONE continuous shot: who or what is in it and how it looks, then exactly what moves and how, in order, with clear motion verbs, then the camera (static, slow push-in, tracking shot, pan, orbit...), the setting, the light and the style. Describe motion over time, not a still picture. No cuts, no lists, no quality tags.""",
    "wan_i2v": """Wan 2.2, a video model that animates the user's own picture (the first frame is given). Write one paragraph of 40 to 90 words in the present tense: mostly what moves and how, in order, with clear motion verbs, and what the camera does (static, slow push-in, tracking shot, pan, orbit...). Name the subject briefly so the motion is clear, but do not describe the picture at length. ONE continuous shot: no cuts, no lists, no quality tags.""",
    "negative": """A negative prompt: things the picture must NOT contain. Translate what the user lists into short comma-separated English phrases on one line. Add nothing they did not ask for.""",
    # Bria's FIBO is trained on structured captions (VGL); the fields are the ones of its own prompt-to-JSON writer
    "fibo": """FIBO 2.0 (Bria) was trained on structured JSON captions and follows them far more exactly than plain text. After "Prompt:" write ONE valid JSON object (double quotes, no comments, no markdown) with these keys:
"short_description": one sentence with the whole picture;
"objects": a list, one entry per subject or important thing, each {"description", "location" (where in the frame), "relative_size", "appearance_details"};
"background_setting": the place and what is behind;
"lighting": {"conditions", "direction"};
"aesthetics": {"composition", "mood_atmosphere"};
"photographic_characteristics": {"camera_angle", "focus"};
"style_medium": photograph, oil painting, 3D render...;
"artistic_style": a few words.
Only when the user asks for written words in the picture, add "text_render": a list of {"text" (exactly as asked, in its own language), "location", "color", "font"}. No other keys.""",
    # Characters (sd-forge-characters): the character itself; the sheet prompt around it is assembled by the tab
    "character": """A character design for a professional character reference sheet (front, side and back views, facial rotations, a close-up), drawn by FLUX 3 from the description. After "Prompt:" write ONE valid JSON object (double quotes, no comments, no markdown) with exactly these keys:
"name": a short first name that fits (keep the name if the user gave one);
"summary": one short English line: who the character is;
"appearance": 3 to 5 sentences that start with "a" or "an": age, gender, build, skin, face, eyes, hair and its style, the usual expression, then EVERY piece of clothing and accessory with its exact color and material, and how the personality shows in the face and posture. Concrete, visual words only; everything must be drawable from the front, the side and the back;
"style": the rendering style: keep the user's (anime, realistic photo, Pixar, clay...); if they name none, "Premium stylized 3D animation, polished cinematic rendering";
"avoid": comma-separated things that must not appear, always including: different faces, inconsistent clothing, extra limbs, distorted anatomy, skeleton overlays, text, cropped body.""",
    # Video Studio's Text to Video: the video prompt becomes the picture of its opening moment, which FLUX 3 draws
    # before the video model animates it (asked by Video Studio itself, field "vs_first_frame")
    "first_frame": """The user gives the description of a video shot (in any language). Write the prompt for ONE still picture: the very first moment of that shot, which an image model (FLUX) draws and a video model then animates. 40 to 90 words of flowing English: who and what is in the frame, how they look (faces, hair, clothes, colors, materials), their pose at the very start of the action (about to move, not mid-blur; nothing that happens later, no "then", "begins to" or "toward the camera"), each subject exactly once, the place and the background, the light and the time of day, the framing taken from the camera words (wide, medium, close-up, low angle...) and the style. No motion over time, no camera moves, no sound, no cuts, no quality tags.""",
    # Video Studio's Replace a character (Wan 2.2 Animate, with either video model chosen): the motion comes from the
    # video, so the words only describe who appears. "Dance a waltz" drew a flowing white gown on a girl in trousers
    # (2026-11-11); describing her real clothes, with "no dress", removed it.
    "video_place": """The people of a filmed video stay exactly as they are and the place around them is drawn anew. Write ONE paragraph of 25 to 60 words that describes ONLY the new place, from near to far: what the ground under their feet is (wet sand, snow, cobblestones...), what stands at the sides and behind, the sky or the ceiling, the light with its direction and color, the weather and what moves there (waves, falling snow, steam). Concrete looks, materials and colors. Never write a person, an animal that was not asked for, an action of the people, a camera word, a command ("replace", "change") or a quality tag.""",
    "video_object": """One thing in a filmed video is replaced by a new one, or a new thing is added. Write ONLY the new object as a noun phrase of 6 to 25 words that starts with "a" or "an": what it is, its color, material, shape and one or two visible details ("a bright red raincoat with a glossy surface and silver snaps"). When the user says where it goes or who holds or wears it, end with that. No sentence, no command ("replace", "change", "add"), nothing about the old object, the place, the light or the camera. When the user only asks to remove something, name that thing in a few words.""",
    "wan_replace": """The video model puts the character(s) from the user's picture into the motion of a person in a video: the movement, the camera and the place come from the video. Write one paragraph of 40 to 90 words that describes ONLY who appears, as the picture shows them: for each character, who it is (a young woman, an upright Dalmatian...), face and hair, then EVERY piece of clothing and footwear with its color, and the style (the picture's: 3D animation, photo...). Then one short clause on what they do (dance together, walk, talk) and the place in plain words. Never name a dance style, an occasion or a role that suggests a costume (waltz, ballet, wedding, ball, princess); when the character wears trousers or shorts, say "no dress, no skirt". No camera words, no quality tags.""",
    # LTX-2.3 (Video Studio): Lightricks' prompting guide - one detailed chronological paragraph; sound is generated too
    "ltx_t2v": """LTX-2.3 makes the video and its sound together, from a long, precise description. Write ONE flowing paragraph of 90 to 180 words in the present tense, in chronological order, as one continuous shot: start with the main action, then the exact movements and gestures, how the people and things look, the place and the background, the camera (angle and movement: static, slow push-in, tracking shot, orbit, handheld...), the light and the colors, and any change during the shot. End with the sound: the ambient sound, the sound effects and any music, and every spoken line in double quotes, saying who speaks and how (\"she whispers: ...\"); spoken words stay in the language the user wants them spoken. No lists, no cuts, no quality tags, no negative words. Everything seen comes from the words, so describe the subjects fully.""",
    "ltx_i2v": """LTX-2.3 makes the video and its sound together, from a long, precise description. Write ONE flowing paragraph of 90 to 180 words in the present tense, in chronological order, as one continuous shot: start with the main action, then the exact movements and gestures, how the people and things look, the place and the background, the camera (angle and movement: static, slow push-in, tracking shot, orbit, handheld...), the light and the colors, and any change during the shot. End with the sound: the ambient sound, the sound effects and any music, and every spoken line in double quotes, saying who speaks and how (\"she whispers: ...\"); spoken words stay in the language the user wants them spoken. No lists, no cuts, no quality tags, no negative words. The user's picture is the first frame: name the subjects briefly as they are in it and spend the words on what moves and what is heard.""",
    "ltx_ingredients": """LTX-2.3 makes the video and its sound together, from a long, precise description. Write ONE flowing paragraph of 90 to 180 words in the present tense, in chronological order, as one continuous shot: start with the main action, then the exact movements and gestures, how the people and things look, the place and the background, the camera (angle and movement: static, slow push-in, tracking shot, orbit, handheld...), the light and the colors, and any change during the shot. End with the sound: the ambient sound, the sound effects and any music, and every spoken line in double quotes, saying who speaks and how (\"she whispers: ...\"); spoken words stay in the language the user wants them spoken. No lists, no cuts, no quality tags, no negative words. FLUX 3 first draws the opening frame from the user's pictures: name each pictured character or thing as "the <2-6 word look> from picture N" (picture 1 when there is one) and keep the pictures' style.""",
    "wan_ingredients": """Wan 2.2 makes a 5 second video of characters and things the user gives as pictures: FLUX 3 first draws the opening frame from those pictures, then Wan animates it. Write one paragraph of 60 to 110 words in the present tense describing ONE continuous shot. Name each pictured character or thing as "the <2-6 word look> from picture N" (picture 1 when there is one; the user may say "the character", "him", "her" or a name), then the setting, exactly what they do in order with clear motion verbs, their expressions, what the camera does (tracking shot, slow push-in, orbit, low angle...), the light and the time of day, and the style (keep the pictures' style; if a style is given below, end with it). Describe motion over time, not a still picture. No cuts, no lists, no quality tags.""",
    "fibo_edit": """FIBO 2.0 Edit changes the user's own picture. Write ONE direct English instruction in the imperative, 1 to 3 sentences: exactly what to change, how it should look after, and what must stay as it is ("keep the face, the pose and the background unchanged"). Do not describe the whole picture. When several reference pictures are used, call them <image_1>, <image_2>... in the user's order.""",
    # Ideogram 4.6: the caption schema and rules of Ideogram's own open-source magic prompt (ideogram-oss/ideogram4.6,
    # src/ideogram4/magic_prompt_system_prompts/text_to_image_v1.txt, Apache-2.0), shortened for a small writer.
    # Key order matters to the model; tidy_ideogram puts every key in its place whatever order the writer used.
    "ideogram": """Ideogram 4.6 follows a structured JSON caption far more exactly than plain text. After "Prompt:" write ONE minified JSON object on one line (double quotes, no markdown, no comments) with these keys, in this order:
"high_level_description": one sentence (two at most, under 50 words) that starts with the subject: the subject(s), the medium and the overall composition. Real people, brands, characters and places by their full names.
"style_description": {"aesthetics": a few mood and look words, "lighting": the light, then for a photo "photo": camera, lens and framing, and "medium": "photograph"; for anything else "medium": "illustration", "3d_render", "painting" or "graphic_design", and "art_style": the style in a few words; last, optionally, "color_palette": up to 8 uppercase #RRGGBB colors of the picture}.
"compositional_deconstruction": {"background": ..., "elements": [...]}.
- background: the scene's shell only: walls, the floor or ground and its state (wet, sandy, snowy), the sky, weather, horizon, distant scenery, blurred crowds, the scene's light. Never furniture, people, animals or objects that could be placed: those are elements.
- elements: one entry per subject or placeable thing. A single subject (a person, an animal, a car, a building) is ONE element; its parts go in its desc. {"type":"obj","bbox":[y1,x1,y2,x2],"desc":"..."}, and for every piece of written text {"type":"text","bbox":[y1,x1,y2,x2],"text":"the exact words","desc":"..."}. bbox: 0-1000 from the top-left corner, y first, for the target aspect ratio given below; leave bbox out for crowds, fields of flowers or particles. desc: 20 to 60 words that start with what it is and say where the user put it ("on the right"): for a person skin tone, hair, every garment with its color, expression, pose, a held object; for a thing its shape, material and color. No shadows, no camera words, no "vibrant/stunning/glowing" in a desc.
- Layout: picture the real shape. Bands: top y 40-250, middle 300-700, bottom 780-960; across: left x 40-330, center 330-670, right 670-960. A title or headline is centered unless the user says otherwise, spans most of the width (x about 100-900) and is 12-20% of the height on a wide picture; a small line (tagline, date, credits) is 4-7% of the height and as wide as its words need. The main subject gets a big box, a subject the user calls small a small one. A box has the thing's own shape on this picture: a standing person or a tower is tall and narrow, a car or a boat long and low. In an eye-level scene whatever stands on the ground (people, cars, animals, tables) has the bottom of its box in the lower half, the nearer the lower and bigger; only the sky, birds, the sun or moon and far things sit high.
- Text: the "text" value holds the exact characters to draw, in the user's own language (Hebrew stays Hebrew, never translated or transliterated), \\n between lines. Everything else is English. Every quoted phrase the user wrote is a text element. Inside other strings write names of signs in single quotes, never double quotes.
- Every person, animal and object the user names is an element of its own, and every quoted phrase a text element: count what the user named and check the list before you answer. A subject resting on something (a cat on books) is its own element next to it.
- Be concrete: one value for everything, never "or", "such as", "various", "maybe".
- A photo with no style asked: an everyday phone-photo look, natural daylight, neutral white balance, an off-center framing; never "warm" for the light.
- A transparent background: "background":"transparent background" and "on a transparent background" in the high_level_description.""",
    # image to image: Ideogram's instruction caption (image_to_image_v1.txt of the same repository). The writer does
    # not see the pictures, so what stays the same is named the way the user's words name it.
    "ideogram_edit": """Ideogram 4.6 edits the user's picture (image 1; more reference pictures are image 2, image 3...). After "Prompt:" write ONE minified JSON object on one line (double quotes, no markdown):
{"instruction_caption":{"high_level_instruction":"...","content_change_instructions":[{"type":"...","desc":"..."}],"content_that_stay_the_same":[{"type":"...","desc":"..."}],"style_change_instructions":[],"style_that_stay_the_same":[{"type":"...","desc":"..."}]}}
- high_level_instruction: one sentence on how the result relates to the pictures ("The same man from image 1 standing on a snowy street instead of the beach").
- content_change_instructions: one entry per change the user asked for, and nothing else. type is one of: object_reference:object_modify, object_reference:object_move, object_add, object_remove, character_reference:character_modify, character_reference:character_move, character_add, character_remove, text_reference:text_modify, text_add, text_remove, background_variation, color_palette, style_reference, perspective_shift, spot_change, background_removal, general_edits. desc: 1 to 3 sentences in the active voice ("Change...", "Add...", "Replace..."), naming the picture at the first mention ("the woman from image 1"); for anything new say its color, material or kind, its size and where it is (top-left, center, bottom-right... from the viewer's side).
- content_that_stay_the_same: what must not change, with types character_reference:character_same, object_reference:object_same, background_reference or layout_reference: the people, the background and the framing of image 1 that the user did not ask to change. You cannot see image 1: name a person only when the user's words name one, otherwise keep "Everything else in image 1" as one layout_reference.
- style_change_instructions: a color, light, material or art-style change the user asked for, with both ends named ("from cool daylight to golden sunset light"); type style_transfer, color_palette or style_reference; [] when there is none.
- style_that_stay_the_same: [{"type":"style_reference","desc":"The photographic style, light and colors of image 1."}] unless the style changes.
Words to write in the picture go in single quotes inside a desc, in their own language. Never "or", never bounding boxes, never aspect ratios.""",
}

# One example per target, used while fewer than two liked examples of its own exist. The learned ones replace it.
EXAMPLES = {
    "mmaudio": ("Three knocks on a wooden door", "Three distinct knocks on a wooden door, with short pauses and a dry wooden resonance."),
    "ace_music": ("Calm piano with gentle strings", "Calm instrumental piano with gentle sustained strings, a relaxed tempo and a soft, warm arrangement."),
    "sd15": ("ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה",
             "a red-haired girl running through a sunflower field at sunset, long flowing red hair, summer dress, "
             "tall sunflowers all around, golden hour, warm backlight, lens flare, wide shot, photorealistic, "
             "highly detailed, masterpiece, best quality"),
    "sdxl": ("ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה",
             "A red-haired girl running through a field of tall sunflowers at sunset, long hair flowing behind her, "
             "golden hour backlight, soft lens flare, wide shot, cinematic photograph, warm saturated colors, "
             "sharp focus, highly detailed"),
    "pony": ("ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה",
             "score_9, score_8_up, score_7_up, 1girl, solo, red hair, long hair, running, sundress, sunflower field, "
             "sunset, golden hour, backlighting, lens flare, wide shot, full body"),
    "booru": ("ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה",
              "masterpiece, best quality, 1girl, solo, red hair, long hair, running, sundress, sunflower field, "
              "sunset, golden hour, backlighting, lens flare, wide shot, full body"),
    "flux": ("ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה",
             "A red-haired girl runs through a field of tall sunflowers at sunset, her long hair streaming behind "
             "her. The low sun sits behind her, rimming her hair with golden light and casting long shadows across "
             "the flowers. A wide, cinematic photograph with a soft lens flare and warm, saturated colors."),
    "wan_t2v": ("איש עושה עמידת ידיים על החוף",
                "A man in swim shorts stands on a sunny beach, bends down, places his hands on the wet sand and "
                "kicks his legs up into a steady handstand, his body straight and his toes pointing at the sky. He "
                "holds the pose while small waves roll in behind him. The camera stays at eye level and slowly "
                "circles to his side. Bright midday sun, clear blue sky, realistic, natural motion."),
    "wan_i2v": ("הילדה מסתובבת אל המצלמה ומחייכת, הרוח מזיזה לה את השיער",
                "The girl slowly turns her head toward the camera and breaks into a warm smile, while a light "
                "breeze lifts strands of her hair across her face. The flowers behind her sway gently. The camera "
                "holds steady, then pushes in slightly toward her face. Smooth, natural motion."),
    "negative": ("ידיים מעוותות, מטושטש, טקסט, סימן מים",
                 "deformed hands, blurry, text, watermark"),
    "fibo": ("ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה",
             '{"short_description": "A red-haired girl runs through a field of tall sunflowers at sunset.", '
             '"objects": [{"description": "a young girl with long red hair in a light summer dress, running", '
             '"location": "center", "relative_size": "medium", "appearance_details": "hair streaming behind her, '
             'arms slightly open, joyful"}, {"description": "tall sunflowers", "location": "all around and in the '
             'foreground", "relative_size": "large", "appearance_details": "golden petals catching the low sun"}], '
             '"background_setting": "an open sunflower field reaching to the horizon under a warm evening sky", '
             '"lighting": {"conditions": "golden hour sunset", "direction": "backlit from behind the girl"}, '
             '"aesthetics": {"composition": "wide shot, the girl in the center third", "mood_atmosphere": '
             '"carefree, warm, nostalgic"}, "photographic_characteristics": {"camera_angle": "eye level", '
             '"focus": "sharp on the girl, the far field softly blurred"}, "style_medium": "photograph", '
             '"artistic_style": "cinematic, warm saturated colors, soft lens flare"}'),
    "character": ("בחור צעיר וחייכן עם כובע מצחייה אדום הפוך, חולצה לבנה וג'ינס קרוע, סגנון אנימציה תלת ממדית",
                  '{"name": "Marcus", "summary": "A friendly, street-smart young man with an easy smile.", '
                  '"appearance": "A friendly young man, about 25, with an athletic build, warm brown skin, an '
                  'expressive face with big dark eyes and short black textured curly hair, wearing a confident '
                  'playful smile. He wears a red baseball cap backward, an oversized plain white t-shirt, a thin gold '
                  'chain, ripped light-blue jeans and clean white sneakers. He stands relaxed and open, shoulders '
                  'loose, every bit the charming street-smart guy.", "style": "Premium stylized 3D animation, polished '
                  'cinematic rendering", "avoid": "different faces, inconsistent clothing, aggressive expression, '
                  'weapons, extra limbs, distorted anatomy, skeleton overlays, text, cropped body"}'),
    # a shot with a sequence: only its first moment is drawn (what comes after is left to the video model)
    "first_frame": ("בחורה בשמלה אדומה יושבת על ספסל בחוף, קמה ורצה לעבר הים, המצלמה עוקבת אחריה",
                    "A single young woman in a flowing red summer dress sits on a weathered wooden bench on a sandy "
                    "beach, hands resting on the edge of the seat, leaning slightly forward as if about to stand. "
                    "Behind her the calm turquoise sea stretches to the horizon under a clear sky. Warm late-afternoon "
                    "sun, soft long shadows, a medium shot at eye level, realistic photograph."),
    "video_place": ("תחליף את הרקע לחוף טרופי עם עצי דקל",
                    "A sunny tropical beach: fine white sand on the ground with a few shells and footprints, gentle "
                    "turquoise waves rolling in behind, tall coconut palms leaning in from both sides, a bright blue "
                    "sky with small white clouds, strong warm sunlight from above casting short soft shadows."),
    "video_object": ("במקום המעיל החום מעיל גשם אדום מבריק",
                     "a bright red raincoat with a glossy wet-looking surface, a wide hood and silver snap buttons"),
    "wan_replace": ("הבחורה עם הכובע הצהוב והכלב הדלמטי רוקדים ואלס במקום הזוג",
                    "A young woman with curly brown hair in a mustard-yellow beanie, a light-blue denim jacket over a "
                    "purple hoodie, dark cargo trousers and white sneakers - trousers, no dress, no skirt - and an "
                    "upright anthropomorphic Dalmatian in a dark suit jacket, white shirt, light trousers and black "
                    "shoes dance together in a bright room with white curtains and a wooden floor. Premium stylized "
                    "3D animation."),
    "ltx_t2v": ("איש עושה עמידת ידיים על החוף",
                "A man in swim shorts walks onto a sunny beach, bends down, plants his hands in the wet sand and "
                "kicks his legs up into a steady handstand, toes pointing at the sky, his arms trembling slightly as he "
                "holds it. Small waves roll in and wash around his hands. He is tanned and lean, with short dark hair. "
                "Behind him the sea glitters under a clear blue sky and a few gulls glide past. The camera starts wide "
                "at eye level and slowly circles to his side as he holds the pose. Bright midday sunlight, deep blue "
                "and warm sand tones, realistic. Sound: waves breaking and hissing on the sand, gulls calling in the "
                "distance, a light wind, and the man exhales sharply as he kicks up."),
    "ltx_i2v": ("הילדה מסתובבת אל המצלמה ומחייכת, הרוח מזיזה לה את השיער",
                "The girl slowly turns her head toward the camera and breaks into a warm smile, while a light breeze "
                "lifts strands of her hair across her face and she tucks one behind her ear. The flowers behind her "
                "sway gently and a few petals drift past. The camera holds steady at eye level, then pushes in slightly "
                "toward her face as the smile widens. Soft afternoon light, warm colors. Sound: a gentle breeze "
                "rustling the flowers, distant birdsong, and she laughs softly under her breath."),
    "ltx_ingredients": ("הדמות מכדררת כדורסל במגרש רחוב, קולעת ומחייכת למצלמה",
                        "The young man in the backward red cap from picture 1 dribbles a basketball between his legs on "
                        "an outdoor street court on a sunny afternoon, spins past an invisible defender, jumps and sinks "
                        "a shot that swishes through the net, then turns to the camera with a big grin and points at it. "
                        "He wears a white t-shirt, a thin gold chain and ripped light-blue jeans. Chain-link fences and "
                        "apartment blocks stand behind the court. The camera tracks beside him at hip height and slowly "
                        "pushes in on the grin. Warm late-afternoon sun, long soft shadows, the same premium stylized 3D "
                        "animation look as the picture. Sound: the ball thudding on the asphalt, sneakers squeaking, the "
                        "swish of the net, distant traffic, and he shouts: \"Told you!\""),
    "wan_ingredients": ("הדמות מכדררת כדורסל במגרש רחוב, קולעת ומחייכת למצלמה",
                        "The young man in the backward red cap from picture 1 dribbles a basketball between his legs "
                        "on an outdoor street court on a sunny afternoon, spins past an invisible defender, jumps and "
                        "sinks a shot, then turns to the camera with a big grin. The camera tracks beside him at hip "
                        "height and slowly pushes in on the smile. Warm late-afternoon sun, long soft shadows, the "
                        "same premium stylized 3D animation look as the picture, smooth natural motion."),
    "fibo_edit": ("תצבע את המכונית בצהוב",
                  "Paint the car bright yellow. Keep the road, the mountains, the lighting, the camera angle and "
                  "every other detail unchanged."),
    # the words to draw stay Hebrew in "text"; everything else is English
    "ideogram": ('פוסטר למסעדת פלאפל בשם "פלאפל שמש" עם פיתה מלאה בפלאפל, ולמטה כתוב "טעים, חם, טרי"',
                 '{"high_level_description":"A graphic design poster for a falafel restaurant named \'פלאפל שמש\', '
                 'with a stuffed falafel pita in the center and a short tagline at the bottom.",'
                 '"style_description":{"aesthetics":"bold, appetizing, clean layout","lighting":"even, bright, flat '
                 'light","medium":"graphic_design","art_style":"flat vector illustration with thick dark outlines",'
                 '"color_palette":["#F2B33D","#2E7D32","#FFF8E7","#C0392B"]},'
                 '"compositional_deconstruction":{"background":"A solid light cream poster surface with a faint '
                 'sun-ray pattern spreading from the center.","elements":['
                 '{"type":"text","bbox":[60,120,230,880],"text":"פלאפל שמש","desc":"Large bold rounded sans-serif '
                 'headline in deep green across the top of the poster."},'
                 '{"type":"obj","bbox":[280,230,800,770],"desc":"A round pita bread stuffed with five golden-brown '
                 'falafel balls, chopped tomato and cucumber, green parsley and a drizzle of white tahini, in flat '
                 'vector style."},'
                 '{"type":"text","bbox":[850,250,930,750],"text":"טעים, חם, טרי","desc":"Small red sans-serif '
                 'tagline centered along the bottom edge."}]}}'),
    "ideogram_edit": ("תלביש לה מעיל אדום ותוסיף שלג",
                      '{"instruction_caption":{"high_level_instruction":"The same woman from image 1 wearing a red '
                      'coat in a snowy version of the same scene",'
                      '"content_change_instructions":[{"type":"character_reference:character_modify","desc":"Dress '
                      'the woman from image 1 in a knee-length red wool coat with large black buttons, keeping her '
                      'face, hair and pose."},{"type":"background_variation","desc":"Cover the ground, the roofs and '
                      'the branches in image 1 with fresh white snow, and add light snowflakes falling across the '
                      'whole frame."}],'
                      '"content_that_stay_the_same":[{"type":"character_reference:character_same","desc":"The woman '
                      'from image 1: her face, hair, pose and place in the frame."},{"type":"layout_reference",'
                      '"desc":"The framing and composition of image 1."}],'
                      '"style_change_instructions":[{"type":"color_palette","desc":"From the colors of image 1 to a '
                      'cold winter look of white snow under soft grey daylight."}],'
                      '"style_that_stay_the_same":[{"type":"style_reference","desc":"The photographic style of '
                      'image 1."}]}}'),
}


# the literal meaning of each built-in example (the model writes one before every prompt)
MEANINGS = {
    "ילדה ג'ינג'ית רצה בשדה חמניות בשקיעה": "A red-haired girl runs in a sunflower field at sunset.",
    "איש עושה עמידת ידיים על החוף": "A man does a handstand on the beach.",
    "בחורה בשמלה אדומה יושבת על ספסל בחוף, קמה ורצה לעבר הים, המצלמה עוקבת אחריה":
        "A girl in a red dress sits on a bench on the beach, gets up and runs toward the sea, the camera follows her.",
    "הילדה מסתובבת אל המצלמה ומחייכת, הרוח מזיזה לה את השיער":
        "The girl turns to the camera and smiles; the wind moves her hair.",
    "ידיים מעוותות, מטושטש, טקסט, סימן מים": "Deformed hands, blurry, text, watermark.",
    "תצבע את המכונית בצהוב": "Paint the car yellow.",
    'פוסטר למסעדת פלאפל בשם "פלאפל שמש" עם פיתה מלאה בפלאפל, ולמטה כתוב "טעים, חם, טרי"':
        "A poster for a falafel restaurant named 'Falafel Shemesh' with a pita full of falafel, and at the bottom "
        "it says 'tasty, hot, fresh'.",
    "תלביש לה מעיל אדום ותוסיף שלג": "Dress her in a red coat and add snow.",
    "בחור צעיר וחייכן עם כובע מצחייה אדום הפוך, חולצה לבנה וג'ינס קרוע, סגנון אנימציה תלת ממדית":
        "A young smiling guy with a backward red cap, a white shirt and ripped jeans, 3D animation style.",
    "הבחורה עם הכובע הצהוב והכלב הדלמטי רוקדים ואלס במקום הזוג":
        "The girl with the yellow hat and the Dalmatian dog dance a waltz instead of the couple.",
    "הדמות מכדררת כדורסל במגרש רחוב, קולעת ומחייכת למצלמה":
        "The character dribbles a basketball on a street court, scores and smiles at the camera.",
}

def answer(meaning, prompt):
    """An example answer in the two-line form the model is asked for."""
    return f"Meaning: {meaning}\nPrompt: {prompt}" if meaning else f"Prompt: {prompt}"


def example(target):
    source, prompt = EXAMPLES[target]
    return source, answer(MEANINGS.get(source, ""), prompt)


def parse(text):
    """(meaning, prompt) from the model's two lines; an answer without labels is all prompt."""
    text = (text or "").strip()
    m = re.search(r"^\s*meaning\s*:\s*(.*)$", text, re.I | re.M)
    meaning = m.group(1).strip() if m else ""
    p = re.search(r"^\s*(?:english\s+)?prompt\s*:\s*", text, re.I | re.M)
    if p:
        prompt = text[p.end():]
    elif m:
        prompt = text[:m.start()] + text[m.end():]
    else:
        prompt = text
    return meaning, prompt.strip()


def system_prompt(target, creativity="Rich", notes=(), avoid=(), words=(), aspect=""):
    """The writer's instructions for `target`, with the user's word lessons and notes from earlier ratings, and
    versions he disliked. `creativity`: the strength (0.1 to 1) or a level's name; `aspect`: "W:H" of the picture
    (Ideogram's boxes are drawn for it)."""
    how = CREATIVITY[level(creativity)]
    text = BASE.format(creativity=how, target=TARGETS[target], guide=GUIDES[target])
    if target == "ideogram":
        text += (f"\nTarget image aspect ratio: {aspect or '1:1'} (width:height). Every bbox is for this shape: "
                 "a round thing on a wide picture gets a wider x-span than y-span." + _shape_hint(aspect))
    if target in ("mmaudio", "ace_music"):
        text = ("You translate sound and music requests from ANY language into English for an audio model. "
                "Preserve the user's intent and write only audible details. Never turn the request into an image or video prompt.\n"
                "Answer in exactly two lines:\nMeaning: a literal English translation.\nPrompt: the English audio prompt.\n"
                f"Target model: {TARGETS[target]}\n{GUIDES[target]}")
    if target == "first_frame":
        # the base rule "keep the action, never drop a detail" (and Rich's "what exactly happens") made the writer
        # retell the whole shot - sits, stretches, leaps, walks to the camera - and FLUX drew one cat per moment, two
        # cats in one picture (2026-11-15). Here the later moments must be dropped.
        text = text.replace(
            "- Keep everything the user asked for: the subject, the action, how many, colors, mood, place, style. "
            "Never drop a detail and never change the meaning.",
            "- Keep the subject, how many there are, colors, mood, place and style exactly. Of the action keep ONLY its "
            "first moment, the pose just before it starts: leave out everything that happens after it (later moves, "
            "where the subject goes, what it lands on, walking toward the camera). A still picture that mentions two "
            "moments shows the subject twice. Each person or animal appears exactly once: say how many (a single cat, "
            "two women).")
        text = text.replace(how,
                            "Make the opening moment concrete and visual: how the subject looks, its starting pose, "
                            "where, the light, the framing and the style. No new characters, objects or story.")
    if target == "negative":
        # a list of things to avoid has nothing to enrich
        text = text.replace(how, CREATIVITY["Faithful"])
    if words:
        text += ("\n\nWords the user taught you (they are in this request; translate them exactly so):\n"
                 + "\n".join(f"- {he} = {en}" for he, en in words))
    if notes:
        text += "\n\nNotes the user gave on earlier prompts (follow them):\n" + "\n".join(f"- {n}" for n in notes)
    if avoid:
        # worded with care: "write differently" alone made the model change the subject (a fox became a wolf)
        text += ("\n\nThe user rated these earlier prompts for the same idea as weak. Translate the idea afresh from "
                 "the user's own words and keep its meaning and subject exactly; improve the way it is written:\n"
                 + "\n".join(f"- {a}" for a in avoid))
    return text


# ---------------------------------------------------------------------- which target

_BOORU = re.compile(r"illustrious|noob|ilxl|animagine|\bwai", re.I)


def target_for(field, architecture="", checkpoint="", video_mode=""):
    """The target for a prompt field. `architecture` is "sd15", "sdxl", "flux" (read from the checkpoint's
    weights), "fibo" (a FIBO 2.0 checkpoint of sd-forge-fibo2) or "ideogram" (sd-forge-ideogram46), `video_mode` the open Video Studio sub-tab,
    "ltx:<sub-tab>" when Video Studio's video model is an LTX one."""
    field = field or ""
    ltx = (video_mode or "").startswith("ltx:")
    mode = (video_mode or "").split(":", 1)[-1]
    if field in ("fs_effects", "fs_music"):
        return "mmaudio" if field == "fs_effects" else "ace_music"
    if field.startswith("vs_part"):
        return "ltx_i2v" if ltx else "wan_i2v"  # a part runs between two of the user's pictures
    if field == "ch_character":
        return "character"  # sd-forge-characters: the character for a reference sheet
    if field == "ch_video":
        # sd-forge-characters: what the character does in a video (it goes to Ingredients)
        return "ltx_ingredients" if ltx else "wan_ingredients"
    if field == "vs_first_frame":
        return "first_frame"
    if field.startswith("vs_") and mode == "replace":
        return "wan_replace"  # Replace a character has its own engines (MiniMax-H3, Wan Animate) whichever model is chosen
    if field.startswith("vs_") and mode in ("environment", "object"):
        return "video_place" if mode == "environment" else "video_object"
    if field.startswith("vs_"):
        if ltx:
            return {"i2v": "ltx_i2v", "ltx_audio": "ltx_i2v", "ingredients": "ltx_ingredients"}.get(mode, "ltx_t2v")
        return {"i2v": "wan_i2v", "ingredients": "wan_ingredients"}.get(mode, "wan_t2v")
    if "neg" in field:
        return "negative"
    if architecture == "fibo":
        # img2img and Edit Turbo always edit a picture; Dev in txt2img draws a new one
        edit = field.startswith("img2img") or re.search(r"edit", checkpoint or "", re.I)
        return "fibo_edit" if edit else "fibo"
    if architecture == "ideogram":
        # img2img edits its picture (image 1); txt2img draws a new one from a full caption
        return "ideogram_edit" if field.startswith("img2img") else "ideogram"
    if architecture == "flux":
        return "flux"
    if architecture == "sdxl":
        name = checkpoint or ""
        if re.search(r"pony", name, re.I):
            return "pony"
        if _BOORU.search(name):
            return "booru"
        return "sdxl"
    return "sd15"


# ---------------------------------------------------------------------- cleaning the answer

_LORA = re.compile(r"<(?:lora|lyco|hypernet):[^>]+>", re.I)


def split_tags(text):
    """(text without <lora:...> tags, the tags). The tags go back on unchanged after writing."""
    tags = _LORA.findall(text or "")
    return _LORA.sub(" ", text or "").strip(), tags


def _repair_json(text):
    """Candidates for a JSON object the writer broke: a quote inside a string that was not escaped (צה"ל, a quoted
    sign), an escape JSON does not have (\\' around a shop's name), a line break inside a string, or an answer cut
    off by the token limit (the FIBO caption stopped at 320
    tokens, 2026-12-11: "Expecting ',' delimiter"). The full repair first, then the same cut back to the end of an
    earlier member, nearest first."""
    out, stack, cuts = [], [], []
    in_str = esc = False
    n = len(text)
    for i, c in enumerate(text):
        if in_str:
            if esc:
                esc = False
                if c in '"\\/bfnrtu':
                    out.append("\\" + c)
                else:
                    out.append(c)  # \' and other escapes JSON does not have: the character alone
            elif c == "\\":
                esc = True
            elif c == '"':
                j = i + 1
                while j < n and text[j] in " \t\r\n":
                    j += 1
                if j >= n or text[j] in ",:}]":
                    in_str = False
                    out.append(c)
                else:
                    out.append('\\"')  # a quote in the middle of the words
            elif c in "\r\n":
                out.append("\\n")
            else:
                out.append(c)
            continue
        if c == '"':
            in_str = True
        elif c in "{[":
            stack.append("}" if c == "{" else "]")
        elif c in "}]":
            if not stack or stack[-1] != c:
                continue  # a stray closer
            stack.pop()
            out.append(c)
            if not stack:
                break  # the object is complete; what follows is chatter
            continue
        elif c == ",":
            cuts.append(("".join(out), list(stack)))
        out.append(c)
    body = "".join(out)
    closers = lambda st: "".join(reversed(st))
    full = body + ('"' if in_str else "")
    full = re.sub(r"[,:\s]+$", "", full)
    yield full + closers(stack)
    for cut, st in reversed(cuts[-8:]):
        yield re.sub(r"[,\s]+$", "", cut) + closers(st)


class _Glued(dict):
    """An object the writer glued out of two: `{"type": "obj", ..., "desc": "a cat", "type": "obj", ...}`, the
    `},{` between them left out (the bookstore poster, 2026-12-11). JSON keeps only the last of each key and the
    cat was lost; `parts` holds each object."""
    parts = ()


def _pairs(pairs):
    groups, seen = [[]], set()
    for key, value in pairs:
        if key in seen:
            groups.append([])
            seen = set()
        groups[-1].append((key, value))
        seen.add(key)
    if len(groups) == 1:
        return dict(pairs)
    glued = _Glued(pairs)
    glued.parts = [dict(group) for group in groups]
    return glued


def _unglue(value):
    """`value` with every glued object in a list split back into its objects."""
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(_unglue(part) for part in (item.parts if isinstance(item, _Glued) else [item]))
        return out
    if isinstance(value, dict):
        return {key: _unglue(item) for key, item in value.items()}
    return value


def _loads(text):
    import json
    return _unglue(json.loads(text, object_pairs_hook=_pairs))


def load_json_object(text):
    """The JSON object in a model's answer (```json fences and chatter around it are fine); a broken or cut-off
    object is repaired when it can be. ValueError when there is none."""
    import json
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0:
        raise ValueError(f"the writer gave no JSON: {text[:120]!r}")
    if end > start:
        try:
            value = _loads(text[start:end + 1])
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
    # a key with no value at the end of an object: `"desc": "...", ""}` (the bookstore poster, 2026-12-11)
    dangling = re.sub(r',\s*"[^"\\]*"\s*(?=})', "", text[start:])
    for source in dict.fromkeys((dangling, text[start:])):
        for candidate in _repair_json(source):
            try:
                value = _loads(candidate)
            except ValueError:
                continue
            if isinstance(value, dict) and value:
                return value
    raise ValueError(f"the writer's JSON could not be read: {text[start:start + 160]!r}")


def tidy_json(text):
    """FIBO's caption as JSON, laid out to be read and edited in the prompt box. A model answer that is not valid
    JSON raises ValueError (sd-forge-fibo2 refuses a prompt that starts with "{" and does not parse)."""
    import json
    value = load_json_object(text)
    if not isinstance(value.get("short_description"), str):
        raise ValueError("the writer's JSON caption has no short_description")
    return json.dumps(value, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------- Ideogram 4.6 captions

_HEX = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


def _palette(colors, cap):
    out = []
    for color in colors if isinstance(colors, list) else []:
        m = _HEX.match(str(color).strip())
        if m:
            h = m.group(1).upper()
            out.append("#" + ("".join(ch * 2 for ch in h) if len(h) == 3 else h))
    return out[:cap]


def _first(source, keys):
    for key in keys:
        value = source.get(key) if isinstance(source, dict) else None
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _bbox(value):
    if not (isinstance(value, (list, tuple)) and len(value) == 4):
        return None
    try:
        y1, x1, y2, x2 = (max(0, min(1000, int(round(float(v))))) for v in value)
    except (TypeError, ValueError):
        return None
    y1, y2 = sorted((y1, y2))
    x1, x2 = sorted((x1, x2))
    return [y1, x1, y2, x2] if y2 > y1 and x2 > x1 else None


_WHERE = (("top", "upper", "above"), ("bottom", "lower", "below", "foot of"), ("left",), ("right",))


def _box_fit(box, element, width, height):
    """How well a box [y1, x1, y2, x2] agrees with its element: a one-line text lies wider than tall (in pixels, on
    a picture of width x height), and where the desc says it is (top / bottom / left / right)."""
    y1, x1, y2, x2 = box
    score = 0
    if element["type"] == "text" and "\n" not in element.get("text", ""):
        score += 1 if (x2 - x1) * width >= (y2 - y1) * height else -1
    words = (element.get("desc") or "").lower()
    cy, cx = (y1 + y2) / 2, (x1 + x2) / 2
    for side, near in zip(_WHERE, (cy < 400, cy > 600, cx < 400, cx > 600)):
        if any(w in words for w in side):
            score += 1 if near else -1
    return score


def _oriented(box, element, aspect):
    """The small writer sometimes writes a box as [x1, y1, x2, y2]: the headline of a poster came out as a tall
    strip down the left side (2026-12-11). When the box with its axes swapped fits the element better, it is
    swapped."""
    try:
        width, height = (max(1e-3, float(v)) for v in str(aspect or "1:1").split(":"))
    except ValueError:
        width = height = 1.0
    swapped = [box[1], box[0], box[3], box[2]]
    return swapped if _box_fit(swapped, element, width, height) > _box_fit(box, element, width, height) else box


def _ratio(aspect):
    """Height over width of a "W:H" aspect (1.0 when unreadable)."""
    try:
        width, height = (max(1e-3, float(v)) for v in str(aspect or "1:1").split(":"))
    except ValueError:
        return 1.0
    return height / width


def _shape_hint(aspect):
    ratio = _ratio(aspect)
    if abs(ratio - 1) < 0.05:
        return ""
    if ratio < 1:
        return (f" The picture is {1 / ratio:.2f} times as wide as it is tall: a box 100 by 100 in these numbers is a "
                f"flat rectangle, and a line of words needs a long, low box. Here a standing person 600 tall is about "
                f"{600 * PERSON * ratio:.0f} wide, a tower even narrower, a car 200 tall about {200 * 2.2 * ratio:.0f} wide.")
    return (f" The picture is {ratio:.2f} times as tall as it is wide: a box 100 by 100 in these numbers is a tall "
            f"rectangle, and a long title may need two lines.")


GLYPH = 0.62  # a letter's width over the line's height, on average (capitals, spaces and Hebrew letters alike)
SIDE = 560    # the widest a text set to the left or the right may be
_TEXT_SIZE = re.compile(r"\b(?:(?P<big>big|bigger|large|larger|huge|giant|massive|title|headline|heading|wordmark)|"
                        r"(?P<small>small|smaller|tiny|thin line|tagline|subtitle|caption|fine print|credits?|date|"
                        r"slogan|byline))\b")
_TEXT_TOP = re.compile(r"\b(top|upper|header)\b")
_TEXT_BOTTOM = re.compile(r"\b(bottom|lower|footer|foot)\b")


def _text_box(box, element, aspect):
    """A text box sized and placed by what its own desc says, on the picture's real shape. The writer drew the big
    title of a 16:9 film poster ("a big, elegant serif title at the top") 5% tall and 10% wide, and its small line
    "at the bottom" as a narrow strip in the left corner (2026-12-11). A big title gets 12-20% of the height (less
    on a tall picture, so its letters still fit across), centered unless the desc says left or right; a small line
    4-7%; either is widened to hold its letters; "top" and "bottom" move a box that sits in the other half. A text
    the desc gives no size keeps the writer's box, only moved when it contradicts top or bottom."""
    words = (element.get("desc") or "").lower()
    lines = [line.strip() for line in str(element.get("text", "")).split("\n") if line.strip()]
    if not lines:
        return box
    ratio, count, longest = _ratio(aspect), len(lines), max(len(line) for line in lines)
    need = lambda height: longest * GLYPH * height * ratio  # the x-span `longest` letters take at this line height
    y1, x1, y2, x2 = box
    line, width = (y2 - y1) / count, x2 - x1
    first = _TEXT_SIZE.search(words)
    size = (first.lastgroup if first else None)
    short = 1.0 if ratio <= 1 else 1 / ratio  # 1000 units of height measured on the picture's shorter side
    if size == "big":
        target = max(60 * short, min(200 * short, 820 / (longest * GLYPH * ratio), 320 / count))
        low, high = 0.6 * target, 1.6 * target
    elif size == "small":
        target = 50 * short
        low, high = 0.5 * target, 1.5 * target
    else:
        target = low = high = None
    if target is not None and not low <= line <= high:
        line = target
    if target is not None and need(line) > 940:  # wider than the picture: smaller letters
        line = 940 / (longest * GLYPH * ratio)
    resized = target is not None and (abs(line * count - (y2 - y1)) > 1 or width < 0.8 * need(line))
    if resized:
        width = max(width if width >= 0.8 * need(line) else 0, min(940, need(line)))
    left, right = re.search(r"\bleft\b", words), re.search(r"\bright\b", words)
    if target is not None and bool(left) != bool(right) and width > SIDE:
        # "on the left side": a column beside the subject, not a band across the picture (a 21:9 banner's headline
        # ran into the cup on the right)
        line = min(line, max(low, SIDE / (longest * GLYPH * ratio)))
        width, resized = min(SIDE, max(need(line), 0.8 * SIDE)), True
    height = line * count
    cy, cx = (y1 + y2) / 2, (x1 + x2) / 2
    if _TEXT_TOP.search(words) and not _TEXT_BOTTOM.search(words) and (cy > 350 or resized):
        cy = max(40 + height / 2, min(cy, 250 - height / 2)) if cy <= 350 else 40 + height / 2
    elif _TEXT_BOTTOM.search(words) and not _TEXT_TOP.search(words) and (cy < 650 or resized):
        cy = min(960 - height / 2, max(cy, 780 + height / 2)) if cy >= 650 else 960 - height / 2
    if resized:
        cx = 40 + width / 2 if left and not right else 960 - width / 2 if right and not left else 500
    y1 = max(20, min(980 - height, cy - height / 2))
    x1 = max(20, min(980 - width, cx - width / 2))
    return [int(round(y1)), int(round(x1)), int(round(min(1000, y1 + height))), int(round(min(1000, x1 + width)))]


_SIDE_PHRASE = re.compile(r"\b(?:on|to|at|in) the (left|right)\b|\b(left|right)(?:-hand)? (?:side|third|half|edge|corner)\b")
_BAND_PHRASE = re.compile(r"\b(?:at|in|on) the (top|bottom)\b|\b(top|bottom|upper|lower) (?:third|half|edge|part|corner|left|right)\b")


# A thing's usual width over height in pixels, by the word that names it; the first such word in the desc counts
# ("a small figure of an old lighthouse keeper" is a person, "a cup of coffee on a table" a cup).
PERSON = 0.38
_SHAPES = (
    (r"person|man|woman|girl|boy|child|kid|figure|keeper|soldier|dancer|astronaut|knight|wizard|warrior|athlete|"
     r"runner|chef|nurse|doctor|farmer|fisherman|sailor|monk|king|queen|princess|prince|robot|statue|character", PERSON),
    (r"lighthouse|tower|skyscraper|obelisk|minaret|rocket|column|pillar|lamp ?post|streetlight|totem", 0.3),
    (r"bottle|vase|candle|flask|thermos|perfume", 0.4),
    (r"tree|palm|cactus|sunflower", 0.6),
    (r"door|doorway|gate|window|wardrobe|fridge|refrigerator", 0.55),
    (r"car|truck|bus|tram|van|jeep|taxi|limousine|motorcycle|tractor", 2.2),
    (r"bicycle|bike", 1.7),
    (r"train|bridge", 3.0),
    (r"boat|ship|yacht|sailboat|submarine|canoe|kayak|ferry", 2.0),
    (r"sofa|couch|bench|bed", 2.2),
    (r"table|desk|counter", 1.8),
    (r"shoe|sneaker|loafer", 2.0),
    (r"horse|cow|deer|elephant|dog|lion|tiger|bear|camel|wolf|fox", 1.4),
    (r"airplane|aeroplane|plane|jet|airship", 2.0),
    (r"cup|mug|teacup|bowl", 1.15),
    (r"ball|globe|planet|moon|sun|clock|plate|pizza|coin|apple|orange|wheel|donut|doughnut|cake|burger|logo|emblem|"
     r"badge", 1.0),
)
_SHAPE_WORDS = [(re.compile(r"\b(?:" + words + r")(?:e?s)?\b"), shape) for words, shape in _SHAPES]
_SMALL_THING = re.compile(r"\b(small|little|miniature)\b")
_FAR_THING = re.compile(r"\b(tiny|distant|faraway|far away|far-off|far off|in the distance|on the horizon|speck)\b")
_BIG_THING = re.compile(r"\b(large|big|huge|giant|towering|massive|enormous|dominant|dominates|fills)\b")


def _shape_of(desc):
    """(usual width over height in pixels, the word that named it) of the thing a desc starts with, or (None, "")."""
    words = (desc or "").lower()[:80]  # the desc starts with what the thing is
    found = min(((m.start(), shape, m.group(0)) for pattern, shape in _SHAPE_WORDS
                 for m in [pattern.search(words)] if m), default=None)
    if not found:
        return None, ""
    _, shape, word = found
    if shape == PERSON:  # a person's pose
        if re.search(r"\b(sitting|seated|crouching|kneeling)\b", words):
            shape = 0.75
        elif re.search(r"\b(lying|lies|reclining|sleeping|asleep)\b", words):
            shape = 2.5
        elif re.search(r"\b(portrait|bust|head and shoulders|close-up|closeup|face)\b", words):
            shape = 0.8
    return shape, word


def _shaped(box, element, ratio, main=False):
    """A thing's box in the thing's own shape on the picture's real shape, and big enough for what the desc says.
    The writer draws boxes as if every picture were square: on a 16:9 poster its 400 x 400 box for a lighthouse is
    538 x 307 pixels, a lying rectangle, so the lighthouse came out small, and a standing keeper got a square
    (2026-12-11). The area stays the writer's (raised to 15% of the picture for a thing the desc calls big, to 10% for
    the main subject; lowered to 6% for a small one, 2.5% for a tiny or distant one); the shape becomes the thing's own when the writer's
    is more than 1.6 times off; a tall thing keeps its foot where the writer put it."""
    import math
    y1, x1, y2, x2 = (v / 1000 for v in box)
    height, width = y2 - y1, x2 - x1
    area, words = height * width, (element.get("desc") or "").lower()
    shape, _ = _shape_of(words)
    far, small, big = _FAR_THING.search(words), _SMALL_THING.search(words), _BIG_THING.search(words)
    small = small or far
    wanted = area
    if far and area > 0.025:
        wanted = 0.025
    elif small and area > 0.06:
        wanted = 0.06
    elif not small and big and area < 0.15:
        wanted = 0.15
    elif not small and main and area < 0.1:
        wanted = 0.1
    unit = shape * ratio if shape else width / height  # width over height in these numbers
    if abs(math.log((width / height) / unit)) < math.log(1.6):
        unit = width / height  # near enough: the writer's own shape
    if unit == width / height and wanted == area:
        return box
    new_h = math.sqrt(wanted / unit)
    new_w = wanted / new_h
    if new_h > 0.75:
        new_w, new_h = new_w * 0.75 / new_h, 0.75
    if new_w > 0.92:
        new_h, new_w = new_h * 0.92 / new_w, 0.92
    top = y2 - new_h if unit < 0.7 * ratio else (y1 + y2) / 2 - new_h / 2  # a tall thing stands where it stood
    left = (x1 + x2) / 2 - new_w / 2
    top, left = max(0.02, min(0.98 - new_h, top)), max(0.02, min(0.98 - new_w, left))
    return [round(1000 * top), round(1000 * left), round(1000 * (top + new_h)), round(1000 * (left + new_w))]


def _main_thing(elements, summary):
    """The thing the high_level_description names first (it starts with the subject), else the first thing."""
    things = [e for e in elements if e["type"] == "obj" and "bbox" in e]
    if not things:
        return None
    text = (summary or "").lower()
    named = [(text.find(word), e) for e in things for word in [_shape_of(e.get("desc"))[1]] if word and word in text]
    return min(named, key=lambda pair: pair[0])[1] if named else things[0]


def _placed(box, element):
    """A thing's box moved to the side or band its desc names when it sits on the other side: the cup the user put
    "on the right" of a 21:9 banner came at the bottom center (2026-12-11). Its size stays the writer's. Only plain
    places count ("on the right", "left side", "in the bottom right corner"), not "in his right hand"."""
    words = (element.get("desc") or "").lower()
    y1, x1, y2, x2 = box
    side = next((g for m in [_SIDE_PHRASE.search(words)] if m for g in m.groups() if g), None)
    band = next((g for m in [_BAND_PHRASE.search(words)] if m for g in m.groups() if g), None)
    band = {"upper": "top", "lower": "bottom"}.get(band, band)
    if side == "right" and (x1 + x2) / 2 < 600:
        x1, x2 = max(20, 960 - (x2 - x1)), 960
    elif side == "left" and (x1 + x2) / 2 > 400:
        x1, x2 = 40, min(980, 40 + (x2 - x1))
    if band == "top" and (y1 + y2) / 2 > 400:
        y1, y2 = 40, min(980, 40 + (y2 - y1))
    elif band == "bottom" and (y1 + y2) / 2 < 600:
        y1, y2 = max(20, 960 - (y2 - y1)), 960
    return [y1, x1, y2, x2]


def _clear_of_text(elements, drawn):
    """A thing whose box dips a little into a line of text above or below it fits between them: moved, or made up
    to 40% smaller when the room is short. The keeper of the film poster stood on "IN CINEMAS THIS WINTER", and a
    lighthouse made tall grew into the title (2026-12-11). A thing the writer drew with a line of words well inside
    its own box (`drawn`: the boxes before _shaped) is left where it is: the words are meant to lie over it."""
    texts = [e for e in elements if e["type"] == "text" and "bbox" in e]
    for thing in (e for e in elements if e["type"] == "obj" and "bbox" in e):
        y1, x1, y2, x2 = thing["bbox"]
        middle, height = (y1 + y2) / 2, y2 - y1
        oy1, _, oy2, _ = drawn.get(id(thing), thing["bbox"])
        top, bottom, behind = 0, 1000, False
        for text in texts:
            ty1, tx1, ty2, tx2 = text["bbox"]
            if min(x2, tx2) <= max(x1, tx1):
                continue  # not above or below this thing
            words = (ty1 + ty2) / 2
            behind |= min(words - oy1, oy2 - words) >= 0.25 * (oy2 - oy1)
            if words < min(400, middle):
                top = max(top, ty2 + 15)
            elif words > max(600, middle):
                bottom = min(bottom, ty1 - 15)
        if behind or (y1 >= top and y2 <= bottom):
            continue
        room = bottom - top
        if height > room:
            if room < 0.6 * height:
                continue  # too little room: the words lie over it
            scale = room / height
            half = (x2 - x1) * scale / 2
            x1, x2, y1, y2 = (x1 + x2) / 2 - half, (x1 + x2) / 2 + half, top, bottom
        elif y1 < top:
            y1, y2 = top, top + height
        else:
            y1, y2 = bottom - height, bottom
        thing["bbox"] = [int(round(v)) for v in (y1, x1, y2, x2)]


_GERSHAYIM = re.compile(r'(?<=[\u05D0-\u05EA])"(?=[\u05D0-\u05EA](?![\u05D0-\u05EA]))')
_QUOTED = re.compile(r'"([^"\n]{1,80})"|\u201C([^\u201D\n]{1,80})\u201D|\u00AB([^\u00BB\n]{1,80})\u00BB')


def quoted(source):
    """The words the user put in quotes. A gershayim inside a Hebrew word (צה"ל, ארה"ב) is not a quote; a prefix
    letter before one is (ב"דף חדש")."""
    text = _GERSHAYIM.sub("\u05F4", source or "")
    out = []
    for m in _QUOTED.finditer(text):
        words = next(g for g in m.groups() if g is not None).strip().replace("\u05F4", '"')
        if words and words not in out:
            out.append(words)
    return out


def _plain(text):
    return re.sub(r"[\W_]+", "", str(text).replace("\u05F4", '"')).lower()


def missing_words(source, caption):
    """Words the user quoted that the writer kept, in quotes, in the caption's prose but gave no text element: the
    shop's name on the bookstore poster (2026-12-11). Words it translated (a quoted style: "ציור שמן" became oil
    painting) are not words to draw and are left alone."""
    cd = caption.get("compositional_deconstruction") or {}
    elements = cd.get("elements") or []
    drawn = _plain(" ".join(e.get("text", "") for e in elements))
    prose = " ".join([caption.get("high_level_description", ""), cd.get("background", "")]
                     + [e.get("desc", "") for e in elements])
    out = []
    for words in quoted(source):
        if _plain(words) and _plain(words) not in drawn and re.search(
                r"['\"\u2018\u2019\u201C\u201D]\s*" + re.escape(words) + r"\s*['\"\u2018\u2019\u201C\u201D]", prose):
            out.append(words)
    return out


def ideogram_caption(value, aspect="", source=""):
    """Ideogram's text-to-image caption with every key where its verifier wants it (ideogram4/caption_verifier.py):
    high_level_description, style_description (aesthetics, lighting, photo + medium | medium + art_style,
    color_palette), compositional_deconstruction (background, elements: type, bbox, [text], desc, color_palette).
    Common shortcuts a writer uses (summary, objects, bg, palette) are read too; a box written with its axes swapped
    is turned back (`aspect`: "W:H" of the picture), and words the user quoted (`source`) that the writer named but
    did not place get a text element. ValueError when nothing usable."""
    cd = value.get("compositional_deconstruction")
    cd = cd if isinstance(cd, dict) else {}
    out = {}
    summary = _first(value, ("high_level_description", "summary", "short_description", "description", "prompt"))
    if summary:
        out["high_level_description"] = summary
    sd = value.get("style_description")
    if isinstance(sd, dict):
        medium = _first(sd, ("medium",))
        photo, art = _first(sd, ("photo",)), _first(sd, ("art_style",))
        # exactly one of photo / art_style; with both (or neither) the medium decides
        is_photo = bool(photo) if bool(photo) != bool(art) else medium.lower().startswith("photo")
        style = {"aesthetics": _first(sd, ("aesthetics",)), "lighting": _first(sd, ("lighting",))}
        if is_photo:
            style["photo"] = photo
            style["medium"] = "photograph"
        else:
            style["medium"] = medium or "illustration"
            style["art_style"] = art or photo
        palette = _palette(sd.get("color_palette", sd.get("palette")), 16)
        if palette:
            style["color_palette"] = palette
        out["style_description"] = style
    background = _first(cd, ("background", "bg", "setting")) or _first(value, ("background", "background_setting"))
    raw = cd.get("elements")
    if not isinstance(raw, list):
        raw = next((value[k] for k in ("elements", "objects") if isinstance(value.get(k), list)), [])
    elements = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = "text" if str(item.get("type", "")).lower() == "text" or (
            "text" in item and str(item.get("type", "")).lower() != "obj") else "obj"
        element = {"type": kind}
        box = _bbox(item.get("bbox", item.get("box")))
        if box:
            element["bbox"] = box
        if kind == "text":
            words = item.get("text")
            if not isinstance(words, str) or not words.strip():
                continue
            element["text"] = words
        element["desc"] = _first(item, ("desc", "description", "appearance_details"))
        if box:
            element["bbox"] = _oriented(box, element, aspect)
            if kind == "text":
                element["bbox"] = _text_box(element["bbox"], element, aspect)
        palette = _palette(item.get("color_palette", item.get("palette")), 5)
        if palette:
            element["color_palette"] = palette
        elements.append(element)
    if not summary and not elements:
        raise ValueError("the writer's Ideogram caption has no description and no elements")
    main = _main_thing(elements, summary)
    drawn = {id(e): list(e["bbox"]) for e in elements if e["type"] == "obj" and "bbox" in e}
    for element in elements:
        if element["type"] == "obj" and "bbox" in element:
            element["bbox"] = _placed(_shaped(element["bbox"], element, _ratio(aspect), element is main), element)
    _clear_of_text(elements, drawn)
    out["compositional_deconstruction"] = {"background": background, "elements": elements}
    for words in missing_words(source, out):
        elements.append({"type": "text", "text": words, "desc": f"The words '{words}' written clearly and legibly, "
                                                                "in the style of the picture."})
    return out


EDIT_LISTS = ("content_change_instructions", "content_that_stay_the_same", "style_change_instructions",
              "style_that_stay_the_same")


PEOPLE = re.compile(r"\b(woman|women|man|men|girl|girls|boy|boys|lady|ladies|guy|guys|person|people|child|children"
                    r"|kid|kids|couple)\b", re.I)


def _no_invented_people(out, source=""):
    """The writer does not see image 1. A person it keeps "the same" that neither the user's words nor the changes
    asked for name is one it made up (its example is about a woman: "the woman from image 1" turned up in an edit
    of a lighthouse in the rain), so that entry goes and the rest of image 1 is kept as a whole."""
    asked = " ".join([source or "", out["high_level_instruction"]]
                     + [e["desc"] for e in out["content_change_instructions"] + out["style_change_instructions"]])
    named = {w.lower() for w in PEOPLE.findall(asked)}
    stay = out["content_that_stay_the_same"]
    kept = [e for e in stay if not ({w.lower() for w in PEOPLE.findall(e["desc"])} - named)]
    if len(kept) < len(stay) and not any(e["type"] == "layout_reference" for e in kept):
        kept.append({"type": "layout_reference", "desc": "Everything else in image 1: its subjects, background and "
                                                         "framing."})
    out["content_that_stay_the_same"] = kept


def ideogram_instruction(value, source=""):
    """Ideogram's image-to-image instruction caption: {"instruction_caption": {high_level_instruction, then the four
    lists of {type, desc}}}, in the verifier's order (target_canvas and other keys left out)."""
    inner = value.get("instruction_caption") if isinstance(value.get("instruction_caption"), dict) else value
    out = {"high_level_instruction": _first(inner, ("high_level_instruction", "instruction", "summary"))}
    for key in EDIT_LISTS:
        entries = []
        for item in inner.get(key) or []:
            if isinstance(item, dict) and _first(item, ("desc",)):
                entries.append({"type": _first(item, ("type",)) or "general_edits", "desc": _first(item, ("desc",))})
            elif isinstance(item, str) and item.strip():
                entries.append({"type": "general_edits", "desc": item.strip()})
        out[key] = entries
    if not out["high_level_instruction"] and not out["content_change_instructions"] \
            and not out["style_change_instructions"]:
        raise ValueError("the writer's Ideogram instruction has no change in it")
    _no_invented_people(out, source)
    return {"instruction_caption": out}


def layout(value, depth=0):
    """JSON laid out for a prompt box: nested objects open over lines, every element of a list of objects on one
    line of its own, short objects and lists of words or numbers on one line."""
    import json
    flat = lambda v: json.dumps(v, ensure_ascii=False, separators=(", ", ": "))
    inner, outer = " " * (depth + 1), " " * depth
    holds = lambda v: isinstance(v, dict) or (isinstance(v, list) and any(isinstance(x, dict) for x in v))
    if isinstance(value, dict) and any(holds(v) for v in value.values()):
        rows = [f"{inner}{json.dumps(k, ensure_ascii=False)}: {layout(v, depth + 1)}" for k, v in value.items()]
        return "{\n" + ",\n".join(rows) + "\n" + outer + "}"
    if isinstance(value, list) and any(isinstance(x, dict) for x in value):
        return "[\n" + ",\n".join(inner + flat(x) for x in value) + "\n" + outer + "]"
    return flat(value)


def tidy_ideogram(text, edit=False, aspect="", source=""):
    """The writer's Ideogram caption, put in order and laid out to be read and edited in the prompt box (the
    extension sends it minified)."""
    value = load_json_object(text)
    return layout(ideogram_instruction(value, source) if edit else ideogram_caption(value, aspect, source))


CHARACTER_KEYS = ("name", "summary", "appearance", "style", "avoid")


def tidy_character(text):
    """The character as JSON with its five keys, laid out to be read and edited; ValueError when the answer has
    no usable character (no appearance)."""
    import json
    value = load_json_object(text)
    if not str(value.get("appearance") or "").strip():
        raise ValueError("the writer's character has no appearance")
    tidy_value = {k: str(value.get(k) or "").strip() for k in CHARACTER_KEYS}
    return json.dumps(tidy_value, ensure_ascii=False, indent=1)


def tidy(text, target, tags=(), aspect="", source=""):
    """The prompt part of the model's answer, clean: no quotes, labels or line breaks, the user's LoRA tags at the
    end."""
    text = parse(text)[1]
    if target == "fibo":
        return tidy_json(text)
    if target in ("ideogram", "ideogram_edit"):
        return tidy_ideogram(text, target == "ideogram_edit", aspect, source)
    if target == "character":
        return tidy_character(text)
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'`":
        text = text[1:-1].strip()
    tag_like = FAMILY[target] in ("tags", "mixed", "booru", "negative")
    text = re.sub(r"\s*\n+\s*", ", " if tag_like and FAMILY[target] != "mixed" else " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    if tag_like:
        # "fox in snow:1.2, ..." -> "(fox in snow:1.2), ...": a weight without its brackets is read as words
        text = re.sub(r"(^|,\s*)([A-Za-z][^,():]*?):(\d(?:\.\d+)?)(?=\s*(?:,|$))", r"\1(\2:\3)", text)
    if tags:
        missing = [t for t in tags if t.lower() not in text.lower()]
        if missing:
            text = f"{text} {' '.join(missing)}".strip()
    return text
