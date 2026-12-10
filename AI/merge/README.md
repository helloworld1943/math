# Canonical merged relation vocabulary

The [merge world](../Rel/merge/) contains **3,574 individually commented
declarations**, organized in 31 populated files and an empty preserved
placeholder. Use qualified `merge_` names with `import merge;`.

The vocabulary now targets the **partial-role, noncreating-view** model in
[grammar-meta.txt](../grammar-meta.txt) and
[grammar-meta.md](../grammar-meta.md). It contains no computation clauses,
implicit inverses, inheritance or truth propagation.

> **Declaration-stage migration only:** the parser, renderer, runtime and
> existing example/story programs have **not** been migrated to the new
> grammar. Signature loading and index generation work, but old programs
> using changed signatures, removed names or explicit references need a
> separate migration. No compatibility declarations are retained.

## What changed for partial bindings

The original News/TinyStory merge had 3,586 declarations. Twelve families
formerly separated by recipient, location, time, quantity or other extra
roles now each use one canonical declaration:

| Canonical declaration | Removed variant | Available roles after anchor |
|---|---|---|
| `Builds` | `BuildsAt` | builder, construction, place |
| `Arrives` | `ArrivesAtTime` | traveler, destination, time |
| `Harvests` | `HarvestsQuantity` | harvester, crop, quantity |
| `Performs` | `PerformsAt` | performer, performance, venue |
| `Rescues` | `RescuesAt` | rescuer, endangered, place |
| `Scores` | `ScoresInMatch` | player, point, quantity, match |
| `Travels` | `TravelsBetween` | traveler, origin, destination |
| `Announces` | `AnnouncesTo` | speaker, audience, content |
| `Clarifies` | `ClarifiesTo` | source, listener, content |
| `Explains` | `ExplainsBySource` | source, reason, claim |
| `Says` | `Tells` | speaker, listener, content |
| `Plays` | `PlaysWith` | player, activity, partner, toy |

`Scores.point` remains distinct from `Scores.quantity`: the scoring entity
or point is not silently treated as a numeric count. `Arrives.traveler` may
be a person, group or vehicle; it does not invent a vehicle.

A signature lists **available named roles, not a mandatory complete tuple**.
The first role is an existing non-root context anchor. Later roles:

- may be omitted when unspecified;
- must select proper descendants of that anchor;
- require at least one bound role and a direct-child witness;
- must target distinct nodes;
- merge by compatible union for the same anchor/relation;
- must not conflict or be filled with invented participants.

Every view has its own direct-child-witness requirement. Paths select
existing nodes directly; no physical reference or proxy nodes are allocated.
Missing roles are not false, wildcard matches or anonymous entities.

For example, under the **new specification**:

```uplus
import merge;

global {
    construction @merge_Builds {
        node builder @merge_Builds.builder @merge_IsPerson;
        node house @merge_Builds.construction @merge_IsHouse;
        setting {
            node site @merge_IsPlace;
        }
    }

    view global.construction @merge_Builds {
        .builder @merge_Builds.builder;
        .setting.site @merge_Builds.place;
    }
}
```

The view extends the same `Builds` map and creates no graph nodes. The
builder is its direct-child witness; the place is a selected grandchild.
Without place information, simply leave `place` unbound. This example is a
specification example, not a program supported by the current parser.

Two-role relations such as `Unit(quantity,unit)` still require a **context
anchor** for their first role. The role's domain name does not override the
meta-grammar's structural rule.

## What remains distinct

The cleanup does not equate related but different meanings:

- `Believes`, `Says`, `Reports`, `Quotes` and `Alleges` differ in attitude or
  attribution. `Quotes` retains the explicit quotation assertion; `Says`
  can contain structured quoted content without being its synonym.
- `IsPatient` / `IsPatientDisposition`, `IsCricket` / `IsCricketSport`,
  `IsStable` / `IsAnimalStable`, and other homonyms remain separate.
