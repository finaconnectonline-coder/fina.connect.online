import os
from jinja2 import Environment, FileSystemLoader

# 1. Postavljanje Jinja2 okruženja
# Pretpostavljamo da je 'templates' mapa na ovoj putanji. Prilagodite ako je drugačije.
template_dir = '/home/dzokic/templates/ubl'
env = Environment(loader=FileSystemLoader(template_dir))
template = env.get_template('invoice.xml')

# 2. Lažni podaci (Mockup) - ovo inače dolazi iz vaše baze
# Podaci su uzeti iz vašeg PDF primjera (Racun_2025-11-0001.pdf)
context = {
    "racun": {
        "broj_racuna": "2025-11-0001",
        "datum_izdavanja": "2025-11-07",  # Format YYYY-MM-DD
        "datum_dospijeca": "2025-11-07",
        "valuta": "EUR",
        # Iznosi iz PDF-a
        "ukupno_bez_pdv": "1134.00",
        "ukupno_pdv": "283.50",
        "ukupno_sa_pdv": "1417.50",
        "ukupno_za_platiti": "1417.50",
        "porezne_stavke": [
            {
                "oznaka": "S",        # Standardna stopa
                "postotak": "25.00",  # HR PDV
                "osnovica": "1134.00",
                "iznos": "283.50"
            }
        ],
        "stavke": [
            {
                # Stavka 1 iz PDF-a
                "opis": "Evidencija radnog vremena za period od 21.10.2025 do 27.10.2025.",
                "naziv": "Evidencija rada", # Skraćeni naziv
                "kolicina": "1.00",
                "jedinica_mjere_kod": "H87", # H87 = komad/paušal (često se koristi za 'kom')
                "cijena_jedinicna": "1134.00",
                "ukupno_redak": "1134.00",
                "porez_oznaka": "S",
                "porez_postotak": "25.00"
            }
        ]
    },
    "izdavatelj": {
        # Podaci Viskovic BAU iz PDF-a
        "naziv": "Viskovic BAU",
        "naziv_registrirani": "Viskovic BAU", # Puni pravni naziv
        "adresa_ulica": "Bongert 13",
        "grad": "Herrenberg",
        "postanski_broj": "71083",
        "drzava_kod": "DE", # Njemačka adresa u PDF-u? (Treba provjeriti točnost)
        "oib": "12345678901", # Ovdje ide pravi OIB (VAT ID)
        "iban": "DE10603400710803121300"
    },
    "kupac": {
        # Podaci Jan Platter iz PDF-a
        "naziv": "Jan Platter",
        "naziv_registrirani": "Jan Platter",
        "adresa_ulica": "Landshausweg 81",
        "grad": "Weil in Schönbuch",
        "postanski_broj": "71093",
        "drzava_kod": "DE",
        "oib": "56447032919"
    }
}

# 3. Generiranje XML-a
try:
    xml_output = template.render(context)
    
    # Spremanje rezultata u datoteku za provjeru
    output_path = '/home/dzokic/broker_app/test_invoice_output.xml'
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(xml_output)
        
    print(f"✅ USPJEH! XML je generiran i spremljen na: {output_path}")
    print("Sada možete preuzeti tu datoteku i pregledati je.")

except Exception as e:
    print(f"❌ GREŠKA pri generiranju: {e}")
