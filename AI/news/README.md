# News corpus and merged vocabulary

> **Partial-role revision:** declarations and indexes now target the new
> meta-grammar. Parser and example programs have not been migrated; old
> runtime/example tests are not acceptance tests for this declaration-only
> step. See [current schema validation](../merge/README.md#rebuild-and-validate-this-declaration-revision).

The former News relation world has been replaced by the
[canonical merge world](../Rel/merge/). All examples now use `import merge;`
and `merge_`-qualified relations. See the
[merged vocabulary guide](../merge/README.md) for the value whitelist,
deduplication decisions, typed names, structural units and migration map.

The [local news dataset](../../cleannews/news.txt) was fully scanned without
sampling or deduplication:

| Measure | Result |
|---|---:|
| Bytes | 291,879,510 |
| Blank-line-delimited text blocks | 83,916 |
| Physical lines | 1,317,926 |
| Nonempty lines | 1,234,002 |
| Text characters | 287,895,296 |
| Word tokens | 45,646,959 |
| Distinct surface forms | 400,736 |

SHA-256:
`34f89f1dc425ff0b07ec3f7d3c8bd7dc1902f53cc5650555eea0ec14073b0838`

Blocks are not verified article boundaries. The scanner casefolds Unicode
letter words and normalizes curly apostrophes. Boilerplate is included in
the evidence: `newslocker`, for example, occurs 125,283 times. Frequencies
are lexical evidence, not semantic coverage, fact checking or relation
extraction.

- [Corpus aggregates](./corpus-analysis.json) retain the full original scan.
- [Vocabulary index](./vocabulary-index.csv) lists every current merged
  relation, full comment, signature and evidence from this corpus.
- [Summary](./vocabulary-summary.json) records current merged-world counts
  and the source fingerprint.
- [Original fictional examples](./examples/) cover attributed allegations,
  forecasts, charges, proposed acquisitions and climate targets.

The existing examples preserve uncertainty and quotation scope in the older
program model. Charges do not become
convictions, forecasts do not become measurements, and proposals do not
become completed transactions. Names use typed name relations; units use
explicit nodes rather than free-form string values.

```sh
.venv/bin/python -m AI.news.scan
.venv/bin/python -m AI.news.build_index
.venv/bin/python -m unittest AI.news.test_vocabulary
```

The scanner streams all input bytes and rejects missing, empty or invalid
UTF-8 input explicitly. Nothing is sent to external services. Ordinary
tests use small original fixtures rather than rescanning the entire corpus.
