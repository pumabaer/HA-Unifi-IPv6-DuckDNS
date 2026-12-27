# UniFi IPv6 → DuckDNS

<img src="images/logo@2x.png" alt="IPv6 → DuckDNS" height="80">

**[English](#english) · [Deutsch](#deutsch)**

---

## English

Home Assistant integration that reads the public **IPv6 (and optionally IPv4) address of
a UniFi gateway** (UDM, UDM Pro / Pro Max, UXG, UCG …) via SSH and keeps the
**AAAA / A records at DuckDNS** up to date.

With IPv6 there is no NAT: every device has its own public address. If you want to reach
the gateway itself from outside (VPN, WireGuard, port forwarding …), you need *its*
address, not the one of Home Assistant. The official UniFi integration doesn't provide
it, so this integration asks the gateway directly.

### How it works

1. Every 15 minutes (configurable) Home Assistant logs into the gateway via SSH and reads
   the chosen addresses (see below).
2. A **new** address is not sent right away: the integration waits (default 60 s,
   configurable), reads again and only sends it if the same address comes back. Right
   after a WAN switch or a new prefix the gateway sometimes still reports the old one.
3. The confirmed addresses are sent to DuckDNS.

### Which address from which WAN

You choose separately for IPv4 and IPv6 where the address comes from. The integration
reads the WAN interfaces from the gateway and lists them with their current address,
e.g. "ppp0 – 203.0.113.25" or "eth6 – 2001:db8:…".

| | Choice | What happens |
| --- | --- | --- |
| **IPv4** | Automatic (default) | DuckDNS takes the public IPv4 the request comes from. As only DuckDNS can see a change, DuckDNS is contacted on every check. |
| | a WAN | the public IPv4 of this WAN interface |
| | Unchanged | the A record is left as it is |
| **IPv6** | Active WAN (default) | the address the gateway currently uses towards the internet (`ip -6 route get …`), so it follows a failover |
| | a WAN | only the address of this WAN interface |
| | Unchanged | the AAAA record is left as it is |

Example: IPv4 from WAN1 (has a public IPv4) and IPv6 from WAN2 (has a public IPv6, but
its IPv4 is only CGNAT).

Private and CGNAT addresses (192.168.…, 100.64.0.0/10, DS-Lite) can't be reached from
outside and are **never** sent. If the chosen WAN has no usable address (down, CGNAT),
its record at DuckDNS stays unchanged and the problem sensor turns on; the other address
is still updated. There is no fallback to another WAN.

### Entities

| Entity | Content |
| --- | --- |
| WAN IPv6 | current IPv6 of the chosen WAN (not with "Unchanged") |
| WAN IPv4 | current IPv4 of the chosen WAN (only if a WAN is chosen) |
| Last DuckDNS update | time of the last successful DuckDNS update |
| DuckDNS IPv4 | IPv4 that DuckDNS has stored for the domain |
| Problem | on if the gateway can't be read, a chosen WAN has no usable address or DuckDNS refuses; attribute `error` gives the reason |
| Button "Update DuckDNS now" | read the addresses and send them to DuckDNS immediately |

If the gateway or the chosen WAN can't be read, the WAN sensors become **unavailable**;
no outdated value is kept. Entity IDs follow the language of your Home Assistant.

### Installation

<!-- ha-marketplace:exclude-start -->
[![Open in the Marketplace of your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pumabaer&repository=HA-Unifi-IPv6-DuckDNS&category=integration)

**Marketplace / HACS:** use the button above, or add this repository as a custom
repository (type *Integration*). Install it and restart Home Assistant.

As long as this repository is not in the catalog, the Marketplace needs a connection to
GitHub. Restart Home Assistant when it asks you to; with HACS, always restart.

**Manual:** copy the folder `custom_components/udm_ipv6_duckdns` to
`/config/custom_components/` and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

Then add the integration:

[![Add to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=udm_ipv6_duckdns)

or *Settings → Devices & services → Add integration → UniFi IPv6 DuckDNS*.

### Setup

| Field | Example |
| --- | --- |
| Gateway address | `192.168.1.1` |
| SSH port | `22` |
| SSH user | `root` |
| SSH password | set in the UniFi console under *Settings → Control Plane → Console → SSH* |
| DuckDNS domain(s) | `myhome` (several separated by commas) |
| DuckDNS token | from duckdns.org |

In the second step you choose which address from which WAN is sent. The addresses are
then read once and sent to DuckDNS, so SSH login and token are checked right away.
Password and token are stored in the integration's configuration, not in automations or
YAML files, and are hidden in the diagnostics download.

Options (cog wheel on the integration): which address from which WAN, wait before
sending, check interval, send to DuckDNS at least every …, lookup address.

Gateway login, DuckDNS domain(s) and token can be changed later via
*⋮ → Reconfigure*. Password and token can be left empty to keep the stored ones.

### Notes

- The SSH host key is not checked (like the *SSH Command* integration with
  `check_known_hosts: false`). The connection only goes to your own network.
- With IPv4 "Automatic" DuckDNS sets the public IPv4 the request comes from, i.e. the
  one of Home Assistant. That fits if Home Assistant is behind this gateway, also with
  another router (e.g. a FRITZ!Box) in front of it.
- If no IPv4 is sent ("Unchanged" or WAN without usable address), the integration looks
  up the current A record via DNS and sends it back unchanged. If the domain has no A
  record yet, DuckDNS may set one itself the first time.
- Entries from versions before 2026.12.4 keep working: "IPv4 and IPv6" becomes
  Automatic / Active WAN, "Only IPv4" becomes Automatic / Unchanged, "Only IPv6" becomes
  Unchanged / Active WAN.
- A UniFi firmware update can reset the SSH password. Home Assistant then asks for the
  new one under *Repairs*.

### Versions

Version numbers follow the Home Assistant scheme **year.month.patch**, e.g. `2026.12.0`
for the first version in December 2026 and `2026.12.1` for a fix in the same month.
Every version is a GitHub release; the changes are listed in the release notes.

### License

[MIT](LICENSE)

---

## Deutsch

Home-Assistant-Integration, die die öffentliche **IPv6- (und auf Wunsch IPv4-)Adresse
eines UniFi-Gateways** (UDM, UDM Pro / Pro Max, UXG, UCG …) per SSH ausliest und die
**AAAA- bzw. A-Einträge bei DuckDNS** aktuell hält.

Bei IPv6 gibt es kein NAT: Jedes Gerät hat seine eigene öffentliche Adresse. Wer das
Gateway selbst von außen erreichen will (VPN, WireGuard, Port-Weiterleitung …), braucht
dessen Adresse, nicht die von Home Assistant. Die offizielle UniFi-Integration liefert
sie nicht, deshalb fragt diese Integration das Gateway direkt.

### So funktioniert es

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
„ppp0 – 203.0.113.25“ oder „eth6 – 2001:db8:…“.

| | Auswahl | Was passiert |
| --- | --- | --- |
| **IPv4** | Automatisch (Standard) | DuckDNS nimmt die öffentliche IPv4, von der die Anfrage kommt. Weil nur DuckDNS eine Änderung sieht, wird DuckDNS bei jeder Prüfung kontaktiert. |
| | ein WAN | die öffentliche IPv4 dieses WAN-Interfaces |
| | Unverändert | der A-Eintrag bleibt, wie er ist |
| **IPv6** | Aktives WAN (Standard) | die Adresse, die das Gateway gerade ins Internet nutzt (`ip -6 route get …`), folgt also einem Failover |
| | ein WAN | nur die Adresse dieses WAN-Interfaces |
| | Unverändert | der AAAA-Eintrag bleibt, wie er ist |

Beispiel: IPv4 von WAN1 (hat eine öffentliche IPv4) und IPv6 von WAN2 (hat eine
öffentliche IPv6, aber nur eine CGNAT-IPv4).

Private und CGNAT-Adressen (192.168.…, 100.64.0.0/10, DS-Lite) sind von außen nicht
erreichbar und werden **nie** gesendet. Hat das gewählte WAN keine nutzbare Adresse
(ausgefallen, CGNAT), bleibt sein Eintrag bei DuckDNS unverändert und der Problem-Sensor
geht an; die andere Adresse wird trotzdem aktualisiert. Es wird nicht auf ein anderes
WAN ausgewichen.

### Entitäten

| Entität | Inhalt |
| --- | --- |
| WAN IPv6 | aktuelle IPv6 vom gewählten WAN (nicht bei „Unverändert“) |
| WAN IPv4 | aktuelle IPv4 vom gewählten WAN (nur wenn ein WAN gewählt ist) |
| Letzte DuckDNS-Aktualisierung | Zeitpunkt der letzten erfolgreichen DuckDNS-Aktualisierung |
| DuckDNS IPv4 | IPv4, die DuckDNS für die Domain gespeichert hat |
| Problem | an, wenn das Gateway nicht lesbar ist, ein gewähltes WAN keine nutzbare Adresse hat oder DuckDNS ablehnt; Attribut `error` nennt den Grund |
| Knopf „DuckDNS jetzt aktualisieren“ | Adressen sofort lesen und an DuckDNS senden |

Ist das Gateway oder das gewählte WAN nicht lesbar, werden die WAN-Sensoren **nicht
verfügbar**; es bleibt kein veralteter Wert stehen. Die Entitäts-IDs richten sich nach
der Sprache deines Home Assistant.

### Installation

<!-- ha-marketplace:exclude-start -->
[![Im Marketplace deines Home Assistant öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=pumabaer&repository=HA-Unifi-IPv6-DuckDNS&category=integration)

**Über den Marketplace / HACS:** den Knopf oben benutzen oder dieses Repository als
benutzerdefiniertes Repository (Typ *Integration*) hinzufügen. Installieren und Home
Assistant neu starten.

Solange das Repository nicht im Katalog steht, braucht der Marketplace eine Verbindung zu
GitHub. Home Assistant neu starten, wenn es dazu auffordert, mit HACS immer.

**Manuell:** den Ordner `custom_components/udm_ipv6_duckdns` nach
`/config/custom_components/` kopieren und Home Assistant neu starten.
<!-- ha-marketplace:exclude-end -->

Danach die Integration hinzufügen:

[![Zu deinem Home Assistant hinzufügen](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=udm_ipv6_duckdns)

oder *Einstellungen → Geräte & Dienste → Integration hinzufügen → UniFi IPv6 DuckDNS*.

### Einrichtung

| Feld | Beispiel |
| --- | --- |
| Adresse des Gateways | `192.168.1.1` |
| SSH-Port | `22` |
| SSH-Benutzer | `root` |
| SSH-Passwort | in der UniFi-Konsole unter *Einstellungen → Control Plane → Konsole → SSH* |
| DuckDNS-Domain(s) | `meinhaus` (mehrere mit Komma) |
| DuckDNS-Token | von duckdns.org |

Im zweiten Schritt wählst du, welche Adresse von welchem WAN gesendet wird. Dann werden
die Adressen einmal gelesen und an DuckDNS gesendet, damit ist sofort geprüft, dass SSH
und Token stimmen. Passwort und Token liegen in der Konfiguration der Integration, nicht
in Automationen oder YAML-Dateien, und werden im Diagnose-Download ausgeblendet.

Optionen (Zahnrad an der Integration): welche Adresse von welchem WAN, Wartezeit vor dem
Senden, Prüfintervall, spätestens zu DuckDNS senden alle …, Abfrage-Adresse.

Gateway-Zugang, DuckDNS-Domain(s) und Token lassen sich später über
*⋮ → Neu konfigurieren* ändern. Passwort und Token können dabei leer bleiben, dann
gelten die gespeicherten weiter.

### Hinweise

- Der SSH-Host-Schlüssel wird nicht geprüft (wie bei der Integration *SSH Command* mit
  `check_known_hosts: false`). Die Verbindung geht nur ins eigene Netz.
- Bei IPv4 „Automatisch“ setzt DuckDNS die öffentliche IPv4, von der die Anfrage kommt,
  also die von Home Assistant. Das passt, wenn Home Assistant hinter diesem Gateway
  steht, auch mit einem Router (z. B. einer FRITZ!Box) davor.
- Wird die IPv4 nicht mitgeschickt („Unverändert“ oder WAN ohne nutzbare Adresse), liest
  die Integration den bestehenden A-Eintrag per DNS und schickt ihn unverändert mit. Hat
  die Domain noch gar keinen A-Eintrag, kann DuckDNS beim ersten Mal selbst einen setzen.
- Einträge aus Versionen vor 2026.12.4 laufen unverändert weiter: „IPv4 und IPv6“ wird
  zu Automatisch / Aktives WAN, „Nur IPv4“ zu Automatisch / Unverändert, „Nur IPv6“ zu
  Unverändert / Aktives WAN.
- Nach einem UniFi-Firmware-Update kann das SSH-Passwort zurückgesetzt sein. Dann fragt
  Home Assistant unter *Reparaturen* nach dem neuen.

### Versionen

Die Versionsnummer folgt dem Schema von Home Assistant: **Jahr.Monat.Patch**,
z. B. `2026.12.0` für die erste Version im Dezember 2026 und `2026.12.1` für eine
Korrektur im selben Monat. Jede Version ist ein GitHub-Release; die Änderungen stehen
in den Release-Notizen.

### Lizenz

[MIT](LICENSE)
