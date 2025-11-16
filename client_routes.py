from fastapi import APIRouter, Depends, HTTPException, Request, Response, Form, status, File, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
import logging
from datetime import datetime, date
import uuid

# Importamo modele
from database import SessionLocal, Client, SentInvoice, Partner, IzlazniRacun, StavkaRacuna # Dodani Partner, IzlazniRacun, StavkaRacuna

# Konfiguracija loggera
logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/client",
    tags=["client"]
)

templates = Jinja2Templates(directory="templates")

# --- Lokalna get_db funkcija ---
def get_db():
    from database import SessionLocal as LocalSession
    db = LocalSession()
    try:
        yield db
    finally:
        db.close()

# --- DEPENDENCY: Provjera tko je ulogiran ---
def get_logged_in_client(request: Request, db: Session = Depends(get_db)):
    from database import Client as ClientModel
    client_id = request.cookies.get("fina_client_session")
    if not client_id:
        return None
    client = db.query(ClientModel).filter(ClientModel.id == int(client_id), ClientModel.is_active == True).first()
    return client

# ==========================
# RUTE ZA PRIJAVU (LOGIN)
# ==========================

@router.get("/login", response_class=HTMLResponse)
async def client_login_page(request: Request):
    return templates.TemplateResponse("client_login.html", {"request": request})

