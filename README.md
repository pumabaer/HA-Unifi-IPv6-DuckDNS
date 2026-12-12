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
   führt `ip -6 route get 2606:4700:4700::1111` aus. Die Antwort enthält hinter `src` die
   globale IPv6-Adresse, die das Gateway gerade ins Internet nutzt – also die des aktiven
   WAN (auch nach einem Failover).
2. Hat sich die Adresse geändert, wird sie an DuckDNS gesendet. Zusätzlich einmal nach
   jedem Start von Home Assistant und – einstellbar – spätestens alle 24 Stunden.

## Entitäten

| Entität | Inhalt |
| --- | --- |
| `sensor.…_wan_ipv6` | aktuelle IPv6 des Gateways |
| `sensor.…_letzte_duckdns_aktualisierung` | Zeitpunkt der letzten erfolgreichen DuckDNS-Aktualisierung |
| `binary_sensor.…_problem` | an, wenn das Gateway nicht lesbar ist oder DuckDNS ablehnt; Attribut `error` nennt den Grund |
| `button.…_duckdns_jetzt_aktualisieren` | Adresse sofort lesen und an DuckDNS senden |

Ist das Gateway nicht erreichbar, wird der IPv6-Sensor **nicht verfügbar** – es bleibt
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

Bei der Einrichtung wird die Adresse einmal gelesen und an DuckDNS gesendet – damit ist
sofort geprüft, dass SSH und Token stimmen. Passwort und Token liegen in der
Konfiguration der Integration, nicht in Automationen oder YAML-Dateien, und werden im
Diagnose-Download ausgeblendet.

Optionen (Zahnrad an der Integration): Prüfintervall, Mindestintervall für DuckDNS,
Abfrage-Adresse.

Gateway-Zugang, DuckDNS-Domain(s) und Token lassen sich später über
*⋮ → Neu konfigurieren* an der Integration ändern. Passwort und Token können dabei leer
bleiben, dann gelten die gespeicherten weiter.

## Hinweise

- Der SSH-Host-Schlüssel wird nicht geprüft (wie bei der Integration *SSH Command* mit
  `check_known_hosts: false`). Die Verbindung geht nur ins eigene LAN.
- DuckDNS setzt bei einem Aufruf ohne `ip`-Parameter den **IPv4**-Eintrag automatisch auf
  die öffentliche IPv4, von der die Anfrage kommt. Das ist bei einem Heimnetz in der
  Regel genau die richtige Adresse.
- Nach einem UniFi-Firmware-Update kann das SSH-Passwort zurückgesetzt sein. Dann meldet
  Home Assistant eine erneute Anmeldung (*Reparaturen*), und das neue Passwort wird
  einfach dort eingegeben.

## Versionen

Die Versionsnummer folgt dem Schema von Home Assistant: **Jahr.Monat.Patch**,
z. B. `2026.12.0` für die erste Version im Dezember 2026 und `2026.12.1` für eine
Korrektur im selben Monat. Jede Version ist ein GitHub-Release; die Änderungen stehen
in den Release-Notizen.

