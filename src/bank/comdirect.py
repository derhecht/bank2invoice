import requests
import uuid
import json
import logging
import time
import random
from typing import Any
from datetime import datetime
from .base import BankConnector

APPLICATION_JSON = "application/json"

logger = logging.getLogger(__name__)

class ComdirectRESTConnector(BankConnector):
    def __init__(self, client_id, client_secret, user_id, pin):
        self.client_id = client_id
        self.client_secret = client_secret
        self.user_id = user_id
        self.pin = pin
        self.base_url = "https://api.comdirect.de"
        self.session = requests.Session()
        self.access_token = None
        self.refresh_token = None
        self.token_a = None
        self.session_id = uuid.uuid4().hex

    def _get_request_info(self):
        return {
            "clientRequestId": {
                "sessionId": self.session_id,
                "requestId": datetime.now().strftime('%H%M%S%f')[:-3]
            }
        }

    def _get_headers(self, with_auth=True):
        headers = {
            "Accept": APPLICATION_JSON,
            "Content-Type": APPLICATION_JSON,
            "x-http-request-info": json.dumps(self._get_request_info(), separators=(',', ':'))
        }
        if with_auth and self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def authenticate(self):
        logger.info("Authentifizierung bei Comdirect REST API (Schritt 1)...")
        url = f"{self.base_url}/oauth/token"
        payload = {
            "grant_type": "password",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "username": self.user_id,
            "password": self.pin
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": APPLICATION_JSON
        }
        
        try:
            response = self.session.post(url, data=payload, headers=headers)
            if response.status_code != 200:
                logger.error(f"Fehler bei der Authentifizierung (Schritt 1): {response.status_code} - {response.text}")
                return False
                
            data = response.json()
            self.access_token = data.get("access_token")
            self.token_a = self.access_token
            logger.debug("Erster OAuth2 Access Token erhalten.")
            return True
        except Exception as e:
            logger.exception(f"Verbindungsfehler bei Authentifizierung: {str(e)}")
            return False

    def _secondary_authenticate(self):
        logger.info("Authentifizierung bei Comdirect REST API (Schritt 2 - cd_secondary)...")
        url = f"{self.base_url}/oauth/token"
        payload = {
            "grant_type": "cd_secondary",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "token": self.token_a
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json"
        }
        
        try:
            response = self.session.post(url, data=payload, headers=headers)
            if response.status_code != 200:
                logger.error(f"Fehler bei der cd_secondary Authentifizierung: {response.status_code} - {response.text}")
                return False
                
            data = response.json()
            self.access_token = data.get("access_token")
            self.refresh_token = data.get("refresh_token")
            logger.info("Finaler Banking Access Token erhalten.")
            return True
        except Exception as e:
            logger.exception(f"Verbindungsfehler bei cd_secondary Authentifizierung: {str(e)}")
            return False

    def _get_validated_session(self):
        try:
            # 1. Session abrufen
            url = f"{self.base_url}/api/session/clients/user/v1/sessions"
            response = self.session.get(url, headers=self._get_headers())
            
            if response.status_code != 200:
                logger.error(f"Fehler beim Abrufen der Session: {response.status_code}")
                return None
                
            sessions = response.json()
            if not sessions:
                logger.error("Keine aktive Session gefunden.")
                return None
                
            # Wir suchen eine gültige oder zu validierende Session
            session = sessions[0]
            session_uuid = session.get("identifier")
            
            # 2. Prüfen ob Session validiert ist
            if session.get("sessionStatus") == "VALIDATED":
                return session_uuid
                
            # 3. Validierung einleiten (SCA)
            logger.info("SCA Validierung erforderlich...")
            val_url = f"{self.base_url}/api/session/clients/user/v1/sessions/{session_uuid}/validate"
            val_body = {
                "identifier": session_uuid,
                "sessionTanActive": True,
                "activated2FA": True
            }
            val_resp = self.session.post(val_url, json=val_body, headers=self._get_headers())
            
            if val_resp.status_code == 201:
                challenge_id = self.get_challenge_id(val_resp)

                tan = input("Bitte TAN eingeben: ")
                
                # 4. TAN absenden
                auth_headers = self._get_headers()
                auth_headers["x-once-authentication"] = tan
                if challenge_id:
                    auth_headers["x-once-authentication-info"] = json.dumps({"id": challenge_id}, separators=(',', ':'))
                
                patch_body = {
                    "identifier": session_uuid,
                    "sessionTanActive": True,
                    "activated2FA": True
                }
                patch_resp = self.session.patch(
                    f"{self.base_url}/api/session/clients/user/v1/sessions/{session_uuid}", 
                    json=patch_body, 
                    headers=auth_headers
                )
                if patch_resp.status_code == 200:
                    logger.info("Session erfolgreich validiert.")
                    return session_uuid
                else:
                    logger.error(f"TAN Validierung fehlgeschlagen: {patch_resp.status_code} - {patch_resp.text}")
            else:
                logger.error(f"Konnte Validierung nicht einleiten: {val_resp.status_code}")
        except Exception as e:
            logger.exception(f"Fehler während SCA-Prozess: {str(e)}")
        
        return None

    def get_challenge_id(self, val_resp) -> Any:
        challenge_id = None
        # Comdirect sendet TAN-Info oft in x-once-authentication-info (JSON)
        auth_info = val_resp.headers.get("x-once-authentication-info")
        if auth_info:
            info = json.loads(auth_info)
            challenge_id = info.get("id")
            print("\n--- TAN ERFORDERLICH (REST API) ---")
            print(f"Typ: {info.get('typ')}")
            if info.get('challenge'):
                print(f"Challenge: {info.get('challenge')}")
        return challenge_id

    def get_transactions(self, start_date, end_date):
        """
        Holt Umsätze von Comdirect via REST API.
        """
        try:
            if not self.authenticate():
                return []
                
            session_uuid = self._get_validated_session()
            if not session_uuid or not self._secondary_authenticate():
                return []

            # Konten abrufen
            acc_url = f"{self.base_url}/api/banking/clients/user/v2/accounts/balances"
            
            # Retry für 429 bei Kontenabfrage
            acc_resp = None
            for attempt in range(3):
                acc_resp = self.session.get(acc_url, headers=self._get_headers())
                if acc_resp.status_code == 429:
                    wait_time = 2 ** attempt
                    logger.warning(f"429 Too Many Requests bei Kontenabfrage. Warte {wait_time}s...")
                    time.sleep(wait_time)
                    continue
                break

            if not acc_resp or acc_resp.status_code != 200:
                logger.error(f"Fehler beim Abrufen der Konten: {acc_resp.status_code if acc_resp else 'No Response'}")
                return []
                
            account_balances = acc_resp.json().get("values", [])
            if not account_balances:
                logger.warning("Keine Konten gefunden.")
                return []
                
            # Wir nehmen das erste Konto vom Typ Giro
            selected_balance = next((b for b in account_balances if b.get('account', {}).get('accountType', {}).get('text') == 'Girokonto'), account_balances[0])
            account_id = selected_balance.get("accountId")
            iban = selected_balance.get("account", {}).get("iban")
            
            logger.info(f"Hole Umsätze für IBAN {iban} von {start_date} bis {end_date}...")

            # Umsätze abrufen
            tx_url = f"{self.base_url}/api/banking/v1/accounts/{account_id}/transactions"
            
            transactions = []
            paging_first = 0
            has_more = True

            self.fill_transactions(end_date, has_more, paging_first, start_date, transactions, tx_url)
            
            return transactions
        except Exception as e:
            logger.exception(f"Allgemeiner Fehler beim Abrufen der Bankumsätze (REST): {str(e)}")
            return []

    def fill_transactions(self, end_date, has_more, paging_first, start_date, transactions, tx_url):
        while has_more:
            params = {
                "paging-first": paging_first,
                "transactionState": "BOOKED"
            }

            time.sleep(1.5 ** random.randint(1, 5) + 1)

            # Retry-Logik für 429 Fehler
            max_retries = 5
            for attempt in range(max_retries):
                tx_resp = self.session.get(tx_url, params=params, headers=self._get_headers())
                if tx_resp.status_code == 429:
                    wait_time = 1.5 ** attempt + 1
                    logger.warning(f"429 Too Many Requests beim Abrufen der Umsätze. Warte {wait_time:.1f}s (Versuch {attempt + 1}/{max_retries})...")
                    time.sleep(wait_time)
                    continue
                break

            if tx_resp.status_code != 200:
                logger.error(f"Fehler beim Abrufen der Umsätze: {tx_resp.status_code}")
                break

            data = tx_resp.json()
            raw_transactions = data.get("values", [])

            if not raw_transactions:
                break

            has_more = self.filter_transactions(end_date, has_more, raw_transactions, start_date, transactions)

            if has_more:
                paging_info = data.get("paging", {})
                matches = paging_info.get("matches", 0)
                paging_first += len(raw_transactions)

                if paging_first >= matches:
                    has_more = False

    def filter_transactions(self, end_date, has_more, raw_transactions, start_date, transactions) -> Any:
        for tx in raw_transactions:
            booking_date_data = tx.get("bookingDate")
            if not booking_date_data:
                continue

            if isinstance(booking_date_data, dict):
                booking_date_str = booking_date_data.get("date")
            else:
                booking_date_str = booking_date_data

            if not booking_date_str:
                continue

            booking_date = datetime.strptime(booking_date_str, "%Y-%m-%d").date()

            # Da absteigend sortiert: Wenn Datum < start_date, sind wir fertig
            if booking_date < start_date:
                has_more = False
                break

            # Nur innerhalb des Zeitraums (end_date inclusive)
            if booking_date > end_date:
                has_more = False
                break

            amount_data = tx.get("amount")
            if isinstance(amount_data, dict):
                amount = float(amount_data.get("value", 0))
            else:
                # Fallback für den Fall, dass amount direkt ein String oder Zahl ist
                try:
                    amount = float(amount_data)
                except (TypeError, ValueError):
                    amount = 0

            # Nur Haben-Buchungen (Geldeingang)
            if amount < 0:
                continue

            payee_iban, payee_name = self.get_payer_info(tx)

            transactions.append({
                'amount': amount,
                'currency': amount_data.get("unit") if isinstance(amount_data, dict) else None,
                'date': booking_date_str,
                'payee_name': payee_name,
                'payee_iban': payee_iban,
                'purpose': tx.get("remittanceInfo", "").replace("\n", " "),
                'raw': tx
            })
        return has_more

    def get_payer_info(self, tx) -> Any:
        # Versuche Name und IBAN des Absenders zu extrahieren
        remitter = tx.get("remitter")
        if isinstance(remitter, dict):
            payee_name = remitter.get("holderName", "Unbekannt")
            payee_iban = remitter.get("iban", "")
        else:
            # Fallback falls remitter direkt ein String oder anders strukturiert ist
            payee_name = str(remitter) if remitter else "Unbekannt"
            payee_iban = ""
        return payee_iban, payee_name
