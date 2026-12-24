# LINAK BLE Verbindungstest

Version 1.1.1 für Home Assistant. Prüft den Bluetooth-Zugang zu einem BLE2LIN über einen ausgewählten Adapter oder ESPHome-Proxy. Experimentelle Diagnose ohne Fahrbefehle, aktive Kopplungsanforderung, GATT-Schreibzugriff oder Abonnement von Messwerten. Während des Versuchs kann eine Bluetooth-Verbindung belegt sein.

## Installation und Update

In HACS unter „Benutzerdefinierte Repositories“ die URL https://github.com/Gitarist2018/ha-linak-ble als Integration hinzufügen. „LINAK BLE Verbindungstest“ herunterladen und Home Assistant neu starten. Für Updates aus dem Hauptzweig bei Bedarf in HACS erneut herunterladen und main wählen. Alternativ den Ordner custom_components/linak_test nach /config/custom_components/linak_test kopieren und neu starten.

Bei einem Update von 1.0.0 bleiben Empfänger, Adapter und die manuelle Testtaste erhalten. Für eine neue Einrichtung unter Einstellungen → Geräte & Dienste → Integration hinzufügen nach „LINAK Verbindungstest“ suchen. Empfänger und Adapter anhand von Name und Adresse wählen. Fehlt der Empfänger, aktives Scanning prüfen und die Einrichtung erneut öffnen.

## Automatischer Versuch

1. Etwaige parallele Verbindungsversuche anderer Integrationen oder Apps beenden. Den ESPHome-Proxy online lassen. Der separate ESPHome-Funktest ist nicht erforderlich.
2. Unter Einstellungen → Geräte & Dienste → Entitäten nach „LINAK“ suchen. „LINAK auf Service warten“ einmal drücken. Alternativ unter Entwicklerwerkzeuge → Aktionen die Aktion button.press mit dieser Entität ausführen.
3. In den Home-Assistant-Benachrichtigungen den Wartezustand prüfen. Das normale Kopplungsfenster des eigenen Geräts nach Herstelleranleitung aktivieren. Den Lift während des Verbindungsversuchs möglichst in Ruhe lassen. Keine Tastenfolgen oder gegenläufigen Fahrbefehle erforderlich.
4. Sobald ein neues Paket des gewählten Adapters die Service-UUID `99fa0001-338a-1024-8a49-009c0215f78a` enthält, startet genau ein Verbindungsversuch der Integration. Der Bluetooth-Stack kann intern erneut ansetzen. Die aktualisierte Benachrichtigung enthält das Ergebnis. Nach spätestens fünf Minuten ohne Treffer endet die Beobachtung. Für den Verbindungsversuch und die Trennung kommen bis zu 31 Sekunden hinzu.
5. „LINAK Test abbrechen“ beendet den laufenden Test und fordert bei einem laufenden Verbindungsversuch die Trennung an. Diese Taste stoppt keinen Motor. „LINAK Verbindung testen“ bleibt für einen sofortigen Versuch verfügbar. Während ein Test läuft, werden weitere Startbefehle ignoriert.

## Auswertung

Ab 1.1.1 abonniert die Integration während der Wartezeit neue Bluetooth-Meldungen der ausgewählten Empfängeradresse. Nur der gewählte Adapter zählt. Sobald „Empfang bereit“ erscheint, kann das Gerät eingeschaltet werden. Mit Rohdaten lösen nur neue Pakete mit der passenden 128-Bit-Servicekennung aus, auch wenn Home Assistant die Kennung schon gespeichert hat. Das Ergebnis nennt den Auslöser. Nach einem Timeout werden die Zahl der eingegangenen Meldungen und die Zahl der Rohdatenpakete ausgegeben.

Liefert ein Adapter keine Rohdaten, muss die zusammengeführte Serviceanzeige von fehlend auf sichtbar wechseln. Bei älteren Home-Assistant-Versionen ohne Einzelpaket-API wird wie zuvor alle 250 ms die Anzeige geprüft. In beiden Fällen kann eine zwischengespeicherte Kennung die Erkennung verzögern. Das manuelle Testen bleibt möglich.

Ein Treffer belegt die Ankündigung eines Dienstes. Ob sich das Gerät verbinden oder steuern lässt, ist eine eigene Frage. Bei Erfolg enthält die Benachrichtigung die vom Bluetooth-Client gemeldeten GATT-Dienste, Merkmale und Zugriffsarten. Ein Cache kann beteiligt sein. Die Integration liest keine Positionswerte aus. Bei Fehlern werden Fehlertyp, verfügbare Meldung und Dauer angezeigt. Vor öffentlicher Weitergabe Geräteadressen entfernen.

Das Ergebnis bleibt als Home-Assistant-Benachrichtigung bis zum Verwerfen oder nächsten Test erhalten. Zum Wechsel des Adapters den Integrationseintrag entfernen und neu anlegen. Zum Deinstallieren anschließend in HACS entfernen oder den manuell kopierten Ordner löschen und Home Assistant neu starten.

## Entwicklung

`python -m unittest discover -s tests -v` führt die isolierten Tests mit simulierten Bluetooth-Daten aus. Ein Test mit echter Hardware und laufendem Home Assistant steht für Version 1.1.1 aus.
