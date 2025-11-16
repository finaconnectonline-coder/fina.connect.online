import logging.config
import requests
from zeep import Client, Transport, Settings
from zeep.plugins import HistoryPlugin
from lxml import etree
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- KONFIGURACIJA ---
WSDL_FILE = "/home/dzokic/broker_app/wsdl/FiskalizacijaService.wsdl"
SERVICE_URL = "https://cistest.apis-it.hr:8509/FiskalizacijaService-Eprod"
CERT = ("/home/dzokic/broker_app/certs/konjik_javni_certifikat.pem", 
        "/home/dzokic/broker_app/certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem")

history = HistoryPlugin()

def test_debug():
    print("--- POČETAK DEBUG TESTA (Plan F) ---")
    try:
        session = requests.Session()
        session.cert = CERT
        session.verify = False
        # DODANO: Maskiramo se kao običan browser/klijent
        session.headers.update({"User-Agent": "Mozilla/5.0 (FinaConnect Client)"})
        
        transport = Transport(session=session, timeout=20)
        # DODANO: strict=False da bude manje osjetljiv na sitne greške u FINA WSDL-u
        settings = Settings(strict=False, xml_huge_tree=True)

        client = Client(wsdl=WSDL_FILE, transport=transport, settings=settings, plugins=[history])
        
        # VRAĆENO NA ISPRAVAN BINDING
        service = client.create_service(
            '{http://www.apis-it.hr/fin/2012/services/FiskalizacijaService}FiskalizacijaService',
            SERVICE_URL
        )

        print(f"Šaljem Echo na {SERVICE_URL}...")
        try:
            response = service.echo("test") # Šaljemo samo malu slova, najjednostavnije
            print(f"\n🎉 USPJEH! FINA kaže: {response}")
        except Exception as e:
            print(f"\n(FINA vratila grešku): {e}")

        # --- ŠTO SMO POSLALI ---
        print("\n--- 📤 POSLANI XML ---")
        sent_xml = history.last_sent["envelope"]
        print(etree.tostring(sent_xml, pretty_print=True, encoding="unicode"))

        # --- ŠTO SMO PRIMILI ---
        print("\n--- 📥 PRIMLJENI ODGOVOR ---")
        if history.last_received and history.last_received["envelope"] is not None:
             print(etree.tostring(history.last_received["envelope"], pretty_print=True, encoding="unicode"))
        else:
             # Ako nije XML, možda je raw tekst greške
             print("Nije XML odgovor. Provjera raw contenta...")
             if history.last_response is not None:
                 print(history.last_response.content.decode('utf-8', errors='replace'))

    except Exception as e:
        print(f"CRITICAL ERROR: {e}")

if __name__ == "__main__":
    test_debug()
