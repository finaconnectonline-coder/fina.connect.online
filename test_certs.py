import os
from lxml import etree
import xmlsec

# Putanje do tvojih certifikata
KEY_FILE = "certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem"
CERT_FILE = "certs/konjik_javni_certifikat.pem"

def test_loading():
    print(f"--- TESTIRANJE UČITAVANJA CERTIFIKATA ---")
    
    # 1. Provjera postoje li datoteke
    if not os.path.exists(KEY_FILE):
        print(f"❌ GREŠKA: Ne vidim datoteku ključa: {KEY_FILE}")
        return
    if not os.path.exists(CERT_FILE):
        print(f"❌ GREŠKA: Ne vidim datoteku certifikata: {CERT_FILE}")
        return
    print("✅ Datoteke fizički postoje.")

    try:
        # 2. Inicijalizacija xmlsec biblioteke
        # Ovo je kritično - često zna pucati ako fale sistemski paketi
        xmlsec.init() 
        
        # 3. Pokušaj učitavanja PRIVATNOG KLJUČA
        # Koristimo KeyFormat.PEM jer pretpostavljamo da je PEM format (tekstualni)
        key = xmlsec.Key.from_file(KEY_FILE, xmlsec.KeyFormat.PEM, password=None)
        print("✅ Privatni ključ uspješno učitan (nije tražio lozinku, odlično!).")

        # 4. Pokušaj učitavanja JAVNOG CERTIFIKATA u taj isti ključ
        # Ovo provjerava jesu li par (matematički povezani)
        key.load_cert_from_file(CERT_FILE, xmlsec.KeyFormat.PEM)
        print("✅ Javni certifikat uspješno povezan s ključem.")

        print("\n🎉 ZAKLJUČAK: Certifikati su ispravni i spremni za potpisivanje!")

    except xmlsec.Error as e:
        print(f"\n❌ GREŠKA KOD XMLSEC: {e}")
        print("Mogući uzroci: kriva lozinka (ako ipak treba), krivi format datoteke, ili nepodudarajući par ključ/certifikat.")
    except Exception as e:
        print(f"\n❌ NEOČEKIVANA GREŠKA: {e}")
    finally:
        # Uvijek počisti za sobom
        xmlsec.shutdown()

if __name__ == "__main__":
    test_loading()
