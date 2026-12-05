"""Make it yours: the game's settings. Change them here; the rest of the folder is how the game works."""

SHARES = [0.2, 0.4, 0.6, 0.8, 1.0]  # each clue's gain, as a share of the dial's top gain. The first clue scores most.
VOICES = ["flux-kit-en", "flux-marcus-en"]  # one is picked for each round
CHOICES = 12  # names on offer each round: the secret dial, and others of its kind picked at random
MODES = {
    "accent": {"label": "Accents", "question": "Where am I from?"},
    "emotion": {"label": "Emotions", "question": "How am I feeling?"},
    "character": {"label": "Characters", "question": "Which character am I?"},
}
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
REVEAL = {"accent": "I'm from {name}.", "emotion": "That was {name}, at full strength.",
          "character": "That was {name}, at full strength."}

NAME = "Mystery"  # what the page calls the voice
LLM_TRIES = 2  # how often the LLM is asked for a round's lines before the round is called off
