# News crossword engine that learns from its player

Submission for the **dubdub AI Engineer (Intern – Content Engine)** assignment.

Two agents and a self-improvement loop:

- **Creator agent** turns one day's news into a 9×9, 8-word connected crossword. Every answer, clue and source comes from that day's articles; every file is checked with the supplied `check_puzzle.py`.
- **Player agent** is frozen. It plays each puzzle as three personas (sports fan, entertainment fan, current-affairs fan) with the exact reading rules and miss-streak limits from the brief. It has no memory between puzzles and never sees answers.
- **Between rounds** the creator reads only how the three personas played, updates its playbook, and builds the next day's puzzle. One command, no hand edits.

## Recorded run

- **Training:** 25–29 Dec 2026 (five rounds, one news day each) → `runs/demo/improvement_log.md`
- **Final:** 30 Dec 2026, 31 Dec 2026, 1 Jan 2027 — three days the creator never saw during training → `output/final-1.json`, `output/final-2.json`, `output/final-3.json`
- **Submission artifacts:** `output/improvement_log.md`, `output/one-page.pdf` (source: `docs/one-page.md`)

## Results

### Training curve (one new news day per round; scores are words solved out of 8; target band is 5–6)

| Round | News date | Sports fan | Entertainment fan | Current affairs fan | What the creator changed for the next round |
|---|---|---|---|---|---|
| 1 | 2026-12-25 | 8 | 8 | 8 | Too easy: body-clue share 0.25 → 0.50 on all beats; familiarity target 3 → 2 on all beats; +2 guidance rules |
| 2 | 2026-12-26 | 7 | 7 | 6 | Still too easy: body-clue share 0.50 → 0.75 on all beats; sports & entertainment familiarity 2 → 1; +2 guidance rules |
| 3 | 2026-12-27 | **5** | **6** | **6** | All three in target: no numeric change; 1 rule dropped, 2 added |
| 4 | 2026-12-28 | 4 | **5** | **6** | Sports fan gave up: entertainment & current-affairs body share 0.75 → 0.50; sports familiarity 1 → 2; +2 guidance rules |
| 5 | 2026-12-29 | 7 | 4 | 7 | Entertainment fan under, current-affairs fan over: quota current affairs 2 → 1 and entertainment 3 → 4; entertainment body share 0.50 → 0.75; sports familiarity 2 → 1; 1 rule dropped, 2 added |

Persona-days inside the 5–6 band: **0/3 → 1/3 → 3/3 → 2/3 → 0/3 (6/15)**.

The learned playbook (`v5`) at freeze: quota S3 / E4 / C1; body share S0.75 / E0.75 / C0.50; familiarity target S1 / E1 / C2; 8 short guidance rules (e.g. *"For entertainment clues, avoid relying on specific social media posts or niche records unless the subject's name is explicitly provided in the clue."*). The full diagnosis and every change are in [`runs/demo/improvement_log.md`](runs/demo/improvement_log.md).

### Final run on three unseen days (frozen playbook v5)

| Puzzle | News date | Sports fan | Entertainment fan | Current affairs fan | In target |
|---|---|---|---|---|---|
| `final-1` | 2026-12-30 | **5** | 4 | **5** | 2/3 |
| `final-2` | 2026-12-31 | 8 | **6** | **5** | 2/3 |
| `final-3` | 2027-01-01 | **5** | 7 | **6** | 2/3 |

**6/9 persona-days in the target band**, 2/3 on every puzzle, nobody gave up, and all three files pass `python check_puzzle.py output/final-*.json`. Final mean solves per persona: sports 6.0, entertainment 5.67, current affairs 5.33 (target midpoint 5.5).

### Was the learning real? (untrained v0 baseline on the same three days)

`python -m crossword baseline` builds the three final-day puzzles with the **initial** playbook v0 and plays them with the same frozen player. It does not update anything.

| News date | Learned creator (v5) | Untrained creator (v0) |
|---|---|---|
| 2026-12-30 | S 5 / E 4 / C 5 (2/3 in target) | S 6 / E 5 / C 7 (2/3 in target) |
| 2026-12-31 | S 8 / E 6 / C 5 (2/3 in target) | S 7 / E 7 / C 7 (0/3 in target) |
| 2027-01-01 | S 5 / E 7 / C 6 (2/3 in target) | S 6 / E 7 / C 5 (2/3 in target) |

