# ESPHome 2026.12.2: experimentelle MTU-Ausnahmen

Dieser externe Komponenten-Override basiert auf dem unveränderten ESPHome-Release 2026.12.2
(Commit 95e8e79b832f97cf3843e61dffa91364f1a465a0), https://github.com/esphome/esphome/tree/2026.12.2/esphome/components/bluetooth_connection.
Die mitgelieferte Original-Lizenz gilt für die entsprechenden ESPHome-Quelldateien und deren Änderungen.

**Nur für ESPHome 2026.12.2 (ESP32 / Bluedroid).** Vor einem ESPHome-Upgrade den Override entfernen.
Die Home-Assistant-Integration ist davon unabhängig; keine Änderung ihrer Fahrbefehle ist nötig.

Dies zum bestehenden Gerätekonfigurations-YAML hinzufügen (vorhandene `external_components:`
Liste erweitern, nicht doppelt anlegen):

```yaml
external_components:
  - source:
      type: git
      url: https://github.com/Gitarist2018/ha-linak-ble
      ref: esphome-mtu-2026.12.2
      path: firmware/components
    components: [bluetooth_connection]
    refresh: 5min

bluetooth_connection:
  skip_mtu_exchange:
    - "CD:A5:11:22:DD:5B"
```

Die Liste kann erweitert oder geleert werden. Änderungen benötigen einen erneuten ESPHome-Build
und ein OTA-Update. Nur exakt gelistete Peer-MACs werden betroffen; andere Geräte verwenden die
ursprüngliche Aushandlung. Leere Liste: keine Ausnahme. Das Überspringen ist kein Verbindungs-
oder Authentifizierungsbypass. Der vorhandene OPEN_EVT-Rückfall meldet MTU 23; GATT-Suche,
Authentifizierung und die normale Verbindungsfreigabe bleiben erhalten.

Im Protokoll einer neuen gelisteten Verbindung erscheint `MTU exchange skipped for configured peer (mtu=23)`.
Anschließend muss bei erfolgreicher GATT-Suche `Discovery finished, sending connected (mtu=23)` erscheinen.
Bei ungelisteten Geräten erscheint die neue Meldung nicht. Bei ausbleibender Verbesserung oder Fehlern:
beide hinzugefügten Konfigurationsblöcke bzw. nur deren neue Einträge entfernen und die Originalfirmware
erneut installieren. Keine Sicherungsunterbrechung des LINAK erforderlich.

Die Ausnahme ist ein Experiment. Ein MTU-Fehler kann auch Folge einer schlechten Funkverbindung sein.
Zuerst nur validieren/kompilieren und bei Fehlern nicht flashen; den freien Fahrweg und eine unabhängige
lokale Stoppmöglichkeit beim Praxistest sicherstellen. Bluetooth ist kein Not-Aus.

## Änderungen gegenüber dem Upstream

- `__init__.py`: versionsgebundene YAML-Liste und Codegen-Definition.
- `bluetooth_connection_bluedroid.cpp`: nur der explizite Skip im CONNECT_EVT, mit existierendem
  MTU-23-Fallback.
- `mtu_exceptions.h`: exakter Vergleich der Peer-MAC.
- Andere mitgelieferte Dateien der Komponente sind vom Upstream-Release übernommen.
