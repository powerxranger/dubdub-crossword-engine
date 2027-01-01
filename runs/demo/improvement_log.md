# Improvement log

_Written automatically by `python -m crossword demo`; one entry per training round._

- Creator model: `gemini-3.1-flash-lite`; Coach model: `gemini-3.1-flash-lite`; Player model: `gemini-3.1-flash-lite`
- Target: each persona solves 5 or 6 of the 8 words.
- Only the player's attempts are used: scores drive the numeric controller; wrong guesses, blanks and player reasons drive the LLM coach's clue-writing guidance.

## Summary

| Round | News date | Sports fan | Entertainment fan | Current affairs fan | Creator changes |
|---|---|---|---|---|---|
| 1 | 2026-12-25 | 8/8 | 8/8 | 8/8 | body_share, body_share, body_share, familiarity_target, familiarity_target, familiarity_target, guidance |
| 2 | 2026-12-26 | 7/8 | 7/8 | 6/8 | body_share, body_share, body_share, familiarity_target, familiarity_target, guidance |
| 3 | 2026-12-27 | 5/8 | 6/8 | 6/8 | guidance |
| 4 | 2026-12-28 | 4/8 | 5/8 | 6/8 | body_share, body_share, familiarity_target, guidance |
| 5 | 2026-12-29 | 7/8 | 4/8 | 7/8 | topic_quota, body_share, familiarity_target, guidance |

## Round 1 - 2026-12-25 (round-1)

Playbook v0 -> v1

### How each persona played

- **sports_fan: 8/8 solved** - The player successfully leveraged both headline keywords and specific athlete names to solve all sports-related clues.
  - Attempts: 1A (entertainment, headline): `KING` [yes]; 5A (sports, body): `JAVELIN` [yes]; 4D (sports, headline): `TENNIS` [yes]; 2D (sports, headline): `GOALS` [yes]; 7A (entertainment, headline): `TRENDS` [yes]; 8A (current_affairs, headline): `PORTALS` [yes]; 6D (entertainment, body): `POET` [yes]; 3D (current_affairs, body): `SANDBOXES` [yes]
- **entertainment_fan: 8/8 solved** - The player effectively used headline context to identify film-related answers and general definitions for artistic terms.
  - Attempts: 1A (entertainment, headline): `KING` [yes]; 4D (sports, headline): `TENNIS` [yes]; 7A (entertainment, headline): `TRENDS` [yes]; 2D (sports, headline): `GOALS` [yes]; 6D (entertainment, body): `POET` [yes]; 5A (sports, body): `JAVELIN` [yes]; 8A (current_affairs, headline): `PORTALS` [yes]; 3D (current_affairs, body): `SANDBOXES` [yes]
- **current_affairs_fan: 8/8 solved** - The player demonstrated strong proficiency in connecting technical body-text definitions to their respective current affairs topics.
  - Attempts: 1A (entertainment, headline): `KING` [yes]; 3D (current_affairs, body): `SANDBOXES` [yes]; 8A (current_affairs, headline): `PORTALS` [yes]; 2D (sports, headline): `GOALS` [yes]; 4D (sports, headline): `TENNIS` [yes]; 5A (sports, body): `JAVELIN` [yes]; 7A (entertainment, headline): `TRENDS` [yes]; 6D (entertainment, body): `POET` [yes]

### What the creator changed

- `body_share`: sports 0.25->0.50 - out-of-band non-sports fans averaged 8.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `body_share`: entertainment 0.25->0.50 - out-of-band non-entertainment fans averaged 8.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `body_share`: current_affairs 0.25->0.50 - out-of-band non-current_affairs fans averaged 8.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `familiarity_target`: current_affairs 3->2 - current_affairs_fan solved 8/8 (over target): asked for more niche current_affairs answers
- `familiarity_target`: entertainment 3->2 - entertainment_fan solved 8/8 (over target): asked for more niche entertainment answers
- `familiarity_target`: sports 3->2 - sports_fan solved 8/8 (over target): asked for more niche sports answers
- guidance added: "For headline-based clues, ensure the primary noun or subject mentioned in the headline is referenced to anchor the player's search."
- guidance added: "When writing body-based clues for technical terms, provide a clear, dictionary-style definition that avoids overly abstract phrasing."

