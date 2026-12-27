# Umstieg von Version 1.x auf 2.0

Nur für bestehende Installationen mit `linak_test`. Neue Installationen benötigen
keine Migration. Die Domain ändert sich in `linak_ble_remote`; das ist ein
inkompatibler Wechsel für Home Assistant, kein gewöhnliches HACS-Update.

## Vorbereitungen

1. Vollständiges Home-Assistant-Backup erstellen, das die Konfiguration einschließt.
   Für die Rückkehr bei Problemen Version 1.4.19 bzw.
   [den alten Stand](https://github.com/Gitarist2018/ha-linak-ble/tree/dd6cb9c5e4ff2ae486b3fd6b6eacb00394dab440)
   verfügbar halten.
2. Lift in eine sichere Endlage bringen und laufende Fahrbefehle abwarten.
   Die alten Integrationseinträge **nicht löschen**; sonst gehen Zuordnungen verloren.
3. Version 2.0 via HACS herunterladen (oder den neuen Ordner aus GitHub manuell
   nach `/config/custom_components/linak_ble_remote` kopieren).
   Noch nicht neu starten. Prüfen, dass der neue Ordner mit korrektem Manifest
   vorhanden ist. Bei HACS-Problemen erst die Installation klären, nicht blind fortfahren.
4. Das Skript [migrate_domain.py](../scripts/migrate_domain.py) herunterladen und
   z. B. als `/config/migrate_linak_domain.py` ablegen. Es benötigt nur Python 3.

## Migration (HAOS, Terminal-/SSH-Add-on mit Python und Zugriff auf /config)

Home Assistant Core muss vollständig angehalten sein, das Terminal-Add-on bleibt
dabei erreichbar. Bei Container- oder Core-Installationen entsprechend den Prozess
stoppen. Dies ist ein bewusstes Offline-Verfahren, da die Domain kein über die
Optionsmaske änderbarer Wert ist.

```sh
ha core stop
python3 /config/migrate_linak_domain.py --config /config
```

Die Vorschau ändert nichts. Wenn die gemeldete Anzahl und die Installation stimmen:

```sh
python3 /config/migrate_linak_domain.py --config /config --apply --core-stopped
```

Nur ausführen, wenn Core tatsächlich gestoppt ist. Bei jeder Fehlermeldung
abbrechen und nicht einfach Core starten oder erneut migrieren. Das Skript erstellt
vor dem Schreiben eine lokale Sicherung der betroffenen Registrierungsdateien und
verweigert die Zusammenführung alter und neuer Installation. Es ändert nur die
Domain der Konfiguration, Plattform der Entitäten und die Integrationskennungen
der Geräte; vorhandene IDs, Optionen und Kopplung bleiben unverändert. Eine
vorhandene Positionsdatei wird unter dem neuen Namen kopiert, die alte bleibt
erhalten. Keine Änderung der Bluetooth-Firmware oder Schlüssel.

## Automationen überprüfen

Vor oder nach dem Neustart (bei Bearbeitung der Automationen in der Oberfläche
diese vorher bei Bedarf deaktivieren):

- Direkte Ereignisauslöser: `linak_test_full_travel` durch
  `linak_ble_remote_full_travel` ersetzen.
- Geräteauslöser: `domain: linak_test` durch `domain: linak_ble_remote` ersetzen.
  Die Typen `full_open_completed`, `full_close_completed` und die Geräte-ID bleiben gleich.
- Entitätsbasierte Automationen, z. B. `cover.maennertraum`, bleiben unverändert,
  sofern die Migration erfolgreich war.

```sh
ha core start
```

In Einstellungen → Geräte & Dienste prüfen, ob der Lift unter LINAK BLE
Fernbedienung verfügbar ist und dieselben Entitäts-IDs besitzt. Zunächst eine
Positionsdiagnose ausführen, anschließend unter Aufsicht einen Fahrtest durchführen.
Den alten Komponentenordner erst nach erfolgreicher Prüfung entfernen, falls
er noch vorhanden ist. Keine neue Integration für denselben Lift hinzufügen.

## Rückkehr

Bei Problemen Core erneut stoppen und das zuvor erstellte vollständige HA-Backup
mit der alten Integration wiederherstellen. Die zusätzliche Sicherung des Skripts
enthält die drei originalen Registrierungsdateien sowie eine Liste neu erstellter
Positionsdateien (`created-files.json`). Sie ist nur für eine gezielte
Offline-Rücknahme unmittelbar nach der Migration gedacht; bei späteren Änderungen
ist das vollständige Backup vorzuziehen.

Der Migrationsweg wurde mit simulierten Registrierungsdateien getestet, nicht
an einer produktiven HA-Installation. Ein Standard-Store-Format wird vorausgesetzt.
