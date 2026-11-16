#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Archive wiki revisions, then generate and compare Conveyor data offline."""

import argparse
import hashlib
import json
import math
import sys
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
API = "https://satisfactory.wiki.gg/api.php"
PAGES = {
    name: f"Template:Docs{name.title()}.json"
    for name in ("items", "buildings", "recipes")
}
SCHEMA_VERSION = 1
type Record = dict[str, Any]
type Dataset = dict[str, Record]
type GameData = dict[str, Dataset]


def encode(value: Any) -> bytes:
    text = json.dumps(
        value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
    )
    return (text + "\n").encode("utf-8")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path) -> Any:
    return decode(path.read_bytes())


def decode(raw: str | bytes) -> Any:
    def unique_object(pairs: list[tuple[str, Any]]) -> Record:
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique_object)


def require(condition: Any, message: str) -> None:
    if not condition:
        raise ValueError(message)


def parse_response(response: Record) -> dict[str, tuple[Record, Record]]:
    require(isinstance(response, dict), "Expected a MediaWiki response object")
    require("error" not in response, f"Wiki API error: {response.get('error')}")
    query = response.get("query", {})
    require(isinstance(query, dict), "Expected a MediaWiki query object")
    pages = query.get("pages", [])
    require(isinstance(pages, list), "Expected MediaWiki formatversion=2")
    require(all(isinstance(page, dict) for page in pages), "Invalid wiki page records")
    result = {}
    for name, title in PAGES.items():
        matches = [page for page in pages if page.get("title") == title]
        require(len(matches) == 1, f"Missing or duplicate wiki page: {title}")
        revisions = matches[0].get("revisions", [])
        require(
            isinstance(revisions, list) and len(revisions) == 1,
            f"Expected one revision for {title}",
        )
        revision = revisions[0]
        require(isinstance(revision, dict), f"Invalid revision for {title}")
        require(isinstance(revision.get("revid"), int), f"Missing revision: {title}")
        content = revision.get("slots", {}).get("main", {}).get("content")
        require(isinstance(content, str), f"Missing JSON content: {title}")
        result[name] = (revision, decode(content))
    return result


def records(data: Any, label: str) -> Dataset:
    require(isinstance(data, dict) and data, f"{label}: expected nonempty object")
    result = {}
    for key, variants in data.items():
        require(
            isinstance(variants, list) and variants,
            f"{label}/{key}: expected record variants",
        )
        for record in variants:
            require(isinstance(record, dict), f"{label}/{key}: invalid record")
            require(record.get("className") == key, f"{label}/{key}: ID mismatch")
            require(
                type(record.get("stable")) is bool,
                f"{label}/{key}: missing stable flag",
            )
        stable = [record for record in variants if record["stable"]]
        require(len(stable) <= 1, f"{label}/{key}: multiple stable variants")
        if stable:
            record = stable[0]
            require(
                isinstance(record.get("name"), str) and record["name"].strip(),
                f"{label}/{key}: missing name",
            )
            result[key] = dict(record)
    require(result, f"{label}: no stable records")
    return result


def number(value: Any, label: str, *, positive: bool = False) -> None:
    require(
        type(value) in (int, float)
        and math.isfinite(value)
        and (value > 0 if positive else value >= 0),
        f"{label}: invalid quantity {value!r}",
    )


def unresolved_references(data: GameData) -> list[Record]:
    lookup = data["items"] | data["buildings"]
    issues = []
    for key, recipe in data["recipes"].items():
        for field in ("ingredients", "products", "producedIn"):
            for entry in recipe[field]:
                identifier = entry if field == "producedIn" else entry["item"]
                target = data["buildings"] if field == "producedIn" else lookup
                if identifier not in target:
                    issues.append(
                        {
                            "recipe": key,
                            "recipeName": recipe["name"],
                            "field": field,
                            "identifier": identifier,
                            "buildingRecipe": recipe["inBuildGun"],
                        }
                    )
    return sorted(
        issues,
        key=lambda issue: (issue["recipe"], issue["field"], issue["identifier"]),
    )


