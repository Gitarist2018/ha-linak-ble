# LINAK BLE Fernbedienung · 2.0.5

Home-Assistant-Integration für einen BLE2LIN am TV-Lift. Für kompatible Steuerungen mit zwei Richtungstasten wird die direkte Tastensteuerung empfohlen. Ein Update startet keine Fahrt. Standardmäßig ist weiterhin die reine Positionsabfrage eingestellt. Die bisherigen Diagnosetasten bleiben verfügbar.

[English introduction](README.en.md) · [Migration von Version 1.x](docs/migration-2.0.md) · [Optionale Proxy-Firmware](firmware/README.md)

## Überblick

- Zwei Richtungstasten wie bei der Originalfernbedienung (Öffnen, Schließen und erneuter Tastendruck zum Stoppen bei kompatibler Steuerung).
- Bestätigte Endlagen und neustartsicher gespeicherte letzte Ruheposition.
- Geräteauslöser für vollständig beobachtete Öffnungs- und Schließfahrten.
- ESPHome-Bluetooth-Proxys, optional mit dynamischer MTU-Ausnahme.
- Diagnosefunktionen und profilabhängige Einstellungen.

Unabhängige Community-Integration; keine offizielle Modline- oder LINAK-Software. Die Kompatibilität ist am jeweiligen Lift zu prüfen. Bluetooth ist kein Not-Aus.

**Wichtig für Bestandsinstallationen:** Version 2.0 verwendet die Domain `linak_ble_remote` statt `linak_test`. Vor dem Neustart nach einem Update die [Migrationsanleitung](docs/migration-2.0.md) beachten. Die Firmware-URL bleibt unverändert.

## Änderungen in 2.0.5

- Bei einem erneuten Tastendruck in der aktuell gemessenen Bewegungsrichtung bleibt die letzte frische Prozentanzeige bis zur nächsten Positionsmessung sichtbar, sofern die bestehende Bluetooth-Sitzung weiterverwendet wird. `position_pending: true` kennzeichnet diesen vorübergehenden Anzeigewert; der originale Messzeitpunkt bleibt erhalten. Der Stopp wird nicht vorweggenommen.
- Bei fehlender frischer Messung, Richtungswechsel, Lese-/Schreibfehler oder Sitzungsende wird die Anzeige wie zuvor ungültig. Keine zusätzlichen Abfragen oder Fahrimpulse; Vollfahrtereignisse und persistente Ruheposition bleiben unverändert.

## Änderungen in 2.0.4

- Während Öffnungs- und Schließfahrten wird aus jedem gültigen gemessenen Rohwert auch die aktuelle Cover-Position in Prozent berechnet. Bewegungswerte liegen zwischen 1 und 99 %; 0 und 100 % bleiben bestätigten Ruhe-Endlagen vorbehalten. Ungültige oder fehlende Messwerte liefern weiterhin keine aktuelle Prozentposition.
- Keine zusätzlichen Bluetooth-Abfragen. Motorsteuerung, Fahrtauslöser, persistente Ruheposition und Neustart-Wiederherstellung bleiben unverändert.

## Änderungen in 2.0.3

- Das Cover zeigt nach einem Neustart die gespeicherte Ruheposition mit `position_restored: true`, auch wenn die erste Bluetooth-Abfrage fehlschlägt. Ein neuer Messwert oder eine Positionsinvalidierung durch einen Fahrbefehl beendet diesen Rückfallzustand. `last_known_restored` und der Positionssensor unterscheiden weiterhin gespeicherte von bestätigten Messungen.
- Keine gespeicherte Position dient als Fahrtnachweis oder löst ein Vollfahrtereignis aus. Automationen mit zwingend bestätigter Endlage müssen weiterhin `sensor.<lift>_position` und dessen Attribut `current_confirmed` prüfen. Keine neue Firmware oder Migration erforderlich.

## Änderungen in 2.0.2

- Ein Timeout beim automatischen Positionslesen im Direktmodus bricht die Messreihe nicht mehr sofort ab. Auf der noch verbundenen Bluetooth-Sitzung sind bis zu zwei erneute Leseversuche mit jeweils 150 ms Pause möglich. Eine erfolgreiche Messung setzt den Fehlerzähler zurück; die normale Positionsüberwachung läuft weiter.
- Der Nachlauf wird nicht verlängert. Ein neuer Tastendruck hat Vorrang vor einer geplanten Wiederholung. Bei Verbindungsverlust, anderen Lesefehlern oder ausgeschöpften Wiederholungen wird die Messreihe beendet. Fahrimpulse werden niemals automatisch wiederholt.
- Die vollständige Fahrt kann nach einem kurzzeitigen Timeout weiterhin erkannt werden, sofern die vorhandenen Kriterien und die maximale Messlücke von 3,5 s eingehalten werden. Bei längerer Messlücke bleibt der Fahrtauslöser aus, auch wenn die Endposition anschließend gelesen wird.
- Im Befehlsprotokoll stehen die Leseversuche und die erfolgreiche Wiederaufnahme. Die Firmware, Automationen, Einstellungen und Entitäten bleiben unverändert.

## Änderungen in 2.0.1

- Direkte Tastensteuerung: Nach zwei stationären Messungen in der Zielendlage oder nach erkanntem Bewegungsverlauf und bestätigtem Zwischenhalt enden die automatischen Positionsabfragen. Die Bluetooth-Verbindung bleibt bis zum Ende des eingestellten Nachlaufs gehalten. Der nächste Richtungsimpuls setzt die Messungen wieder in Gang.
- Bei einer gehaltenen Verbindung und absichtlich beendeter Messreihe wird eine ältere, gegenüberliegende Endlagenmessung bei Bedarf vor dem nächsten Tastendruck einmal aktualisiert (maximal eine Sekunde, innerhalb der vorhandenen Startfrist). Ein Lesefehler liefert keinen Fahrtnachweis, der Richtungsimpuls wird nicht wiederholt. Die Erkennung vollständiger Fahrten erfordert unverändert einen frischen Ausgangswert, beobachtete Bewegung und zwei stationäre Zielmessungen.
- Das Befehlsprotokoll nennt den bestätigten Stillstand und Ergebnisse der vollständigen Fahrtenerkennung. Externe Bedienung nach dem Ende der Messreihe wird ohne zusätzliche regelmäßige Positionsabfrage nicht erfasst.
- Keine neue Firmware oder Migration erforderlich. Entitäten und Ereignisnamen bleiben gleich.

## Änderungen in 2.0.0

