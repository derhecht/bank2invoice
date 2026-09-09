import requests
import logging

logger = logging.getLogger(__name__)

class ZohoClient:
    def __init__(self, org_id, client_id, client_secret, refresh_token, base_url="https://www.zohoapis.eu/invoice/v3", auth_url="https://accounts.zoho.eu/oauth/v2/token"):
        self.org_id = org_id
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.base_url = base_url
        self.auth_url = auth_url
        self.access_token = None
        self.headers = {}

    def refresh_access_token(self):
        """
        Erneuert den Access Token mit dem Refresh Token.
        """
        params = {
            "refresh_token": self.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "grant_type": "refresh_token"
        }
        response = requests.post(self.auth_url, params=params)
        if response.status_code == 200:
            data = response.json()
            self.access_token = data.get("access_token")
            self.headers = {
                "Authorization": f"Zoho-oauthtoken {self.access_token}",
                "X-com-zoho-invoice-organizationid": self.org_id,
                "Content-Type": "application/json;charset=UTF-8"
            }
            logger.info("Access Token erfolgreich erneuert.")
            return True
        else:
            logger.error(f"Fehler beim Erneuern des Access Tokens: {response.text}")
            return False

    def get_open_invoices(self):
        """
        Holt alle offenen (unpaid oder overdue) Rechnungen.
        """
        invoices = []
        for status in ["unpaid", "overdue"]:
            url = f"{self.base_url}/invoices"
            response = requests.get(url, headers=self.headers, params={"status": status})
            if response.status_code == 200:
                data = response.json()
                invoices.extend(data.get("invoices", []))
            else:
                logger.error(f"Fehler beim Abrufen der {status} Rechnungen: {response.text}")
        
        return invoices

    def create_payment(self, customer_id, invoice_id, amount, date, reference_number=None):
        """
        Erfasst eine Zahlung für eine Rechnung.
        """

        # Zoho Invoice erwartet das Datum im Format YYYY-MM-DD
        if "T" in date:
            date = date.split("T")[0]

        url = f"{self.base_url}/customerpayments"
        payload = {
            "customer_id": customer_id,
            "payment_mode": "banktransfer",
            "amount": amount,
            "date": date,
            "reference_number": reference_number,
            "invoices": [
                {
                    "invoice_id": invoice_id,
                    "amount_applied": amount
                }
            ]
        }
        
        response = requests.post(url, headers=self.headers, json=payload)
        if response.status_code == 201:
            logger.info(f"Zahlung für Rechnung {invoice_id} erfolgreich erfasst.")
            return True
        else:
            logger.error(f"Fehler beim Erfassen der Zahlung für Rechnung {invoice_id}: {response.text}")
            return False
