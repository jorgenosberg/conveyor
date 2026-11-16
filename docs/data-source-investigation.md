# Wiki data investigation

Investigated on 2026-11-13, before adopting the wiki update. Counts and historical
comparisons below refer to the pre-update bundle at Git revision
`83a0bcb080ae2b25d08711bba1df84b78e875e0a`.

## Findings and evidence

**VERIFIED: all 61 unresolved references are inherited source gaps.** The current
wiki snapshot, current bundled files, and the initial commit contain the same
61 missing construction product identifiers. There are no unresolved production
ingredients or machine identifiers in the current wiki snapshot. All affected
recipes have `inBuildGun: true` and refer to a missing building descriptor in
`products`.

The gaps comprise 15 half foundations, 15 inner corner extensions, 15 outer
corner extensions, 15 foundation stairs, and one concrete inner corner quarter
pipe.

Examples:

| Recipe identifier | Display name | Missing product identifier |
| --- | --- | --- |
| `Recipe_QuarterPipeMiddle_Ficsit_4x1_C` | Half Foundation (1 m) | `Desc_QuarterPipeMiddle_Ficsit_4x1_C` |
| `Recipe_QuarterPipeMiddleInCorner_Ficsit_8x1_C` | Inner Corner Extension (1 m) | `Desc_QuarterPipeMiddleInCorner_Ficsit_8x1_C` |
| `Recipe_Stair_FicsitSet_8x1_01_C` | Foundation Stairs (1 m) | `Desc_Stair_FicsitSet_8x1_01_C` |
| `Recipe_QuarterPipeInCorner_Concrete_8x4_C` | Inner Corner Quarter Pipe | `Desc_QuarterPipeInCorner_Concrete_8x4_C` |

**VERIFIED: these are real construction pieces.** The wiki's
[Foundations page](https://satisfactory.wiki.gg/wiki/Foundations) lists half
foundations, inner/outer corner extensions, foundation stairs, and concrete inner
corner quarter pipes. Its foundation tables are written directly in wikitext.
They do not depend on the completeness of `Template:DocsBuildings.json`. A piece
can therefore appear in the article while being absent from that JSON dataset.

**VERIFIED: the app conceals the missing descriptors with fallback names.**
`Recipe._parseItems` in `lib/models/recipe.dart` uses `_fallbackName` when the
product's class identifier is not in the item/building lookup. The recipe remains
browsable, but lacks its building metadata and uses an inferred name and image
path. The new importer exposes the gap rather than introducing it.

**VERIFIED: the original data closely matches historical wiki exports.** Compare
JSON values from initial commit `1e75b3296cfde82de3e5c8ba7fcee3e26bd21cd0`
(2026-01-25) against the last wiki revision preceding that commit:

| Dataset | Wiki revision | Revision timestamp (UTC) | Comparison with initial commit |
| --- | --- | --- | --- |
| Items | [58076](https://satisfactory.wiki.gg/wiki/Template:DocsItems.json?oldid=58076) | 2025-06-12 11:20:43 | All 192 records equal as parsed JSON |
| Buildings | [58075](https://satisfactory.wiki.gg/wiki/Template:DocsBuildings.json?oldid=58075) | 2025-06-12 11:20:04 | Same 467 identifiers, only 10 `name` fields differ |
| Recipes | [60223](https://satisfactory.wiki.gg/wiki/Template:DocsRecipes.json?oldid=60223) | 2025-11-09 15:29:10 | Same 949 identifiers, only the Catwalk T recipe's `name` differs |

Later commits normalize whitespace and add/fix image paths. The Settings screen
also attributes the data to the official wiki. Together, these are strong
evidence that the datasets were copied from the wiki or the same generated
exports. No original download log or import manifest exists, so the exact
acquisition method and game build cannot be proven.

The wiki documents that its three JSON datasets are parsed from the game's
documentation export in
[Module:DocsUtils](https://satisfactory.wiki.gg/wiki/Module:DocsUtils/doc) and the
[recipe dataset discussion](https://satisfactory.wiki.gg/wiki/Template_talk:DocsRecipes.json).

**HYPOTHESIS: the underlying game export or its wiki conversion omits some
building descriptor types.** The consistent set of missing construction products
supports this, but the wiki JSON alone cannot establish which stage drops them.
The parser linked in the wiki discussion is not proof of the exact parser
revision or configuration that generated these snapshots. Do not treat these
identifiers as removed game content or guess replacements.

## Current source revisions

The live snapshot used for this investigation contains:

| Dataset | Revision | Revision timestamp (UTC) |
| --- | --- | --- |
| Items | 62019 | 2026-06-02 19:00:53 |
| Buildings | 62020 | 2026-06-02 19:01:27 |
| Recipes | 62858 | 2026-09-01 22:07:18 |

Relative to the bundle, it adds 4 items, 18 buildings, and 23 recipe records.
The added items are FICSMAS data cartridges. The added recipe records cover
construction, seasonal content, and waste-free Ficsonium burning. No shared recipe
has changed ingredient quantities, products, cycle time, or machine. Shared
recipe changes are names, unlock descriptions, and three alternate flags.

Those flags change from true to false for Compacted Coal, Polyester Fabric, and
Turbofuel. Treat that as a source classification change, not evidence of a new
recipe or different production rate.

## Handling in the adopted update

The original 61 recipe/product exceptions remain preserved in the historical
source snapshots. The current `scripts/wiki_reference_exceptions.json` has no
entries: all 61 outputs are resolved by `scripts/wiki_building_supplements.json`.
Names and unlock requirements come from the exact source recipes. Icons are
verified against Foundations revision 60027. Supplemental records include those
source references and leave unsupported technical properties absent.

The adopted source snapshot, policy, and reviewed report are preserved under
`data_sources/wiki/2026-11-13/`. See [the import guide](data-import.md) for replay
instructions. The manifest leaves the game version unverified and records the
actual wiki revisions.

The November 16 icon correction keeps the same game-data sources and archives
the corrected mappings under `data_sources/wiki/2026-11-16/`. Its report has no
missing catalog image paths; the 61 descriptor gaps above remain unchanged.

The later construction snapshot at `data_sources/wiki/2026-11-16-construction/`
resolves all 61 references. It archives the supplements, cited Foundations
wikitext, icon mappings, and a report with no unresolved references or missing
catalog images. This supplies the metadata needed by the app without claiming
that the wiki's original building export has been corrected. Future source
records that replace a supplement cause validation to fail until the redundant
supplement is removed.
