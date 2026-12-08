# AI English → Req graph prototype

Run from the repository root:

```sh
.venv/bin/python -m english_graph.server --port 8773
```

Open <http://127.0.0.1:8773/>. No new Python dependencies are required.
Nod and the existing Language X pipeline are unchanged.

## AI setup

### OpenAI (explicit remote mode)

Select **OpenAI (remote, opt-in)** in the page, then enable its consent
checkbox. Extraction sends the submitted English text and public Req catalog
to `https://api.openai.com/v1`; question mapping sends the question, current
graph proposal and catalog. The server only permits that exact remote endpoint.
No repository implementation files are sent. The provider's retention policy
and API charges apply.

The backend reads `OPENAI_API_KEY` from its environment. Do not paste a key
into chat, source code, the endpoint URL, or browser fields. An editor/Copilot
subscription does not automatically supply OpenAI API credentials.

In **your own terminal**, enter the key without including it in shell history,
then start the server. For macOS's default zsh:

```sh
read -rs 'OPENAI_API_KEY?OpenAI API key: '; echo
export OPENAI_API_KEY
.venv/bin/python -m english_graph.server --port 8774
```

Open <http://127.0.0.1:8774/>. Port 8774 avoids conflicting with the already
running keyless demo on 8773. Alternatively stop your existing server and
restart it on 8773 with the environment variable set. The key is inherited
only at process startup; changing a different terminal's environment does
not update a running server.

**Connect / list models** retrieves account-visible model IDs. Choose an
exact chat-completions API model ID supporting JSON-object output. Display
names such as “gpt-6.1 sol” are not assumed to be public API identifiers.
The demo does not silently substitute another model. Model discovery lists
other model types too; not every ID supports chat completions. Missing key,
invalid model, unsupported parameters, authentication or billing failures
are reported explicitly.

The browser receives only a Boolean indicating whether a key is configured.
Authorization is added on the backend and never included in prompts, graph
exports or error responses. HTTP redirects and environment proxies remain
disabled in both modes. Remote mode requires explicit consent on each request;
switching providers resets the consent checkbox.

### Local model (default)

Start an OpenAI-compatible **local inference** server, for example Ollama
with a downloaded instruction model, or LM Studio's local server. Enter a
literal loopback endpoint such as `http://127.0.0.1:11434/v1` or
`http://127.0.0.1:1234/v1`. Use **Connect / list models**, then **Extract with AI**. The model must support chat completions with JSON-object output
and sufficient context for the 404-relation catalog. Nothing is installed
or downloaded automatically.

The backend permits only HTTP literal loopback IPs, an explicit port and the
`/v1` path. Credentials, non-loopback destinations, redirects and environment
proxies are forbidden. It cannot certify whether a separately configured
local endpoint itself delegates inference to a remote service: configure it
for local inference. In local mode only submitted text, the public Req schema, and a
submitted question/current proposal are sent. No repository source or keys
are sent. Text is not saved by the demo backend. The local model's own logging
and retention policy is outside this prototype.

If no model is running, an explicit connection error appears. There is no
silent rule-based extraction or fake success. **Load hand-authored fixture**
is an explicitly labeled non-AI example for exploring the viewer. You can
also paste an AI-generated proposal into the JSON editor.

**Show supplied Purdy article graph** loads an assistant-prepared interpretation
of the sports article supplied in this conversation, without any API request.
It retains the article body as plain text and omits hyperlink targets, images
and unrelated Editor's Picks. This example is not a configured-model response
and has not been independently fact-checked. It records relevant event,
participant, name, time and discourse relations; it does not force irrelevant
animal or country classifications. Expected birth and future plans are not
encoded as completed asserted events. **Show all** displays the complete
graph; the initial arrival-event neighborhood is selected for readability.

## Schema and admission

The page includes an expandable **Req grammar**, also available at
<http://127.0.0.1:8773/grammar.txt>. It lists all 404 predicate signatures
without argument type annotations, followed by the implication rules,
17 specification-only classifiers for richer decorations, five claim/scope
markers, and 1,500 independent `global { ... }` examples.
The signatures are generated from the catalog used for admission and AI prompts.
The catalog still holds predicate descriptions and allowed argument kinds;
the simplified notation does not change validation.
Every signature and every decoration rule has an explanatory comment.

