import json
from pathlib import Path
import tempfile
import unittest
from scripts.migrate_domain import NEW, OLD, apply, plan


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)
        self.store = self.config / ".storage"
        self.store.mkdir()
        self.write("core.config_entries", {"data": {"entries": [
            {"entry_id": "lift", "domain": OLD, "options": {"mode": "direct"},
             "data": {"address": "receiver", "source": "proxy"}},
            {"entry_id": "other", "domain": "other"}]}})
        self.write("core.entity_registry", {"data": {"entities": [
            {"entity_id": "cover.maennertraum", "unique_id": "lift_lift",
             "platform": OLD, "config_entry_id": "lift"},
            {"entity_id": "switch.other", "platform": "other", "config_entry_id": "other"}]}})
        self.write("core.device_registry", {"data": {"devices": [
            {"id": "device", "identifiers": [[OLD, "lift"]], "config_entries": ["lift"]}]}})
        self.write(f"{OLD}.lift.position", {"key": f"{OLD}.lift.position", "data": {"raw": 40}})
        manifest = self.config / "custom_components" / NEW / "manifest.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"domain": NEW}))

    def write(self, name, obj):
        (self.store / name).write_text(json.dumps(obj))

    def test_preview_and_migration_preserves_ids_and_options(self):
        changes, counts = plan(self.config)
        self.assertEqual(counts, (1, 1, 1))
        self.assertEqual(json.loads((self.store / "core.config_entries").read_text())["data"]["entries"][0]["domain"], OLD)
        backup = apply(self.config, changes)
        entries = json.loads((self.store / "core.config_entries").read_text())["data"]["entries"]
        self.assertEqual(entries[0]["entry_id"], "lift")
        self.assertEqual(entries[0]["domain"], NEW)
        self.assertEqual(entries[0]["options"], {"mode": "direct"})
        self.assertEqual(entries[1]["domain"], "other")
        entities = json.loads((self.store / "core.entity_registry").read_text())["data"]["entities"]
        self.assertEqual(entities[0]["entity_id"], "cover.maennertraum")
        self.assertEqual(entities[0]["unique_id"], "lift_lift")
        self.assertEqual(entities[0]["platform"], NEW)
        device = json.loads((self.store / "core.device_registry").read_text())["data"]["devices"][0]
        self.assertEqual(device["id"], "device")
        self.assertEqual(device["identifiers"], [[NEW, "lift"]])
        self.assertEqual(json.loads((self.store / f"{NEW}.lift.position").read_text())["data"], {"raw": 40})
        self.assertTrue((self.store / f"{OLD}.lift.position").exists())
        self.assertTrue((backup / "core.config_entries").exists())
        with self.assertRaises(ValueError):
            plan(self.config)

    def test_conflicting_new_position_is_not_overwritten(self):
        self.write(f"{NEW}.lift.position", {"key": "other"})
        with self.assertRaises(ValueError):
            plan(self.config)

    def test_existing_new_entry_rejected(self):
        self.write("core.config_entries", {"data": {"entries": [
            {"entry_id": "lift", "domain": OLD}, {"entry_id": "new", "domain": NEW}]}})
        with self.assertRaises(ValueError):
            plan(self.config)
