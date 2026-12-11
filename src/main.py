import argparse
import csv
import json
import logging
import os
from datetime import datetime, timedelta
import yaml
from zoho.client import ZohoClient
from bank.comdirect import ComdirectRESTConnector
from logic.matcher import Matcher
from utils.notifier import send_email
from dotenv import load_dotenv

LOG_FILE_PATH = os.path.abspath("bank2invoice.log")
TRANSACTIONS_CSV_PATH = os.path.join(os.path.dirname(LOG_FILE_PATH), "transactions.csv")

# Logging konfigurieren
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE_PATH),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

TRANSACTION_CSV_FIELDS = ["amount", "currency", "date", "payee_name", "payee_iban", "purpose", "raw"]


def write_transactions_csv(transactions, output_path=TRANSACTIONS_CSV_PATH):
    transactions = list(transactions)
    fieldnames = list(TRANSACTION_CSV_FIELDS)
    for transaction in transactions:
        for fieldname in transaction:
            if fieldname not in fieldnames:
                fieldnames.append(fieldname)

    with open(output_path, "w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for transaction in transactions:
            row = {
                fieldname: json.dumps(value, ensure_ascii=False, default=str)
                if isinstance(value, (dict, list)) else value
                for fieldname, value in transaction.items()
            }
            writer.writerow(row)


# Logging auf DEBUG setzen für Diagnose
#logging.getLogger('urllib3').setLevel(logging.DEBUG)

def load_config(config_path):
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)

def main():
    parser = argparse.ArgumentParser(description='Bank2Invoice: Kontoumsätze mit Zoho Invoice abgleichen.')
    parser.add_argument('--config', default='config.yaml', help='Pfad zur Konfigurationsdatei')
    parser.add_argument('--days', type=int, default=30, help='Anzahl der Tage, die zurückgeprüft werden sollen')
    args = parser.parse_args()

    if not os.path.exists(args.config):
        logger.error(f"Konfigurationsdatei {args.config} nicht gefunden.")
        return

    config = load_config(args.config)
    
    # Zoho Client initialisieren
    zoho_cfg = config['zoho']
    zoho = ZohoClient(
        org_id=zoho_cfg['org_id'],
        client_id=zoho_cfg['client_id'],
        client_secret=zoho_cfg['client_secret'],
        refresh_token=zoho_cfg['refresh_token'],
        base_url=zoho_cfg.get('base_url', "https://www.zohoapis.eu/invoice/v3"),
        auth_url=zoho_cfg.get('auth_url', "https://accounts.zoho.eu/oauth/v2/token")
    )
    
    if not zoho.refresh_access_token():
        logger.error("Zoho Authentifizierung fehlgeschlagen.")
        return

    # Offene Rechnungen holen
    invoices = zoho.get_open_invoices()
    logger.info(f"{len(invoices)} offene Rechnungen in Zoho gefunden.")

    # Bank Connector initialisieren
    bank_cfg = config['bank']
    if bank_cfg['type'] == 'comdirect':
        bank = ComdirectRESTConnector(
            client_id=bank_cfg['client_id'],
            client_secret=bank_cfg['client_secret'],
            user_id=bank_cfg['user_id'],
            pin=bank_cfg['pin']
        )
    else:
        logger.error(f"Nicht unterstützter Bank-Typ: {bank_cfg['type']}")
        return

    # Umsätze holen
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=args.days)
    transactions = bank.get_transactions(start_date, end_date)
    logger.info(f"{len(transactions)} neue Haben-Buchungen bei der Bank gefunden.")
    write_transactions_csv(transactions, TRANSACTIONS_CSV_PATH)

    # Matching
    matcher = Matcher(invoices)
    match_results = matcher.find_matches(transactions)

    ambiguous_matches = []
    
    for result in match_results:
        tx = result.transaction
        if result.status in ['exact', 'fallback']:
            inv = result.invoice
            logger.info(f"Treffer ({result.status}): {tx['amount']} EUR von {tx['payee_name']} für Rechnung {inv['invoice_number']}")
            
            # Buchung in Zoho
            success = zoho.create_payment(
                customer_id=inv['customer_id'],
                invoice_id=inv['invoice_id'],
                amount=tx['amount'],
                date=tx['date'].isoformat() if hasattr(tx['date'], 'isoformat') else str(tx['date']),
                reference_number=f"{tx['purpose'][:50]}"
            )
            
            if not success:
                ambiguous_matches.append(f"Buchungsfehler bei {inv['invoice_number']}: {tx['amount']} EUR von {tx['payee_name']}")
        
        elif result.status == 'ambiguous':
            logger.warning(f"Uneindeutiger Treffer: {tx['amount']} EUR von {tx['payee_name']}. Grund: {result.reason}")
            ambiguous_matches.append(f"Uneindeutig: {tx['amount']} EUR von {tx['payee_name']} - {result.reason}")
        
        elif result.status == 'no_match':
            # Optionale Logik für "no_match" - meistens einfach ignorieren, da es private Buchungen sein können
            logger.debug(f"Kein Match für {tx['amount']} EUR von {tx['payee_name']}")

    report_ambiguous(ambiguous_matches, config)


def report_ambiguous(ambiguous_matches, config):
    # Benachrichtigung bei Problemen
    if ambiguous_matches and config.get('notifications'):
        logger.debug("Folgende Bankumsätze konnten nicht automatisch zugeordnet werden:")
        logger.debug("\n".join(ambiguous_matches))

        notif_cfg = config['notifications']

        if notif_cfg['smtp']['enable']:
            subject = "[Bank2Invoice] Manuelle Prüfung erforderlich"
            body = "Folgende Bankumsätze konnten nicht automatisch zugeordnet werden:\n\n"
            body += "\n".join(ambiguous_matches)

            send_email(subject, body, notif_cfg['email'], notif_cfg['smtp'])


if __name__ == "__main__":
    main()
