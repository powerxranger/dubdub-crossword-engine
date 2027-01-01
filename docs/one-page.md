# News crosswords that learn from how they're played

**Krish Aggarwal** · dubdub AI Engineer (Intern – Content Engine) · github.com/powerxranger/dubdub-crossword-engine

**What I built.** A creator agent turns one day's news into a 9×9, 8-word connected crossword. A frozen player agent plays each puzzle as three personas (sports, entertainment, current affairs) under the brief's reading rules and 3/4/6 miss limits. After every round the creator reads only how they played, updates a small playbook and builds the next puzzle. `python -m crossword demo` runs all five rounds; `python -m crossword final` builds the three held-out puzzles.

**How the creator works.**

- **News:** Google News RSS (India, IST day) → decoded publisher links → trafilatura article text; 27–36 articles per day across the three beats, cached.
- **Answers and clues:** an LLM reads each beat's articles and nominates single words that appear verbatim, each with a headline clue and a body clue. Guards reject ungrounded answers and any clue containing the answer. A clue rewrite is rejected if it drifts from the validated draft.
- **Layout:** an exact backtracking solver packs 8 answers into a 9×9 grid satisfying the supplied checker (every run of 2+ letters is a listed word, single unchecked letters allowed, all cells connected) and the playbook's beat quota and mix of headline words vs body-only words (answer absent from the article headline).
- **Player (never changes):** same prompt, model and code every round, temperature 0, no memory between puzzles. Each persona gets full text only for its beat, headlines for the rest, the clues and grid letters revealed by solved words; never the answers.

**The playbook it learns.** Topic quotas (sum 8), body-clue share per beat, answer familiarity target per beat, and up to 8 guidance rules. After each round:

- **Deterministic controller:** moves only personas outside 5–6. It shifts a word slot from an over-target persona's beat to an under-target persona's beat; raises body-clue share when non-experts are too good or lowers it when they struggle; moves familiarity toward everyday (under) or niche (over) answers. Steps, bounds and the quota sum are unit-tested.
- **LLM coach:** reads wrong guesses, blanks and player reasons, adds at most two general clue-writing rules and may drop an old one. It cannot change numbers or code.

**Rejected.** Fine-tuning or RL on weights (too little data, opaque); free-form self-rewriting prompts (drift and format risk); a fixed grid template (limits the day's vocabulary); generic dictionary fill (answers must come from the day's news); a web UI (the brief is about the loop); paid news APIs (none available; Guardian's test key 401s, GDELT rate-limits).

**What it learned.** Round 1 was too easy (8/8/8) → body-clue share 0.25→0.5, familiarity 3→2 on all beats. Round 2 still easy (7/7/6) → body share →0.75, sports/entertainment familiarity →1. Round 3 landed in band (5/6/6) → no numeric change. Round 4 the sports fan gave up at 4/8 → entertainment and current-affairs body share back to 0.5, sports familiarity 1→2. Round 5 the entertainment fan fell to 4/8 while current affairs rose to 7 → quota current affairs 2→1 and entertainment 3→4, entertainment body share 0.5→0.75. The coach accumulated and pruned rules, e.g. *"For entertainment clues, avoid relying on specific social media posts or niche records unless the subject's name is explicitly provided in the clue."*

**Did it improve?** Training, persona-days in the 5–6 band: 0/3 → 1/3 → 3/3 → 2/3 → 0/3 (6/15); the middle rounds show the controller working, the last reflects one-day noise. On three unseen days the frozen learned creator (v5) scored `final-1` 5/4/5, `final-2` 8/6/5, `final-3` 5/7/6 — **6/9 persona-days in band, 2/3 on every puzzle**. The untrained v0 creator on the same three days scored 6/5/7, 7/7/7, 6/7/5 — 4/9 in band. So learning helped (6/9 vs 4/9; mean solves nearer the 5.5 midpoint), but it is a modest, noisy improvement, not a stable optimum: one news day can move a persona by 1–2 words and the final playbook carries some overcorrection from round 5. With 5 rounds × 8 words I would not claim more.

**Where the player is unlike a real person.** It is an LLM with broad pretraining knowledge and may know a niche word from world knowledge even with only a headline, so non-beat clues are easier than for a real reader. It never tires, misreads the grid, asks for a hint or retries a word; giving up is a hard streak rule and it always produces a guess when it has one. Its "reading" is plain text capped at 3,200 characters per article. Creator and player share one model family, so they can share blind spots. The three personas are prompts, not measured human audiences.
