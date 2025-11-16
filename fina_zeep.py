import logging
from requests import Session
from zeep import Client, Transport
from zeep.cache import SqliteCache
import urllib3

# Isključujemo SSL upozorenja (samo za test)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Logging da vidimo što se događa
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- KONFIGURACIJA ---
# WSDL je "uputstvo" koje FINA server objavljuje.
# Obično je na istoj adresi kao servis + "?wsdl"
WSDL_URL = "https://cistest.apis-it.hr:8509/FiskalizacijaService-Eprod?wsdl"

# Naši certifikati
CERT = ("/home/dzokic/broker_app/certs/konjik_javni_certifikat.pem", 
        "/home/dzokic/broker_app/certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem")

def test_fina_echo():
    logger.info("--- POČETAK ZEEP TESTA ---")
    
    try:
        # 1. Priprema transporta s našim certifikatima
        session = Session()
        session.cert = CERT
        session.verify = False # Za testnu okolinu često treba false ako nemamo njihov CA
        
        # Dodajemo default timeout da ne visi vječno
        transport = Transport(session=session, timeout=20, operation_timeout=20)

        # 2. Kreiranje klijenta (ovo automatski čita WSDL s FINA servera)
        logger.info(f"Spajam se na WSDL: {WSDL_URL}")
        # Koristimo cache da ne skidamo WSDL svaki put
        client = Client(WSDL_URL, transport=transport) 
        
        logger.info("✅ WSDL uspješno učitan! FINA nas vidi.")

        # 3. Slanje ECHO poruke
        # Zeep zna da postoji funkcija 'Echo' jer je pročitao u WSDL-u
        logger.info("Šaljem Echo poruku...")
        response = client.service.Echo("Javlja li se FINA preko Zeepa?")
        
        logger.info("🎉 ODGOVOR PRIMLJEN!")
        print(f"\nFINA KAŽE: {response}\n")

    except Exception as e:
        logger.error(f"💥 GREŠKA: {e}")
        # Ako je greška XML parsiranja, ispiši detalje ako postoje
        if hasattr(e, 'content'):
             logger.error(f"Sadržaj greške: {e.content}")

if __name__ == "__main__":
    test_fina_echo()