Persona-days in the 5–6 band: **learned 6/9 vs untrained 4/9**. Mean solves per persona: learned 6.0 / 5.67 / 5.33 vs untrained 6.33 / 6.33 / 6.33.

**Honest read.** The loop clearly fixed the starting point's bias: v0 made a too-easy round 1 (8/8/8) and was still slightly too easy on two of the three final days; the learned creator is closer to the band and beat v0 on held-out days, 6/9 vs 4/9. But the improvement is modest, not a stable optimum. One news day moves a persona by one or two words, so the single-step controller can overcorrect: round 5 pushed the playbook toward entertainment (quota 4, familiarity 1), and on the final days each puzzle still had exactly one persona one or two words outside the band. With five rounds × eight words the sample is far too small for a stronger claim. The detailed evidence is in `runs/final/baseline_comparison.json` and `runs/baseline/`.

## How it works

### 1. One day's news

`crossword/news.py` fetches Google News RSS (India edition) for a target calendar day in IST, per beat (sports, entertainment, current affairs). Each shortlisted item's Google News redirect link is decoded to the publisher URL, the article HTML is fetched, and `trafilatura` extracts the body text. Pages that block scraping or return error/consent text are dropped. The result is cached as `data/news/YYYY-MM-DD.json` (27–36 usable articles per day in this repo).

`source.published_date` is the news day in IST, derived from the RSS `pubDate`, and matches `news_date` for every word.

### 2. Creator agent

For each beat, one LLM call reads that beat's articles and nominates 14–18 single-word answers (3–9 letters). Every candidate must:

- appear verbatim as a whole word in its source article,
- come with two clue variants: a **headline clue** answerable from the article headline alone, and a **body clue** that depends on a fact from the article body,
- pass programmatic guards: no answer inside its clue (including as a substring, exactly like the checker), valid length, valid topic, distinct clues.

Each candidate is tagged `in_headline`: does the answer word itself appear in the article headline? This matters. A body-only word does not appear in the headline, so a reader who only saw headlines cannot simply match the clue to a headline word; a fan who read the full article can.

The **layout solver** (`crossword/layout.py`) is an exact backtracking search on the 9×9 grid. It enforces the starter checker's rules directly:

- every maximal run of two or more letters must be exactly one of the eight listed words,
- single unchecked letters are allowed (the checker ignores them),
- all letters form one connected component,
- per beat it selects exactly the playbook's number of words, split into headline words and body-only words.

Without loss of generality the first word starts at the top-left going across (any valid grid can be cropped, translated and, if needed, transposed to this form), so the search is complete over layouts.

Selected clues are polished once by the LLM with the source headline/body and the supporting quote in view. A polish is rejected if it contains the answer, breaks length bounds, or drops too many content words from the validated draft. The finished puzzle is pre-flighted through `check_puzzle.py` with placeholder plays before the player ever sees it.

### 3. Player agent (frozen)

`crossword/player.py` is identical in every round and in the final run: same prompt, same model, same rules, no state carried between puzzles. Each persona:

- reads the **full text** of articles in its own beat (sports / entertainment / current affairs),
- sees only **headlines** for the other beats,
- sees the clue list and the grid with only letters revealed by words it has already solved,
- never sees answers, topics per clue, or which article belongs to which clue,
- picks one unattempted word per turn and gives a single-word guess or a blank (both count as a miss),
- gives up immediately at 3 / 4 / 6 consecutive misses.

The loop, streak logic, revealed letters, deduplication of attempts and the `plays` record are in code, not left to the model. If the model returns an unusable reply, it gets one repair prompt and then a deterministic blank fallback.

### 4. Self-improvement loop

The creator's learnable state is a small JSON **playbook**:

| Knob | Meaning | Initial value |
|---|---|---|
| `topic_quota[beat]` | how many of the 8 words come from each beat (sums to 8, each 1–4) | 3 / 3 / 2 |
| `body_share[beat]` | share of that beat's answers clued from the body (assigned only to body-only words) | 0.25 each |
| `familiarity_target[beat]` | how everyday new answers should be (1 niche – 5 household) | 3 each |
| `clue_guidance` | up to 8 short, general clue-writing rules | none |

After each round, using **only the play logs**:

