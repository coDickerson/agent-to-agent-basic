# Hear the dial

Deepgram's steering API changes how a voice sounds with dials, in three kinds: accents, emotions and characters.

Hear the dial is a guessing game built on them. A voice reads a short line with one dial on, and you guess which
dial it is from the sound alone. Each clue turns the dial up, so naming it at a lower gain earns more points.

The API also takes several dials at once, so the harder level turns on an accent, an emotion and a character
together, and you name all three.

Below the game, a graph shows how well people recognize each dial at each gain, and what they confuse it with.
That's why we built it: Deepgram needs to know this, and only listeners can tell.

Play it at <https://agent-to-agent-basic.vercel.app>, or locally with `uv run -m apps.accent_game`.
