import os
import logging
from lxml import etree
from signxml import XMLSigner, methods
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from cryptography.hazmat.backends import default_backend

# --- KONSTANTE PUTA DO CERTIFIKATA ---
# Pretpostavlja da je ova skripta u 'services' direktoriju, a 'certs' je pored 'broker_app'
# Prilagodite ovo ako je struktura drugačija.
# Ova putanja pretpostavlja: /home/dzokic/broker_app/services/signing_service.py
APP_DIR = os.path.dirname(os.path.abspath(__file__)) 
CERT_DIR = os.path.join(os.path.dirname(APP_DIR), "certs") # Idemo jedan nivo gore do 'broker_app' pa u 'certs'

# Ako su 'certs' i 'services' OBA unutar 'broker_app'
# koristite ovu liniju umjesto gornje dvije:
# APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# CERT_DIR = os.path.join(APP_DIR, "certs")


PRIVATE_KEY_PATH = os.path.join(CERT_DIR, "konjik_privatni_kljuc_DEKRIPTIRAN.pem")
PUBLIC_CERT_PATH = os.path.join(CERT_DIR, "konjik_javni_certifikat.pem")

# Provjera putanja (za debugiranje)
# print(f"APP_DIR: {APP_DIR}")
# print(f"CERT_DIR: {CERT_DIR}")
# print(f"PRIVATE_KEY_PATH: {PRIVATE_KEY_PATH}")


logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s')
log = logging.getLogger(__name__)

class XmlSigningService:
    """
    Servis za digitalno potpisivanje (XML-DSig) e-Računa.
    """

    def __init__(self):
        log.info("Inicijalizacija XmlSigningService...")
        try:
            # Koristimo apsolutne putanje koje smo definirali gore
            log.info(f"Učitavanje privatnog ključa s putanje: {PRIVATE_KEY_PATH}")
            with open(PRIVATE_KEY_PATH, "rb") as f:
                self.private_key = load_pem_private_key(
                    f.read(),
                    password=None, 
                    backend=default_backend()
                )

            log.info(f"Učitavanje javnog certifikata s putanje: {PUBLIC_CERT_PATH}")
            with open(PUBLIC_CERT_PATH, "r") as f:
                self.public_cert = f.read()

            log.info("Certifikati uspješno učitani.")

        except FileNotFoundError as e:
            log.error(f"KRITIČNA GREŠKA: Certifikat nije pronađen!")
            log.error(f"Pokušao učitati: {e.filename}")
            log.error("Provjerite jesu li putanje na vrhu skripte (CERT_DIR) ispravne.")
            raise
        except Exception as e:
            log.error(f"Greška pri učitavanju certifikata: {e}")
            raise

    def sign_ubl_invoice(self, xml_string_content: str) -> str:
        """
        Potpisuje XML string (UBL račun) i vraća potpisani XML string.
        """

        log.info("Pokrećem potpisivanje XML-a...")

        # 1. Parsiraj XML
        parser = etree.XMLParser(remove_blank_text=True)
        xml_bytes = xml_string_content.encode('utf-8')
        root = etree.fromstring(xml_bytes, parser=parser)

        # 2. Inicijaliziraj potpisnika
        signer = XMLSigner(
            method=methods.enveloped,
            digest_algorithm='sha256',
            c14n_algorithm='http://www.w3.org/2001/10/xml-exc-c14n#'
        )

        # 3. Potpiši XML
        signed_root = signer.sign(
            root,
            key=self.private_key,
            cert=self.public_cert
        )

        log.info("XML uspješno potpisan.")

        # 4. Vrati potpisani XML kao string
        return etree.tostring(signed_root, pretty_print=False, encoding="unicode")

# --- Blok za Testiranje ---
if __name__ == "__main__":

    # Definiramo testni XML ovdje da budemo sigurni
    test_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2">
        <ID>TEST-123</ID>
        <IssueDate>2025-11-05</IssueDate>
        <ContractDocumentReference>
            <ID>Ugovor-456</ID>
        </ContractDocumentReference>
    </Invoice>"""

    print("==========================================")
    print("--- POKREĆEM TEST SERVISA ZA POTPISIVANJE ---")
    print("==========================================")

    # Sav kod unutar "if" bloka mora biti uvučen s 4 razmaka
    try:
        # Pretpostavka je da je klasa 'XmlSigningService' definirana iznad
        service = XmlSigningService() 

        print("\n--- XML PRIJE POTPISIVANJA ---")
        print(test_xml)

        potpisani_xml = service.sign_ubl_invoice(test_xml)

        print("\n--- XML NAKON POTPISIVANJA ---")
        print(potpisani_xml)

        #
        # =========================================================
        # ISPRAVLJENI UVJET (s 'ds:')
        # =========================================================
        #
        if "<ds:Signature" in potpisani_xml and "<ds:X509Certificate>" in potpisani_xml:
            print("\n==========================================")
            print("--- TEST USPJEŠAN! ---")
            print("==========================================")
        else:
            print("\n==========================================")
            print("--- TEST NEUSPJEŠAN! (Potpis nije pronađen) ---")
            print("==========================================")

    except Exception as e:
        print(f"\n==========================================")
        print(f"--- TEST NEUSPJEŠAN! (Dogodila se greška) ---")
        print(f"GREŠKA: {e}")
        print("==========================================")