- Einheitliche technische Domain `linak_ble_remote`, Installationsordner und Ereignisname `linak_ble_remote_full_travel`.
- Einmalige Migration für 1.x-Installationen: Konfiguration, Entitäts- und Geräte-IDs sowie gespeicherte Position bleiben bei erfolgreicher Offline-Migration erhalten. Geräteauslöser und direkte Ereignisautomationen müssen auf die neue Domain bzw. den neuen Ereignisnamen umgestellt werden.
- Die Fahrbefehle, Positionsmessungen und ESPHome-Firmware sind unverändert. Kein automatischer Fahrimpuls bei Update oder Migration.

## Änderungen in 1.4.19

**Geräteauslöser für vollständige Fahrten – ohne zusätzliche Entitäten.** In Home Assistant
unter Automation → Auslöser → Gerät den LINAK-Lift auswählen:

- **Vollständige Öffnungsfahrt abgeschlossen** (von 0 % auf 100 %).
- **Vollständige Schließfahrt abgeschlossen** (von 100 % auf 0 %).

Die Fahrt muss über Home Assistant gestartet werden. Eine bestätigte Ausgangsendlage,
Bewegung in der angeforderten Richtung und zwei stationäre Messungen in der
gegenüberliegenden konfigurierten Endlage sind erforderlich. Ein weiterer Fahrbefehl
im Direktmodus, gemessener Zwischenstillstand, Rückbewegung, Positionsfehler oder
zu lange Messlücke verwirft die laufende Fahrt. Ein erneuter Start aus der
Zwischenposition löst nichts aus; auch nach einem Neustart wird keine Fahrt
aus einer gespeicherten Position abgeleitet. Die Auslöser arbeiten im Direktmodus
und bei der aktiv überwachten Fahrt, nicht in den reinen Diagnose-/Richtungstestmodi.

Im Direktmodus werden ausschließlich die vorhandenen Positionsabfragen verwendet.
Wurde die Endlage bei einer gehaltenen Verbindung nicht kürzlich gemessen, oder
endet der Bluetooth-Nachlauf vor beiden Endmessungen, bleibt der Auslöser aus.
Sehr kurze Unterbrechungen durch die physische Fernbedienung zwischen Bluetooth-
Messungen sind nicht sicher erkennbar. Die Geräteauslöser sind keine
Sicherheitsfunktion. Die Fahrbefehle, Leseintervalle, Entitäts-IDs und Firmware bleiben
unverändert.

## Änderungen in 1.4.18

- Der Anzeigename lautet **LINAK BLE Fernbedienung**.
- Alle Zahlenoptionen sind direkt beschreibbare Eingabefelder mit sichtbarem Wert; bestehende Einstellungen, Wertebereiche und Entitäts-IDs bleiben erhalten.
- **Rohwerte kalibrieren:** Den Lift jeweils per Originalfernbedienung vollständig öffnen bzw. schließen, Stillstand abwarten und die Diagnosetaste „LINAK Position authentifiziert lesen“ drücken. Den gemessenen Rohwert bei Bewegungswert 0 im passenden Endlagenfeld hinterlegen, nicht den Prozentwert. Die Toleranz dient nur der Erkennung von Endlagen, nicht der Programmierung des Motors.
- **Zusätzliche regelmäßige Positionsabfrage:** 0 (Standard) deaktiviert nur periodische Zusatzabfragen, nicht die einmalige Abfrage beim Laden und nicht die Positionsabfragen im direkten Bluetooth-Nachlauf. Bei 60–3600 s wird auch ohne Fahrbefehl periodisch gelesen (z. B. zur Erkennung einer Bedienung per Originalfernbedienung); bei belegter oder gehaltener Sitzung wird der Abfragetermin übersprungen.

## Änderungen in 1.4.17

Die beiden profilabhängigen Nachlaufzeiten werden als beschriftete Zahlenfelder mit Einheit Sekunden dargestellt. Der aktuelle Wert ist direkt sichtbar und kann in ganzen Sekunden eingegeben werden. Standardwerte, Wertebereiche, Positionssensor und Steuerungsverhalten bleiben unverändert.

## Änderungen in 1.4.16

- Der Anzeigename lautet jetzt **LINAK Fernbedienung**. Integrationsdomain, vorhandene Entitäts-IDs, gespeicherte Positionen und Automationen bleiben unverändert.
- Optionen in zwei Schritten: zuerst Betriebsart wählen, anschließend die passenden Einstellungen bearbeiten.
- Direkte Tastensteuerung: nur direkter Nachlauf. Richtungs- und Stoppprüfung: nur experimenteller Impuls-Stopp. Fahrt mit aktiver Positionsüberwachung: experimenteller Impuls-Stopp und Nachlauf für überwachte Fahrt. Nur Positionsabfrage: keine Fahr- oder Nachlaufoptionen. Allgemeine Einstellungen bleiben in allen Betriebsarten verfügbar.
- Inaktive Optionen bleiben gespeichert und werden beim Wechsel der Betriebsart wieder angeboten. Speichern während eines laufenden Befehls oder gehaltenen Bluetooth-Sitzung wird abgelehnt, damit der Reload diese nicht abbricht. Keine Änderung der Fahrbefehle oder Firmware.

## Änderungen in 1.4.15

Zwei getrennte Bluetooth-Nachlauf-Einstellungen:

- **Direkte Tastensteuerung (0–120 s, Standard 45 s):** Ab dem gesendeten Richtungsimpuls bleibt die Verbindung für weitere Tastendrücke und die automatische Positionsabfrage verfügbar. Jeder weitere gesendete Impuls startet die Zeit erneut. Bestehende Installationen behalten 45 s, auch wenn der bisherige Nachlauf auf 0 steht.
- **Überwachte Fahrt (Testmodus, 0–30 s, Standard 0):** Der bisherige Nachlauf nach bestätigtem Fahrtende oder Zwischenhalt bleibt separat erhalten.
- **Empfehlung:** Die längere Dauer einer vollständigen Öffnungs- oder Schließfahrt messen und etwa 10–15 s Reserve für abschließende Positionsmessungen und weitere Tastendrücke addieren (z. B. 30 s Fahrt + 15 s Reserve = 45 s). Eine längere Zeit macht weitere Tastendrücke schneller, belegt aber einen Proxy-Verbindungsslot länger und kann die Originalfernbedienung vorübergehend blockieren. Bei 0 wird sofort getrennt und die automatische Positionsabfrage nach dem Fahrimpuls entfällt. Bei zu kurzer Zeit kann die Endlage unbestätigt bleiben. Der Nachlauf ändert weder die Motorlaufzeit noch die Endlagen und ist kein Sicherheitsmechanismus.

## Änderungen in 1.4.14

Das Modline-Originalmotiv erscheint jetzt auf hellgrauem Hintergrund wie auf der gewünschten Vorlage. Ausschließlich das Markenbild wurde optisch angepasst.

## Änderungen in 1.4.13