def validate(data: GameData) -> None:
    items = data["items"]
    buildings = data["buildings"]
    require(not items.keys() & buildings.keys(), "Item/building IDs overlap")
    lookup = items | buildings
    for key, item in lookup.items():
        for field in ("description", "unlockedBy", "abbreviation", "fluidColor"):
            value = item.get(field)
            require(value is None or isinstance(value, str), f"{key}: invalid {field}")
        for field in ("stackSize", "energy", "radioactive", "sinkPoints"):
            if item.get(field) is not None:
                number(item[field], f"{key}/{field}")
        for field in ("canBeDiscarded", "alienItem"):
            require(
                item.get(field) is None or type(item[field]) is bool,
                f"{key}: invalid {field}",
            )
    for key, item in items.items():
        require(
            item.get("form") in ("solid", "liquid", "gas"),
            f"{key}: unsupported item form",
        )
    for key, recipe in data["recipes"].items():
        require(
            recipe.get("unlockedBy") is None
            or isinstance(recipe["unlockedBy"], str),
            f"{key}: invalid unlockedBy",
        )
        for flag in (
            "alternate", "inCraftBench", "inWorkshop", "inBuildGun", "inCustomizer"
        ):
            require(type(recipe.get(flag)) is bool, f"{key}: invalid {flag}")
        machines = recipe.get("producedIn")
        require(isinstance(machines, list), f"{key}: missing machines")
        for machine in machines:
            require(isinstance(machine, str), f"{key}: invalid machine identifier")
        number(recipe.get("duration"), f"{key}/duration", positive=bool(machines))
        for field in ("ingredients", "products"):
            entries = recipe.get(field)
            require(isinstance(entries, list), f"{key}: missing {field}")
            for entry in entries:
                require(isinstance(entry, dict), f"{key}: invalid {field} entry")
                item = entry.get("item")
                require(isinstance(item, str), f"{key}: invalid item identifier")
                number(entry.get("amount"), f"{key}/{item}", positive=True)


def archive(args: argparse.Namespace) -> None:
    require(not args.snapshot.exists(), f"Snapshot already exists: {args.snapshot}")
    if args.response:
        raw = args.response.read_bytes()
    else:
        params = {
            "action": "query",
            "prop": "revisions",
            "titles": "|".join(PAGES.values()),
            "rvprop": "ids|timestamp|content",
            "rvslots": "main",
            "format": "json",
            "formatversion": "2",
        }
        request = Request(
            API + "?" + urlencode(params),
            headers={
                "User-Agent": "Conveyor-data-import/1 (github.com/jorgenosberg/conveyor)"
            },
        )
        with urlopen(request, timeout=60) as response:
            raw = response.read()
    parsed = parse_response(decode(raw))
    asset_paths = {}
    for name in ("items", "buildings"):
        baseline = records(read_json(args.baseline / f"{name}.json"), name)
        asset_paths.update(
            {
                key: value["assetPath"]
                for key, value in baseline.items()
                if value.get("assetPath")
            }
        )
    paths_raw = encode(asset_paths)
    exceptions = getattr(args, "exceptions", None)
    exceptions_raw = encode(
        read_json(exceptions) if exceptions else {"schemaVersion": 1, "entries": []}
    )
    icons = getattr(args, "icons", None)
    icon_mapping_raw = encode(read_json(icons) if icons else {})
    supplements = getattr(args, "supplements", None)
    supplements_raw = encode(
        read_json(supplements) if supplements else {"schemaVersion": 1, "entries": []}
    )
    evidence = getattr(args, "supplement_evidence", None)
    evidence_raw = encode(read_json(evidence) if evidence else {})
    lock = {
        "schemaVersion": SCHEMA_VERSION,
        "source": API,
        "gameVersion": None,
        "branch": "stable",
        "language": "en",
        "includesSeasonalContent": True,
        "files": {
            "response.json": digest(raw),
            "asset_paths.json": digest(paths_raw),
            "reference_exceptions.json": digest(exceptions_raw),
            "icon_mapping.json": digest(icon_mapping_raw),
            "building_supplements.json": digest(supplements_raw),
            "construction_evidence.json": digest(evidence_raw),
        },
        "pages": {
            name: {
                "title": PAGES[name],
                "revision": revision["revid"],
                "timestamp": revision["timestamp"],
            }
            for name, (revision, _) in parsed.items()
        },
    }
    args.snapshot.mkdir(parents=True, exist_ok=False)
    (args.snapshot / "response.json").write_bytes(raw)
    (args.snapshot / "asset_paths.json").write_bytes(paths_raw)
    (args.snapshot / "reference_exceptions.json").write_bytes(exceptions_raw)
    (args.snapshot / "icon_mapping.json").write_bytes(icon_mapping_raw)
    (args.snapshot / "building_supplements.json").write_bytes(supplements_raw)
    (args.snapshot / "construction_evidence.json").write_bytes(evidence_raw)
    (args.snapshot / "lock.json").write_bytes(encode(lock))
    print(f"Archived wiki revisions in {args.snapshot}")


