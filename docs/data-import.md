# Updating game data from the wiki

Run with uv and Python 3.15 or newer. The data importer and its tests use only the
standard library. The separate icon helper uses a pinned Pillow dependency for
WebP conversion. Scripts declare their requirements using PEP 723 metadata.
No game installation is needed. uv selects a compatible Python and can install
it if missing.
The importer reads the wiki's structured JSON pages, not HTML recipe tables:

- https://satisfactory.wiki.gg/wiki/Template:DocsItems.json
- https://satisfactory.wiki.gg/wiki/Template:DocsBuildings.json
- https://satisfactory.wiki.gg/wiki/Template:DocsRecipes.json

## Fetch and archive

From the repository root, choose a new directory for each snapshot:

```sh
uv run scripts/import_wiki_data.py fetch --snapshot build/wiki-source
```

The snapshot contains the original API response, existing image mappings, the
reviewed reference exception policy, construction supplements and evidence, and
`lock.json`. The lock records each page's
revision ID and timestamp, input SHA-256
checksums, language, branch selection, and seasonal-content policy. A revision
identifies the wiki content, not the game build. `gameVersion` is deliberately
null until it can be established from evidence.

An already downloaded MediaWiki response can be archived without network access:

```sh
uv run scripts/import_wiki_data.py fetch --snapshot build/wiki-source --response /path/to/response.json
```

The response must use MediaWiki `action=query`, `prop=revisions`,
`rvprop=ids|timestamp|content`, `rvslots=main`, and `formatversion=2`, with all
three page titles. API failures, missing pages, and invalid JSON are rejected.

`build/` is ignored by Git. When adopting an update, preserve the complete source
snapshot outside `build/` in an archive accessible to other developers, or commit
it under `data_sources/wiki/<snapshot-name>/`. Keep it outside `assets/` so it is
not bundled into the app. Record its location with the update. The manifest alone
does not preserve the source bytes required for offline reproduction.

## Generate and review

```sh
uv run scripts/import_wiki_data.py generate --snapshot build/wiki-source --output build/wiki-candidate
```

Generation is offline and checks the archived checksums. It selects stable
records, including seasonal recipes, and rejects ambiguous stable variants.
Unknown fields are preserved. Reviewed construction supplements are merged before
reference validation. It does not silently merge missing records from
the old dataset. Empty products are valid for customization and waste-free fuel
burning. Machine recipes require positive durations.

The command writes a field-by-field `report.json` covering additions, removals,
changes, missing image files, and fractional quantities. Unapproved unresolved
references produce a failing exit status and a report, with no candidate assets.
`referenceIssues` records the recipe name, missing identifier, field,
whether it is a construction recipe, and whether the same issue exists in the
baseline. See [the source investigation](data-source-investigation.md) for the
61 construction outputs missing from both the original and current wiki exports.
The current dataset supplies those records through the supplements below, so
there are no remaining exceptions in `scripts/wiki_reference_exceptions.json`.
`scripts/wiki_reference_exceptions.json` lists the exact recipe/product pairs
approved for the current update, with source evidence. Fetch archives this policy
(override it with `--exceptions PATH`). An exception applies only to a construction
product that was also missing from the baseline, with no producing machines.
It never permits missing ingredients or machines. The report keeps these records
as warnings, and the manifest records their count. New reference gaps still fail.
Do not hand-edit snapshots and refresh their checksums to hide source problems.

On success, the directory also contains the three candidate datasets and
`manifest.json`. The manifest includes the importer checksum and output checksums
and counts. The same snapshot and script produce identical datasets and manifest;
the comparison report additionally depends on `--baseline` (default
`assets/data/`) and the locally available images. Use a fresh output directory for
each run. Existing directories and the baseline directory cannot be overwritten.

Existing image paths are preserved by class identifier, with a leading slash
removed to make them relative Flutter asset paths. Reviewed overrides from
`scripts/wiki_icons.json` are archived during fetch (override with `--icons PATH`)
and their checksum is verified during generation. The mappings use class
identifiers, so later display-name changes do not break them. Unmapped new paths
are inferred and checked against local files. The data importer reports missing
icons; the separate icon sync below handles downloads. No existing images are removed.

Wiki quantities are already normalized for display. The importer preserves them
without further fluid conversion or integer truncation. The Dart models preserve
fractional recipe durations and quantities, including Nitro Rocket Fuel's 2.4-second
cycle and Battery's fluid quantities.

After reviewing a successful report, copy only `items.json`, `buildings.json`,
`recipes.json`, and `manifest.json` into `assets/data/`. Review the Git diff and
commit them together with the importer revision and source archive location.
Normal app builds use committed assets and do not contact the wiki. The Settings
screen displays each source page's revision and edit date. An unverified game
version is labeled explicitly.