**Coach's reading:** All players successfully solved every clue, indicating that the current balance of headline-based and body-based clues is highly effective. The reliance on explicit keywords from headlines and clear definitions in the body text allowed for consistent performance across all three personas.

**Guidance now in force:**
- For headline-based clues, ensure the primary noun or subject mentioned in the headline is referenced to anchor the player's search.
- When writing body-based clues for technical terms, provide a clear, dictionary-style definition that avoids overly abstract phrasing.

_Playbook after round 1: quota={'sports': 3, 'entertainment': 3, 'current_affairs': 2}, body_share={'sports': 0.5, 'entertainment': 0.5, 'current_affairs': 0.5}, familiarity_target={'sports': 2, 'entertainment': 2, 'current_affairs': 2}._

## Round 2 - 2026-12-26 (round-2)

Playbook v1 -> v2

### How each persona played

- **sports_fan: 7/8 solved** - Maintained high accuracy but struggled when a body clue required a specific technical role rather than a general term.
  - Attempts: 2D (sports, headline): `TOSS` [yes]; 1D (sports, body): `PITCH` [yes]; 1A (entertainment, headline): `PROTEST` [yes]; 3D (sports, body): `SPINNER` [yes]; 4D (current_affairs, headline): `ELECTION` [yes]; 7A (entertainment, body): `FUGITIVE` [no]; 6A (entertainment, body): `BUDGET` [yes]; 5A (current_affairs, body): `SENATE` [yes]
- **entertainment_fan: 7/8 solved** - Successfully identified character roles when the clue provided enough context to distinguish between a profession and a title.
  - Attempts: 1A (entertainment, headline): `PROTEST` [yes]; 2D (sports, headline): `TOSS` [yes]; 7A (entertainment, body): `SURGEON` [yes]; 6A (entertainment, body): `BUDGET` [yes]; 4D (current_affairs, headline): `ELECTION` [yes]; 1D (sports, body): `PITCH` [yes]; 3D (sports, body): `BOWLER` [no]; 5A (current_affairs, body): `SENATE` [yes]
- **current_affairs_fan: 6/8 solved** - Struggled with entertainment-based body clues, indicating a need for clearer signposting when crossing topic boundaries.
  - Attempts: 4D (current_affairs, headline): `ELECTION` [yes]; 5A (current_affairs, body): `SENATE` [yes]; 1A (entertainment, headline): `PROTEST` [yes]; 2D (sports, headline): `TOSS` [yes]; 7A (entertainment, body): `FUGITIVE` [no]; 6A (entertainment, body): `BUDGET` [yes]; 1D (sports, body): `PITCH` [yes]; 3D (sports, body): `BOWLING` [no]

### What the creator changed

- `body_share`: sports 0.50->0.75 - out-of-band non-sports fans averaged 7.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `body_share`: entertainment 0.50->0.75 - out-of-band non-entertainment fans averaged 7.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `body_share`: current_affairs 0.50->0.75 - out-of-band non-current_affairs fans averaged 7.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `familiarity_target`: entertainment 2->1 - entertainment_fan solved 7/8 (over target): asked for more niche entertainment answers
- `familiarity_target`: sports 2->1 - sports_fan solved 7/8 (over target): asked for more niche sports answers
- guidance added: "For body-based clues involving specific roles or professions, ensure the clue includes a unique descriptor from the text to distinguish it from broader categories."
- guidance added: "When writing body clues for entertainment topics, prioritize identifying the subject by their specific role or function within the narrative rather than just their name."

**Coach's reading:** Players performed well on headline-based clues but struggled with body-based clues that required specific role identification or character details. The confusion between general terms like 'bowler' and specific roles like 'spinner' suggests that body clues need to be more precise regarding the context provided in the text.

