import logging
from requests import Session
from zeep import Client, Transport
import urllib3

# Isključujemo SSL upozorenja
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- KONFIGURACIJA ---
# 1. Lokalna putanja do WSDL-a
WSDL_FILE = "/home/dzokic/broker_app/wsdl/FiskalizacijaService.wsdl"

# 2. Prava adresa servisa (ona koja je radila s CURL-om)
# Ovo je bitno jer WSDL možda sadrži staru adresu.
SERVICE_URL = "https://cistest.apis-it.hr:8509/FiskalizacijaService-Eprod"

# 3. Certifikati
CERT = ("/home/dzokic/broker_app/certs/konjik_javni_certifikat.pem", 
        "/home/dzokic/broker_app/certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem")

def test_local_wsdl():
    logger.info("--- POČETAK LOKALNOG WSDL TESTA ---")
    
    try:
        # Priprema transporta s certifikatima
        session = Session()
        session.cert = CERT
        session.verify = False
        transport = Transport(session=session, timeout=20)

        # Učitavanje WSDL-a s diska
        logger.info(f"Čitam WSDL iz datoteke: {WSDL_FILE}")
        client = Client(wsdl=WSDL_FILE, transport=transport)
        logger.info("✅ WSDL uspješno pročitaj i parsiran!")

        # --- KLJUČNI DIO: Forsiranje prave adrese ---
        # Kreiramo servis koji gleda na točnu URL adresu
        service = client.create_service(
            '{http://www.apis-it.hr/fin/2012/services/FiskalizacijaService}FiskalizacijaService',
            SERVICE_URL
        )
        logger.info(f"Servis konfiguriran na adresu: {SERVICE_URL}")

        # Slanje ECHO poruke
        logger.info("Šaljem Echo poruku...")
        response = service.echo("Javlja li se FINA lokalno?")
        
        logger.info("🎉 ODGOVOR PRIMLJEN!")
        print(f"\nFINA ODGOVORIO: {response}\n")

    except Exception as e:
        logger.error(f"💥 GREŠKA: {e}")

if __name__ == "__main__":
    test_local_wsdl()
