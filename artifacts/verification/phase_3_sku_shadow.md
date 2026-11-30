# Phase 3 SKU shadow comparison

The six synthetic cases share frozen admissible evidence. Three can be linked and three require abstention.

| Approach | Supported links | Incorrect links | Appropriate abstentions | Missed links | Lookups |
| --- | ---: | ---: | ---: | ---: | ---: |
| Existing exact matching on unknown SKUs | 0 | 0 | 3 | 3 | 6 |
| One-shot fixture with all eligible evidence | 3 | 0 | 3 | 0 | 6 |
| Bounded fixture investigator | 3 | 0 | 3 | 0 | 13 |

The confirmed alias case stops after the alias lookup. The cross-reference case performs alias, candidate and source lookups. Both approaches abstain when verified sources disagree. On this dataset the bounded approach matches the simpler fixture’s output with more reads, so it remains in shadow. The live DeepSeek comparison requires a configured credential. No provider quality or cost conclusion follows from the fixture result.
