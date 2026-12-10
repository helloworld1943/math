# Canonical merged relation vocabulary

The [merge world](../Rel/merge/) replaces the separate News and TinyStory
worlds. Use **`import merge;`** and **`merge_`**-qualified relation names.
There are **3,586 individually commented declarations** in 31 populated files,
plus the preserved empty string-free-symbols placeholder, with no
computation clauses, inheritance, implicit inverses or truth propagation.

The source worlds contained 3,793 declarations. Equivalent concepts and clear
synonyms are consolidated; genuinely different meanings and more specific
frames are retained. The merged count is not capped at the earlier
per-corpus 1,000-2,000 limit: unrelated concepts are not dropped to meet a
numerical target.

## Values: a closed whitelist

Only these eight relations permit a `val|` string:

| Declaration | Allowed information |
|---|---|
| `Time(val|time)` | Times of day, durations and partial temporal expressions. |
| `DateTime(val|time)` | ISO dates or datetimes, preserving known precision/timezone. |
| `Number(val|quantity)` | Numeric representations, without units or descriptions. |
| `PersonName(val|person)` | Individual people's names. |
| `OrganizationName(val|organization)` | Organization names. |
| `CountryName(val|country)` | Country names. |
| `CityName(val|city)` | City names. |
| `PlaceName(val|place)` | Other place names. |

`DateTime` is the canonical spelling of the requested datetime value category.
Date-only values do not imply a known time of day.

There is **no generic `Name` value relation**. Do not put concepts, policies,
actions, occupations, quoted sentences, units, URLs or document titles into a
name or time value. The generic graph grammar validates signatures and
payload permission, **not the semantic truth of a supplied name**; callers
remain responsible for supplying actual names/numbers/times in these slots.

`Text`, `Title`, `SourceId`, `Url`, `Language`, `Code`, `License`, `Unit`,
`Alias`, `PublishedAt` and `UpdatedAt` now take **structured node arguments**,
not free-form values. Their comments document the new signatures. The original
quote or URL cannot be recovered unless its content is expressible using
explicit relations; do not silently substitute prose in an allowed value.

## Relationships carry meaning

Units are relations and classifiers rather than strings:

```uplus
import merge;

global {
    x1 @merge_IsAmount @merge_Number("2500000") @merge_Unit {
        node x2 @merge_Unit.unit @merge_IsUsDollar;
    }
}
```

Percentage changes and percentage-point changes have distinct unit
classifiers. Reductions are indicated with `IsReduction`, not with a string
such as `"percent reduction"`. Counted kinds use `CountsKind` and an explicitly
classified kind node, as in the
[cookie quantity example](../tinystory/examples/06_reflexive_and_quantity.rel).

Names and aliases retain typed values, with the alias relationship explicit:

```uplus
import merge;

global {
    node x1 @merge_IsMinistry @merge_OrganizationName("Ministry of Home Affairs");
    node x2 @merge_OrganizationName("MHA");

    x3 @merge_Alias {
        ref(global.x1) x4 @merge_Alias.entity;
        ref(global.x2) x5 @merge_Alias.alternative;
    }
}
```

Temporal relationships still use `OccursWhen`, `During`, `Before`,
`StateFrame` and related frames. `IsWednesday`, `IsDecember`, `DayOfMonth`,
`MonthOf` and `Number` can preserve a partial date without inventing a year;
see the [migrated Singapore example](../tinystory/stories/singapore_glasses_review.u+).

Keep reported and hypothetical content in its original scope. A charge is
not a conviction; a proposal is not a completed deal; a forecast is not an
observed value. The migration preserves those distinctions.

## Consolidation and disambiguation

Examples of equivalent concepts:

- The two `IsPerson` declarations become one `merge_IsPerson`.
- `IsBaby` becomes `IsInfant`; `IsDoctor` becomes `IsPhysician`.
- `IsBig` becomes `IsLarge`; `IsFixed` becomes `IsRepaired`.
- Narrative `Event`, `State`, `Process`, `Question`, `Answer` and `Episode`
  use the corresponding `Is...` concept classifiers.
