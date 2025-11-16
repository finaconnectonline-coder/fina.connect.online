import csv
import os
from database import SessionLocal, KPDKlasifikacija, Base, engine

# --- POSTAVKE ---
# Ispravna putanja do CSV datoteke (kako ste naveli)
CSV_FILE_PATH = '/home/dzokic/broker_app/locales/KPD-klasifikacija-proizvoda-prema-djelatnosti.csv'

# ------------------

def import_data():
    """
    Glavna funkcija za uvoz KPD šifrarnika iz CSV datoteke u bazu.
    """

    # Provjera postoji li datoteka
    if not os.path.exists(CSV_FILE_PATH):
        print(f"GREŠKA: Datoteka nije pronađena na putanji: {CSV_FILE_PATH}")
        print("Molimo provjerite da ste datoteku 'KPD-klasifikacija-proizvoda-prema-djelatnosti.csv' prebacili na server.")
        return

    print("Povezivanje s bazom podataka 'broker.db'...")
    # Stvori sesiju baze podataka
    db = SessionLocal()

    # Brojači za statistiku
    added_count = 0
    skipped_count = 0

    try:
        print(f"Čitanje CSV datoteke: {CSV_FILE_PATH} ...")

        # Otvori CSV datoteku koristeći ; kao separator (delimiter)
        with open(CSV_FILE_PATH, mode='r', encoding='utf-8') as file:
            # Koristimo delimiter=';' kako je navedeno u CSV-u
            reader = csv.reader(file, delimiter=';')

            # Preskoči zaglavlje (header) ako postoji
            try:
                next(reader) 
                print("Preskačem zaglavlje (header) CSV datoteke...")
            except StopIteration:
                print("Datoteka je prazna.")
                return

            print("Započinjem uvoz šifri...")

            # Prođi kroz svaki red u CSV datoteci
            for row in reader:
                if not row: # Preskoči prazne redove
                    continue

                # Pretpostavljamo da je struktura: Šifra;Opis
                sifra = row[0].strip()
                opis = row[1].strip()

                if not sifra or not opis:
                    print(f"Preskačem red zbog nepotpunih podataka: {row}")
                    skipped_count += 1
                    continue

                # Provjeri postoji li šifra već u bazi
                exists = db.query(KPDKlasifikacija).filter(KPDKlasifikacija.sifra == sifra).first()

                if exists:
                    # Ako postoji, preskoči
                    skipped_count += 1
                else:
                    # Ako ne postoji, dodaj novu
                    nova_sifra = KPDKlasifikacija(
                        sifra=sifra,
                        opis=opis
                    )
                    db.add(nova_sifra)
                    added_count += 1

            # Spremi sve promjene u bazu
            print("Spremanje podataka u bazu...")
            db.commit()
            print("Uspješno spremljeno!")

    except Exception as e:
        print(f"Dogodila se greška tijekom uvoza: {e}")
        db.rollback() # Poništi sve promjene ako dođe do greške
    finally:
        db.close() # Uvijek zatvori sesiju

    print("\n--- REZULTATI UVOZA ---")
    print(f"Uspješno dodano novih šifri: {added_count}")
    print(f"Preskočeno (već postoje): {skipped_count}")
    print("--------------------------")

if __name__ == "__main__":
    # Pokreni glavnu funkciju
    import_data()
