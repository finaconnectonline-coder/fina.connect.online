#!/home/dzokic/broker_app/venv/bin/python3
# -*- coding: utf-8 -*-

"""
FINA Connect - Skripta za provjeru statusa eRačina
==================================================
Verzija 2.5: Privremeno isključena SSL verifikacija servera
             (session.verify = False) SAMO ZA TESTIRANJE
             na 'prez.fina.hr' serveru.
"""

import sqlite3
import zeep
import logging
from zeep.transports import Transport
from zeep.exceptions import Fault
from pathlib import Path
from datetime import datetime
from requests import Session

#
# --- NOVI DODATAK: Utišavanje "InsecureRequestWarning" ---
# Budući da ćemo isključiti verifikaciju, ovo će spriječiti 
# da nam konzola bude puna upozorenja.
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# --- KRAJ DODATKA ---
#

# --- KONFIGURACIJA ---
# Molimo uredite ove putanje i vrijednosti

# 1. Apsolutna putanja do direktorija aplikacije
APP_DIR = Path('/home/dzokic/broker_app')

# 2. Putanja do vaše SQLite baze
DB_PATH = APP_DIR / 'broker.db'

# 3. Putanje do FINA certifikata (iz vašeg 'ls -l certs/' ispisa)
CERT_FILE = APP_DIR / 'certs' / 'fina_client.crt'  # (Ovo je sada OK)
KEY_FILE = APP_DIR / 'certs' / 'fina_client.key'    # (Ovo je sada OK)

# OVO VIŠE NIJE BITNO, JER JE VERIFIKACIJA ISKLJUČENA
CA_BUNDLE = APP_DIR / 'certs' / 'fina_bundle.pem'

# 4. FINA Web Servis WSDL URL (Testni poslužitelj)
FINA_WSDL_URL = 'https://prez.fina.hr/B2GFinaInvoiceWebService/services/B2GFinaInvoiceWebService?wsdl' # [PROVJERI ME]

# --- KRAJ KONFIGURACIJE ---

# Postavljanje logiranja
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
log = logging.getLogger('zeep')
log.setLevel(logging.INFO)

def connect_db():
    """Stvara konekciju na SQLite bazu."""
    try:
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        log.info(f"Uspješno spojen na bazu: {DB_PATH}")
        return conn
    except sqlite3.Error as e:
        log.error(f"Greška pri spajanju na bazu: {e}")
        return None

def get_broker_config(db_conn):
    """Dohvaća konfiguraciju posrednika (OIB, Ime) iz baze."""
    try:
        cursor = db_conn.cursor()
        cursor.execute("SELECT broker_oib, broker_name FROM broker_config WHERE id = 1")
        config = cursor.fetchone()
        if config and config['broker_oib'] and config['broker_oib'] != '12345678901':
            log.info(f"Učitani podaci posrednika: {config['broker_name']} (OIB: {config['broker_oib']})")
            return config
        else:
            log.error("Podaci o posredniku (OIB) nisu postavljeni u 'broker_config' tablici! Molimo popunite formu u Admin Panelu.")
            return None
    except sqlite3.Error as e:
        log.error(f"Greška pri dohvaćanju konfiguracije posrednika: {e}")
        return None

def get_pending_invoices(db_conn):
    """Dohvaća sve račune koji čekaju provjeru statusa."""
    try:
        cursor = db_conn.cursor()
        final_statuses = ('ISPORUČENO', 'ODBIJENO', 'GREŠKA')
        query = f"SELECT id, fina_message_id FROM sent_invoices WHERE status NOT IN ({','.join('?' for _ in final_statuses)})"
        cursor.execute(query, final_statuses)
        invoices = cursor.fetchall()
        log.info(f"Pronađeno {len(invoices)} računa za provjeru statusa.")
        return invoices
    except sqlite3.Error as e:
        log.error(f"Greška pri dohvaćanju računa iz baze: {e}")
        return []

