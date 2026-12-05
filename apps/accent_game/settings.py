"""Make it yours: the game's settings. Change them here; the rest of the folder is how the game works."""

SHARES = [0.2, 0.4, 0.6, 0.8, 1.0]  # each clue's gain, as a share of the dial's top gain. The first clue scores most.
VOICES = ["flux-kit-en", "flux-marcus-en"]  # Accents rounds and the harder level: one is picked for each round
VOICE = "flux-kit-en"  # every other round: always this one, so its own accent never muddles an emotion or character
CHOICES = 12  # names on offer each round: the secret dial, and others of its kind picked at random
MODES = {
    "accent": {"label": "Accents", "question": "Based on the sound, where am I from?"},
    "emotion": {"label": "Emotions", "question": "Based on the sound, how am I feeling?"},
    "character": {"label": "Characters", "question": "Based on the sound, which character am I?"},
}
# The harder level: one voice with a dial of each of these kinds on at once, and a pick for each kind. Each pick
# is played, saved and scored exactly like a round of its own kind: the same names on offer, gains and points.
HARDER = {"label": "Harder level", "kinds": ["accent", "emotion", "character"],
          "question": "Based on the sound, where am I from, how am I feeling, and which character am I?"}
# A mode plays every dial in its group from GET /dials, but the gateway files some dials under a group
# that doesn't fit the mode's question ("character" holds nervous, an emotion). These are moved.
REGROUP = {"nervous": "emotion"}
TOPICS = ["my morning", "a meal I cooked", "my family", "a hobby", "the weather this week", "my pet",
          "getting to work", "plans for the weekend", "a childhood memory", "learning something new",
          "my neighbours", "a trip to the shops"]
WRITER = f"""You write lines for a listening game. Players hear a voice and guess how it was changed:
an accent, an emotion or a character voice. So the words must give nothing away.
Write exactly {len(SHARES)} lines, one per line, with no numbering. Each line is one or two short
sentences, 14 to 24 words in total, in the first person, about the topic you're given.
Keep them flat and factual: no feelings, no exclamation marks, no jokes, no slang or dialect words,
and no place names, nationalities, foods, sports or anything else that hints at a country.
Pick everyday words with many different vowel sounds (water, better, car, dance, home, about,
night, bird, three, today), because that's where an accent shows.
No quotes, brackets, emoji or markdown."""
# What the voice says when a round ends. Like every clue, it's sent with the secret dial alone, at its top gain,
# so it's the same voice you've been hearing. No [emotion] tags here: a second dial would change how it sounds.
RIGHT_FIRST, RIGHT, WRONG = "On the very first clue!", "You got it!", "Not this time."
REVEAL = {"accent": "I'm from {name}.", "emotion": "Right now, you're listening to {name} at full strength.",
          "character": "Right now, you're listening to {name} at full strength."}
# The harder level's answer, said with its three dials together at their top gains.
ALL_RIGHT, SOME_RIGHT = "You got all three!", "You got {n} of three."
REVEAL_HARDER = "I'm from {accent}, and you're listening to {emotion} and {character}, all at full strength."

NAME = "Mystery"  # what the page calls the voice
LLM_TRIES = 2  # how often the LLM is asked for a round's lines before the round is called off
