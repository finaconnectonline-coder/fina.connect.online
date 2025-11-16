import sys
import os
from database import SessionLocal, KPDKlasifikacija, Product, Client

def populate_products():
    """
    Briše stare artikle klijenta i kreira nove iz KPD šifrarnika,
    počevši od šifre 1000.
    """
    db = SessionLocal()
    
    try:
        # 1. Pronađi testnog klijenta (prvog u bazi)
        client = db.query(Client).first()
        if not client:
            print("GREŠKA: Nema registriranih klijenata u bazi.")
            return

        print(f"Radim s klijentom: {client.name} (ID: {client.id})")

        # 2. Obriši postojeće artikle (DA KRENEMO ČISTO OD 1000)
        print("Brisanje postojećih artikala klijenta...")
        deleted = db.query(Product).filter(Product.client_id == client.id).delete()
        db.commit()
        print(f"Obrisano {deleted} starih artikala.")

        # 3. Dohvati sve KPD šifre
        kpd_entries = db.query(KPDKlasifikacija).all()
        if not kpd_entries:
            print("GREŠKA: KPD šifrarnik je prazan. Prvo pokrenite 'import_kpd.py'.")
            return
            
        print(f"Pronađeno {len(kpd_entries)} KPD šifri. Kreiram nove artikle počevši od šifre 1000...")

        # 4. Kreiraj artikle s novim šiframa
        start_code = 1000
        counter = 0
        
        for i, kpd in enumerate(kpd_entries):
            # Generiraj šifru: 1000, 1001, 1002...
            nova_sifra = str(start_code + i)
            
            new_product = Product(
                client_id=client.id,
                sifra_artikla=nova_sifra,     # NOVA ŠIFRA (1000+)
                naziv=kpd.opis[:200],         # Naziv iz KPD-a
                jedinica_mjere="kom",
                cijena_bez_pdv=100.00,        # Testna cijena
                stopa_pdv=25.0,
                kpd_sifra=kpd.sifra           # Poveznica na pravi KPD
            )
            db.add(new_product)
            counter += 1
            
            if counter % 500 == 0:
                print(f"Pripremljeno {counter} artikala...")

        # 5. Spremi sve
        print(f"Spremanje {counter} novih artikala u bazu...")
        db.commit()
        print(f"GOTOVO! Kreirani artikli od šifre {start_code} do {start_code + counter - 1}.")

    except Exception as e:
        print(f"Dogodila se greška: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    populate_products()