The checked-in output is [AI/nature_lan/grammar-rules.text](../AI/nature_lan/grammar-rules.text).
The signatures and rules use the simple-decoration portion of the design in
[AI/grammar-meta.txt](../AI/grammar-meta.txt); internal programs are not included.
Signatures use only `x` and `y` for node parameters. The six literal-permitting
predicates also have an optional `{v}` literal slot, for example
`Req_IsNumber(x, {v})`. This is a specification of the new notation, not a
change to the demo's existing JSON entity-value representation.

Each registered implication uses the compact context-scoped `u+` form:

```text
<! Req_IsAnimal(x)<=Req_IsSheep(x) !>
```

Both sides bind the same existing implicit owner, unordered or ordered;
the conclusion only adds a Req application. The shorthand does not impose
an unordered-context kind test.
The body binds existing local argument nodes, which must be
distinct from their owner and from one another. Premises are unordered and
additional facts do not prevent matching. A rule may unpack or generalize an
existing connection, but cannot create a link by pairing unrelated endpoints.
Write alternatives as separate patterns, not `||`. Conclusions are deduplicated
to reach a fixed point. The rules are specified but not executed by the demo.

The additional rules include two compact conjunctions, nine basic structural
scene recognizers, and six ordered/nested/reference/quoted-content patterns.
They recognize, for example, a person reading a book,
giving to a recipient, traveling to school, using a camera to observe, and
reading before eating. The structural premises bind one existing child
context and its ordinary member nodes. Every participant link is tied to
the appropriate event; separate facts about unrelated participants are
insufficient. Ordered phrase patterns use `c[...]`: ordinary nodes, references
and child contexts supply member order, with unmatched members allowed between
matches. Req decorations remain unordered. Temporal sequence separately
requires an explicit `Req_Before` fact and does not imply adjacency or causation.
Nested scene composition uses previously derived child-scene tags without
reconstructing entities. Shared-actor patterns explicitly match references
to one parent member; they never merge the local references or copy its facts.
The parent context owns the derived scene tag.
No new contexts/entities or compiled results are generated by these rules.

Full patterns deliberately use an unordered outer `g{}` and explicit
unordered `{}` or ordered `[]` children. Empty child blocks constrain kind,
not emptiness. Compact predicates work in either owner kind.

These 17 classifiers and five scope markers are deliberately specification-only: the JSON
demo has no context-pattern matcher, and they are not exported or accepted as
part of its 404-predicate catalog. No execution mechanism is added here.
The [pattern tests](./test_scene_patterns.py) and
[bounded matching tests](./test_structured_matching.py) check variable scope, arity,
connectedness, kind compatibility, Layer 0 construction, and counterexamples
with missing facts, split events, reversed sequences, wrong context kinds,
wrong owners, different reference targets, or nonasserted evidence.

The rules cover clear classifications (for example, shark to fish to animal),
roles projected from existing links, and selected restatements such as
`ParentOf` to `ChildOf`. They do not infer species from groups, classify
food senses as live animals, or treat residence as current location. `Req_IsNoun` closes the core vocabulary:
proper nouns, common nouns, and noun heads in determiner links establish
noun use, but subject and object roles alone do not. `Req_IsFood` classifies
what is referred to, not the word that refers to it; even `Req_RefersTo` can
link a pronoun to food. Each rule's premises must also constrain its
conclusion arguments to kinds accepted by the catalog, even though the
displayed grammar omits type annotations.
The food taxonomy uses culinary fruit/vegetable senses and eggs as food,
not an inference that every botanical fruit or biological egg is edible.

All 1,500 examples use the new meta notation. Each independent `global {}`
contains a `scene` context and an explicit `Req_IsAssertedContext(scene)` marker.
Word-order examples use an ordered `scene[...]`. Ordinary nodes are valueless;
the six literal predicates carry quoted payloads instead. The examples contain
no instantiated inference lines. Their tags, original English, source URLs,
underlying entity identities, facts, polarity, modes and values are retained.
Comments explain the example but do not add semantic facts.

Nonasserted or negative facts are quoted inside separate claim contexts,
using local references to the original argument nodes. `Req_IsNegativeClaim`,
`Req_IsAttributedClaim`, `Req_IsUncertainClaim` and `Req_IsConditionalClaim`
markers on those contexts retain polarity and mode explicitly. These markers
are natural-language interpretation conventions, not extra meta syntax.
Interpreting a claim resolves its argument references; it does not assert
the proposition, merge nodes or automatically copy referent classifications.
No claim-content-to-parent promotion rule exists.