**Guidance now in force:**
- For headline-based clues, ensure the primary noun or subject mentioned in the headline is referenced to anchor the player's search.
- When writing body-based clues for technical terms, provide a clear, dictionary-style definition that avoids overly abstract phrasing.
- For body-based clues involving specific roles or professions, ensure the clue includes a unique descriptor from the text to distinguish it from broader categories.
- When writing body clues for entertainment topics, prioritize identifying the subject by their specific role or function within the narrative rather than just their name.

_Playbook after round 2: quota={'sports': 3, 'entertainment': 3, 'current_affairs': 2}, body_share={'sports': 0.75, 'entertainment': 0.75, 'current_affairs': 0.75}, familiarity_target={'sports': 1, 'entertainment': 1, 'current_affairs': 2}._

## Round 3 - 2026-12-27 (round-3)

Playbook v2 -> v3

### How each persona played

- **sports_fan: 5/8 solved** - Struggled with entertainment-specific trivia that lacked sufficient context within the provided text.
  - Attempts: 4A (sports, headline): `CACTUS` [no]; 5D (sports, body): `AUCTION` [yes]; 8A (sports, body): `TITLE` [yes]; 6A (entertainment, headline): `SISTERS` [yes]; 3D (entertainment, body): blank [blank]; 2D (current_affairs, body): `RADIOLOGY` [yes]; 1A (current_affairs, body): `COPRA` [yes]; 7D (entertainment, body): blank [blank]
- **entertainment_fan: 6/8 solved** - Correctly identified the actor's record but was misled by clues that focused on specific names rather than roles.
  - Attempts: 3D (entertainment, body): `KAMRA` [no]; 6A (entertainment, headline): `WANJENS` [no]; 4A (sports, headline): `BOWL` [yes]; 7D (entertainment, body): `STREAK` [yes]; 5D (sports, body): `AUCTION` [yes]; 8A (sports, body): `TITLE` [yes]; 1A (current_affairs, body): `COPRA` [yes]; 2D (current_affairs, body): `RADIOLOGY` [yes]
- **current_affairs_fan: 6/8 solved** - Performed well on factual topics but failed to infer the correct answer when the clue relied on subjective descriptors like 'serene'.
  - Attempts: 1A (current_affairs, body): `COPRA` [yes]; 2D (current_affairs, body): `RADIOLOGY` [yes]; 4A (sports, headline): `BOWL` [yes]; 5D (sports, body): `AUCTION` [yes]; 6A (entertainment, headline): `SISTERS` [yes]; 8A (sports, body): `STILL` [no]; 7D (entertainment, body): `STREAK` [yes]; 3D (entertainment, body): blank [blank]

### What the creator changed

- guidance removed: "When writing body clues for entertainment topics, prioritize identifying the subject by their specific role or function within the narrative rather than just their name."
- guidance added: "For entertainment clues, avoid relying on specific social media posts or niche records unless the subject's name is explicitly provided in the clue."
- guidance added: "When writing body-based clues, avoid using subjective adjectives that do not directly describe the answer's function or definition."

**Coach's reading:** Players struggled with entertainment clues that relied on specific social media posts or niche actor records not clearly linked to the primary subject. While headline-based clues were generally successful, body-based clues for entertainment topics need more context to bridge the gap for non-specialist readers.

**Guidance now in force:**
- For headline-based clues, ensure the primary noun or subject mentioned in the headline is referenced to anchor the player's search.
- When writing body-based clues for technical terms, provide a clear, dictionary-style definition that avoids overly abstract phrasing.
- For body-based clues involving specific roles or professions, ensure the clue includes a unique descriptor from the text to distinguish it from broader categories.
- For entertainment clues, avoid relying on specific social media posts or niche records unless the subject's name is explicitly provided in the clue.
- When writing body-based clues, avoid using subjective adjectives that do not directly describe the answer's function or definition.

_Playbook after round 3: quota={'sports': 3, 'entertainment': 3, 'current_affairs': 2}, body_share={'sports': 0.75, 'entertainment': 0.75, 'current_affairs': 0.75}, familiarity_target={'sports': 1, 'entertainment': 1, 'current_affairs': 2}._

## Round 4 - 2026-12-28 (round-4)

Playbook v3 -> v4

### How each persona played