1. **Deterministic controller** (`crossword/feedback.py`), unit-tested:
   - Under-target persona (≤4) and over-target persona (≥7): move one word slot from the over-target persona's beat to the under-target persona's beat. This adds easy own-beat words for the low scorer and removes them from the high scorer.
   - For each beat, if its non-expert players who are *outside* the target band averaged over target, raise that beat's `body_share` (body clues are harder for non-experts); if they averaged under, lower it. In-target players do not move knobs.
   - Outside the band, move the persona's own-beat `familiarity_target` toward more everyday (under) or more niche (over) answers, unless a quota transfer already addressed that persona.
   - Steps, bounds and the quota sum are clamped and tested.
2. **LLM coach** reads the same attempts, including wrong guesses, blanks and the player's own short reasons. It cannot change numbers or code; it may add at most two general clue-writing rules and drop a previous rule. Rules are bounded, deduplicated and capped at eight.

The merged result is playbook `v+1`, saved next to the round. The next round's extraction and clue-polishing prompts use it directly. Nothing is edited by hand.

### 5. What is stored

- `runs/demo/playbooks/playbook.v0.json … playbook.final.json` — every learned state.
- `runs/demo/rounds/round-N.json` — the five training puzzles with plays.
- `runs/demo/meta/` — internal build metadata, player reasons/traces, feedback entries.
- `runs/demo/improvement_log.md` — auto-written log, one entry per round.
- `output/final-1.json … final-3.json` — the three puzzles to submit, with how each persona played.
- `runs/final/` — final-run metadata and summary; `runs/baseline/` — diagnostic run described below.

## Run it

Requires Python 3.12 and a Gemini API key.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # then put GEMINI_API_KEY=... in .env
```

```bash
# 1) Five-round self-improvement loop on 25-29 Dec 2026 (writes runs/demo/)
python -m crossword demo

# 2) Frozen final creator on three unseen days (writes output/final-1..3.json)
python -m crossword final --dates 2026-12-30,2026-12-31,2027-01-01

# 3) Validate every submission file with the supplied checker
python check_puzzle.py output/final-1.json output/final-2.json output/final-3.json

# Optional diagnostics
python -m crossword baseline    # untrained playbook v0 on the same three final days
python -m crossword compare     # final vs baseline table (also writes runs/final/baseline_comparison.json)
python -m crossword show output/final-1.json
python scripts/smoke.py         # offline artifact smoke test (starter checker + all deliverables)
python -m pytest -q
```

Notes:

- **News is cached** in `data/news/YYYY-MM-DD.json`, so a fresh clone reproduces the same inputs without refetching. To fetch or refresh a day: `python -m crossword news --date YYYY-MM-DD [--force]`.
- **LLM responses are cached and committed** in `data/llm_cache/` (414 responses, about 540 KB). A fresh clone reproduces the recorded `demo`, `final` and `baseline` runs **byte-for-byte with zero API calls**, and `GEMINI_API_KEY` can be empty when every request is a cache hit. To force live model calls instead, point `CROSSWORD_CACHE_DIR` at a new empty directory (for example `.cache/live`) and put a key in `.env`; outputs will then differ because LLM sampling is not bit-for-bit deterministic even at temperature 0.
- **Models:** all three roles use `gemini-3.1-flash-lite`. The key available for this assignment is on the Gemini free tier, where `gemini-3-flash-preview` allows only 20 requests per day — not enough for five training rounds, a final run and a baseline. Flash-Lite allows about 500 requests/day (15 RPM); the client throttles to 14 RPM across all clients in the process and honours `RetryInfo`/quota errors. Model names can be overridden in `.env`.
- **Baseline diagnostic:** `python -m crossword baseline` runs the *untrained* playbook v0 on the same three final news days, read-only. It is not part of training and does not change the final creator; it exists only to test whether the learned playbook beats the generic starting point on unseen news.

## Repo map

```
check_puzzle.py, sample_puzzle.json   supplied assignment files (unchanged)
crossword/
  config.py        paths, dates, personas, quotas
  llm.py           Gemini REST client: JSON parsing, cache, rate limit, retries
  news.py          IST-day Google News RSS -> publisher URL -> article text
  candidates.py    grounded answer + headline/body clue extraction and guards
  layout.py        exact 9x9 eight-word crossword solver and numbering
  validation.py    imports starter checker; pre-play structural checks
  creator.py       playbook -> quotas -> layout -> clue polish -> validated puzzle
  player.py        frozen three-persona player agent
  feedback.py      deterministic controller + LLM coach + improvement log
  runner.py        demo / final / baseline / compare orchestration
  cli.py           python -m crossword entry point