An input adapter must nominate only asserted scopes for ordinary decoration,
not recursively run world-fact rules on every quoted claim. A context cannot
be both an asserted scope and a quoted claim. A reported-reading pattern
may explicitly inspect attributed content but yields only a reported-scene
classification. These are specification requirements; the JSON runtime
is unchanged and has no claim-context execution engine.

The [u+ reader/writer](./meta_format.py) supports the generated source subset,
not general rule matching or compilation. Every rendered example is parsed
back, checked against Layer 0 ownership/arity/distinct-target/order rules,
and decoded back to the original facts, literal values and modes in tests.
Thus preservation is measured semantically rather than by the old formatting.
The five marker `CheckCtx` obligations are emitted as separate grammar rules.
Missing premises remain nonmatches; failed checks are diagnostics.

The corpus contains 43 original factual projections based on indexed excerpts
from 26 public NASA, NOAA, National Park Service, museum, library and USDA
pages, and 1,457 explicitly labeled synthetic scenarios. Direct page fetching
was unavailable during collection; source verification used web search results,
not full-page review. News items are historical, not claimed to be current.
Source clips are short projections, not lossless article parses. Proper names,
dates and locations are retained where encoded; finer species distinctions,
generic quantification and tense are not a complete semantic formalization.
No article prose is copied and synthetic scenarios are not presented as news.

Twenty reusable event classifications and `Req_NameOf` extend the original
383-predicate vocabulary to 404; no noun-per-example expansion is used.
The corpus includes location, participants, instruments, sequence, ownership,
negation, uncertainty, attribution, conditions, names, dates and word roles.
The legacy `@negative`, `@uncertain`, `@attributed` and `@conditional` syntax
has been removed from the rendered examples in favor of claim contexts.
The existing JSON API retains its original polarity/mode fields and optional
entity values; this migration does not change its accepted input format.

Regenerate and validate the corpus without making network requests:

```bash
.venv/bin/python -m english_graph.corpus --write
.venv/bin/python -m unittest english_graph.test_corpus english_graph.test_demo english_graph.test_literals english_graph.test_nouns english_graph.test_scene_patterns english_graph.test_structured_matching
```

Generation rejects renamed/relabeled synthetic duplicates using graph keys
that ignore names and literal spelling. Tests check the exact count, unique
English, structural diversity, vocabulary coverage, source markers, literal
permissions, serialized facts, and derivations from positive asserted premises.
These checks establish structural consistency, not English entailment or truth.

[catalog.py](./catalog.py) defines 404 distinct unary/binary Req kinds:
word grammar; names/values; animals; objects/places; events; event participants;
spatial descriptions; temporal/comparison relations; social/possession;
language/discourse. `Req_IsNoun` is the noun classifier, not `Req_IsNone`.
Each has an input order, allowed entity kinds, and a description.

These are **404 vocabulary schemas, not 404 proven classifiers**. A shared
fixed admission program validates references, arity, declared kinds, exact
source spans, polarity, attribution and bounded graph size. An AI can still
misclassify a word, animal or country, choose the wrong referent, or attach
an irrelevant quote. Structural admission does not establish semantic
correctness, entailment, real-world truth, or a proof.

JSON shape:

An entity may optionally include `"value"`, but only a positive, asserted
`Req_IsNumber`, `Req_IsName`, `Req_IsCountry`, `Req_IsCity`, `Req_IsDate` or
`Req_IsTime` on that same entity authorizes it. The validator checks this
after reading all requirements, so definition order is irrelevant. Value-less
entities remain valid, including entities with those classifications.

Numbers must be finite JSON numbers, not Boolean or numeric strings. JSON
does not accept a leading `+`; `+9` is represented as `9`. Name/country/city
literals are nonblank strings up to 120 characters. Date literals must be
valid `YYYY-MM-DD` calendar dates; time literals must be `HH:MM` in the range
`00:00`-`23:59`. Explicit null, arrays, objects and arbitrary descriptions are
not permitted as values. If several positive asserted permitting predicates
are attached to a valued entity, each must accept its literal.

The original 150 relation names remain compatible; three new designations
(`Req_IsName`, `Req_IsCountry`, `Req_IsCity`) extend the catalog to 153 rather
than deleting unrelated predicates. `Req_IsCountryName`, `Req_IsCityName`
and `Req_IsPersonName` alone do not grant literal permission. Registry/identity
validity is not established by allowing a string. Entity labels and source
mentions remain existing display/grounding metadata, separate from the
semantic value. Req applications do not accept a value field.