def update_invoice_status(db_conn, invoice_id, new_status, error_msg=None):
    """Ažurira status računa u bazi."""
    try:
        cursor = db_conn.cursor()
        query = """
            UPDATE sent_invoices
            SET status = ?, error_message = ?, status_updated_at = ?
            WHERE id = ?
        """
        timestamp = datetime.now()
        cursor.execute(query, (new_status, error_msg, timestamp, invoice_id))
        db_conn.commit()
        log.info(f"Ažuriran račun ID {invoice_id}. Novi status: {new_status}")
    except sqlite3.Error as e:
        log.error(f"Greška pri ažuriranju statusa za račun ID {invoice_id}: {e}")

def create_soap_client():
    """Inicijalizira Zeep SOAP klijent s FINA certifikatima."""
    try:
        session = Session()
        
        #
        # --- MODIFICIRANA LINIJA (BYPASS) ---
        # Govorimo Pythonu da NE provjerava certifikat servera.
        session.verify = False 
        # --- KRAJ MODIFIKACIJE ---
        
        # Ovdje se predstavljamo FINA-i s našim certifikatom
        session.cert = (str(CERT_FILE), str(KEY_FILE)) 

        transport = Transport(session=session)
        client = zeep.Client(FINA_WSDL_URL, transport=transport)
        log.info(f"SOAP klijent uspješno kreiran za {FINA_WSDL_URL}")
        return client
    except Exception as e:
        log.error(f"Greška pri kreiranju SOAP klijenta: {e}")
        log.error(f"Provjerite jesu li .crt i .key ispravni i je li FINA WSDL URL točan.")
        return None

def check_fina_status(client, fina_message_id, broker_oib):
    """Poziva FINA GetB2BOutgoingInvoiceStatus web servis."""
    
    try:
        request_data = {
            'HeaderSupplier': {
                'MessageID': f"status-{fina_message_id}-{datetime.now().timestamp()}",
                'SupplierID': broker_oib, 
                'MessageType': '9011'
            },
            'Data': {
                'B2BOutgoingInvoiceStatus': {
                    'MessageID': fina_message_id
                }
            }
        }
        
        response = client.service.GetB2BOutgoingInvoiceStatus(request_data)

        if response and response.Data and response.Data.B2BOutgoingInvoiceStatus:
            status_info = response.Data.B2BOutgoingInvoiceStatus
            new_status = status_info.InvoiceStatus
            error_msg = status_info.ErrorMessage if hasattr(status_info, 'ErrorMessage') else None
            return new_status, error_msg
        else:
            log.warning(f"FINA vratila neočekivan odgovor za {fina_message_id}")
            return None, "Neočekivan odgovor od FINA-e"

    except Fault as fault:
        log.error(f"SOAP Greška za {fina_message_id}: {fault.message}")
        return 'GREŠKA', fault.message
    except Exception as e:
        log.error(f"Opća greška za {fina_message_id}: {e}")
        return 'GREŠKA', str(e)

def main():
    log.info("=== Pokretanje skripte za provjeru statusa ===")
    
    db_conn = connect_db()
    if not db_conn:
        return

    config = get_broker_config(db_conn)
    if not config:
        db_conn.close()
        return
    
    VAS_POSREDNIK_OIB = config['broker_oib']

    soap_client = create_soap_client()
    if not soap_client:
        db_conn.close()
        return

    invoices_to_check = get_pending_invoices(db_conn)
    if not invoices_to_check:
        log.info("Nema računa za provjeru. Završavam.")
        db_conn.close()
        return

    for invoice in invoices_to_check:
        invoice_id = invoice['id']
        fina_msg_id = invoice['fina_message_id']
        
        if not fina_msg_id:
            log.warning(f"Račun ID {invoice_id} nema FINA Message ID, preskačem.")
            update_invoice_status(db_conn, invoice_id, 'GREŠKA', 'Nedostaje FINA Message ID')
            continue
        
        log.info(f"Provjeravam status za račun ID {invoice_id} (FINA ID: {fina_msg_id})...")
        new_status, error_msg = check_fina_status(soap_client, fina_msg_id, VAS_POSREDNIK_OIB)

        if new_status:
            update_invoice_status(db_conn, invoice_id, new_status, error_msg)
        else:
            log.warning(f"Nije dobiven novi status za račun ID {invoice_id}.")

    db_conn.close()
    log.info("=== Skripta za provjeru statusa završila ===")

if __name__ == "__main__":
    main()