- `IsPetroleum` / `IsCookingOil`, `IsEconomicMarket` / `IsMarketPlace`,
  `IsLegalSentence` / `IsSentence` preserve sense distinctions.
- `Plans`, `Intends`, `ProposesAcquisition` and `Acquires` do not become
  interchangeable merely because roles can be missing.
- Specialized predicates such as `SearchesForMissing`, `ManufacturesFor`,
  `CreatesWork` and `Produces` retain their domain meanings.
- Generic event-role modifiers such as `OccursWhen`, `HasTheme` and
  `HasDestination` remain available; their removal was not part of this step.

`Corefers` remains a semantic assertion relating a mention to its referent.
It is **not** a reference-node declaration or a way around descendant locality.
Views do not permit external participants or same-node role repetition.

## Values: a closed whitelist

Only these eight relations permit a `val|` string:

| Declaration | Allowed information |
|---|---|
| `Time(val|time)` | Times of day, durations and partial temporal expressions. |
| `DateTime(val|time)` | ISO dates/datetimes, preserving known precision/timezone. |
| `Number(val|quantity)` | Numeric representations, without units or descriptions. |
| `PersonName(val|person)` | Individual people's names. |
| `OrganizationName(val|organization)` | Organization names. |
| `CountryName(val|country)` | Country names. |
| `CityName(val|city)` | City names. |
| `PlaceName(val|place)` | Other place names. |

There is no generic `Name` value relation. Do not store concept labels,
sentences, occupations, policies or activities in a typed name. Current
signature validation controls payload permission, not semantic truth or the
validity of every supplied date/number/name.

`Text`, `Title`, `SourceId`, `Url`, `Language`, `Code`, `License`, `Unit`,
`Alias`, `PublishedAt` and `UpdatedAt` use structured roles rather than
unrestricted values. Their missing content is not recoverable by inventing
prose or putting it in an allowed value slot.

Units use classifier nodes such as `IsPercentUnit`, `IsPercentagePointUnit`,
`IsUsDollar` and `IsTonne`; counted concepts use `CountsKind`. Percentage-point
changes are not percent changes.

## Indexes and migration records

- [Declarations](../Rel/merge/): full comments and role names.
- [Migration map](./migration.json): all 3,793 original News/TinyStory names
  now map to the current canonical targets. Role maps are composed through
  the revision, preserving the original role names and payload policy.
- `partial_role_revision.mappings` in that file additionally maps each
  affected previous `merge_*` signature to the new signature. This is
  documentation and tooling data, not a runtime alias or automatic graph rewrite.
- [Combined index](./vocabulary-index.csv): current roles, anchor role,
  bindable participant roles, binding model, comments and separate corpus evidence.
- [Summary](./vocabulary-summary.json): exact structural counts, binding
  policy, payload whitelist and explicit runtime/program migration status.
- [News index](../news/vocabulary-index.csv) and
  [TinyStory index](../tinystory/vocabulary-index.csv): same declarations
  with corpus-specific evidence.

Historical origin names are kept for lookup/evidence. They do not make
removed declarations callable.

The [news](../news/corpus-analysis.json) and
[story](../tinystory/corpus-analysis.json) aggregate scans are unchanged.
Lexical matches are not semantic coverage, parser accuracy or factual proof.

## Rebuild and validate this declaration revision

From the repository root:

```sh
.venv/bin/python -m AI.news.build_index
.venv/bin/python -m AI.tinystory.build_index
.venv/bin/python -m AI.merge.build_index
.venv/bin/python -m unittest AI.merge.test_schema_revision
```

The declaration-focused suite checks role mappings, consolidation, distinct
senses, comments, payload permission, index reproduction and binding-policy
metadata. It does not claim that the old parser implements partial roles or
views. Older runtime/example tests encode old signatures and are not the
acceptance suite for this intentionally breaking declaration-stage change.
