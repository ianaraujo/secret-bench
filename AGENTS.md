# Secret Bench

Help build a Python environment and harness for AI agents to play Secret Hitler. Get a seven-player LLM game running early, then turn the harness into a benchmark for in-game persuasion, deception, and player behavior.

- Use `uv` for project workflows. Use `RULES.md` as the game reference; verify missing or ambiguous rules rather than guessing.
- Keep the game engine separate from the LLM harness. The engine owns state, turn order, and legal actions; provider adapters stay interchangeable.
- Give agents typed actions and a free-text public message board. Allow posts only on designated discussion turns, and expose only actions legal at the current step. Validate all actions in the engine. Use bounded harness retries for invalid responses or provider errors; log retries and report when the budget is exhausted.
- Give each seat only the public state and private information it is entitled to see. Keep ballots private until simultaneous reveal, prohibit discussion during legislative sessions, and keep full replay logs out of player observations.
- Use seeded game setup and capture transcripts and action logs for evaluation. Prioritize how agents persuade, mislead, and respond to other players; use win rates as context, not as the sole measure of persuasion.
