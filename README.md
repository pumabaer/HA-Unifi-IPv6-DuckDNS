# UniFi IPv6 → DuckDNS

<img src="images/logo@2x.png" alt="IPv6 → DuckDNS" height="80">

Home-Assistant-Integration, die die öffentliche **IPv6-Adresse eines UniFi-Gateways**
(UDM, UDM Pro / Pro Max, UXG, UCG …) per SSH ausliest und sie als **AAAA-Eintrag bei
DuckDNS** aktuell hält.

Bei IPv6 gibt es kein NAT: Jedes Gerät hat seine eigene öffentliche Adresse. Wer das
Gateway selbst von außen erreichen will (VPN, WireGuard, Port-Weiterleitung …), braucht
dessen Adresse – nicht die von Home Assistant. Die offizielle UniFi-Integration liefert
sie nicht, deshalb fragt diese Integration das Gateway direkt.

## So funktioniert es

1. Alle 15 Minuten (einstellbar) meldet sich Home Assistant per SSH am Gateway an und
   liest die gewählten Adressen aus (siehe unten).
2. Eine **neue** Adresse wird nicht sofort gesendet: Die Integration wartet (Standard
   60 s, einstellbar), fragt das Gateway erneut und sendet nur, wenn dann dieselbe
   Adresse kommt. Direkt nach einem WAN-Wechsel oder neuen Präfix meldet das Gateway
   sonst manchmal noch die alte Adresse.
3. Die bestätigten Adressen gehen an DuckDNS.

### Welche Adresse von welchem WAN

Für IPv4 und IPv6 wählst du getrennt, woher die Adresse kommt. Die WANs liest die
Integration vom Gateway und zeigt sie mit ihrer aktuellen Adresse an, z. B.
„ppp0 – 89.183.32.21“ oder „eth6 – 2a0d:3344:…“.

| | Auswahl | Was passiert |
| --- | --- | --- |
| **IPv4** | Automatisch (Standard) | DuckDNS nimmt die öffentliche IPv4, von der die Anfrage kommt. Weil nur DuckDNS eine Änderung sieht, wird DuckDNS bei jeder Prüfung kontaktiert. |
| | ein WAN | die öffentliche IPv4 dieses WAN-Interfaces |
| | Unverändert | der A-Eintrag bleibt, wie er ist |
| **IPv6** | Aktives WAN (Standard) | die Adresse, die das Gateway gerade ins Internet nutzt (`ip -6 route get …`), also auch nach einem Failover |
| | ein WAN | nur die Adresse dieses WAN-Interfaces |
| | Unverändert | der AAAA-Eintrag bleibt, wie er ist |

Beispiel: IPv4 vom DSL-Anschluss (öffentliche IPv4) und IPv6 von Starlink (öffentliche
IPv6, IPv4 nur CGNAT).

Private und CGNAT-Adressen (192.168.…, 100.64.0.0/10, DS-Lite) sind von außen nicht
erreichbar und werden **nie** gesendet. Hat das gewählte WAN keine nutzbare Adresse
(ausgefallen, CGNAT), bleibt der Eintrag bei DuckDNS unverändert und der Problem-Sensor
geht an; die andere Adresse wird trotzdem aktualisiert. Es wird nicht auf ein anderes
WAN ausgewichen.

## Entitäten

| Entität | Inhalt |
| --- | --- |
| `sensor.…_wan_ipv6` | aktuelle IPv6 vom gewählten WAN (nicht bei „Unverändert“) |
| `sensor.…_wan_ipv4` | aktuelle IPv4 vom gewählten WAN (nur wenn ein WAN gewählt ist) |
| `sensor.…_letzte_duckdns_aktualisierung` | Zeitpunkt der letzten erfolgreichen DuckDNS-Aktualisierung |
| `sensor.…_duckdns_ipv4` | IPv4, die DuckDNS für die Domain gespeichert hat |
| `binary_sensor.…_problem` | an, wenn das Gateway nicht lesbar ist, ein gewähltes WAN keine nutzbare Adresse hat oder DuckDNS ablehnt; Attribut `error` nennt den Grund |
| `button.…_duckdns_jetzt_aktualisieren` | Adresse sofort lesen und an DuckDNS senden |

