# Bank2Invoice

Ein Tool zum automatischen Abgleich von Bankumsätzen mit offenen Rechnungen in Zoho Invoice.

## Features

- **Bank-Integration**: Unterstützung für Comdirect via FinTS (erweiterbar).
- **Zoho Invoice**: Automatisches Laden offener Rechnungen und Buchen von Zahlungen.
- **Matching-Logik**:
  1. Primär: Exakter Betrag + Rechnungsnummer im Verwendungszweck.
  2. Fallback: Exakter Betrag + Kundenname.
- **Sicherheit**: Uneindeutige Treffer werden nicht gebucht, sondern per E-Mail gemeldet.
- **Automatisierung**: Optimiert für die Ausführung als Cronjob.

## Installation

1. Repository klonen oder Dateien kopieren.
2. Abhängigkeiten installieren:
   ```bash
   pip install -r requirements.txt
   ```
3. Konfiguration erstellen:
   ```bash
   cp config.yaml.example config.yaml
   ```
   Bearbeiten Sie die `config.yaml` und tragen Sie Ihre API-Daten und Bankzugänge ein.

## Nutzung

Starten des Abgleichs (prüft standardmäßig die letzten 7 Tage):
```bash
python src/main.py
```

Optionaler Zeitraum (z.B. 30 Tage):
```bash
python3 src/main.py --days 365
```

Die abgerufenen Bankumsätze werden vor dem Matching in `transactions.csv` im selben Verzeichnis wie `bank2invoice.log` gespeichert. Die Datei wird bei jedem Lauf überschrieben und enthält auch die vollständigen Rohdaten der Bank; behandeln Sie sie daher vertraulich.

## Automatisierung (Cronjob)

Um das Tool täglich um 8:00 Uhr auszuführen, fügen Sie einen Cronjob hinzu (`crontab -e`):

```cron
0 8 * * * /usr/bin/python3 /pfad/zu/Bank2Invoice/src/main.py --config /pfad/zu/Bank2Invoice/config.yaml >> /pfad/zu/Bank2Invoice/cron.log 2>&1
```

## Hinweise zur Zoho API

Sie müssen eine "Self Client" App in der [Zoho API Console](https://api-console.zoho.eu/) erstellen, um `client_id`, `client_secret` und den initialen `refresh_token` zu erhalten.
Erforderliche Scopes:
- `ZohoInvoice.invoices.READ`
- `ZohoInvoice.customerpayments.CREATE`
- `ZohoInvoice.customerpayments.READ`