- **sports_fan: 4/8 solved**, gave up - Struggled with non-sports terminology and gave up when faced with complex technical or character-based clues.
  - Attempts: 4A (sports, body): `BOWL` [yes]; 7A (sports, headline): `TRANSFER` [yes]; 5A (entertainment, headline): `KING` [yes]; 1D (entertainment, body): `POPCORN` [yes]; 6A (entertainment, body): `ELOIS` [no]; 1A (current_affairs, body): `QUANTA` [no]; 2D (current_affairs, body): `STIMULUS` [no]
  - Never reached: 3D
- **entertainment_fan: 5/8 solved** - Correctly identified headline-anchored clues but relied on character names rather than the specific role description provided in the text.
  - Attempts: 1D (entertainment, body): `POPCORN` [yes]; 5A (entertainment, headline): `KING` [yes]; 6A (entertainment, body): `FRAN` [no]; 4A (sports, body): `BOWL` [yes]; 7A (sports, headline): `TRANSFER` [yes]; 1A (current_affairs, body): `PHOTON` [no]; 3D (sports, body): `SPINNER` [yes]; 2D (current_affairs, body): `STIMULUS` [no]
- **current_affairs_fan: 6/8 solved** - Demonstrated the highest success rate by focusing on specific terminology found directly in the text, though still tripped up by sports-specific jargon.
  - Attempts: 1A (current_affairs, body): `PIXELS` [yes]; 5A (entertainment, headline): `KING` [yes]; 2D (current_affairs, body): `SUBSIDIES` [yes]; 6A (entertainment, body): `ELOISE` [no]; 4A (sports, body): `BOWL` [yes]; 7A (sports, headline): `TRANSFER` [yes]; 1D (entertainment, body): `POPCORN` [yes]; 3D (sports, body): `BOWLING` [no]

### What the creator changed

- `body_share`: entertainment 0.75->0.50 - out-of-band non-entertainment fans averaged 4.0/8 (need easier); body clues are the fair way to adjust difficulty for non-experts.
- `body_share`: current_affairs 0.75->0.50 - out-of-band non-current_affairs fans averaged 4.0/8 (need easier); body clues are the fair way to adjust difficulty for non-experts.
- `familiarity_target`: sports 1->2 - sports_fan solved 4/8 (under target): asked for more everyday sports answers
- guidance added: "For character-based clues, avoid using names that might distract players; instead, focus on the specific action or state described in the text."
- guidance added: "When defining technical or scientific terms, ensure the clue uses the exact terminology found in the article to prevent players from guessing related but incorrect synonyms."

**Coach's reading:** Players struggled with character-specific entertainment clues and technical terminology, often guessing based on thematic associations rather than precise definitions. While headline-based clues performed well, body-based clues for niche roles or scientific concepts frequently led to incorrect inferences.

**Guidance now in force:**
- For headline-based clues, ensure the primary noun or subject mentioned in the headline is referenced to anchor the player's search.
- When writing body-based clues for technical terms, provide a clear, dictionary-style definition that avoids overly abstract phrasing.
- For body-based clues involving specific roles or professions, ensure the clue includes a unique descriptor from the text to distinguish it from broader categories.
- For entertainment clues, avoid relying on specific social media posts or niche records unless the subject's name is explicitly provided in the clue.
- When writing body-based clues, avoid using subjective adjectives that do not directly describe the answer's function or definition.
- For character-based clues, avoid using names that might distract players; instead, focus on the specific action or state described in the text.
- When defining technical or scientific terms, ensure the clue uses the exact terminology found in the article to prevent players from guessing related but incorrect synonyms.

_Playbook after round 4: quota={'sports': 3, 'entertainment': 3, 'current_affairs': 2}, body_share={'sports': 0.75, 'entertainment': 0.5, 'current_affairs': 0.5}, familiarity_target={'sports': 2, 'entertainment': 1, 'current_affairs': 2}._

## Round 5 - 2026-12-29 (round-5)

Playbook v4 -> v5

### How each persona played

