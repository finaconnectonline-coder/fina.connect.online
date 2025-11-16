import requests
import urllib3
import logging

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# KONFIGURACIJA
URL = "https://cistest.apis-it.hr:8509/FiskalizacijaService-Eprod"
CERT = ("/home/dzokic/broker_app/certs/konjik_javni_certifikat.pem", 
        "/home/dzokic/broker_app/certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem")

def test_raw_echo():
    # PLAN H: Najjednostavniji mogući XML bez ikakvih razmaka viška
    xml_envelope = """<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:tns="http://www.apis-it.hr/fin/2012/types/f73">
    <soapenv:Body>
        <tns:EchoRequest>TEST</tns:EchoRequest>
    </soapenv:Body>
</soapenv:Envelope>"""

    # Zaglavlja točno kao u dokumentaciji
    headers = {
        "Content-Type": "text/xml; charset=utf-8",
        "Content-Length": str(len(xml_envelope.encode('utf-8'))),
        "SOAPAction": "http://e-porezna.porezna-uprava.hr/fiskalizacija/2012/services/FiskalizacijaService/echo"
    }

    print("--- Šaljem PLAN H Echo zahtjev ---")
    try:
        response = requests.post(
            URL, 
            data=xml_envelope.encode('utf-8'), 
            headers=headers, 
            cert=CERT, 
            verify=False, 
            timeout=15
        )
        
        print(f"STATUS: {response.status_code}")
        print("ODGOVOR SERVERA:")
        print(response.text)
        print("---------------------------------------------------")

    except Exception as e:
        print(f"GREŠKA: {e}")

if __name__ == "__main__":
    test_raw_echo()