Literal values are included in the immutable graph payload, exported JSON,
node inspector and X-style `node x = literal;` display. This does not create
mutable runtime storage or change the current source-grounding requirements.

The noun-category extension adds 30 referent classifications for animals,
people/roles, places, groups, objects and concepts. `Req_IsSheep` was already
present; new examples include `Req_IsBear`, `Req_IsWolf`, `Req_IsShepherd`,
`Req_IsFlock`, `Req_IsHill` and `Req_IsLesson`. These are not one predicate per
English word and do not authorize literals. `Req_IsNoun` remains a grammatical
classification of a word node; semantic categories classify referent nodes
using their declared kind. No taxonomy, species, group membership or truth of
warning content is automatically inferred. Existing story files are not
rewritten or enriched by guessing the meanings of anonymous IDs.

A second batch adds 200 categories: 30 animals, 30 people/occupations,
30 foods/drinks, 30 everyday objects/tools, 30 places/buildings, 25
nature/geography categories and 25 body parts. Abstract concepts were not
expanded in this batch. Food senses such as `Req_IsChickenMeat`,
`Req_IsFishMeat` and `Req_IsOrangeFruit` are distinguished from animals
or other senses. These remain declared semantic interpretations, not
automatic dictionary lookups or taxonomy deductions. Some natural phenomena
permit place/object/concept representations; referent kinds are explicit
in each catalog entry. The six literal permissions and graph-size limits
remain unchanged. The larger prompt may require a larger model context;
there is no guarantee that vocabulary expansion improves extraction quality.

```json
{
  "entities": [{
    "id": "cat_word",
    "label": "cat",
    "kind": "word",
    "mentions": [{"start": 0, "end": 3, "quote": "cat"}]
  }],
  "requirements": [{
    "predicate": "Req_IsNoun",
    "arguments": ["cat_word"],
    "polarity": "positive",
    "mode": "asserted",
    "evidence": {"start": 0, "end": 3, "quote": "cat"}
  }]
}
```

Offsets are Unicode code-point indices, end-exclusive. Every mention and
requirement must quote an exact, nonempty substring of the submitted source.
IDs are local graph identities; words and referents are distinct entities.
Mode is `asserted`, `attributed`, `uncertain`, or `conditional`. Polarity is
`positive` or `negative`. An attributed claim must not become an established
assertion simply because it appears in the text. The fixed validator checks
mode spelling, not whether the AI correctly recognized the mode.

Limits: 6000 source characters, 150 entities, 400 requirements, 20 mentions
per entity, 1 MB HTTP requests, 2 MB local model replies, 120-second model
timeout. Outputs truncated by the model or malformed JSON are explicitly
rejected, not repaired. All-or-nothing admission avoids presenting a partial
invalid graph as accepted.

## Graph and questions

The snapshot uses real Layer 0 Entity nodes and generic Req application
nodes, plus root 0. Repeated logical arguments deduplicate physical links.
It reuses the existing [SVG graph viewer](../bridges_layers/grammar_graph.js):
zoom, fit, keyboard pan, search, full/neighborhood mode, and exact direct
input/output coloring. Selecting a relation shows its contract and source
evidence. Source/JSON edits invalidate the graph and previous answers.

**Check exact relation** works without AI. **Use local AI to select question
relation** maps one English question to one predicate and existing argument
tuple; fixed code performs the lookup. Unsupported question mappings fail
explicitly. Answers:

- `yes`: an exact positive asserted fact exists.
- `no`: an exact negative asserted fact exists.
- `unknown`: no asserted matching fact; missing/attributed/uncertain claims
  are not false.
- `conflict`: both positive and negative assertions exist.

No transitive inference, automatic symmetry, world knowledge, or semantic
proof is performed. Both extraction and question mapping may be wrong; inspect
their proposed nodes and query plan. JSON downloads include source, origin,
full polarity/attribution/evidence and snapshot. The displayed X-style text
is a **different English dialect**, not executable independent Language X;
it is not a lossless serialization because polarity/mode are only comments.
Use JSON as the authoritative export.

This is the first AI-assisted representation demo, **not an RL implementation**.
The next experiment should use verified labeled text/question data and compare
a text-only baseline, oracle graphs and learned graphs before adding a
restricted-action controller.

## Validation

```sh
.venv/bin/python -m unittest english_graph.test_demo
node --check english_graph/app.js
node --test bridges_layers/test_grammar_graph.cjs
```

Model transport tests use a local fixture HTTP server, not a real model.
They demonstrate endpoint/validation integration, not English-model quality.
