# ESPHome MTU-Optimierung 1.0.0 (experimentell)

Dieses separat versionierte Paket basiert auf ESPHome **2026.12.2** (Commit
95e8e79b832f97cf3843e61dffa91364f1a465a0), ESP32/Bluedroid. Vor einem
ESPHome-Upgrade das Paket entfernen und die Standardfirmware verwenden.
Das Paket ersetzt ausschließlich die interne Bluetooth-Verbindungskomponente.
Die übrigen Bluetooth-Proxy-, WLAN-, API- und OTA-Einstellungen bleiben unverändert.

## Einrichtung

Aus dem Zahnrad der LINAK-Integration (ab 1.4.11) oder hier kopieren:

```yaml
packages:
  linak_mtu: github://Gitarist2018/ha-linak-ble/firmware/linak-mtu.yaml@esphome-mtu-dynamic-2026.12.2-v1
```

Diesen Eintrag in die bestehende Konfiguration eines funktionierenden ESP32-Proxy
einfügen. Gibt es bereits einen `packages:`-Block, **nur dessen Eintrag ergänzen**.
Falls zuvor die statische MTU-Optimierung genutzt wurde, ihren
`external_components:`-Listeneintrag für `bluetooth_connection` und den alten
`bluetooth_connection:`-Block mit `skip_mtu_exchange:` entfernen (andere Einträge
nicht löschen). Die PIN-/MAC-Adresse des Lifts wird nicht mehr in der YAML benötigt.
API-Verschlüsselung für den Proxy wird empfohlen. Die Paketversion bleibt absichtlich
fest; künftige Firmware-Versionen erhalten eine neue Referenz.

Zuerst validieren und kompilieren; nur bei Erfolg per OTA installieren. Kein
Stromreset am LINAK erforderlich. Dann in Home Assistant das Zahnrad der
LINAK-Integration öffnen, den gewünschten Proxy wählen und die Option
„Automatisch (empfohlen)“ speichern. Die Integration erkennt die registrierte
ESPHome-Aktion und verifiziert den echten Bluetooth-Adapter-MAC über deren Antwort
(nicht WLAN-MAC oder Gerätename).

## Status und Verhalten

Der Diagnosesensor „MTU-Status“ zeigt den letzten bestätigten Zustand sowie
Firmware-Version, Adapter-MAC, Belegung der Tabelle und Persistenz. Eine neue
Verbindung zu einem bestätigten Peer meldet weiterhin
`MTU exchange skipped for configured peer (mtu=23)`.
Die Ausnahme wird vor dem nächsten Verbindungsaufbau wirksam. Die Fahrtlogik
bleibt unverändert, auch bei einer fehlenden oder fehlerhaften Optimierung.
Synchronisation läuft unabhängig davon im Hintergrund, ca. einmal pro Minute,
nur bei nicht gehaltener Sitzung. Die Tabelle enthält bis zu 16 dynamische
Ausnahmen. Nur tatsächliche Änderungen werden gespeichert; eine fehlgeschlagene
Speicherung wird beim nächsten Abgleich erneut versucht. Keine BLE-Fahrbefehle
werden erneut gesendet, und die Verbindung wird nicht getrennt.

Die Option „Standardverhalten“ entfernt die dynamische Ausnahme, nicht statische
YAML-Ausnahmen. Frühere statische Firmware ohne API-Aktion lässt sich nicht von
normaler ESPHome-Firmware unterscheiden. „MTU überspringen (Unterstützung
erwartet)“ meldet fehlende Unterstützung deutlicher, hält Fahrbefehle aber nicht auf.
Bei Proxywechseln werden nach bestätigter neuer Ausnahme alte dynamische
Einträge für diesen Lift auf erreichbaren anderen v1-Proxys entfernt. Ein offline
befindlicher Proxy kann erst bei Wiedererreichbarkeit bereinigt werden. Beim
Löschen der Integration wird eine Best-effort-Bereinigung erreichbarer Proxys
versucht; offline verbliebene Einträge sind manuell zu entfernen.

## Manuelle Diagnose/Bereinigung

Die ESPHome-API-Aktion
`esphome.<knotenname>_linak_mtu_v1` akzeptiert drei Strings:

- `operation`: `query`, `enable` oder `disable`
- `address`: exakte Peer-MAC (mit Doppelpunkten)
- `adapter`: bei `query` leer; bei Änderungen die aus `query` bestätigte
  Bluetooth-MAC des Proxys.

Sie liefert Version, Adapter, Adresse, Status der statischen/dynamischen
Ausnahme, Persistenz, Belegung und ggf. Fehler. Eine falsche Adapter-MAC wird
ohne Änderung abgewiesen. Die Tabelle wird neustartsicher im ESP32-NVS gespeichert.
Statische Ausnahmen können nur durch einen neuen Firmware-Build geändert werden.
Der unveränderte frühere Branch `esphome-mtu-2026.12.2` bleibt verfügbar.

## Rückkehr zur Standardfirmware

Dynamische Ausnahmen zuerst in Home Assistant deaktivieren, falls gewünscht;
den oben hinzugefügten Paketeintrag entfernen und die Standard-ESPHome-Firmware
erneut installieren. Kein dauerhafter Stromreset am Lift. Ein alter NVS-Eintrag
wird von Standardfirmware ignoriert; bei erneuter Installation desselben
Firmwarepakets werden noch gespeicherte dynamische Einträge wieder geladen.

Die MTU-Ausnahme ist experimentell: Funkprobleme können auch unabhängig vom MTU
auftreten. Beim Praxistest freien Fahrweg und unabhängige lokale Stoppmöglichkeit
sicherstellen. Bluetooth ist kein Not-Aus.

## Implementierung

Die mitgelieferte Original-Lizenz gilt für die ESPHome-Quelldateien und ihre
Änderungen. Statisch konfigurierte Adressen bleiben optional unterstützt.
`mtu_table.h` implementiert exakte MAC-Vergleiche, `mtu_dynamic.h` persistente
v1-API, `linak-mtu.yaml` die Einbindung der API. Der CONNECT_EVT nutzt weiterhin
den bestehenden OPEN_EVT-Rückfall mit ATT-MTU 23; GATT-Suche, Authentifizierung
und normale Verbindungsfreigabe bleiben erhalten.
