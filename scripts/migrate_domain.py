#!/usr/bin/env python3
"""Offline, explicit domain migration for existing Home Assistant 1.x installations.

Never run with Home Assistant Core running. Dry run by default; no live HA APIs,
network requests, or automation rewrites. Back up HA first.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile

OLD = "linak_test"
NEW = "linak_ble_remote"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def plan(config):
    storage = config / ".storage"
    paths = {name: storage / name for name in (
        "core.config_entries", "core.entity_registry", "core.device_registry"
    )}
    docs = {name: read(path) for name, path in paths.items()}
    entries = docs["core.config_entries"]["data"]["entries"]
    old_entries = [e for e in entries if e.get("domain") == OLD]
    if not old_entries:
        raise ValueError("Keine 1.x-Konfiguration gefunden; nichts geändert.")
    if any(e.get("domain") == NEW for e in entries):
        raise ValueError("Neue Domain bereits eingerichtet; keine automatische Zusammenführung.")
    ids = {e["entry_id"] for e in old_entries}
    if any(not isinstance(i, str) or not i or Path(i).name != i for i in ids):
        raise ValueError("Ungültige Eintrags-ID.")
    for entry in old_entries:
        entry["domain"] = NEW
    count_entities = count_devices = 0
    for entity in docs["core.entity_registry"]["data"]["entities"]:
        if entity.get("platform") == OLD:
            if entity.get("config_entry_id") not in ids:
                raise ValueError("Verwaister alter Entitätseintrag; manuell prüfen.")
            entity["platform"] = NEW
            count_entities += 1
        elif entity.get("platform") == NEW:
            raise ValueError("Neue Entitätsregistrierung bereits vorhanden.")
    for device in docs["core.device_registry"]["data"]["devices"]:
        identifiers = device.get("identifiers", [])
        if any(len(i) == 2 and i[0] == NEW for i in identifiers):
            raise ValueError("Neue Geräteregistrierung bereits vorhanden.")
        for identifier in identifiers:
            if len(identifier) == 2 and identifier[0] == OLD:
                if identifier[1] not in ids:
                    raise ValueError("Verwaister alter Geräteeintrag; manuell prüfen.")
                identifier[0] = NEW
                count_devices += 1
    changes = {paths[name]: obj for name, obj in docs.items()}
    for entry_id in ids:
        old = storage / f"{OLD}.{entry_id}.position"
        new = storage / f"{NEW}.{entry_id}.position"
        if new.exists():
            raise ValueError("Neue Positionsdatei bereits vorhanden; manuell prüfen.")
        if old.exists():
            obj = read(old)
            if obj.get("key") != old.name:
                raise ValueError("Unerwarteter Positionsspeicher-Schlüssel.")
            obj["key"] = new.name
            changes[new] = obj
    return changes, (len(ids), count_entities, count_devices)


def atomic_json(path, obj, mode):
    fd, tmp = tempfile.mkstemp(prefix=".linak-migration-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(obj, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def apply(config, changes):
    manifest = config / "custom_components" / NEW / "manifest.json"
    if not manifest.is_file() or read(manifest).get("domain") != NEW:
        raise ValueError("Version 2.0 ist noch nicht im neuen Integrationsordner installiert.")
    backup = config / ("linak-migration-backup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    backup.mkdir(mode=0o700)
    existing = {p for p in changes if p.exists()}
    for path in existing:
        shutil.copy2(path, backup / path.name)
    (backup / "created-files.json").write_text(json.dumps(
        sorted(p.name for p in changes if p not in existing)), encoding="utf-8")
    print(f"Sicherung: {backup}", flush=True)
    done = []
    try:
        for path, obj in changes.items():
            mode = stat.S_IMODE(path.stat().st_mode) if path in existing else 0o600
            atomic_json(path, obj, mode)
            done.append(path)
    except BaseException:
        for path in reversed(done):
            if path in existing:
                shutil.copy2(backup / path.name, path)
            else:
                path.unlink(missing_ok=True)
        raise
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("/config"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--core-stopped", action="store_true",
                        help="Bestätige explizit: Home Assistant Core ist vollständig gestoppt.")
    args = parser.parse_args()
    if args.apply and not args.core_stopped:
        parser.error("--apply benötigt --core-stopped (Core vorher wirklich stoppen!).")
    try:
        changes, counts = plan(args.config)
        print(f"Migration: {counts[0]} Integrationseinträge, {counts[1]} Entitäten, {counts[2]} Gerätekennungen.")
        if args.apply:
            apply(args.config, changes)
            print("Migration abgeschlossen. Vor Core-Start Automationen prüfen.")
        else:
            print("Nur Vorschau; keine Dateien geändert.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Abbruch: {exc}\n")


if __name__ == "__main__":
    main()
