import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import main


class TransactionsCsvTest(unittest.TestCase):
    def test_writes_transactions_with_extra_and_nested_fields(self):
        transactions = [
            {
                "amount": 12.5,
                "currency": "EUR",
                "date": "2026-12-10",
                "payee_name": "Müller, Jürgen",
                "payee_iban": "DE123",
                "purpose": "Rechnung 12\nDanke",
                "raw": {"remitter": {"holderName": "Müller"}, "tags": ["Überweisung"]},
                "extra": "Zusatzfeld",
            },
            {"amount": 4, "payee_name": "Zweite Buchung"},
        ]

        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "transactions.csv"
            main.write_transactions_csv(transactions, output_path)

            with output_path.open(encoding="utf-8", newline="") as csv_file:
                rows = list(csv.DictReader(csv_file))

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["payee_name"], "Müller, Jürgen")
        self.assertEqual(rows[0]["purpose"], "Rechnung 12\nDanke")
        self.assertEqual(rows[0]["extra"], "Zusatzfeld")
        self.assertEqual(json.loads(rows[0]["raw"]), transactions[0]["raw"])
        self.assertEqual(rows[1]["payee_name"], "Zweite Buchung")

    def test_writes_headers_for_empty_transactions_and_overwrites_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "transactions.csv"
            output_path.write_text("old data", encoding="utf-8")

            main.write_transactions_csv([], output_path)

            with output_path.open(encoding="utf-8", newline="") as csv_file:
                reader = csv.reader(csv_file)
                headers = next(reader)
                rows = list(reader)

        self.assertEqual(headers, ["amount", "currency", "date", "payee_name", "payee_iban", "purpose", "raw"])
        self.assertEqual(rows, [])

    def test_main_exports_transactions_before_matching(self):
        events = []
        config = {
            "zoho": {
                "org_id": "",
                "client_id": "",
                "client_secret": "",
                "refresh_token": "",
            },
            "bank": {"type": "comdirect", "client_id": "", "client_secret": "", "user_id": "", "pin": ""},
        }
        transactions = [{"amount": 10, "payee_name": "Test"}]

        with patch.object(sys, "argv", ["main.py"]), \
                patch.object(main.os.path, "exists", return_value=True), \
                patch.object(main, "load_config", return_value=config), \
                patch.object(main, "ZohoClient") as zoho_client, \
                patch.object(main, "ComdirectRESTConnector") as bank_connector, \
                patch.object(main, "write_transactions_csv", side_effect=lambda *args: events.append("export")), \
                patch.object(main, "Matcher") as matcher:
            zoho_client.return_value.refresh_access_token.return_value = True
            zoho_client.return_value.get_open_invoices.return_value = []
            bank_connector.return_value.get_transactions.return_value = transactions
            matcher.return_value.find_matches.side_effect = lambda _: events.append("matching") or []

            main.main()

        self.assertEqual(events, ["export", "matching"])


if __name__ == "__main__":
    unittest.main()
