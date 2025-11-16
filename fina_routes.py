from fastapi import APIRouter, Depends, HTTPException, Request, Response, File, UploadFile, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
import logging
from datetime import datetime

# Importamo SessionLocal i modele
from database import SessionLocal, IzlazniRacun, Client, Partner, BrokerConfig, StavkaRacuna, SentInvoice

# Konfiguracija loggera
logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/portal/fina",
    tags=["fina"]
)

templates = Jinja2Templates(directory="templates")

# --- Lokalna get_db funkcija ---
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
# -------------------------------

# --- 1. DASHBOARD (MONITOR) ---
@router.get("/", response_class=HTMLResponse)
async def fina_monitor(request: Request, db: Session = Depends(get_db), status_message: str = None, status_message_class: str = ""):
    logger.info("FINA Monitor: Dohvaćanje računa...")
    try:
        # 1. Dohvati NAŠE interne račune (iz ERP-a)
        interni_racuni = db.query(IzlazniRacun).options(
            joinedload(IzlazniRacun.client),
            joinedload(IzlazniRacun.partner)
        ).order_by(IzlazniRacun.id.desc()).limit(20).all()
        
        # 2. Dohvati VANJSKE račune (uploadane ili preko API-ja)
        vanjski_racuni = db.query(SentInvoice).options(
             joinedload(SentInvoice.client)
        ).order_by(SentInvoice.id.desc()).limit(20).all()

        # Dohvati listu klijenata za dropdown u upload formi
        clients = db.query(Client).filter(Client.is_active == True).all()

        return templates.TemplateResponse("fina_monitor.html", {
            "request": request,
            "interni_racuni": interni_racuni,
            "vanjski_racuni": vanjski_racuni,
            "clients": clients, # Za dropdown
            "status_message": status_message,
            "status_message_class": status_message_class
        })
    except Exception as e:
        logger.error(f"FINA Monitor GREŠKA pri dohvatu: {e}")
        # Vrati prazan template s greškom da se ne sruši cijela stranica
        return templates.TemplateResponse("fina_monitor.html", {
            "request": request, "interni_racuni": [], "vanjski_racuni": [], "clients": [],
            "status_message": f"Kritična greška: {e}", "status_message_class": "danger"
        })

# --- 2. RUTA ZA GENERIRANJE XML-a (Interni) ---
@router.get("/generate-xml/{invoice_id}")
async def generate_ubl_xml(invoice_id: int, db: Session = Depends(get_db)):
    racun = db.query(IzlazniRacun).options(
            joinedload(IzlazniRacun.client).joinedload(Client.settings),
            joinedload(IzlazniRacun.partner),
            joinedload(IzlazniRacun.stavke)
        ).filter(IzlazniRacun.id == invoice_id).first()
    
    if not racun:
        raise HTTPException(status_code=404, detail="Račun nije pronađen")

    context = {
        "racun": {
            "broj_racuna": racun.broj_racuna,
            "datum_izdavanja": str(racun.datum_izdavanja),
            "datum_dospijeca": str(racun.datum_dospijeca),
            "valuta": racun.valuta,
            "oib_izdavatelja": racun.client.oib,
            "ukupno_bez_pdv": f"{racun.ukupno_bez_pdv:.2f}",
            "ukupno_pdv": f"{racun.iznos_pdv:.2f}",
            "ukupno_sa_pdv": f"{racun.ukupno_sa_pdv:.2f}",
            "ukupno_za_platiti": f"{racun.ukupno_sa_pdv:.2f}",
            "napomena": racun.napomena,
            "stavke": [],
            "porezne_stavke": [{"oznaka": "S", "postotak": "25.00", "osnovica": f"{racun.ukupno_bez_pdv:.2f}", "iznos": f"{racun.iznos_pdv:.2f}"}]
        },
        "izdavatelj": {
            "naziv": racun.client.settings.company_name if racun.client.settings else racun.client.name,
            "adresa_ulica": racun.client.settings.company_address if racun.client.settings else "",
            "grad": racun.client.settings.company_city if racun.client.settings else "",
            "postanski_broj": "", "drzava_kod": "HR",
            "oib": racun.client.oib,
            "iban": racun.client.settings.company_iban if racun.client.settings else ""
        },
        "kupac": {
            "naziv": racun.partner.naziv if racun.partner else "Nepoznat kupac",
            "adresa_ulica": racun.partner.adresa if racun.partner else "",
            "grad": racun.partner.grad if racun.partner else "",
            "postanski_broj": racun.partner.postanski_broj if racun.partner else "",
            "drzava_kod": racun.partner.drzava if racun.partner else "HR",
            "oib": racun.partner.oib if racun.partner else ""
        }
    }
    for st in racun.stavke:
        ubl_unit_code = "H87"
        if st.jedinica_mjere and st.jedinica_mjere.lower() in ['sat', 'h', 'hour', 'sati']: ubl_unit_code = "UR"
        context["racun"]["stavke"].append({
            "opis": st.opis, "naziv": st.opis[:50] if st.opis else "", "kolicina": f"{st.kolicina:.2f}",
            "jedinica_mjere_kod": ubl_unit_code, "cijena_jedinicna": f"{st.cijena_bez_pdv:.4f}",
            "ukupno_redak": f"{(st.kolicina * st.cijena_bez_pdv):.2f}", "porez_oznaka": "S", "porez_postotak": f"{st.stopa_pdv:.2f}"
        })

    return Response(content=templates.get_template("ubl/invoice.xml").render(context), media_type="application/xml")

# --- 3. NOVA RUTA: UPLOAD VANJSKOG XML-a ---
@router.post("/upload-xml")
async def upload_external_xml(
    request: Request,
    xml_file: UploadFile = File(...),
    client_id: int = Form(...),
    db: Session = Depends(get_db)
):
    try:
        content = await xml_file.read()
        # Pokušaj dekodirati kao UTF-8, ako ne ide, probaj 'cp1250' (često kod starih Windows programa)
        try:
            xml_text = content.decode('utf-8')
        except UnicodeDecodeError:
            xml_text = content.decode('cp1250', errors='replace')

        novi_vanjski = SentInvoice(
            client_id=client_id,
            client_invoice_id=f"UPLOAD-{int(datetime.now().timestamp())}", # Jedinstveni ID
            xml_content=xml_text,
            status="PRIPREMA"
        )
        db.add(novi_vanjski)
        db.commit()
        msg, cls = "XML uspješno učitan!", "success"
    except Exception as e:
        msg, cls = f"Greška: {e}", "danger"
        logger.error(msg)

    return RedirectResponse(url=f"/portal/fina?status_message={msg}&status_message_class={cls}", status_code=303)