- **sports_fan: 7/8 solved** - The sports fan performed well but was misled by a broad entertainment clue that lacked specific context.
  - Attempts: 1A (sports, headline): `TEST` [yes]; 7A (sports, body): `BOUNCER` [yes]; 5D (entertainment, body): `RAMA` [no]; 2D (sports, body): `STUMPS` [yes]; 6A (entertainment, headline): `DIP` [yes]; 1D (entertainment, body): `THEATRE` [yes]; 3D (current_affairs, headline): `CALENDAR` [yes]; 4A (current_affairs, body): `PARCEL` [yes]
- **entertainment_fan: 4/8 solved** - The entertainment fan struggled with non-entertainment topics, highlighting a need for more accessible clues for cross-beat content.
  - Attempts: 5D (entertainment, body): `RAMA` [no]; 1D (entertainment, body): `THEATRE` [yes]; 1A (sports, headline): `TEST` [yes]; 6A (entertainment, headline): `DIP` [yes]; 4A (current_affairs, body): `PARCEL` [yes]; 7A (sports, body): `BUMPER` [no]; 3D (current_affairs, headline): blank [blank]; 2D (sports, body): blank [blank]
- **current_affairs_fan: 7/8 solved** - The current affairs fan successfully navigated most clues but also fell for the overly broad entertainment definition.
  - Attempts: 3D (current_affairs, headline): `CALENDAR` [yes]; 1A (sports, headline): `TEST` [yes]; 4A (current_affairs, body): `PARCEL` [yes]; 5D (entertainment, body): `RAMA` [no]; 6A (entertainment, headline): `DIP` [yes]; 1D (entertainment, body): `THEATRE` [yes]; 7A (sports, body): `BOUNCER` [yes]; 2D (sports, body): `STUMPS` [yes]

### What the creator changed

- `topic_quota`: current_affairs 2->1, entertainment 3->4 - current_affairs_fan solved 7/8 (over target 5-6) and entertainment_fan solved 4/8 (under target): moved one word slot from current_affairs to entertainment.
- `body_share`: entertainment 0.50->0.75 - out-of-band non-entertainment fans averaged 7.0/8 (need harder); body clues are the fair way to adjust difficulty for non-experts.
- `familiarity_target`: sports 2->1 - sports_fan solved 7/8 (over target): asked for more niche sports answers
- guidance removed: "For headline-based clues, ensure the primary noun or subject mentioned in the headline is referenced to anchor the player's search."
- guidance added: "For entertainment clues, avoid using broad descriptive nouns that could apply to multiple subjects; instead, include a specific detail from the text to narrow the scope."
- guidance added: "When writing body-based clues for non-technical terms, ensure the clue includes a unique context marker from the article to prevent players from guessing common synonyms."

**Coach's reading:** Players consistently struggled with entertainment clues when the definition was too broad, leading to incorrect guesses like 'RAMA' for 'EPIC'. While headline-based clues were highly effective for all personas, body-based clues for niche sports or entertainment terms require more precise context to avoid synonym confusion.

**Guidance now in force:**
- When writing body-based clues for technical terms, provide a clear, dictionary-style definition that avoids overly abstract phrasing.
- For body-based clues involving specific roles or professions, ensure the clue includes a unique descriptor from the text to distinguish it from broader categories.
- For entertainment clues, avoid relying on specific social media posts or niche records unless the subject's name is explicitly provided in the clue.
- When writing body-based clues, avoid using subjective adjectives that do not directly describe the answer's function or definition.
- For character-based clues, avoid using names that might distract players; instead, focus on the specific action or state described in the text.
- When defining technical or scientific terms, ensure the clue uses the exact terminology found in the article to prevent players from guessing related but incorrect synonyms.
- For entertainment clues, avoid using broad descriptive nouns that could apply to multiple subjects; instead, include a specific detail from the text to narrow the scope.
- When writing body-based clues for non-technical terms, ensure the clue includes a unique context marker from the article to prevent players from guessing common synonyms.

_Playbook after round 5: quota={'sports': 3, 'entertainment': 4, 'current_affairs': 1}, body_share={'sports': 0.75, 'entertainment': 0.75, 'current_affairs': 0.5}, familiarity_target={'sports': 1, 'entertainment': 1, 'current_affairs': 2}._