## Adopted snapshot

The app uses `data_sources/wiki/2026-11-16-construction/`, including the source response, image
mappings, exception policy, checksums, and the reviewed change report. It was
compared with the bundled data at Git revision
`83a0bcb080ae2b25d08711bba1df84b78e875e0a` for the original data update on November 13.
That update added 23 recipe records, 18 buildings, and 4 seasonal items. The November
16 snapshot keeps the same wiki data and corrects icon paths. Its report compares
against the November 13 update, which remains archived separately. The 61 known
construction metadata gaps are now resolved by supplemental records in the
construction snapshot. The catalog contains 196 items and 546 buildings; all
recipe inputs, outputs, and catalog image paths resolve.

To reproduce the adopted assets into a new directory:

```sh
uv run scripts/import_wiki_data.py generate --snapshot data_sources/wiki/2026-11-16-construction --output build/wiki-replay
```

The three datasets and manifest should match `assets/data/` byte for byte. The
report will compare against the current bundle, so it will differ from the archived
pre-update report.

## Supplemental construction records

`scripts/wiki_building_supplements.json` contains 61 explicit mappings from a
construction output identifier to its recipe and verified icon. The importer
copies names and unlock requirements directly from those recipes. It does not
invent descriptions, inventory form, stack size, power use, or other technical
properties. Generated records are marked `supplemental` and carry their recipe
and wiki-page provenance. Their wiki links point to the Foundations page.

The recipe source is wiki revision 62858. The icon evidence is Foundations
revision 60027, archived at `data_sources/wiki-construction-evidence/2026-11-16.json`.
Each icon filename must appear in the cited wikitext. Fetch archives and hashes
both inputs (override with `--supplements` and `--supplement-evidence`).

Generation fails if a supplemental identifier already exists in upstream data,
its recipe ceases to produce exactly that construction part, an entry is duplicated,
the source recipe revision changes, or the evidence does not match. Review the
supplements and remove redundant entries when upstream fills a gap. They never
silently override a source record.

In the app, these records are labeled as construction parts in the detail view.
They do not display an inferred Solid badge and are excluded from the solid
inventory filter. Unsupported zero/false defaults are not displayed as facts.

## Wiki icons

`scripts/wiki_icons.json` records 131 identifier-to-file mappings, including the
61 supplemental construction outputs. Shared variants reuse one icon, matching
the wiki's foundation and FICSMAS item tables. The original 70 path corrections
used 56 files: 35 existing WebPs and 21 verified downloads. The full mapping now
uses 77 distinct icons. All 21 additional construction icons were already bundled;
no new image downloads were needed for the supplements. Their imageinfo metadata
and local checksums are archived under `data_sources/wiki-icons/2026-11-16-construction/`.

The icon script uses Pillow 13.0.0, pinned in its PEP 723 metadata and uv lockfile.
Run it with a fresh archive path when adding more mappings:

```sh
uv run --locked scripts/sync_wiki_icons.py --archive data_sources/wiki-icons/NEW-SNAPSHOT
```

It resolves wiki `File:` titles through the MediaWiki imageinfo API, validates
the original PNG sizes and SHA-1 checksums, converts downloads to lossless WebP,
and records source URLs, upload timestamps, SHA-256 checksums, and converter
versions. It requests uncached original bytes without CDN recompression so the
published source checksums remain applicable. Existing files are decoded for
validation and never overwritten. All downloads and conversions must succeed
before new assets are installed.

`data_sources/wiki-icons/2026-11-16/` preserves the icon mapping, API responses,
original downloaded PNGs, and a manifest of the 56 selected assets. Entries marked
`existing` identify the reused local bytes; their current wiki source is a
reference, not proof those existing WebPs were converted from that exact upload.

To verify the selected icons and restore missing downloaded assets offline:

```sh
uv run --locked scripts/sync_wiki_icons.py --archive data_sources/wiki-icons/2026-11-16 --restore
```

Restore requires reused assets to be present from Git and refuses to overwrite
changed assets. Restored outputs must match their recorded checksums. The archive
records the Pillow and libwebp versions needed for exact conversion.

After changing mappings, fetch a new data snapshot (an existing `response.json`
can be supplied with `--response`), generate it, and adopt the candidate files
and manifest together. Do not edit the previous snapshot's checksum lock.

## Tests

```sh
uv run scripts/tests/test_import_wiki_data.py
uv run scripts/tests/test_wiki_icons.py
flutter test test/game_data_repository_test.dart
```

The tests cover offline replay, checksum failure, unresolved references, revision
selection, fractional quantities, construction recipes, reporting, and overwrite
protection. Live downloads are not required for tests.
