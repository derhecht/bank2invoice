from abc import ABC, abstractmethod

class BankConnector(ABC):
    @abstractmethod
    def get_transactions(self, start_date, end_date):
        """
        Holt Kontoumsätze für einen bestimmten Zeitraum.
        Gibt eine Liste von Transaktions-Objekten zurück.
        """
        pass