def image_path(name: str) -> str:
    normalized = "".join(
        " " if character.isspace() else character
        for character in unicodedata.normalize("NFC", name)
    )
    return "assets/images/" + "_".join(normalized.split()) + ".webp"


def change_report(before: Dataset, after: Dataset) -> Record:
    return {
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": {
            key: {field: {"before": before[key].get(field),
                          "after": after[key].get(field)}
                  for field in sorted(before[key].keys() | after[key].keys())
                  if before[key].get(field) != after[key].get(field)
                  or (field in before[key]) != (field in after[key])}
            for key in sorted(before.keys() & after.keys())
            if before[key] != after[key]
        },
    }


def apply_building_supplements(data: GameData, supplements: Record,
                              evidence: Record, recipe_revision: int) -> int:
    require(supplements.get("schemaVersion") == 1, "Unknown supplement schema")
    entries = supplements.get("entries")
    require(isinstance(entries, list), "Expected supplemental building entries")
    if not entries:
        return 0
    source = supplements.get("recipeSource", {})
    require(source.get("title") == PAGES["recipes"]
            and source.get("revision") == recipe_revision,
            "Recipe revision changed; review building supplements")
    cited = supplements.get("evidence", {})
    require(cited.get("page") == evidence.get("title")
            and cited.get("revision") == evidence.get("revision")
            and isinstance(evidence.get("content"), str), "Supplement evidence mismatch")
    pending = {}
    for entry in entries:
        require(isinstance(entry, dict)
                and set(entry) == {"className", "recipe", "assetPath"},
                "Supplement must contain only className, recipe, and assetPath")
        identifier, recipe_id, path = entry["className"], entry["recipe"], entry["assetPath"]
        require(all(isinstance(value, str) and value for value in (identifier, recipe_id, path)),
                "Invalid building supplement identifiers")
        require(identifier not in data["items"] and identifier not in data["buildings"],
                f"Source now provides {identifier}; remove its supplemental record")
        require(identifier not in pending, f"Duplicate building supplement: {identifier}")
        recipe = data["recipes"].get(recipe_id)
        require(recipe is not None and recipe["inBuildGun"] and not recipe["producedIn"]
                and not recipe["inCraftBench"] and not recipe["inWorkshop"],
                f"{identifier}: expected a construction recipe")
        require(recipe["products"] == [{"item": identifier, "amount": 1}],
                f"{identifier}: construction recipe output changed")
        require(path.startswith("assets/images/") and path.endswith(".webp")
                and ".." not in Path(path).parts, f"{identifier}: unsafe supplemental icon")
        icon = Path(path).stem.replace("_", " ") + ".png"
        require(icon in evidence["content"], f"{identifier}: icon not found in cited evidence")
        pending[identifier] = {
            "className": identifier, "name": recipe["name"],
            "unlockedBy": recipe.get("unlockedBy", ""), "assetPath": path,
            "wikiPage": evidence["title"], "stable": True, "supplemental": True,
            "supplementalSource": {
                "recipe": recipe_id, "recipeRevision": recipe_revision,
                "evidencePage": evidence["title"], "evidenceRevision": evidence["revision"],
            },
        }
    data["buildings"].update(pending)
    return len(pending)


