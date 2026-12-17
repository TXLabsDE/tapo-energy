<div align="center">


  [![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5?style=for-the-badge&logo=home-assistant&logoColor=white)](https://hacs.xyz/docs/faq/custom_repositories/)
  [![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.4%2B-18BCF2?style=for-the-badge&logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)
  [![License: MIT](https://img.shields.io/badge/License-MIT-43A047?style=for-the-badge)](LICENSE)

  [English](#english) · [Deutsch](#deutsch)
</div>

---


# TXLabs · Tapo Energy

**Local energy monitoring and switching for Tapo P110 and P115.**

TXLabs designed and integrated a local TPAP adapter to bring newer Tapo firmware into energy monitoring and switching. Read current power, daily and monthly consumption, and control the relay using the existing Tapo account. No additional cloud service or firmware modification is needed. TXLabs confirmed both models in practical Energy Cockpit testing with firmware current at the time.

**Deutsch:** TXLabs hat den lokalen TPAP-Adapter für P110 und P115 entwickelt und integriert. So lassen sich Leistung und Verbrauch lokal erfassen und die Steckdosen mit dem vorhandenen Tapo-Konto schalten. Kein zusätzlicher Cloud-Dienst, keine Firmware-Änderung. Beide Modelle hat TXLabs im Energy Cockpit mit der zum Testzeitpunkt aktuellen Firmware im Einsatz bestätigt.

[TXLabs TPAP implementation / TPAP-Integration ansehen](https://github.com/TXLabsDE/tapo-energy/pull/1)

## English

### Highlights

- Fully local polling — no cloud API is used during normal operation
- Current power, today's energy and monthly energy sensors
- On/off control directly from Home Assistant
- UI-based setup and configurable polling interval
- One config entry per plug
- KLAP or TPAP on local HTTP port 80; individual requests on both paths
- Automatic one-time session recovery if a plug rejects an expired KLAP session

### Supported devices

| Model | Switch control | Current power | Daily energy | Monthly energy |
|:------|:--------------:|:-------------:|:------------:|:--------------:|
| Tapo P110 | ✅ | ✅ | ✅ | ✅ |
| Tapo P115 | ✅ | ✅ | ✅ | ✅ |

> Other Tapo models have not been validated and are not officially supported.

### Why this integration?

Some P110/P115 firmware versions — notably P115 firmware 1.4.x — reject batched `multipleRequest` calls with HTTP 403 after successful authentication. Tapo Energy sends each request separately. The original KLAP path remains available, and plugs advertising local account-based TPAP on port 80 use the new adapter.

### Installation

#### HACS (recommended)

1. Open **HACS** in Home Assistant.
2. Select the three-dot menu and choose **Custom repositories**.
3. Add `https://github.com/MTTPoll/tapo-energy` and select **Integration**.
4. Find **Tapo Energy** in HACS and select **Download**.
5. Restart Home Assistant.
6. Go to **Settings → Devices & services → Add integration** and search for **Tapo Energy**.

#### Manual installation

1. Copy `custom_components/tapo_energy` into your Home Assistant configuration directory at `/config/custom_components/tapo_energy`.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and search for **Tapo Energy**.

### Configuration

Enter the plug's local IP address, your Tapo account email address and password. Repeat the setup for every plug you want to add.

> TPAP uses the normal Tapo account with no change to the third-party compatibility setting. Some KLAP firmware needs that setting. For TPAP, enter the plug’s private IPv4 address. A DHCP reservation is useful for either transport.

The integration polls every 30 seconds by default. Open the integration entry and select **Configure** to change the interval.

### Entities

Each plug provides:

| Entity | Unit | Home Assistant class |
|:-------|:----:|:---------------------|
| Current power | W | Power / Measurement |
| Energy today | kWh | Energy / Total increasing |
| Energy this month | kWh | Energy / Total increasing |
| Switch | On / Off | Switch |

### Troubleshooting

<details>
<summary><strong>The integration cannot connect</strong></summary>

- Verify the plug's IP address and that Home Assistant can reach it on the local network.
- Confirm the Tapo credentials. A rejected TPAP login is not retried automatically; verify the credentials before reloading. Only check the third-party compatibility setting if you are using KLAP.
- Make sure the plug is online and not isolated from Home Assistant by a guest network or VLAN rule.
</details>

<details>
<summary><strong>Entities are unavailable</strong></summary>

Search the Home Assistant log for `tapo_energy`. Temporary network loss is the most common cause. A fixed DHCP lease helps prevent the plug's address from changing.
</details>

<details>
<summary><strong>Authentication succeeds but requests return HTTP 403</strong></summary>

Update the plug to the latest firmware available in the Tapo app. If the problem persists, remove and re-add the plug in the Tapo app to reset its device session.
</details>

---

## Deutsch

### Highlights

- Vollständig lokale Abfrage — im normalen Betrieb wird keine Cloud-API verwendet
- Sensoren für aktuelle Leistung sowie Tages- und Monatsverbrauch
- Ein-/Ausschalten direkt aus Home Assistant
- Einrichtung über die Benutzeroberfläche und einstellbares Abfrageintervall
- Ein Konfigurationseintrag pro Steckdose
- KLAP oder TPAP lokal über HTTP-Port 80, jeweils mit Einzelanfragen
- Einmalige automatische Sitzungswiederherstellung bei abgelehnter KLAP-Sitzung

### Unterstützte Geräte

| Modell | Schalten | Aktuelle Leistung | Tagesverbrauch | Monatsverbrauch |
|:-------|:--------:|:-----------------:|:---------------:|:----------------:|
| Tapo P110 | ✅ | ✅ | ✅ | ✅ |
| Tapo P115 | ✅ | ✅ | ✅ | ✅ |

> Andere Tapo-Modelle wurden nicht validiert und werden nicht offiziell unterstützt.

### Warum diese Integration?

Einige Firmware-Versionen der P110/P115 — insbesondere P115 Firmware 1.4.x — lehnen gebündelte `multipleRequest`-Anfragen trotz erfolgreicher Anmeldung mit HTTP 403 ab. Tapo Energy sendet jede Abfrage einzeln. Der bisherige KLAP-Pfad bleibt erhalten. Steckdosen, die kontobasiertes TPAP auf dem lokalen Port 80 anbieten, verwenden den neuen Adapter.

### Installation

#### HACS (empfohlen)

1. **HACS** in Home Assistant öffnen.
2. Im Drei-Punkte-Menü **Benutzerdefinierte Repositories** auswählen.
3. `https://github.com/MTTPoll/tapo-energy` hinzufügen und die Kategorie **Integration** wählen.
4. **Tapo Energy** in HACS suchen und **Herunterladen** auswählen.
5. Home Assistant neu starten.
6. **Einstellungen → Geräte & Dienste → Integration hinzufügen** öffnen und nach **Tapo Energy** suchen.

#### Manuelle Installation

1. `custom_components/tapo_energy` nach `/config/custom_components/tapo_energy` im Home-Assistant-Konfigurationsverzeichnis kopieren.
2. Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen** öffnen und nach **Tapo Energy** suchen.

### Konfiguration

Die lokale IP-Adresse der Steckdose sowie E-Mail-Adresse und Passwort des Tapo-Kontos eingeben. Die Einrichtung für jede weitere Steckdose wiederholen.

> TPAP nutzt das normale Tapo-Konto, ohne die Drittanbieter-Kompatibilität zu ändern. Manche KLAP-Firmware benötigt diese Option. Für TPAP die private IPv4-Adresse der Steckdose eingeben. Eine DHCP-Reservierung ist bei beiden Protokollen hilfreich.

Standardmäßig fragt die Integration alle 30 Sekunden neue Werte ab. Über **Konfigurieren** am Integrationseintrag lässt sich das Intervall ändern.

### Entitäten

Jede Steckdose stellt bereit:

| Entität | Einheit | Home-Assistant-Klasse |
|:--------|:-------:|:----------------------|
| Aktuelle Leistung | W | Leistung / Messung |
| Verbrauch heute | kWh | Energie / Fortlaufende Summe |
| Verbrauch im Monat | kWh | Energie / Fortlaufende Summe |
| Schalter | Ein / Aus | Schalter |

### Fehlerbehebung

<details>
<summary><strong>Die Integration kann keine Verbindung herstellen</strong></summary>

- IP-Adresse prüfen und sicherstellen, dass Home Assistant die Steckdose im lokalen Netzwerk erreicht.
- Tapo-Zugangsdaten prüfen. Nach einem abgelehnten TPAP-Login wird nicht automatisch erneut versucht, sich anzumelden: Zugangsdaten prüfen und den Eintrag neu laden. Die Drittanbieter-Kompatibilität nur bei KLAP prüfen.
- Sicherstellen, dass die Steckdose online ist und nicht durch Gastnetz- oder VLAN-Regeln von Home Assistant getrennt wird.
</details>

<details>
<summary><strong>Entitäten sind nicht verfügbar</strong></summary>

Im Home-Assistant-Protokoll nach `tapo_energy` suchen. Meist ist die Steckdose kurzzeitig nicht erreichbar. Eine feste DHCP-Zuweisung verhindert, dass sich ihre IP-Adresse ändert.
</details>

<details>
<summary><strong>Anmeldung erfolgreich, danach HTTP 403</strong></summary>

Die Steckdose über die Tapo-App auf die neueste verfügbare Firmware aktualisieren. Bleibt das Problem bestehen, die Steckdose in der Tapo-App entfernen und erneut hinzufügen, um die Gerätesitzung zurückzusetzen.
</details>

---

## Credits / Danksagung

TPAP integration and testing: **TXLabs**. Original integration: [MTTPoll](https://github.com/MTTPoll/tapo-energy). The adapter uses Mihai Dinculescu’s [tapo library](https://github.com/mihai-dinculescu/tapo) (MIT); the existing KLAP path uses [python-kasa](https://github.com/python-kasa/python-kasa).

## Technical details / Technische Details

- Protocol / Protokoll: **KLAP** or account-based **TPAP**, local HTTP port 80. TPAP encrypts the application session even though the transport is HTTP.
- Libraries / Bibliotheken: [`python-kasa`](https://github.com/python-kasa/python-kasa) (KLAP) and [`tapo`](https://pypi.org/project/tapo/0.13.0/) (TPAP).
- Polling / Abfrage: `get_device_info` and `get_energy_usage` as individual requests
- Control / Steuerung: `set_device_info`
- Update interval / Intervall: 30 seconds by default

## Contributing / Mitwirken

Bug reports and pull requests are welcome. Please include the plug model, firmware version and relevant `tapo_energy` log entries in issue reports. Remove account data, IP/MAC addresses, and device IDs before posting.

Fehlerberichte und Pull Requests sind willkommen. Bitte bei Fehlern Steckdosenmodell, Firmware-Version und relevante `tapo_energy`-Protokolleinträge angeben. Vor dem Teilen Kontodaten, IP-/MAC-Adressen und Geräte-IDs entfernen.

## License / Lizenz

TXLabs contributions are released under the [MIT License](LICENSE). Original project and third-party notices are retained. / TXLabs-Beiträge stehen unter der [MIT-Lizenz](LICENSE). Die Hinweise zu Originalprojekt und Bibliotheken bleiben erhalten.