Ist das Gateway oder das gewählte WAN nicht lesbar, werden die WAN-Sensoren **nicht verfügbar** – es bleibt
kein veralteter Wert stehen.

## Installation

**Über den Marketplace / HACS:** dieses Repository als benutzerdefiniertes Repository
(Typ *Integration*) hinzufügen, installieren, Home Assistant neu starten.

**Manuell:** den Ordner `custom_components/udm_ipv6_duckdns` nach
`/config/custom_components/` kopieren und Home Assistant neu starten.

Danach: *Einstellungen → Geräte & Dienste → Integration hinzufügen → UniFi IPv6 DuckDNS*.

## Einrichtung

| Feld | Beispiel |
| --- | --- |
| Adresse des Gateways | `192.168.1.1` |
| SSH-Port | `22` |
| SSH-Benutzer | `root` |
| SSH-Passwort | in der UniFi-Konsole unter *Einstellungen → Control Plane → Konsole → SSH* |
| DuckDNS-Domain(s) | `meinhaus` (mehrere mit Komma) |
| DuckDNS-Token | von duckdns.org |

Im zweiten Schritt wählst du, welche Adresse von welchem WAN gesendet wird. Dann werden
die Adressen einmal gelesen und an DuckDNS gesendet – damit ist
sofort geprüft, dass SSH und Token stimmen. Passwort und Token liegen in der
Konfiguration der Integration, nicht in Automationen oder YAML-Dateien, und werden im
Diagnose-Download ausgeblendet.

Optionen (Zahnrad an der Integration): welche Adresse von welchem WAN, Wartezeit vor dem Senden,
Prüfintervall, Mindestintervall für DuckDNS,
Abfrage-Adresse.

Gateway-Zugang, DuckDNS-Domain(s) und Token lassen sich später über
*⋮ → Neu konfigurieren* an der Integration ändern. Passwort und Token können dabei leer
bleiben, dann gelten die gespeicherten weiter.

## Hinweise

- Der SSH-Host-Schlüssel wird nicht geprüft (wie bei der Integration *SSH Command* mit
  `check_known_hosts: false`). Die Verbindung geht nur ins eigene LAN.
- Bei IPv4 „Automatisch“ setzt DuckDNS die öffentliche IPv4, von der die Anfrage kommt,
  also die von Home Assistant. Das passt, wenn Home Assistant hinter diesem Gateway
  steht, auch mit einem Router (z. B. einer FRITZ!Box) davor.
- Wird die IPv4 nicht mitgeschickt („Unverändert“ oder WAN ohne nutzbare Adresse), liest
  die Integration den bestehenden A-Eintrag per DNS und schickt ihn mit. Hat die Domain
  noch gar keinen A-Eintrag, kann DuckDNS beim ersten Mal selbst einen setzen.
- Einträge aus Versionen vor 2026.12.4 laufen unverändert weiter: „IPv4 und IPv6“ wird
  zu Automatisch / Aktives WAN, „Nur IPv4“ zu Automatisch / Unverändert, „Nur IPv6“ zu
  Unverändert / Aktives WAN.
- Nach einem UniFi-Firmware-Update kann das SSH-Passwort zurückgesetzt sein. Dann meldet
  Home Assistant eine erneute Anmeldung (*Reparaturen*), und das neue Passwort wird
  einfach dort eingegeben.

## Versionen

Die Versionsnummer folgt dem Schema von Home Assistant: **Jahr.Monat.Patch**,
z. B. `2026.12.0` für die erste Version im Dezember 2026 und `2026.12.1` für eine
Korrektur im selben Monat. Jede Version ist ein GitHub-Release; die Änderungen stehen
in den Release-Notizen.

