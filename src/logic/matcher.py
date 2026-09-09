import re
import logging

logger = logging.getLogger(__name__)

class MatchResult:
    def __init__(self, transaction, invoice=None, status='no_match', reason=None):
        self.transaction = transaction
        self.invoice = invoice
        self.status = status # 'exact', 'fallback', 'ambiguous', 'no_match'
        self.reason = reason

class Matcher:
    def __init__(self, invoices):
        self.invoices = invoices

    def find_matches(self, transactions):
        results = []
        for tx in transactions:
            results.append(self.match_transaction(tx))
        return results

    def match_transaction(self, tx):
        amount = tx['amount']
        purpose = tx.get('purpose', '') or ''
        payee_name = tx.get('payee_name', '') or ''
        payee_iban = tx.get('payee_iban', '') or ''

        # 1. Versuch: Exakter Betrag + Rechnungsnummer im Verwendungszweck
        potential_invoices = [inv for inv in self.invoices if float(inv['total']) == amount]
        
        if not potential_invoices:
            return MatchResult(tx, status='no_match', reason="Keine Rechnung mit diesem Betrag gefunden.")

        # Suche nach Rechnungsnummern in purpose
        matches_by_number = []
        for inv in potential_invoices:
            inv_number = inv['invoice_number']
            # Einfache Suche: Ist die Rechnungsnummer im Verwendungszweck enthalten?
            if inv_number.lower() in purpose.lower():
                matches_by_number.append(inv)

        if len(matches_by_number) == 1:
            return MatchResult(tx, matches_by_number[0], status='exact')
        elif len(matches_by_number) > 1:
            return MatchResult(tx, status='ambiguous', reason=f"Mehrere Rechnungen mit Nummerntreffer: {[i['invoice_number'] for i in matches_by_number]}")

        # 2. Fallback: Betrag + Kundenname/IBAN
        matches_by_customer = []
        for inv in potential_invoices:
            customer_name = inv.get('customer_name', '')
            # Hier könnte man noch tiefer gehen und IBANs aus Zoho-Kontakten laden, 
            # falls diese dort hinterlegt sind. Fürs erste nutzen wir den Namen.
            if customer_name.lower() in payee_name.lower() or payee_name.lower() in customer_name.lower():
                matches_by_customer.append(inv)
        
        if len(matches_by_customer) == 1:
            return MatchResult(tx, matches_by_customer[0], status='fallback')
        elif len(matches_by_customer) > 1:
            return MatchResult(tx, status='ambiguous', reason=f"Eindeutiger Betrag, aber mehrere Kunden-Matches: {[i['customer_name'] for i in matches_by_customer]}")

        # Wenn wir hier sind, haben wir zwar Rechnungen mit dem Betrag, aber keine Zuordnung
        if len(potential_invoices) == 1:
            # Wenn es nur EINE Rechnung mit diesem Betrag gibt, könnten wir sie als Fallback nehmen?
            # Der User sagte: "Fallbeispiel Betrag + Kundenname/IBAN abgleichen"
            # Ich bleibe vorsichtig und markiere es als ambiguous, wenn Name nicht passt.
            return MatchResult(tx, status='ambiguous', reason=f"Betrag passt zu Rechnung {potential_invoices[0]['invoice_number']}, aber Name/Verwendungszweck nicht eindeutig.")
        
        return MatchResult(tx, status='ambiguous', reason=f"Betrag passt zu mehreren Rechnungen ({[i['invoice_number'] for i in potential_invoices]}), aber kein Name/Nummer Treffer.")
