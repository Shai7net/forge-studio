"""The Hebrew prompt writer: an idea in Hebrew (or any language) becomes an English prompt written the way the
target model reads best, and it learns from the user's 👍 and 👎 (see memory.py)."""

from . import styles


def compose(source, target, memory=None, creativity="Rich", aspect=""):
    """What the model is asked: (system, example turns, the request, the LoRA tags kept aside). `creativity`: the
    strength under 🌐 (0.1 literal to 1 creative) or a level's name; `aspect`: "W:H" of the picture (Ideogram)."""
    text, tags = styles.split_tags(source)
    # a JSON answer is long: two learned examples leave room for it in the writer's context
    count = 2 if target in styles.JSON_TARGETS else 3
    examples, notes, avoid, words = (memory.lessons(text, target, examples=count) if memory is not None
                                     else ([styles.example(target)], [], [], []))
    system = styles.system_prompt(target, creativity, notes, avoid, words, aspect)
    return system, examples, text, tags
