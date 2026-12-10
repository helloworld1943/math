# TinyStory corpus and merged vocabulary

> **Partial-role revision:** declarations and indexes now target the new
> meta-grammar. Parser, examples and stories have not been migrated; the
> historical runtime suites still encode old signatures. See
> [current schema validation](../merge/README.md#rebuild-and-validate-this-declaration-revision).

The former TinyStory relation world has been replaced by the
[canonical merge world](../Rel/merge/). All examples and existing stories now
use `import merge;` and `merge_`-qualified relations. See the
[merged vocabulary guide](../merge/README.md) for canonical names, role
mappings, disambiguation, the closed value whitelist and structural units.

The original aggregate scan processed all 50 local TinyStories JSON files
without sampling:

| Measure | Result |
|---|---:|
| Story records | 4,967,871 |
| Input bytes | 6,973,633,727 |
| Story-text characters | 3,844,969,178 |
| Word tokens | 760,120,020 |
| Distinct lowercase word surface forms | 43,139 |

Records are not deduplicated. Tokenization counts lowercase ASCII words
with optional internal apostrophes, not lemmas or semantic relations.
Instruction labels and word frequencies are design evidence, not independently
verified story properties or semantic coverage.

- [Corpus aggregates](./corpus-analysis.json) retain the original scan,
  source fingerprints and metadata counts; they contain no copied stories.
- [Vocabulary index](./vocabulary-index.csv) now lists every merged
  declaration, its signature/comment and lexical evidence from TinyStories.
- [Summary](./vocabulary-summary.json) reports current merged-world counts.
- [Six original examples](./examples/) cover sharing, belief, discovery,
  scoped state changes, goals, negation, reflexive roles and quantities.
- [Existing stories](./stories/) have migrated relation names and roles.

Person names use `PersonName`; organizational and place names use their
corresponding typed relations. Counts use `Number` and `CountsKind`, not
strings such as `"cookie"` in a unit payload. Beliefs, plans, dialogue and
negation retain their scope; no rules promote their contents to global truth.
Event modifiers still share an event context without unnecessary wrappers.

```sh
# Full dataset rescan, only when the original dataset is available.
.venv/bin/python -m AI.tinystory.scan

.venv/bin/python -m AI.tinystory.build_index
.venv/bin/python -m unittest AI.tinystory.test_vocabulary
```

The existing corpus-manifest test requires the original 50 JSON files under
`TinyStories_all_data` at the repository root. Saved aggregates suffice for
index rebuilding and vocabulary tests, but not for verifying those files.
The scanner and its dataset format are unchanged.