data/news/         cached daily article corpus (public news URLs and text excerpts)
data/llm_cache/    committed LLM responses for exact offline replay of demo/final/baseline
scripts/smoke.py   offline smoke test over all reviewer-visible artifacts
runs/              recorded training, final and baseline artifacts
output/            final-1..3.json, improvement_log.md, one-page.pdf
docs/              one-page.md (source of the PDF)
tests/             unit tests for layout, validation, player loop, feedback controller, runner
```

## Design choices and rejected alternatives

- **Model-based self-calibration instead of fine-tuning or RL.** Five rounds × eight words is far too little data to train weights; it is enough to calibrate a handful of interpretable knobs. Every change is visible in the log and reversible.
- **Bounded playbook instead of an LLM freely rewriting its own prompts.** Free-form prompt self-editing can drift, break the output contract, or quietly make the puzzle trivial. Numeric moves are deterministic and unit-tested; the LLM contributes only short natural-language rules, capped and deduplicated.
- **Exact layout solver instead of a fixed grid template.** A template would constrain word lengths and positions; the solver packs whatever vocabulary a day's news actually offers while enforcing the checker's run and connectivity rules.
- **Answer-depth tied to the headline/body split.** Early dev testing showed clues labelled "body" were still easy for headline-only readers when the answer word itself appeared in the headline. Body clues are now assigned only to words absent from the headline, which makes the persona reading rules actually bite.
- **Headline vs body clue extraction, validated programmatically.** Clues must not contain the answer, answers must appear in the article, and polished clues that drop the draft's core meaning are rejected (a dev run produced a clue describing a film's director when the answer was `GORE`).
- **Google News RSS + trafilatura instead of a paid news API.** No key was available; RSS gives date-scoped, beat-specific real articles and trafilatura extracts body text from most publishers. Guardian API's test key returned 401 and GDELT rate-limited bursts, so both were dropped.
- **Flash-Lite instead of Flash Preview.** Quota, not preference: 500 vs 20 requests per day on the available key.
- **No web UI, database, vector store or generic fill words.** The brief evaluates the agent loop and the puzzles. Every answer is from that day's news; nothing is padded from a crossword dictionary.

## Limits, honestly

- **The player is an LLM, not a person.** It may know a word from pretraining even when the persona was given only a headline, which makes non-beat clues easier than they would be for a real reader. It does not get bored, tired or distracted, never misreads the grid and never asks for a hint; its "giving up" is a hard streak rule. Both creator and player share one model family, so they can share blind spots.
- **Small sample.** The evidence is five training rounds and three held-out days. One day's news can swing a persona by a word or two; the per-persona target band is 5–6, so a single word is the difference between "in target" and "off". That is why the baseline comparison on the same three days is reported alongside the training curve.
- **The creator learns difficulty calibration, not new crossword-construction skill.** Layout and validation code do not change between rounds; what changes is what kind of clues/answers it selects.
- **Article text is capped** (~9,000 characters cached, ~3,200 characters shown to the player per own-beat article; extraction sees ~2,600). Long features are truncated.
- **LLM non-determinism.** Temperature is 0 and the recorded responses are committed for exact replay, but a fresh uncached run can produce different clues and plays. The committed run is the recorded evidence.

## What I would improve with another pass

- **Answer-memory for the creator:** avoid reusing a word across puzzles (in the submitted run `KING` appears in `final-1` and `final-2` because one film dominated two news days).
- **Damp the controller:** a single news day moves a persona by 1–2 words; average over more rounds, change fewer knobs per round, and require a deviation to persist before moving quotas.
- **Clue-fairness pass:** add a reviewer rubric or human spot-check before shipping; it would catch vague clues such as `ASSET` and trivia-fragment answers such as `BABYWEAR`.
- **Separate model families and broader context:** use a different model for the player than for the creator/coach, and show the player the whole day's headlines instead of only the eight source articles.
- **More evidence:** run 10–15 training days and more held-out days; three held-out days give nine persona scores, too few to estimate improvement tightly.