@router.post("/login")
async def client_login_submit(
    request: Request, response: Response, oib: str = Form(...), api_key: str = Form(...), db: Session = Depends(get_db)
):
    from database import Client as ClientModel
    client = db.query(ClientModel).filter(ClientModel.oib == oib, ClientModel.api_key == api_key).first()
    
    if not client or not client.is_active:
        return templates.TemplateResponse("client_login.html", {"request": request, "error": "Neispravan OIB ili API ključ."})

    response = RedirectResponse(url="/client/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(key="fina_client_session", value=str(client.id), httponly=True, max_age=3600*24)
    logger.info(f"Klijent {client.name} (ID: {client.id}) se uspješno prijavio.")
    return response

@router.get("/logout")
async def client_logout(response: Response):
    response = RedirectResponse(url="/client/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie("fina_client_session")
    return response

# ==========================
# RUTE ZA KLIJENTSKI DASHBOARD
# ==========================

@router.get("/dashboard", response_class=HTMLResponse)
async def client_dashboard(
    request: Request, client: Client = Depends(get_logged_in_client), db: Session = Depends(get_db)
):
    from database import SentInvoice as SentInvoiceModel
    if not client:
        return RedirectResponse(url="/client/login", status_code=status.HTTP_303_SEE_OTHER)
    
    moji_racuni = db.query(SentInvoiceModel).filter(SentInvoiceModel.client_id == client.id)\
                    .order_by(SentInvoiceModel.created_at.desc()).limit(50).all()

    return templates.TemplateResponse("client_dashboard.html", {"request": request, "client": client, "racuni": moji_racuni})

# ==========================
# RUTE ZA UPLOAD VANJSKOG XML-a
# ==========================

@router.post("/upload-xml")
async def client_upload_xml(
    request: Request, client: Client = Depends(get_logged_in_client), xml_file: UploadFile = File(...), db: Session = Depends(get_db)
):
    from database import SentInvoice as SentInvoiceModel
    if not client: return RedirectResponse(url="/client/login", status_code=status.HTTP_303_SEE_OTHER)

    try:
        content = await xml_file.read()
        try: xml_text = content.decode('utf-8')
        except UnicodeDecodeError: xml_text = content.decode('cp1250', errors='replace')
        
        novi_poslani = SentInvoiceModel(
            client_id=client.id,
            client_invoice_id=xml_file.filename,
            xml_content=xml_text,
            status="PRIPREMA"
        )
        db.add(novi_poslani)
        db.commit()

        msg = f"Datoteka '{xml_file.filename}' uspješno učitana i spremna za potpisivanje!"
        cls = "success"
        
    except Exception as e:
        msg = f"Greška pri obradi datoteke: {e}"
        cls = "danger"
        logger.error(msg)
        
    return RedirectResponse(url=f"/client/dashboard?status_message={msg}&status_message_class={cls}", status_code=status.HTTP_303_SEE_OTHER)


# ==========================
# NOVE RUTE ZA RUČNI UNOS
# ==========================

@router.get("/new-invoice", response_class=HTMLResponse)
async def client_manual_invoice_page(request: Request, client: Client = Depends(get_logged_in_client), db: Session = Depends(get_db)):
    from database import Partner as PartnerModel
    
    if not client:
        return RedirectResponse(url="/client/login", status_code=status.HTTP_303_SEE_OTHER)
    
    # Dohvati sve partnere KLIJENTA da ih može odabrati
    partners = db.query(PartnerModel).filter(PartnerModel.client_id == client.id).order_by(PartnerModel.naziv).all()

    return templates.TemplateResponse("client_invoice_manual.html", {
        "request": request,
        "client": client,
        "partners": partners
    })

@router.post("/new-invoice")
async def client_manual_invoice_submit(
    request: Request,
    client: Client = Depends(get_logged_in_client),
    partner_id: int = Form(...),
    ukupno_iznos: float = Form(...),
    datum_izdavanja: str = Form(...),
    prilog_pdf: UploadFile = File(None),
    db: Session = Depends(get_db)
):
    from database import IzlazniRacun as IzlazniRacunModel, ClientSettings, StavkaRacuna, Partner as PartnerModel
    
    if not client:
        return RedirectResponse(url="/client/login", status_code=status.HTTP_303_SEE_OTHER)
        
    try:
        # Dohvaćanje klijentskih postavki za broj računa i valutu
        settings = db.query(ClientSettings).filter(ClientSettings.client_id == client.id).first()
        if not settings: raise ValueError("Nisu pronađene postavke za izdavatelja.")
        
        partner = db.query(PartnerModel).filter(PartnerModel.id == partner_id).first()
        if not partner: raise ValueError("Partner nije pronađen.")

        # --- Logika za kreiranje minimalnog računa (izlazni_racun) ---
        danas = datetime.now()
        broj = settings.invoice_number_format.replace("{YYYY}", str(danas.year)).replace("{NNNN}", f"{settings.invoice_next_number:04d}")

        novi_racun = IzlazniRacun(
            client_id=client.id,
            partner_id=partner_id,
            broj_racuna=broj,
            datum_izdavanja=datetime.strptime(datum_izdavanja, "%Y-%m-%d").date(),
            datum_dospijeca=datetime.strptime(datum_izdavanja, "%Y-%m-%d").date(), # Za test stavljamo isti dan
            valuta=settings.invoice_currency,
            ukupno_bez_pdv=ukupno_iznos / 1.25, # Pretpostavljamo 25% PDV za test
            iznos_pdv=ukupno_iznos - (ukupno_iznos / 1.25),
            ukupno_sa_pdv=ukupno_iznos,
            status="NACRT"
        )
        db.add(novi_racun)
        db.flush() # Dobivanje ID-a prije commit-a

        # Dodavanje jedne paušalne stavke (da račun nije prazan)
        db.add(StavkaRacuna(
            racun_id=novi_racun.id,
            opis=f"Paušalna naknada za račun {broj} (Ručni unos)",
            kolicina=1.0,
            jedinica_mjere="kom",
            cijena_bez_pdv=novi_racun.ukupno_bez_pdv,
            stopa_pdv=25.0
        ))

        settings.invoice_next_number += 1
        db.commit()

        # Ovdje bi se trebala spremiti PDF datoteka na disk (Za sada samo logiramo)
        if prilog_pdf and prilog_pdf.filename:
            # U produkciji: shutil.copyfileobj(prilog_pdf.file, open(f"arhiva/{novi_racun.broj_racuna}.pdf", "wb"))
            logger.info(f"PDF PRILOG ZAPRIMLJEN: {prilog_pdf.filename} za račun {novi_racun.broj_racuna}")


        msg = f"Račun '{broj}' kreiran. Spreman je za pregled i slanje na FINU!"
        cls = "success"

    except Exception as e:
        db.rollback()
        msg = f"Greška pri ručnom unosu: {e}"
        cls = "danger"
        logger.error(msg)

    return RedirectResponse(url=f"/client/dashboard?status_message={msg}&status_message_class={cls}", status_code=status.HTTP_303_SEE_OTHER)