Das integrierte Modline-Design-Logo wird in Home Assistant ab 2026.3 als lokales Markenbild angezeigt. Quelle: [Modline-Design](https://modline.de/wp-content/uploads/2019/04/modline-logo-tranparent.png). Das Originalmotiv wurde für die Darstellung auf hellen und dunklen Oberflächen in ein quadratisches Icon mit dunklem Hintergrund eingepasst. Alle Rechte am Logo verbleiben beim Rechteinhaber. Diese unabhängige Community-Integration ist kein offizielles Produkt von Modline-Design oder LINAK. Keine Änderungen an der Steuerung oder Firmware.

## Änderungen in 1.4.12

Die Benutzeroberfläche unterscheidet nun klar zwischen der empfohlenen Direktsteuerung und den Diagnose- und Testmodi:

- **Direkte Tastensteuerung (empfohlen)** – Richtungsimpulse wie bei der Zweitasten-Fernbedienung; Positionsabfrage im Nachgang.
- **Nur Positionsabfrage (Diagnose)** – keine Fahrbefehle.
- **Testmodus – Richtungs- und Stoppprüfung** – experimentelle Prüfung.
- **Testmodus – Fahrt mit aktiver Positionsüberwachung** – überwachte Testfahrt.

Nur Bezeichnungen und Hilfetexte ändern sich. Gespeicherte Betriebsarten, Entitäts-IDs, Standardwerte und Fahrlogik bleiben unverändert. Die optionale MTU-Optimierung und der experimentelle Impuls-Stopp in den Testmodi bleiben separat gekennzeichnet. Bluetooth ist kein Not-Aus.

## Änderungen in 1.4.11

**Optionale dynamische MTU-Optimierung:** Die Optionen (Zahnrad) enthalten den kopierbaren
YAML-Paketeintrag, Installationshinweise und eine Auswahl Automatisch/MTU überspringen/Standard.
Ein eigener Diagnosesensor zeigt den zuletzt bestätigten Zustand, Proxy-MAC, Firmware-Version,
Tabellenbelegung und Persistenz. Kein Eingriff in Fahrbefehle, Authentifizierung, Stopp, Position
oder Nachlauf. Standard-ESPHome-Proxys funktionieren wie bisher. Die ältere statische Firmware
bleibt nutzbar, meldet sich aber nicht über die neue API. Die Funktion ist experimentell.

Für ESPHome **2026.12.2**, ESP32/Bluedroid, ergänze im bestehenden YAML:

```yaml
packages:
  linak_mtu: github://Gitarist2018/ha-linak-ble/firmware/linak-mtu.yaml@esphome-mtu-dynamic-2026.12.2-v1
```

Vorhandenen packages-Block erweitern. Den bisherigen statischen MTU-Override zuerst entfernen.
Validieren und kompilieren, erst danach per OTA flashen. Firmware wird separat versioniert:
[Anleitung Firmware 1.0.0](https://github.com/Gitarist2018/ha-linak-ble/tree/esphome-mtu-dynamic-2026.12.2-v1/firmware).
Eine Bestätigung erfolgt erst auf Antwort des eindeutig identifizierten Bluetooth-Proxys.
Bei fehlender Unterstützung bleibt der normale Verbindungsaufbau möglich. Keine MAC in YAML,
kein LINAK-Stromreset nötig. Statische Ausnahmen werden nicht von der Integration gelöscht.
Updates der Firmware müssen getrennt vom Integrationsupdate getestet werden.

## Änderungen in 1.4.10

Der Name des Lifts ist bei der Einrichtung und später über die Optionen (Zahnrad) frei wählbar. Bei neuen Installationen ist „TV-Lift“ vorbelegt; bestehende Installationen behalten „Männertraum“. Cover und Positionssensor verwenden den gewählten Anzeigenamen. Neue Entitäts-IDs werden aus dem anfänglichen Namen gebildet (z. B. `cover.tv_lift` und `sensor.tv_lift_position`); spätere Namensänderungen lassen die Entitäts-IDs und damit bestehende Automationen unverändert. Bei einem Namenskonflikt gilt die tatsächlich in Home Assistant zugewiesene ID. Individuell in Home Assistant vergebene Entitätsnamen haben Vorrang. Alle Diagnosefunktionen, Fahrbefehle, Proxy-Einstellungen und der persistente Positionssensor bleiben erhalten. Keine Änderung der Bluetooth-Firmware.

## Änderungen in 1.4.9

Der Bluetooth-Proxy lässt sich in den Optionen (Zahnrad) wechseln. Die Auswahl zeigt verbindungsfähige Adapter, die den vorhandenen LINAK empfangen, samt zuletzt gemessenem RSSI. Der bisherige Adapter bleibt auch bei fehlendem Empfang auswählbar. Bei einem Proxywechsel während einer laufenden Aktion oder gehaltenen Verbindung wird die Änderung abgelehnt; erst nach Stillstand und Trennung wechseln. Nach dem Speichern wird der Eintrag neu geladen und die Position wie bisher einmalig gelesen. Empfängeradresse, Eintrags-ID, Entitäten, Kalibrierung und gespeicherte Ruheposition bleiben erhalten. Diagnose und Fahrbefehle nutzen denselben gewählten Proxy. Ein neuer Adapter kann eine erneute Bluetooth-Kopplung benötigen. Keine automatische Umschaltung und kein Fahrimpuls beim Wechsel.

## Änderungen in 1.4.8

Die versuchsweise Cache-Anforderung aus 1.4.7 wird zurückgenommen. Alle Verbindungsversuche erfolgen wieder ohne GATT-Service-Cache wie in 1.4.6. Im Direktmodus enthält das Befehlsprotokoll jetzt zusätzlich den Verbindungsversuch mit zuletzt bekanntem RSSI (falls verfügbar), die Dauer des GATT-Verbindungsaufbaus sowie die Dauer der Authentifizierung oder die jeweilige Fehlerphase. Fahrbefehle, Zeitgrenzen, Abfragen und Nachlauf bleiben unverändert. Kein Firmware-Update erforderlich.

## Änderungen in 1.4.7

Beim ersten Verbindungsversuch für einen Richtungsimpuls im Direktmodus darf der Bluetooth-Client vorhandene GATT-Dienstinformationen aus dem Cache nutzen. Falls kein verwendbarer Cache zur Verfügung steht, ermittelt der Client die Dienste regulär. Bei einem wiederholbaren Verbindungsfehler verwendet der bereits vorgesehene weitere Verbindungsversuch den Cache nicht. Dienstprüfung, Authentifizierung und vorbereitende Positionsabfrage bleiben obligatorisch. Diagnosen und andere Betriebsarten bleiben unverändert ohne Cache-Anforderung. Startfrist, Nachlauf, Fahrimpulse und Positionssensor bleiben unverändert. Kein Eingriff in die ESPHome-Firmware oder MTU-Aushandlung; die Auswirkung auf die Verbindungsqualität muss praktisch ermittelt werden. In den ESPHome-Logs kann bei genutztem Cache `Connecting v3 with cache` erscheinen.

## Änderungen in 1.4.6

Nach einem neuen Bluetooth-Verbindungsaufbau und der Authentifizierung liest die direkte Tastensteuerung einmal den Positionswert, um den GATT-Zugriff zu bestätigen. Erst nach erfolgreichem Lesen wird der Richtungsimpuls gesendet, sofern die achtsekündige Startfrist noch nicht abgelaufen ist. Der Inhalt der Antwort bestimmt weder Richtung noch Start oder Stopp. Bei einer fehlerhaften Abfrage wird kein Impuls gesendet. Eine bereits gehaltene Verbindung benötigt keine zusätzliche Abfrage. Die Positionsüberwachung nach dem Impuls bleibt unverändert und erfolgt weiterhin seriell, ohne gleichzeitigen Lese- und Schreibzugriff. Die zwölfsekündige Vorbereitungsfrist, die 45 Sekunden Nachlauf und der persistente Positionssensor bleiben erhalten. Keine automatische Wiederholung eines Impulses.

## Änderungen in 1.4.5

Die direkte Tastensteuerung erhält acht statt vier Sekunden Startfrist. Damit kann ein langsamerer erstmaliger Verbindungsaufbau den gewünschten Impuls noch ausführen. Sobald die Verbindung bereit ist, wird sofort gesendet; es gibt keine zusätzliche Wartezeit. Nach Ablauf der acht Sekunden wird kein neuer Fahrimpuls gestartet, ein bis zur zwölfsekündigen Vorbereitungsfrist erfolgreicher Verbindungsaufbau bleibt nur für den nächsten bewussten Tastendruck erhalten. Bereits begonnene Schreibvorgänge werden nie wiederholt. Weitere Betriebsmodi, Verbindungshaltezeit und Positionssensor bleiben unverändert. Ein Tastendruck kann dadurch im ungünstigen Fall erst nach mehreren Sekunden eine Fahrt auslösen; bis zur Rückmeldung Fahrweg freihalten und nicht erneut drücken.

## Änderungen in 1.4.4

Der neue Positionssensor `sensor.maennertraum_position` stellt den zuletzt gemessenen stationären Zustand für Automationen bereit. Die Oberfläche zeigt die übersetzten Namen an, in YAML gelten die folgenden Zustände.

| Zustand | Anzeige |
|---|---|
| `open` | Geöffnet |
| `closed` | Geschlossen |
| `between` | Teilweise geöffnet |

Nur eine gültige Positionsmessung im Stillstand ändert den Sensorzustand. Ein Fahrbefehl oder Verbindungsfehler löscht die letzte bekannte Position nicht. Die Integration speichert den letzten gültigen Rohwert und Messzeitpunkt über den Home-Assistant-Speicher je Integrationseintrag. Änderungen werden im Hintergrund atomar gespeichert; bei regulärem Entladen wird der letzte frisch gemessene Wert nochmals gespeichert. Bei einem plötzlichen Stromausfall kann die allerletzte Messung verloren gehen.

- Nach dem Laden steht die gespeicherte Position bereits vor der einmaligen Bluetooth-Abfrage zur Verfügung. Ab 2.0.3 zeigt auch das Cover die gespeicherte Position mit `position_restored: true`, bis eine neue Messung oder Positionsinvalidierung durch einen Fahrbefehl erfolgt; ein fehlgeschlagener reiner Leseversuch beim Start erhält die Anzeige. Die Sensorattribute `restored` (aus dem Speicher wiederhergestellt), `current_confirmed` (letzte Ruheposition durch aktuellen Cover-Messwert bestätigt) und `measured_at` (Zeitpunkt der Messung) unterscheiden eine alte von einer neuen Messung. Ohne gespeicherten oder gültig gemessenen Wert bleibt der Sensor unbekannt.
- Für Automationen, die sicher eine vollständig geöffnete oder geschlossene Endlage voraussetzen, den Sensorzustand zusammen mit `current_confirmed: true` auswerten. Auch diese Angabe kann veralten, wenn außerhalb der Integration bedient wird und keine neue Messung erfolgt. Automationen können zusätzlich den Messzeitpunkt prüfen. Keine Motorsteuerung verwendet den gespeicherten Zustand.
- Die genaue Position in Prozent bleibt als bisheriges Cover-Attribut verfügbar. Es gibt keine zusätzlichen Verbindungsversuche durch den Positionssensor und keine Änderung der Fahrimpulse oder der direkten Tastensteuerung.

## Änderungen in 1.4.3

**Direkte Tastensteuerung (experimentell)** ist ein zusätzlicher, ausdrücklich auswählbarer Betriebsmodus. Die bisherigen Betriebsarten bleiben erhalten. Nur für Steuerungen verwenden, deren eigene Endlagen und Tastimpulsverhalten bekannt sind. Bei der Erprobung muss der Fahrweg frei sein und eine unabhängige lokale Stoppmöglichkeit zur Verfügung stehen.

- Jeder angenommene Aufruf von `cover.open_cover` bzw. `cover.close_cover` sendet einmal den entsprechenden bekannten Richtungsimpuls über die authentifizierte Verbindung. Auch ein weiteres Drücken derselben Richtung wird als eigener Impuls übertragen. Bis 1.4.5 liest die Integration vor dem Senden keine Position; ab 1.4.6 bestätigt sie bei neu aufgebauter Verbindung einmalig den GATT-Lesezugriff. Sie steuert weder Endlagen noch Stopp selbst. Die Wirkung des Impulses bestimmt der Lift. Das Verhalten an Endlagen und bei Richtungswechseln muss am echten TV-Lift geprüft werden.
- Nach dem Senden bleibt die Verbindung für 45 Sekunden offen. Der damalige Wert für den Bluetooth-Nachlauf in den Optionen galt in diesem Modus nicht; ab 1.4.15 gibt es eine eigene Einstellung. Ein weiterer erfolgreicher Tastendruck beginnt die 45 Sekunden erneut. Die Position wird nach dem Senden etwa alle 1,5 Sekunden ausgelesen, solange die Verbindung gehalten wird. Nach einem Lesefehler wird die aktuelle Position unbekannt; es wird kein neuer Fahrbefehl erzeugt. Eine noch verbundene Bluetooth-Verbindung darf für den nächsten ausdrücklichen Tastendruck genutzt werden.
- Ein Tastendruck braucht bei bestehender Verbindung höchstens eine gerade laufende Positionsabfrage abzuwarten. Es gibt keine Warteschlange für weitere Tastendrücke. Bei laufendem Verbindungsaufbau oder Schreiben wird ein weiterer Befehl als belegt abgelehnt. Die Startfrist (in 1.4.3/1.4.4 vier Sekunden, ab 1.4.5 acht Sekunden) gilt ab Eingang des Befehls. Bei später erfolgreichem Verbindungsaufbau (bis zu zwölf Sekunden) wird nur die Verbindung vorbereitet und der ursprüngliche Impuls verworfen. Ein bestätigter oder unbestätigter Schreibvorgang wird nie wiederholt. Ein fehlgeschlagener Schreibvorgang bedeutet nicht zwangsläufig, dass der Motor stehen blieb.
- Die reine Positionsabfrage beim Laden bleibt erhalten. Die manuelle Positionsdiagnose kann auch im direkten Modus die Verbindung für 45 Sekunden bereithalten. Es gibt keine automatische Verbindung nach Ablauf des Nachlaufs bei Abfrageintervall 0. Die Trennung kann bei einer laufenden Abfrage zusätzliche Zeit benötigen.
- Die separate Stopptaste und die Einstellung „Experimenteller Impuls-Stopp“ sind im direkten Modus ohne Funktion. Beide Richtungstasten bleiben in der Cover-Oberfläche bedienbar, da der Zustand zwischen den Messungen ungewiss ist. Ein erneuter Richtungsimpuls kann abhängig vom Steuerungszustand stoppen, weiterfahren oder eine Fahrt auslösen. Bluetooth ist kein Not-Aus.

## Änderungen in 1.4.2

Zweitastenbedienung mit `cover.open_cover` und `cover.close_cover`:

- Wird derselbe Richtungsbefehl während einer laufenden Fahrt über diese Integration nochmals empfangen, wird er als Stoppanforderung behandelt. Bei aktiviertem experimentellem Impuls-Stopp gelten dieselben Bewegungs-, Zeit- und Restwegprüfungen wie für die Stopptaste. Die Integration sendet keinen zweiten Startimpuls ohne diese Prüfung.
- Vor der Übertragung eines noch nicht ausgeführten Fahrbefehls kann derselbe Richtungsbefehl den Auftrag abbrechen. Weitere Tastendrücke während eines bereits angeforderten Stopps werden zusammengefasst. Ein entgegengesetzter Richtungsbefehl während der Fahrt bleibt gesperrt. Kein Auftrag wird vorgemerkt.
- Nach abgeschlossenem, bestätigtem Zwischenstopp und `ready: true` kann dieselbe Taste eine neue Fahrt starten. Die separate Stopptaste bleibt verfügbar.
- Für physische Taster je einen eindeutigen Dienstaufruf pro Tastendruck verwenden. Die Automation muss während einer laufenden Fahrt weitere Tastendrücke entgegennehmen können (z. B. `mode: parallel`). Keine automatische Wiederholung und keine parallele Aeotec- und Bluetooth-Ansteuerung. Die Standard-Cover-UI von Home Assistant kann die aktuelle Richtung während der Fahrt ausgrauen. Die Dienstaufrufe der beiden Taster sind davon unabhängig.
- Die Stopplogik und der Bluetooth-Nachlauf bleiben unverändert experimentell bzw. optional. Nicht als Not-Aus verwenden. Bei Stoppfehlern vor Ort prüfen und für unabhängige Stoppmöglichkeit sorgen.

## Änderungen in 1.4.1

Beim manuellen Stopp einer überwachten Fahrt kann die Integration einen unmittelbar vorher erfassten Positionswert aus derselben Bluetooth-Verbindung als erste Messung verwenden. Voraussetzung sind eine Bewegung in befohlener Richtung und ein ausreichend aktueller Messwert. Die zweite Messung muss auch dann nach dem Stoppbefehl erfolgen und die weitere Bewegung bestätigen. In diesem Fall darf sie bis zu 450 ms dauern. Die Gesamtfrist von 650 ms ab Stoppanforderung, die Prüfung der Bewegungsrichtung und die Restwegprüfung bleiben bestehen. Die Zeitreserve berücksichtigt die Antwortdauer weiterhin.

Der Protokolleintrag `checking_stop_recent` kennzeichnet die Verwendung eines Messwerts aus der laufenden Überwachung. Ist kein geeigneter Messwert vorhanden, gelten die bisherigen zwei neuen Messungen mit den bisherigen Zeitgrenzen. Keine automatische Wiederholung eines Richtungsimpulses. Der automatische Richtungstest und die regulären Fahrbefehle bleiben unverändert. Dieses Verfahren kann einen mechanischen Halt nicht garantieren.

## Änderungen in 1.4.0

- Beim Laden des Covers wird einmalig die Position authentifiziert gelesen, auch wenn das Abfrageintervall auf 0 steht. Die Positionsabfrage und Verbindungsversuche teilen sich eine Frist von zwölf Sekunden. Die Trennung kann zusätzlich Zeit benötigen. Es wird kein Fahrbefehl gesendet und die Verbindung wird danach freigegeben. Bei einem Fehler bleibt der Zustand unbekannt. Die manuelle Positionsdiagnose bleibt verfügbar. Ein erfolgreicher Start setzt voraus, dass der Proxy und der Empfänger erreichbar sind.
- Die Taste „LINAK Position authentifiziert lesen“ hält im Modus „Fahrt mit Positionsüberwachung“ bei einem gültigen Positionswert ohne Bewegung die Verbindung für den eingestellten Bluetooth-Nachlauf offen. Bei Nachlauf 0, im Lesemodus oder bei Fehlern wird die Verbindung freigegeben. Ein neuer ausdrücklicher Fahrbefehl kann die Verbindung wiederverwenden. Vor einer Fahrt wird die Position weiterhin geprüft. Der Diagnosebericht nennt die Nachlaufzeit. Ohne Folgebefehl wird die Verbindung nach Ablauf getrennt.
- Die Einstellungen, Startfrist und experimentelle Stoppfunktion bleiben unverändert. Kein automatischer Fahrimpuls beim Laden, bei der Diagnose oder beim Ablauf des Nachlaufs.

## Änderungen in 1.3.9

Öffnen, Schließen und die authentifizierte Positionsdiagnose nutzen denselben Verbindungsaufbau mit bis zu drei Versuchen. Nur der Verbindungsaufbau wird bei vorübergehenden Problemen wiederholt. Ein abweichender Gerätename, ein fehlender LINAK-Dienst oder eine ausdrücklich abgelehnte Kopplung brechen den Versuch ab. Beim separaten Stopp bleiben die bisherigen Grenzen erhalten.

- **Vier Sekunden für den Start.** Nach Ablauf wird der Richtungsbefehl verworfen. Ein bereits begonnener Bluetooth-Schreibvorgang oder die mechanische Reaktion kann länger dauern.
- **Bis zu zwölf Sekunden insgesamt für den Verbindungsaufbau** im Modus „Fahrt mit Positionsüberwachung“ bei Bluetooth-Nachlauf größer null. Bei verspäteter Verbindung liest die Integration nur die Position. Bei gültigem Messwert ohne Bewegung bleibt die Verbindung für die gewählte Nachlaufzeit bereit. Das gilt auch, wenn die Startfrist während der Positionsprüfung verstreicht. Der Service meldet dann den abgelaufenen Auftrag als Fehler. Erst ein neuer ausdrücklicher Befehl kann eine Fahrt auslösen. Keine automatische Wiederholung in Automationen einrichten. Bei Nachlauf 0 und im Richtungstest gilt weiterhin die kurze Startfrist auch für den Aufbau.
- **Letzter bekannter Stand.** Bei einem Messfehler bleibt der aktuelle Zustand unbekannt, außer beim noch nicht abgelösten Neustart-Rückfallwert (`position_restored: true`). Die Attribute `last_known_position` (Prozent), `last_known_raw`, `last_known_limit` und `last_known_at` zeigen die letzte gültige Ruheposition (ab 1.4.4 auch aus dem persistenten Speicher). Dieser Wert kann veraltet sein und wird nicht für Fahrentscheidungen verwendet.
- Bei unzuverlässigem Stopp in „Nur lesen“ bleiben. Die Impuls-Stoppfunktion ist unverändert experimentell.

## Änderungen in 1.3.8

**Bluetooth-Nachlauf nach Fahrt** ist optional. Der Standardwert 0 trennt wie bisher nach jeder Aktion. Bei 1 bis 30 Sekunden hält die Integration im Modus „Fahrt mit Positionsüberwachung“ die authentifizierte Verbindung nach bestätigtem Fahrtende oder Zwischenhalt für die eingestellte Zeit offen. Die Originalfernbedienung kann während der Fahrt und bis zum Abschluss der Trennung blockiert sein. Wer ausschließlich während des Befehls verbunden bleiben möchte, lässt den Nachlauf auf 0.

- Bei Abfrageintervall 0 gibt es keine periodischen Positionsabfragen. Ab 1.4.0 erfolgt beim Laden einmalig eine Positionsabfrage. Ein Nachlauf allein startet keine Verbindung. Während des Nachlaufs sendet die Integration weder Fahrbefehle noch regelmäßige Messanfragen. Eine neue Fahrt prüft den Stillstand erneut.
- Bei `phase: standby` und `session_held: true` ist die Verbindung für Folgebefehle vorgemerkt. Das ist keine Garantie für Funkkontakt. `session reused` zeigt die Wiederverwendung im Befehlsprotokoll. Bei Ablauf erscheint nach erfolgreicher Trennung `session released`. Bei einem erkannten Verbindungsabbruch kann der nächste explizite Befehl eine neue Verbindung aufbauen.
- Bei Fehlern, vor anderen Diagnosen als der manuellen Positionsabfrage und beim Entladen wird die Trennung angefordert. Keine automatische Wiederholung eines Fahrimpulses. Der Nachlauf verkürzt weder die erste Verbindung noch die Messzeiten während einer Fahrt. Die Einschränkungen beim manuellen Stopp bleiben bestehen.

## Änderungen in 1.3.7

Für den Start einer Fahrt im überwachten Modus gibt es ein gemeinsames Zeitfenster von vier Sekunden ab Eingang in der Integration. Es umfasst Verbindungsaufbau, eventuellen zweiten Versuch, Authentifizierung und beide Positionsmessungen. Nach Ablauf beginnt die Integration keinen neuen Fahrimpuls. Das Beenden laufender Bluetooth-Aufrufe und die Freigabe des Adapters können länger dauern. Eine bereits gestartete Übertragung oder die mechanische Reaktion kann sich verzögern. Keine automatische Wiederholung eines Fahrimpulses.

Bei einem Timeout vor dem Senden meldet die Integration den Abbruch im Protokoll. Bei langsamer Verbindung können daher mehr Startversuche ausfallen. Die Zeitgrenzen für den manuellen Stopp bleiben unverändert. Eine erfolgreiche Verbindung garantiert keinen zuverlässigen Stopp. Bei unzuverlässigem Stopp in „Nur lesen“ bleiben.

## Änderungen in 1.3.6

- Beim manuellen Stopp während einer überwachten Fahrt dürfen beide Positionsantworten jeweils bis zu 300 ms benötigen. Für die gesamte Entscheidung einschließlich Messpause gelten weiterhin 650 ms ab Eingang der Stoppanforderung. Die übrigen Bewegungsprüfungen und der automatische Richtungstest bleiben unverändert. Die Zeitgrenze garantiert keinen mechanischen Halt.
- Das Attribut `command_log` enthält die letzten 24 Ereignisse. Bei `pulse_skipped` steht der Grund direkt im Eintrag. Er bleibt dort auch nach einer weiteren Fahrt lesbar, bis neuere Ereignisse ihn verdrängen oder die Integration neu geladen wird. Die Attribute `last_stop_check` und `last_stop_reason` beziehen sich weiterhin auf die aktuelle oder letzte Fahrt.

## Änderungen in 1.3.5

- Beim manuellen Stopp einer überwachten Fahrt darf die zweite Positionsantwort bis zu 300 ms dauern. Die erste bleibt auf 200 ms und die gesamte Entscheidung auf 650 ms begrenzt. Bei einer zweiten Antwort über 200 ms wird die zusätzliche Verzögerung als weitere Zeitreserve für den Restweg berücksichtigt. Richtung, Bewegungswerte, Fortschritt und Abstand zur Endlage müssen weiterhin passen. Die Grenzen des automatischen Richtungstests bleiben unverändert.
- Ein separater Stopp ohne laufenden Fahrauftrag darf höchstens zwei Sekunden für Verbindungsaufbau und Authentifizierung benötigen. Nach Ablauf wird kein Befehl mehr gesendet. Das Freigeben der Verbindung kann zusätzliche Zeit kosten. Der separate Stopp verwendet weiterhin nur `ff00`, dessen Wirkung an diesem Lift unsicher ist. `idle` und `ready` beschreiben den Zustand der Integration und bestätigen keinen mechanischen Stillstand.
- Nach einem fehlgeschlagenen Stopp kann der Lift bis zur Endlage fahren. Erst nach überprüftem Stillstand mit „LINAK Position authentifiziert lesen“ den Zustand aktualisieren. Keine neue Fahrt zur Statusabfrage auslösen.

## Änderungen in 1.3.4

- Ein bestätigter Zwischenhalt erscheint in Home Assistant als teilweise geöffnet. **Der Zustand `open` umfasst damit auch Zwischenpositionen.** Für vollständig geöffnet in Automationen das Attribut `limit` auf `open` prüfen. `current_position` ist der aus den beiden Endlagen geschätzte Hubanteil. Zwischenwerte werden auf 1 bis 99 % begrenzt. Es gibt keine prozentuale Zielvorgabe.
- Das Attribut `ready` zeigt, ob die Integration frei für eine neue Fahrt ist. Es bestätigt weder Funkempfang noch mechanischen Stillstand. Während einer Fahrt kann Stopp auch bei `ready: false` angefordert werden. Vor dem Weiterfahren nach einem Zwischenhalt erst den Stillstand vor Ort und dann `ready: true` prüfen. Bei `disconnecting` wird die Verbindung noch freigegeben. Fahrbefehle während einer laufenden Aktion werden verworfen. Ab 1.4.2 wird ein zweiter Befehl in derselben laufenden Richtung als Stoppanforderung behandelt.
- `command_log` enthält die letzten zwölf Ereignisse mit UTC-Zeit. `connecting` umfasst Verbindungsaufbau und Authentifizierung, `checking_position` die Prüfung vor dem Start, `sending` den Startversuch und `monitoring` die Überwachung. `stop received` bedeutet Eingang in der Integration. `rejected: busy` bedeutet, dass ein Befehl während einer laufenden Aktion abgewiesen wurde. `standalone_stop` versucht nur den bisherigen separaten Stopp. Das Protokoll wird beim Neuladen zurückgesetzt.
- Ein manueller Stopp, der während der Positionsabfrage ankommt, wird vor der Prüfung auf fehlenden Fortschritt berücksichtigt. Ein erfolgreicher Stopp oder eine zuverlässige Weiterfahrt am echten Lift ist damit nicht garantiert. Die Zeitgrenzen für den Impuls bleiben unverändert.

## Änderungen in 1.3.3

Bei `pulse_skipped` nennt das Attribut `last_stop_reason` den Grund. Die Integration schreibt ihn auch als Warnung ins Home-Assistant-Protokoll. Die Attribute bleiben bei einem Lesefehler verfügbar und werden mit der nächsten Fahrt oder beim Neuladen zurückgesetzt. Frühere Versuche lassen sich damit nicht nachträglich auswerten.

```jinja
{{ state_attr('cover.maennertraum', 'last_stop_check') }}
{{ state_attr('cover.maennertraum', 'last_stop_reason') }}
```

Der automatische Richtungstest prüft bis zu 1,3 s ab der Stoppanforderung. Nur bei unveränderter Startendlage mit Bewegungswert null darf er erneut lesen, bis Bewegung erkennbar ist. Eine erste Antwort darf dabei bis zu 350 ms dauern. Bei manuellem Stopp bleiben die bisherigen Grenzen von 650 ms insgesamt und 200 ms je Antwort bestehen. Die zweite Antwort muss in beiden Fällen innerhalb von 200 ms vorliegen. Diese experimentellen Fristen begrenzen die Entscheidung, nicht die tatsächliche Fahrzeit. Ein vollständiger Hub bleibt möglich.

## Experimenteller Impuls-Stopp ab 1.3.2

Die Option „Experimenteller Impuls-Stopp“ ist standardmäßig aus. Endlagen, Betriebsart und Kopplung bleiben erhalten. Nur mit freiem Fahrweg, unter Aufsicht und mit unabhängiger lokaler Stoppmöglichkeit testen. Ein erneuter Richtungsimpuls kann eine Bewegung auslösen. Das Verhalten der Originaltasten ist für Bluetooth bislang unbestätigt.

- Im Richtungstest beginnt die Prüfung etwa 0,4 s nach der Bestätigung des Startbefehls. Bei überwachter Fahrt löst die Stopptaste die Prüfung aus. Die Verbindung muss noch zur selben Fahrt gehören. Für Fahrten per Fernbedienung oder Relais wird keine Richtung geraten.
- Zwei neue Messungen im Abstand von mindestens 90 ms müssen Bewegung in der befohlenen Richtung zeigen. Beide müssen zwischen den Endlagen liegen. Der Restweg muss über 15 % des Hubs und über dem geschätzten Weg für 1,5 s liegen. Das sind experimentelle Filter. Übertragung, mechanische Verzögerung und zwischenzeitliche Bedienung können das Ergebnis verändern.
- Nur wenn alle Prüfungen erfüllt sind, wird einmal der gleiche Richtungsimpuls gesendet. Andernfalls bleibt es beim bisherigen Stoppversuch mit `ff00`, der bei diesem Lift wirkungslos sein kann. Kein automatischer weiterer Richtungsimpuls bei Fehlern. Die Prüfungen garantieren keinen Halt.
- Das Cover-Attribut `last_stop_check` meldet `pulse_skipped` bei ausgelassenem Impuls, `pulse_unconfirmed` bei einem Versuch ohne bestätigten Zwischenhalt und `stationary_between` bei zwei gleichen Zwischenpositionen mit Bewegungswert null. Auch dann bleibt die Ursache des Stillstands offen. Beim nächsten Fahrvorgang wird das Attribut zurückgesetzt.

## Änderungen in 1.3.1

- Neue Voreinstellungen sind 40 für geöffnet und 2670 für geschlossen. Gespeicherte Einstellungen bleiben erhalten. Wer zuvor 1212 eingetragen hat, prüft die tatsächliche geschlossene Position in „Nur lesen“ und korrigiert den Wert in den Optionen. Dafür ist keine neue Kopplung nötig.
- Alle Verbindungen nutzen den von der Bluetooth-Integration bereitgestellten `bleak-retry-connector`. Nur der Verbindungsaufbau darf wiederholt werden. Pro Fahranforderung wird maximal ein Startimpuls gesendet.
- Beim Lesen bleiben auch Messwerte außerhalb der konfigurierten Endlagen sichtbar. Das Attribut `limit` zeigt dann `out_of_range`, der Zustand bleibt unbekannt und eine Fahrt aus dieser Position ist gesperrt. `raw_speed` enthält bei der Positionsabfrage den Bewegungswert.
- **Stopp am TV-Lift ist unbestätigt.** Bei einem Test fuhr der Lift trotz Stoppanforderung bis zur Endlage. Bei diesem Verhalten in „Nur lesen“ bleiben. Bei manueller Stoppanforderung und nach dem Richtungstest werden zwei Messungen verglichen. Eine Fehlermeldung nennt bei anhaltender Bewegung beide Rohwerte und Bewegungswerte. Eine bestätigte Bluetooth-Übertragung garantiert keinen mechanischen Halt.
- Der Stopp erfolgt mit `ff00` über `99fa0002`. Die [IDÅSEN-Bibliothek](https://github.com/newAM/idasen/blob/master/idasen/__init__.py) verwendet zusätzlich `0180` über `99fa0031`. Für diesen TV-Lift ist die Wirkung dieses zweiten Befehls ungeklärt. Die Integration sendet ihn nicht.

## Installation und Update

In HACS unter „Benutzerdefinierte Repositories“ die URL https://github.com/Gitarist2018/ha-linak-ble als Integration hinzufügen. „LINAK BLE Fernbedienung“ herunterladen und Home Assistant neu starten. Für Updates aus dem Hauptzweig bei Bedarf in HACS erneut herunterladen und main wählen. Alternativ den Ordner custom_components/linak_ble_remote nach /config/custom_components/linak_ble_remote kopieren und neu starten.

Bei einem Update von 1.x bleiben Empfänger, Adapter und die manuelle Testtaste erhalten. Für eine neue Einrichtung unter Einstellungen → Geräte & Dienste → Integration hinzufügen nach „LINAK BLE Fernbedienung“ suchen. Lift benennen und Empfänger und Adapter anhand von Name und Adresse wählen. Fehlt der Empfänger, aktives Scanning prüfen und die Einrichtung erneut öffnen.

## Inbetriebnahme ohne Stromreset bei bereits gekoppeltem Lift

1. Andere Bluetooth-Steuerungen wie IKEA IDÅSEN deaktiviert lassen. Den bisherigen Adapter und Eintrag behalten. Die bisherige Relaisautomation vorerst nicht auf das neue Cover umstellen.
2. Unter Einstellungen → Geräte & Dienste → Entitäten nach dem gewählten Lift-Namen suchen. Vorgesehene ID ist bei bestehenden Installationen `cover.maennertraum`, bei einer neuen Installation mit Standardnamen `cover.tv_lift`. Bei einem Namenskonflikt die tatsächliche ID prüfen. „LINAK Position authentifiziert lesen“ aktualisiert das Cover. Alternativ die Aktion `homeassistant.update_entity` auf das Cover anwenden.
3. Im Integrationseintrag über das Zahnrad die Optionen öffnen. Die Beispielwerte 40 für geöffnet und 2670 für geschlossen stammen von einem konkreten Lift. Nur nutzen, wenn sie zu den gemessenen Endlagen passen. Toleranz standardmäßig ±5 in Rohwerten. Die Werte werden nie als Zielposition in die Steuerung geschrieben.
4. Zum ersten Test nur „Richtungstest mit Stoppanforderung“ wählen. Fahrweg freihalten, Lift im Blick behalten und eine unabhängige Möglichkeit zum Anhalten bereithalten. Bluetooth kann ausfallen und die Fernbedienung kann während der Verbindung blockiert sein. Ohne sichere lokale Stoppmöglichkeit bei „Nur lesen“ bleiben. Aus einer bekannten Endlage die Gegenrichtung einmal betätigen. Der Test beginnt etwa 0,4 s nach der Bestätigung des Fahrbefehls mit dem Stoppversuch. Das ist keine garantierte Bewegungsdauer. Bei fehlender Reaktion, falscher Richtung oder unzuverlässigem Stopp keine weitere Fahrt über Bluetooth starten.
5. Erst nach geprüfter Richtung und Stoppfunktion „Fahrt mit Positionsüberwachung“ wählen. Öffnen und Schließen senden jeweils einmal einen Richtungsbefehl. Die Steuerung übernimmt die Fahrt und hält an ihren hinterlegten Endlagen. Die Integration beobachtet den Positionswert. Sie sendet keinen zweiten Impuls zum Weiterfahren und keinen zusätzlichen Stopp bei regulär gemeldetem Stillstand im Zielbereich.

## Verhalten und Grenzen

- Der Richtungsbefehl beruht auf dem [IDÅSEN-Protokoll](https://github.com/newAM/idasen). Beim beobachteten Lift genügte ein Impuls zum vollständigen Schließen. Ein einzelner Bluetooth-Befehl kann auch nur eine kurze Bewegung auslösen. Der optionale Impuls-Stopp ist die einzige vorgesehene Wiederholung.
- Die Integration liest 99fa0021, prüft vor der Fahrt zwei Messungen auf Stillstand und sendet über 99fa0002. Eine sinkende Position bedeutet bei den voreingestellten Werten Öffnen. Keine prozentuale Zielvorgabe. Beim Erreichen des Zielbereichs wartet die Überwachung auf Stillstand. Ein Stopp wird bei Bedienung der Stopptaste, fehlendem Fortschritt für 2,5 s, falscher Richtung, Lesefehler oder Zeitlimit von 35 s angefordert. Keine Sicherheitsabschaltung. Bei Verbindungsverlust kann der Lift weiterfahren.
- Die Integration startet bis zu drei Verbindungsversuche beim Lesen und vor einer Fahrt. Der Bluetooth-Client kann bei vorübergehenden Funkfehlern intern erneut ansetzen. Nach vier Sekunden (im direkten Modus ab 1.4.5 acht Sekunden) ab Aufruf verfällt ein noch nicht gesendeter Fahrbefehl. Diagnosen und Fahrten teilen sich den Adapterzugriff. Konkurrierende Befehle werden nicht aufgereiht. Die Stopptaste fordert bei einer laufenden Coverfahrt einen Halt an. Die Taste „LINAK Test abbrechen“ beendet nur die Diagnose.
- Ohne Nachlauf wird die Verbindung nach jeder Aktion freigegeben. Der Aufruf von `pair()` fordert bei ESPHome mit Bluedroid die Verschlüsselung der Verbindung an und kann eine Kopplung anstoßen. Es werden keine Schlüssel gelöscht.
- Externe Bedienung wird erst bei der nächsten Messung sichtbar. Für automatische Aktualisierung ein Intervall von 60 bis 3600 Sekunden einstellen. Standard 0 ist aus. Abfragen belegen Bluetooth kurzzeitig. Nach einem Neustart oder einer Optionsänderung zeigt das Cover die letzte gespeicherte Ruheposition, sofern vorhanden (`position_restored: true`); ohne gespeicherten Wert bleibt der Zustand bis zur nächsten Messung unbekannt. Die Attribute `raw_position`, `measured_at` und `limit` zeigen den letzten Messwert, die Zeit und die Endlage. Bei bestätigtem Zwischenstand ist `limit` gleich `between` und der Cover-Zustand `open`. Nach einem Messfehler werden aktuelle Messwerte verworfen; nur der noch nicht abgelöste Neustart-Rückfallwert kann bei einem reinen Leseversuch sichtbar bleiben.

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

Das Ergebnis bleibt als Home-Assistant-Benachrichtigung bis zum Verwerfen oder nächsten Test erhalten. Ab 1.4.9 den Adapter in den Optionen (Zahnrad) wechseln; den Integrationseintrag nicht löschen. Zum Deinstallieren anschließend in HACS entfernen oder den manuell kopierten Ordner löschen und Home Assistant neu starten.

## Entwicklung

`python -m unittest discover -s tests -v` führt die isolierten Tests mit simulierten Bluetooth-Daten aus. Ein Test mit echter Hardware und laufendem Home Assistant steht für Version 1.4.10 aus.

