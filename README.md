# LINAK BLE Verbindungstest

Version 1.2.1 für Home Assistant. Prüft den Bluetooth-Zugang zu einem BLE2LIN über einen ausgewählten Adapter oder ESPHome-Proxy. Experimentelle Diagnose ohne Fahrbefehle, GATT-Schreibzugriff oder Abonnement von Messwerten. Während des Versuchs kann eine Bluetooth-Verbindung belegt sein.

## Installation und Update

In HACS unter „Benutzerdefinierte Repositories“ die URL https://github.com/Gitarist2018/ha-linak-ble als Integration hinzufügen. „LINAK BLE Verbindungstest“ herunterladen und Home Assistant neu starten. Für Updates aus dem Hauptzweig bei Bedarf in HACS erneut herunterladen und main wählen. Alternativ den Ordner custom_components/linak_test nach /config/custom_components/linak_test kopieren und neu starten.

Bei einem Update von 1.x bleiben Empfänger, Adapter und die manuelle Testtaste erhalten. Für eine neue Einrichtung unter Einstellungen → Geräte & Dienste → Integration hinzufügen nach „LINAK Verbindungstest“ suchen. Empfänger und Adapter anhand von Name und Adresse wählen. Fehlt der Empfänger, aktives Scanning prüfen und die Einrichtung erneut öffnen.

## Position im Normalbetrieb lesen (1.2.1)

Nach der ersten Kopplung den Lift im Stillstand lassen und „LINAK Position authentifiziert lesen“ drücken. Bei aktiver IKEA-Integration diese vorher deaktivieren. Die Taste wartet bis zu 45 Sekunden auf ein frisches Rohdatenpaket vom ausgewählten Gerät und Proxy, auch ohne angekündigte Service-UUID. Sie verbindet einmal, prüft den LINAK-Dienst, ruft `pair()` für die aktuelle Verbindung auf und liest nach Bestätigung das Merkmal 99fa0021. Danach wird die Verbindung getrennt. Es folgt kein zweiter Versuch.

Bei ESPHome mit Bluedroid fordert dieser Aufruf Verschlüsselung an. Der Bluetooth-Stack kann dazu vorhandene Schlüssel nutzen oder eine Kopplung anstoßen. Die Integration löscht keine Schlüssel. Das Ergebnis in den Benachrichtigungen getrennt für jede bekannte Endlage notieren. Es werden keine Endlagen geraten oder Fahrbefehle gesendet.

## Koppeln und Wiederverbindung prüfen (ab 1.2.0)

Die Tasten „LINAK koppeln und prüfen“ und „LINAK Position authentifiziert lesen“ fordern ausdrücklich Pairing an. Dabei können Kopplungsdaten auf dem Adapter und dem Empfänger gespeichert werden. Ob weitere Fernbedienungen gleichzeitig unterstützt werden, hängt vom Empfänger ab. Die Integration löscht keine Kopplungen. Nur mit dem eigenen Empfänger und dem dafür vorgesehenen Adapter verwenden. Für diesen Test sind die Einzelpaket-API von Home Assistant und ein Proxy mit Rohdaten und Pairing-Unterstützung erforderlich.

1. Andere Verbindungsversuche pausieren, insbesondere IKEA IDÅSEN. Den Proxy eingeschaltet lassen. Den Lift während des Versuchs in Ruhe lassen.
2. Unter Einstellungen → Geräte & Dienste → Entitäten nach „LINAK koppeln und prüfen“ suchen und einmal drücken. Auf „Empfang bereit“ in den Benachrichtigungen warten. Erst dann das normale Kopplungsfenster laut Hersteller aktivieren. Wenn das System zuvor ausgeschaltet wurde, erst jetzt einschalten.
3. Der Test wartet höchstens fünf Minuten auf die Servicekennung in einem neuen Rohdatenpaket vom gewählten Adapter. Nach Verbindung und Dienstprüfung fordert er einmal Pairing an und liest das Merkmal 99fa0021. Anschließend wird die Trennung angefordert. Keine Fahr- oder Aufweckbefehle.
4. Bei bestätigtem Pairing und erfolgreicher Trennung wartet die Integration 210 Sekunden, dann bis zu 45 Sekunden auf ein frisches Rohdatenpaket. Sie verbindet sich einmal über denselben Adapter ohne neuen Pairing-Aufruf und liest das Merkmal erneut. Währenddessen weder neu starten noch die Fernbedienung betätigen. Der Abschlussbericht ersetzt die Fortschrittsmeldung.
5. „LINAK Test abbrechen“ beendet die Prüfung. Eine bereits gespeicherte Kopplung bleibt erhalten. Bei einem Abbruch während der Kopplung kann deren Status unklar bleiben.

