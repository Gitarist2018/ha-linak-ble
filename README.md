# LINAK BLE Verbindungstest

Lokaler, manueller Verbindungstest für BLE2LIN mit Home Assistant und einem Bluetooth-Adapter oder ESPHome-Proxy. Experimentell. Keine Fahrbefehle, keine Schreibzugriffe auf GATT-Merkmale und kein automatisches Pairing. Die Integration steuert keinen Lift. Während des Tests kann die Verbindung des Empfängers kurz belegt sein. Nur bei stillstehendem Lift testen.

## Installation

In HACS unter „Benutzerdefinierte Repositories“ die GitHub-URL dieses Projekts mit Typ „Integration“ hinzufügen. „LINAK BLE Verbindungstest“ herunterladen und Home Assistant neu starten. Alternativ den Ordner custom_components/linak_test nach /config/custom_components/linak_test kopieren und neu starten.

## Test

1. In Home Assistant unter Einstellungen → Geräte & Dienste → Integration hinzufügen nach „LINAK Verbindungstest“ suchen.
2. Empfänger und Adapter anhand von Name und Adresse auswählen. Fehlt der Empfänger, aktives Scanning prüfen und die Einrichtung erneut öffnen. Die Auswahl verwendet die von Home Assistant erkannten Bluetooth-Geräte.
3. Unter Entwicklerwerkzeuge → Zustände die Entität „LINAK Verbindung testen“ suchen und im Entitätsdialog drücken. Alternativ unter Entwicklerwerkzeuge → Aktionen die Aktion button.press mit dieser Entität ausführen.
4. Die Home-Assistant-Benachrichtigungen öffnen. Nach etwa 45 Sekunden sollte das Ergebnis vorliegen. Der Test startet nur auf Tastendruck. Er wartet bis zu 10 Sekunden auf einen Eintrag des gewählten Adapters und versucht dann einmal, die Verbindung aufzubauen. Anschließend fordert er die Trennung an.

Die Meldung enthält den zuletzt bekannten RSSI und die vom Bluetooth-Client gemeldeten GATT-Dienste und Eigenschaften oder einen Fehler. Ein Cache kann beteiligt sein. Ein Timeout allein beweist keine Inkompatibilität. Vor dem öffentlichen Teilen von Meldungen Geräteadressen entfernen.

Zum Wechsel des Adapters den Integrationseintrag entfernen und neu anlegen. Zum Deinstallieren anschließend die Integration in HACS entfernen oder den manuell kopierten Ordner löschen und Home Assistant neu starten.