- `Condition` becomes `ConditionFor`; `ChangesState` becomes `ChangesFromTo`.
- `MoreThan` becomes `GreaterThan`; `EqualAmount` becomes `EqualTo`;
  `Repeatedly` becomes `Repeated`.
- `AttributedTo` becomes `Attributes`.
- `Evidence` becomes `SupportsClaim`, with its evidence and claim roles
  mapped explicitly rather than assumed to have the same order.
- Equivalent action frames share one signature even when the old role
  spellings differed, such as `MemberOf`, `Owns`, `Asks`, `Teaches` and `Lends`.

Examples of meanings that **must not** be combined:

| Meaning | Distinct declarations |
|---|---|
| Patience / medical patient | `IsPatientDisposition` / `IsPatient` |
| Cooperative behavior / enterprise | `IsCooperativeBehavior` / `IsCooperative` |
| Animal shelter / stable condition | `IsAnimalStable` / `IsStable` |
| Insect / sport | `IsCricket` / `IsCricketSport` |
| Linguistic sentence / punishment | `IsSentence` / `IsLegalSentence` |
| Mailed parcel / land | `IsParcel` / `IsLandParcel` |
| Obligation / customs duty | `IsDuty` / `IsCustomsDuty` |
| Ship / sports captain | `IsShipCaptain` / `IsTeamCaptain` |
| Railway / athletics track | `IsRailTrack` / `IsAthleticsTrack` |
| Calendar / sports season | `IsSeason` / `IsSportsSeason` |
| Cooking oil / petroleum | `IsCookingOil` / `IsPetroleum` |
| Physical / economic market | `IsMarketPlace` / `IsEconomicMarket` |
| Radio device / medium | `IsRadio` / `IsRadioBroadcasting` |
| Television device / medium | `IsTelevision` / `IsTelevisionBroadcasting` |
| Optical / governance transparency | `IsTransparent` / `IsTransparentGovernance` |

More specific frames remain distinct from their simpler forms: `BuildsAt`,
`ArrivesAtTime`, `HarvestsQuantity`, `PerformsAt`, `RescuesAt`, `ScoresInMatch`
and `TravelsBetween` retain their additional mandatory roles. Do not invent
missing places, times or quantities just to use a more specific frame.

## Files and compatibility

- [Relation definitions](../Rel/merge/): `00_values_and_units.rel` contains
  value and unit structure; the `news_` and `story_` files organize the
  remaining vocabulary. All files form **one namespace**, not separate worlds.
- [Migration map](./migration.json): every one of the 3,793 old qualified
  names, its original roles/payload status, its new target and explicit role
  mapping. Old generic `Name` values require choosing a permitted typed name.
  Former non-name payloads require structural conversion, not automatic
  string copying.
- [Combined searchable index](./vocabulary-index.csv): current signatures,
  full comments, former names and separate evidence from both corpora.
- [Summary](./vocabulary-summary.json): exact counts, value whitelist and
  corpus statistics.
- [News examples](../news/examples/) and
  [TinyStory examples](../tinystory/examples/) now import `merge`.
- [Existing stories](../tinystory/stories/) have also been migrated.

Old `import News;`, `import TinyStory;`, `News_*` and `TinyStory_*` programs
are intentionally not accepted. No compatibility world reintroduces the
removed unrestricted payloads. Use the migration map when converting other
programs.

The [news](../news/corpus-analysis.json) and
[story](../tinystory/corpus-analysis.json) aggregate scans are unchanged.
Lexical evidence is not semantic coverage, parser accuracy or factual
verification. This remains a hand-designed vocabulary, not a text parser.

## Rebuild and test

From the repository root:

```sh
.venv/bin/python -m AI.news.build_index
.venv/bin/python -m AI.tinystory.build_index
.venv/bin/python -m AI.merge.build_index

.venv/bin/python -m unittest AI.merge.test_vocabulary AI.news.test_vocabulary AI.tinystory.test_vocabulary AI.test_worlds
```

Tests check every declaration, comments, migration coverage, value
permissions, semantic distinctions, structural units, scope, reproducible
indexes and graph round trips in annotated u+, expanded u+ and u. The older
TinyStory corpus-manifest test additionally requires the original 50 JSON
dataset files at its configured location; it cannot pass from saved
aggregates alone.