Die Ausgabe unterscheidet Kopplung, Lesen und Wiederverbindung. Der Wert von 99fa0021 wird als Hexfolge und bei vier Bytes zusätzlich als erste zwei Bytes in Little-Endian-Reihenfolge angezeigt. Die Zuordnung zu den Endlagen eines TV-Lifts ist offen. Ein einzelnes Paket ohne Servicekennung belegt kein geschlossenes Kopplungsfenster. Eine erfolgreiche Wiederverbindung belegt keine Speicherung über einen Neustart hinweg.

## Automatischer Versuch ohne Pairing-Anforderung

1. Etwaige parallele Verbindungsversuche anderer Integrationen oder Apps beenden. Den ESPHome-Proxy online lassen. Der separate ESPHome-Funktest ist nicht erforderlich.
2. Unter Einstellungen → Geräte & Dienste → Entitäten nach „LINAK“ suchen. „LINAK auf Service warten“ einmal drücken. Alternativ unter Entwicklerwerkzeuge → Aktionen die Aktion button.press mit dieser Entität ausführen.
3. In den Home-Assistant-Benachrichtigungen den Wartezustand prüfen. Das normale Kopplungsfenster des eigenen Geräts nach Herstelleranleitung aktivieren. Den Lift während des Verbindungsversuchs möglichst in Ruhe lassen. Keine Tastenfolgen oder gegenläufigen Fahrbefehle erforderlich.
4. Sobald ein neues Paket des gewählten Adapters die Service-UUID `99fa0001-338a-1024-8a49-009c0215f78a` enthält, startet genau ein Verbindungsversuch der Integration. Der Bluetooth-Stack kann intern erneut ansetzen. Die aktualisierte Benachrichtigung enthält das Ergebnis. Nach spätestens fünf Minuten ohne Treffer endet die Beobachtung. Für den Verbindungsversuch und die Trennung kommen bis zu 31 Sekunden hinzu.
5. „LINAK Test abbrechen“ beendet den laufenden Test und fordert bei einem laufenden Verbindungsversuch die Trennung an. Diese Taste stoppt keinen Motor. „LINAK Verbindung testen“ bleibt für einen sofortigen Versuch verfügbar. Während ein Test läuft, werden weitere Startbefehle ignoriert.

## Auswertung

Ab 1.1.1 abonniert die Integration während der Wartezeit neue Bluetooth-Meldungen der ausgewählten Empfängeradresse. Nur der gewählte Adapter zählt. Sobald „Empfang bereit“ erscheint, kann das Gerät eingeschaltet werden. Mit Rohdaten lösen nur neue Pakete mit der passenden 128-Bit-Servicekennung aus, auch wenn Home Assistant die Kennung schon gespeichert hat. Das Ergebnis nennt den Auslöser. Nach einem Timeout werden die Zahl der eingegangenen Meldungen und die Zahl der Rohdatenpakete ausgegeben.

Liefert ein Adapter keine Rohdaten, muss die zusammengeführte Serviceanzeige von fehlend auf sichtbar wechseln. Bei älteren Home-Assistant-Versionen ohne Einzelpaket-API wird wie zuvor alle 250 ms die Anzeige geprüft. In beiden Fällen kann eine zwischengespeicherte Kennung die Erkennung verzögern. Das manuelle Testen bleibt möglich.

Ein Treffer belegt die Ankündigung eines Dienstes. Ob sich das Gerät verbinden oder steuern lässt, ist eine eigene Frage. Bei Erfolg enthält die Benachrichtigung die vom Bluetooth-Client gemeldeten GATT-Dienste, Merkmale und Zugriffsarten. Ein Cache kann beteiligt sein. Die beiden bisherigen Verbindungstests lesen keine Positionswerte aus. Bei Fehlern werden Fehlertyp, verfügbare Meldung und Dauer angezeigt. Vor öffentlicher Weitergabe Geräteadressen entfernen.

Das Ergebnis bleibt als Home-Assistant-Benachrichtigung bis zum Verwerfen oder nächsten Test erhalten. Zum Wechsel des Adapters den Integrationseintrag entfernen und neu anlegen. Zum Deinstallieren anschließend in HACS entfernen oder den manuell kopierten Ordner löschen und Home Assistant neu starten.

## Entwicklung

`python -m unittest discover -s tests -v` führt die isolierten Tests mit simulierten Bluetooth-Daten aus. Ein Test mit echter Hardware und laufendem Home Assistant steht für Version 1.2.1 aus.