def generate(args: argparse.Namespace) -> None:
    lock = read_json(args.snapshot / "lock.json")
    require(lock.get("schemaVersion") == SCHEMA_VERSION, "Unknown snapshot schema")
    for name in ("response.json", "asset_paths.json"):
        require(
            digest((args.snapshot / name).read_bytes()) == lock["files"][name],
            f"Snapshot checksum mismatch: {name}",
        )
    exceptions = {"schemaVersion": 1, "entries": []}
    if "reference_exceptions.json" in lock["files"]:
        raw = (args.snapshot / "reference_exceptions.json").read_bytes()
        require(digest(raw) == lock["files"]["reference_exceptions.json"],
                "Snapshot checksum mismatch: reference_exceptions.json")
        exceptions = decode(raw)
    require(exceptions.get("schemaVersion") == 1, "Unknown exception policy schema")
    entries = exceptions.get("entries")
    require(isinstance(entries, list), "Expected exception entries")
    for entry in entries:
        require(isinstance(entry, dict)
                and isinstance(entry.get("recipe"), str)
                and isinstance(entry.get("identifier"), str), "Invalid reference exception")
    allowed = {(entry["recipe"], entry["identifier"]) for entry in entries}
    require(len(allowed) == len(entries), "Duplicate reference exceptions")
    parsed = parse_response(read_json(args.snapshot / "response.json"))
    for name, (revision, _) in parsed.items():
        require(
            lock["pages"][name]["revision"] == revision["revid"],
            f"Snapshot revision mismatch: {name}",
        )
    data = {name: records(content, name) for name, (_, content) in parsed.items()}
    supplemental_count = 0
    if "building_supplements.json" in lock["files"]:
        supplemental_inputs = {}
        for name in ("building_supplements.json", "construction_evidence.json"):
            raw = (args.snapshot / name).read_bytes()
            require(digest(raw) == lock["files"][name], f"Snapshot checksum mismatch: {name}")
            supplemental_inputs[name] = decode(raw)
        supplemental_count = apply_building_supplements(
            data, supplemental_inputs["building_supplements.json"],
            supplemental_inputs["construction_evidence.json"],
            lock["pages"]["recipes"]["revision"],
        )
    validate(data)
    baseline = {
        name: records(read_json(args.baseline / f"{name}.json"), name)
        for name in PAGES
    }
    baseline_issues = {
        (issue["recipe"], issue["field"], issue["identifier"])
        for issue in unresolved_references(baseline)
    }
    reference_issues = [
        issue | {
            "presentInBaseline": (
                issue["recipe"], issue["field"], issue["identifier"]
            ) in baseline_issues
        }
        for issue in unresolved_references(data)
    ]
    for issue in reference_issues:
        issue["approvedException"] = (
            (issue["recipe"], issue["identifier"]) in allowed
            and issue["field"] == "products"
            and issue["buildingRecipe"]
            and issue["presentInBaseline"]
            and not data["recipes"][issue["recipe"]]["producedIn"]
        )
    warnings = [issue for issue in reference_issues if issue["approvedException"]]
    errors = [
        f"{issue['recipe']}: unresolved "
        f"{'machine' if issue['field'] == 'producedIn' else 'item'} {issue['identifier']}"
        for issue in reference_issues if not issue["approvedException"]
    ]
    paths = read_json(args.snapshot / "asset_paths.json")
    if "icon_mapping.json" in lock["files"]:
        raw = (args.snapshot / "icon_mapping.json").read_bytes()
        require(digest(raw) == lock["files"]["icon_mapping.json"],
                "Snapshot checksum mismatch: icon_mapping.json")
        icons = decode(raw)
        require(isinstance(icons, dict), "Expected icon mappings")
        for identifier, entry in icons.items():
            require(identifier in data["items"] or identifier in data["buildings"],
                    f"Icon mapping has unknown identifier: {identifier}")
            require(isinstance(entry, dict) and isinstance(entry.get("assetPath"), str),
                    f"Invalid icon mapping: {identifier}")
            paths[identifier] = entry["assetPath"]
    missing = []
    for name in ("items", "buildings"):
        for key, item in data[name].items():
            path = paths.get(key) or image_path(item["name"])
            if isinstance(path, str):
                path = path.removeprefix("/")
            require(
                isinstance(path, str)
                and path.startswith("assets/images/")
                and ".." not in Path(path).parts,
                f"{key}: unsafe image path",
            )
            item["assetPath"] = path
            if not (ROOT / path).is_file():
                missing.append({"className": key, "path": path})
    payloads = {
        f"{name}.json": encode({key: [record] for key, record in values.items()})
        for name, values in data.items()
    }
    changes = {
        name: change_report(baseline[name], values) for name, values in data.items()
    }
    fractional = sorted(
        key for key, recipe in data["recipes"].items()
        if recipe["duration"] % 1 or any(
            entry["amount"] % 1
            for entry in recipe["ingredients"] + recipe["products"]
        )
    )
    manifest = lock | {
        "importerSha256": digest(Path(__file__).read_bytes()),
        "knownReferenceGaps": len(warnings),
        "supplementalBuildings": supplemental_count,
        "outputs": {
            name: {
                "sha256": digest(raw),
                "count": len(data[name.removesuffix('.json')]),
            }
            for name, raw in payloads.items()
        },
    }
    # Complete validation before creating any candidate files.
    require(
        args.output.resolve() != args.baseline.resolve(),
        "Output must differ from baseline; review candidates before copying",
    )
    args.output.mkdir(parents=True, exist_ok=False)
    if not errors:
        for name, raw in payloads.items():
            (args.output / name).write_bytes(raw)
        (args.output / "manifest.json").write_bytes(encode(manifest))
    report = {
        "valid": not errors,
        "errors": errors,
        "referenceIssues": reference_issues,
        "warnings": warnings,
        "supplementalBuildings": supplemental_count,
        "changes": changes,
        "missingImages": sorted(missing, key=lambda item: item["className"]),
        "fractionalRecipes": fractional,
        "notes": [
            "Game version is unverified; wiki revision dates are not game versions.",
            "Wiki quantities are preserved, with no additional fluid conversion.",
            "Supplemental construction names and unlocks come from the cited recipes.",
        ],
    }
    (args.output / "report.json").write_bytes(encode(report))
    for name, change in changes.items():
        print(
            f"{name}: {len(change['added'])} added, {len(change['removed'])} removed, "
            f"{len(change['changed'])} changed"
        )
    print(f"Missing images: {len(missing)}; fractional recipes: {len(fractional)}")
    print(f"Known construction reference gaps: {len(warnings)}")
    print(f"Supplemental buildings: {supplemental_count}")
    print(f"{'Report' if errors else 'Candidates and report'}: {args.output}")
    require(
        not errors,
        f"{len(errors)} unresolved references; see report.json. "
        "No candidate assets were written.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("fetch", "generate"):
        sub = commands.add_parser(command)
        sub.add_argument("--snapshot", type=Path, required=True)
        sub.add_argument("--baseline", type=Path, default=ROOT / "assets/data")
        if command == "fetch":
            sub.add_argument(
                "--supplements", type=Path,
                default=ROOT / "scripts/wiki_building_supplements.json",
                help="Reviewed supplemental construction records to archive",
            )
            sub.add_argument(
                "--supplement-evidence", type=Path,
                default=ROOT / "data_sources/wiki-construction-evidence/2026-11-16.json",
                help="Archived wiki page used to verify supplemental icons",
            )
            sub.add_argument(
                "--icons", type=Path, default=ROOT / "scripts/wiki_icons.json",
                help="Reviewed class-to-icon mappings to archive",
            )
            sub.add_argument(
                "--exceptions", type=Path,
                default=ROOT / "scripts/wiki_reference_exceptions.json",
                help="Reviewed construction reference exceptions to archive",
            )
            sub.add_argument(
                "--response", type=Path,
                help="Archive an existing API response instead of downloading",
            )
        else:
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        (archive if args.command == "fetch" else generate)(args)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Import failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
