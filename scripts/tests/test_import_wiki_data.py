# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///

import argparse
import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path


SPEC = importlib.util.spec_from_file_location(
    "import_wiki_data", Path(__file__).parents[1] / "import_wiki_data.py"
)
wiki = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wiki)


class WikiImportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.root = Path(self.temp.name)
        self.baseline = self.root / "baseline"
        self.baseline.mkdir()
        self.snapshot = self.root / "snapshot"
        self.exceptions = None
        self.icons = None
        self.supplements = None
        self.supplement_evidence = None
        self.data = {
            "items": {"Item": [{"className": "Item", "name": "Water",
                                 "stable": True, "form": "liquid",
                                 "assetPath": "assets/images/Water.webp"}]},
            "buildings": {"Machine": [{"className": "Machine", "name": "Machine",
                                       "stable": True}]},
            "recipes": {"Recipe": [{
                "className": "Recipe", "name": "Recipe", "stable": True,
                "duration": 2.4, "ingredients": [{"item": "Item", "amount": 1.5}],
                "products": [{"item": "Item", "amount": 2}],
                "producedIn": ["Machine"], "alternate": True, "inCraftBench": False,
                "inWorkshop": False, "inBuildGun": False, "inCustomizer": False,
            }]},
        }
        for name, content in self.data.items():
            (self.baseline / f"{name}.json").write_bytes(wiki.encode(content))

    def archive(self):
        pages = [{"title": title, "revisions": [{
            "revid": index + 1, "timestamp": "2026-01-01T00:00:00Z",
            "slots": {"main": {"content": json.dumps(self.data[name])}},
        }]} for index, (name, title) in enumerate(wiki.PAGES.items())]
        response = self.root / "response.json"
        response.write_bytes(wiki.encode({"query": {"pages": pages}}))
        wiki.archive(argparse.Namespace(response=response, baseline=self.baseline,
                                         snapshot=self.snapshot, exceptions=self.exceptions,
                                         icons=self.icons, supplements=self.supplements,
                                         supplement_evidence=self.supplement_evidence))

    def generate(self, name="output"):
        output = self.root / name
        wiki.generate(argparse.Namespace(snapshot=self.snapshot,
                                        baseline=self.baseline, output=output))
        return output

    def test_offline_replay_is_identical_and_preserves_quantities_and_paths(self):
        self.archive()
        first = self.generate("first")
        second = self.generate("second")
        for path in first.iterdir():
            self.assertEqual(path.read_bytes(), (second / path.name).read_bytes())
        recipe = wiki.read_json(first / "recipes.json")["Recipe"][0]
        self.assertEqual(recipe["duration"], 2.4)
        self.assertEqual(recipe["ingredients"][0]["amount"], 1.5)
        self.assertEqual(wiki.read_json(first / "items.json")["Item"][0]["assetPath"],
                         "assets/images/Water.webp")
        self.assertIsNone(wiki.read_json(first / "manifest.json")["gameVersion"])

    def test_tampered_snapshot_is_rejected_before_output(self):
        self.archive()
        with (self.snapshot / "response.json").open("ab") as file:
            file.write(b" ")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.generate()
        self.assertFalse((self.root / "output").exists())

    def test_unresolved_references_write_report_without_candidates(self):
        self.data["recipes"]["Recipe"][0]["products"][0]["item"] = "Missing"
        self.archive()
        with self.assertRaisesRegex(ValueError, "unresolved references"):
            self.generate()
        output = self.root / "output"
        report = wiki.read_json(output / "report.json")
        self.assertFalse(report["valid"])
        self.assertIn("Missing", report["errors"][0])
        self.assertEqual(report["referenceIssues"][0]["field"], "products")
        self.assertFalse(report["referenceIssues"][0]["presentInBaseline"])
        self.assertFalse((output / "recipes.json").exists())

    def test_multiple_stable_variants_are_rejected(self):
        variants = copy.deepcopy(self.data["items"])
        variants["Item"].append(dict(variants["Item"][0]))
        with self.assertRaisesRegex(ValueError, "multiple stable"):
            wiki.records(variants, "items")

    def test_experimental_variant_is_not_selected(self):
        variants = copy.deepcopy(self.data["items"])
        variants["Item"].append(variants["Item"][0] | {"stable": False, "name": "Other"})
        self.assertEqual(wiki.records(variants, "items")["Item"]["name"], "Water")

    def test_zero_duration_construction_and_empty_products_are_allowed(self):
        self.data["recipes"]["Recipe"][0].update(
            duration=0, producedIn=[], products=[], inBuildGun=True)
        self.archive()
        self.generate()

    def test_zero_duration_machine_recipe_is_rejected(self):
        self.data["recipes"]["Recipe"][0]["duration"] = 0
        self.archive()
        with self.assertRaisesRegex(ValueError, "invalid quantity"):
            self.generate()

    def test_changed_quantities_are_reported(self):
        self.data["recipes"]["Recipe"][0]["duration"] = 3
        self.archive()
        report = wiki.read_json(self.generate() / "report.json")
        self.assertEqual(report["changes"]["recipes"]["changed"]["Recipe"]["duration"],
                         {"before": 2.4, "after": 3})

    def test_generation_never_overwrites_existing_directory(self):
        self.archive()
        output = self.generate()
        previous = (output / "recipes.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.generate()
        self.assertEqual(previous, (output / "recipes.json").read_bytes())

    def test_missing_page_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing or duplicate"):
            wiki.parse_response({"query": {"pages": []}})

    def test_duplicate_json_identifiers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            wiki.decode('{"Item": [], "Item": []}')

    def test_invalid_api_response_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "response object"):
            wiki.parse_response([])

    def test_existing_snapshot_is_not_overwritten(self):
        self.archive()
        before = (self.snapshot / "lock.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.archive()
        self.assertEqual(before, (self.snapshot / "lock.json").read_bytes())

    def test_invalid_item_field_is_rejected(self):
        self.data["items"]["Item"][0]["energy"] = "unknown"
        self.archive()
        with self.assertRaisesRegex(ValueError, "invalid quantity"):
            self.generate()

    def test_inherited_missing_reference_is_identified(self):
        self.data["recipes"]["Recipe"][0]["products"][0]["item"] = "Missing"
        (self.baseline / "recipes.json").write_bytes(wiki.encode(self.data["recipes"]))
        self.data["recipes"]["Recipe"][0]["name"] = "New display name"
        self.archive()
        with self.assertRaisesRegex(ValueError, "unresolved references"):
            self.generate()
        report = wiki.read_json(self.root / "output/report.json")
        self.assertTrue(report["referenceIssues"][0]["presentInBaseline"])

    def approve_missing_product(self):
        self.data["recipes"]["Recipe"][0].update(producedIn=[], inBuildGun=True)
        self.data["recipes"]["Recipe"][0]["products"][0]["item"] = "Missing"
        (self.baseline / "recipes.json").write_bytes(wiki.encode(self.data["recipes"]))
        self.exceptions = self.root / "exceptions.json"
        self.exceptions.write_bytes(wiki.encode({
            "schemaVersion": 1,
            "entries": [{"recipe": "Recipe", "identifier": "Missing"}],
        }))

    def test_approved_inherited_building_output_is_a_warning(self):
        self.approve_missing_product()
        self.archive()
        output = self.generate()
        report = wiki.read_json(output / "report.json")
        self.assertTrue(report["valid"])
        self.assertEqual(len(report["warnings"]), 1)
        self.assertEqual(wiki.read_json(output / "manifest.json")["knownReferenceGaps"], 1)

    def test_exception_does_not_allow_missing_ingredient(self):
        self.approve_missing_product()
        self.data["recipes"]["Recipe"][0]["ingredients"][0]["item"] = "Missing"
        self.archive()
        with self.assertRaisesRegex(ValueError, "unresolved references"):
            self.generate()

    def test_exception_does_not_allow_machine_recipe(self):
        self.approve_missing_product()
        self.data["recipes"]["Recipe"][0]["producedIn"] = ["Machine"]
        self.archive()
        with self.assertRaisesRegex(ValueError, "unresolved references"):
            self.generate()

    def test_exception_requires_missing_output_in_baseline(self):
        self.approve_missing_product()
        baseline = copy.deepcopy(self.data["recipes"])
        baseline["Recipe"][0]["products"][0]["item"] = "Item"
        (self.baseline / "recipes.json").write_bytes(wiki.encode(baseline))
        self.archive()
        with self.assertRaisesRegex(ValueError, "unresolved references"):
            self.generate()

    def test_archived_exception_policy_checksum_is_verified(self):
        self.approve_missing_product()
        self.archive()
        (self.snapshot / "reference_exceptions.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.generate()

    def test_archived_icon_mapping_overrides_inferred_paths(self):
        self.icons = self.root / "icons.json"
        self.icons.write_bytes(wiki.encode({
            "Item": {"assetPath": "assets/images/Mapped.webp", "wikiFile": "File:Mapped.png"}
        }))
        self.archive()
        output = self.generate()
        self.assertEqual(
            wiki.read_json(output / "items.json")["Item"][0]["assetPath"],
            "assets/images/Mapped.webp",
        )

    def test_archived_icon_mapping_checksum_is_verified(self):
        self.archive()
        (self.snapshot / "icon_mapping.json").write_bytes(b" ")
        with self.assertRaisesRegex(ValueError, "checksum mismatch: icon_mapping"):
            self.generate()

    def add_building_supplement(self):
        self.data["recipes"]["Recipe"][0].update(
            producedIn=[], inBuildGun=True, inCraftBench=False, inWorkshop=False,
            products=[{"item": "Construction", "amount": 1}],
        )
        self.supplements = self.root / "supplements.json"
        self.supplements.write_bytes(wiki.encode({
            "schemaVersion": 1,
            "recipeSource": {"title": wiki.PAGES["recipes"], "revision": 3},
            "evidence": {"page": "Foundations", "revision": 10},
            "entries": [{"className": "Construction", "recipe": "Recipe",
                         "assetPath": "assets/images/Half_Foundation.webp"}],
        }))
        self.supplement_evidence = self.root / "evidence.json"
        self.supplement_evidence.write_bytes(wiki.encode({
            "title": "Foundations", "revision": 10,
            "content": "[[File:Half Foundation.png]]",
        }))

    def test_supplement_resolves_product_without_inventing_properties(self):
        self.add_building_supplement()
        self.archive()
        output = self.generate()
        building = wiki.read_json(output / "buildings.json")["Construction"][0]
        self.assertEqual(building["name"], self.data["recipes"]["Recipe"][0]["name"])
        self.assertTrue(building["supplemental"])
        self.assertEqual(building["wikiPage"], "Foundations")
        for field in ("stackSize", "energy", "form", "powerUsage", "sinkPoints"):
            self.assertNotIn(field, building)
        report = wiki.read_json(output / "report.json")
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["supplementalBuildings"], 1)

    def test_source_record_replacing_supplement_is_rejected(self):
        self.add_building_supplement()
        self.data["buildings"]["Construction"] = [{
            "className": "Construction", "name": "Official", "stable": True,
        }]
        self.archive()
        with self.assertRaisesRegex(ValueError, "Source now provides"):
            self.generate()

    def test_changed_supplement_recipe_output_is_rejected(self):
        self.add_building_supplement()
        self.data["recipes"]["Recipe"][0]["products"][0]["item"] = "Item"
        self.archive()
        with self.assertRaisesRegex(ValueError, "output changed"):
            self.generate()

    def test_changed_supplement_recipe_revision_requires_review(self):
        self.add_building_supplement()
        supplement = wiki.read_json(self.supplements)
        supplement["recipeSource"]["revision"] = 2
        self.supplements.write_bytes(wiki.encode(supplement))
        self.archive()
        with self.assertRaisesRegex(ValueError, "revision changed"):
            self.generate()

    def test_supplement_icon_must_appear_in_cited_evidence(self):
        self.add_building_supplement()
        evidence = wiki.read_json(self.supplement_evidence)
        evidence["content"] = "Unrelated page"
        self.supplement_evidence.write_bytes(wiki.encode(evidence))
        self.archive()
        with self.assertRaisesRegex(ValueError, "icon not found"):
            self.generate()

    def test_supplement_checksum_is_verified(self):
        self.add_building_supplement()
        self.archive()
        (self.snapshot / "building_supplements.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "checksum mismatch: building_supplements"):
            self.generate()


if __name__ == "__main__":
    unittest.main()

