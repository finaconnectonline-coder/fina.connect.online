import requests
import urllib3
import logging
import uuid
from datetime import datetime
from lxml import etree
import xmlsec

# Isključujemo SSL upozorenja
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

# --- KONFIGURACIJA ---
URL = "https://cistest.apis-it.hr:8509/FiskalizacijaService-Eprod"
KEY_FILE = "/home/dzokic/broker_app/certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem"
CERT_FILE = "/home/dzokic/broker_app/certs/konjik_javni_certifikat.pem"

# FINA Namespaces
NS = {
    'tns': 'http://www.apis-it.hr/fin/2012/types/f73',
    'soapenv': 'http://schemas.xmlsoap.org/soap/envelope/',
    'ds': 'http://www.w3.org/2000/09/xmldsig#'
}

def generate_test_invoice_xml():
    # 1. Kreiramo osnovni element RacunZahtjev
    zahtjev = etree.Element(f"{{{NS['tns']}}}RacunZahtjev", nsmap=NS)
    zahtjev_id = f"req-{uuid.uuid4()}"
    zahtjev.set("Id", zahtjev_id)

    # 2. Zaglavlje
    zaglavlje = etree.SubElement(zahtjev, f"{{{NS['tns']}}}Zaglavlje")
    etree.SubElement(zaglavlje, f"{{{NS['tns']}}}IdPoruke").text = str(uuid.uuid4())
    etree.SubElement(zaglavlje, f"{{{NS['tns']}}}DatumVrijeme").text = datetime.now().strftime("%d.%m.%YT%H:%M:%S")

    # 3. Racun (Minimalni podaci za test da prođe shemu)
    racun = etree.SubElement(zahtjev, f"{{{NS['tns']}}}Racun")
    etree.SubElement(racun, f"{{{NS['tns']}}}Oib").text = "02994650199" # OIB iz tvog certifikata
    etree.SubElement(racun, f"{{{NS['tns']}}}USustPdv").text = "true"
    etree.SubElement(racun, f"{{{NS['tns']}}}DatVrijeme").text = datetime.now().strftime("%d.%m.%YT%H:%M:%S")
    etree.SubElement(racun, f"{{{NS['tns']}}}OznSlijed").text = "P"

    br_rac = etree.SubElement(racun, f"{{{NS['tns']}}}BrRac")
    etree.SubElement(br_rac, f"{{{NS['tns']}}}BrOznRac").text = "1"
    etree.SubElement(br_rac, f"{{{NS['tns']}}}OznPosPr").text = "POSL1"
    etree.SubElement(br_rac, f"{{{NS['tns']}}}OznNapUr").text = "1"

    etree.SubElement(racun, f"{{{NS['tns']}}}IznosUkupno").text = "125.00"
    etree.SubElement(racun, f"{{{NS['tns']}}}NacinPlac").text = "G"
    etree.SubElement(racun, f"{{{NS['tns']}}}OibOper").text = "02994650199"
    # Dummy ZKI (32 znaka) - FINA će ovo odbiti kao "neispravan ZKI", ali to znači da je PRIMILA poruku!
    etree.SubElement(racun, f"{{{NS['tns']}}}ZastKod").text = "00000000000000000000000000000000"
    etree.SubElement(racun, f"{{{NS['tns']}}}NakDost").text = "false"

    return zahtjev, zahtjev_id

def sign_request(zahtjev_element, zahtjev_id):
    xmlsec.init()
    # Standardni XAdES/XMLDsig potpis za FINU
    signature = xmlsec.template.create(
        zahtjev_element,
        xmlsec.Transform.EXCL_C14N,
        xmlsec.Transform.RSA_SHA1, # FINA često koristi SHA1 za potpisivanje na starim servisima
        ns="ds"
    )
    zahtjev_element.append(signature)
    ref = xmlsec.template.add_reference(signature, xmlsec.Transform.SHA1, uri=f"#{zahtjev_id}")
    xmlsec.template.add_transform(ref, xmlsec.Transform.ENVELOPED)
    xmlsec.template.add_transform(ref, xmlsec.Transform.EXCL_C14N)
    key_info = xmlsec.template.ensure_key_info(signature)
    xmlsec.template.add_x509_data(key_info)

    ctx = xmlsec.SignatureContext()
    ctx.key = xmlsec.Key.from_file(KEY_FILE, xmlsec.KeyFormat.PEM)
    ctx.key.load_cert_from_file(CERT_FILE, xmlsec.KeyFormat.PEM)
    ctx.sign(signature)
    xmlsec.shutdown()
    return zahtjev_element

def send_test():
    print("--- POČETAK INTEGRACIJSKOG TESTA (FISKALIZACIJA) ---")
    try:
        print("1. Generiram i potpisujem XML...")
        zahtjev_xml, zahtjev_id = generate_test_invoice_xml()
        signed_zahtjev = sign_request(zahtjev_xml, zahtjev_id)
        # Bitno: FINA ne voli XML deklaraciju unutar SOAP body-a
        signed_xml_str = etree.tostring(signed_zahtjev, encoding='UTF-8').decode('utf-8')

        soap_envelope = f"""<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">
    <soapenv:Body>
        {signed_xml_str}
    </soapenv:Body>
</soapenv:Envelope>"""

        print(f"3. Šaljem na FINU ({URL})...")
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": "http://e-porezna.porezna-uprava.hr/fiskalizacija/2012/services/FiskalizacijaService/racuni"
        }
        
        # Koristimo tuple za certifikate (cert, key)
        response = requests.post(URL, data=soap_envelope.encode('utf-8'), headers=headers, cert=(CERT_FILE, KEY_FILE), verify=False, timeout=30)
        
        print(f"\nSTATUS: {response.status_code}")
        print("ODGOVOR SERVERA:")
        print(response.text)

        if response.status_code == 200:
            print("\n🎉 USPJEH! FINA JE PRIMILA RAČUN (čak i ako je vratila poslovnu grešku)!")
        elif "Fault" in response.text:
             print("\n⚠️ FINA je odbila zahtjev, ali smo barem dobili konkretan SOAP Fault!")

    except Exception as e:
        print(f"\n❌ KRITIČNA GREŠKA: {e}")

if __name__ == "__main__":
    send_test()
