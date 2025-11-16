from fastapi import FastAPI, HTTPException, Depends, Form, File, UploadFile, status, Response
from fastapi.security import APIKeyHeader
from datetime import datetime, date
import logging
import os
import shutil
import subprocess
import base64
import json
import io
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.orm import Session, joinedload
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.requests import Request # Već ste uvezli Request
from starlette.responses import RedirectResponse, JSONResponse, StreamingResponse, HTMLResponse
from pathlib import Path
from typing import Optional, List, Dict
from pydantic import BaseModel
import pandas as pd
from sqlalchemy import or_, func, Float

# --- IMPORTI ZA PREVOĐENJE (i18n) ---
from starlette.middleware.base import BaseHTTPMiddleware
import gettext
# ------------------------------------

# --- IMPORT ZA E-MAIL ---
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig, MessageType

# --- KRITIČNO: PDF IMPORT ---
try:
    from weasyprint import HTML
except ImportError:
    class HTML:
        def __init__(self, string, base_url=None): pass
        def write_pdf(self, target): pass

# --- IMPORTI ZA SOAP, SSL I HTTP POZIVE ---
import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- DATABASE IMPORTI ---
from database import (
    SessionLocal, Client, BrokerConfig, SentInvoice, ReceivedInvoice,
    generate_api_key, create_db_and_tables, Base, create_engine, ClientSettings,
    Partner, IzlazniRacun, StavkaRacuna, KPDKlasifikacija, Product
)

# --- UČITAVANJE RUTA (FINA i CLIENT) ---
FINA_ROUTES_LOADED = False
CLIENT_ROUTES_LOADED = False
# UKLONJENA JE VARIJABLA GIT_SETUP_LOADED
try:
    from fina_routes import router as fina_router
    from client_routes import router as client_router
    FINA_ROUTES_LOADED = True
    CLIENT_ROUTES_LOADED = True
except ImportError as e:
    logging.warning(f"Upozorenje: Neke rute nisu učitane: {e}")

# --- DODATNI IMPORTI ZA GIT LOGIKU ---
from git_setup_tool import initialize_git_repository # Uvoz skripte
# -------------------------------------

# --- KONSTANTE ---
APP_DIR = Path("/home/dzokic/broker_app")
CERT_DIR = APP_DIR / "certs"
CERT_FILE_PATH = CERT_DIR / "fina_client.crt"
KEY_FILE_PATH = CERT_DIR / "fina_client.key"
GROSMARKT_API_URL = "https://www.grosmarkt-online.eu/api_sati.php"
TRANSLATIONS_DIR = Path(__file__).parent / 'translations'

class Settings(BaseSettings):
    GROSMARKT_SECRET_KEY: str = "default_secret_ako_fali_env"
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')

settings = Settings()

# --- KONFIGURACIJA E-MAILA (SENDGRID) ---
# OBAVEZNO OVDJE UNESITE SVOJ SENDGRID KLJUČ
SENDGRID_API_KEY = "YOUR_SENDGRID_API_KEY_HERE"

conf = ConnectionConfig(
    MAIL_USERNAME="apikey",
    MAIL_PASSWORD=SENDGRID_API_KEY,
    MAIL_FROM="fina.connectonline@gmail.com",
    MAIL_PORT=587,
    MAIL_SERVER="smtp.sendgrid.net",
    MAIL_STARTTLS=True,
    MAIL_SSL_TLS=False,
    USE_CREDENTIALS=True,
    VALIDATE_CERTS=True,
    TEMPLATE_FOLDER=Path(__file__).parent / 'templates'
)
fm = FastMail(conf)
# ----------------------------------------

# --- PYDANTIC MODELI ---
class EInvoiceRequest(BaseModel):
    client_invoice_id: str; xml_content: str
class EInvoiceResponse(BaseModel):
    status: str; fina_message_id: Optional[str] = None; server_timestamp: datetime; message: str
class WorkTimeFilter(BaseModel):
    start_date: Optional[str] = None; end_date: Optional[str] = None; keyword: Optional[str] = None; manager_id: Optional[int] = None; user_ids: List[int] = []

# --- LOGGING ---
LOG_FILE = "app.log"
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s', datefmt='%Y-%m-%d %H:%M:%S', handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()])
logger = logging.getLogger(__name__)

# --- DB INIT ---
try:
    engine = create_engine("sqlite:///./broker.db", connect_args={"check_same_thread": False})
    create_db_and_tables()
    db_init = SessionLocal()
    if not db_init.query(BrokerConfig).filter(BrokerConfig.id == 1).first():
        db_init.add(BrokerConfig(id=1, broker_name="Konjik d.o.o.", broker_oib=""))
        db_init.commit()
    db_init.close()
except Exception as e:
    logger.error(f"FATALNA GRESKA pri inicijalizaciji baze: {e}")

# --- APP SETUP ---
app = FastAPI(title="FINA Connect Broker API", version="1.0.0")
app.mount("/static", StaticFiles(directory="static"), name="static")

# --- MIDDLEWARE ZA PREVOĐENJE (i18n) ---
class LanguageMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        lang_code = request.cookies.get("lang", "hr") # 'hr' je zadani

        try:
            translation_file = TRANSLATIONS_DIR / lang_code / 'LC_MESSAGES' / 'messages.mo'
            if translation_file.exists():
                with open(translation_file, 'rb') as f:
                    trans = gettext.GNUTranslations(f)
            else:
                trans = gettext.NullTranslations()
        except Exception:
            trans = gettext.NullTranslations()

        request.state.gettext = trans.gettext
        response = await call_next(request)
        return response

app.add_middleware(LanguageMiddleware)
# ---------------------------------------

# --- JINJA2 TEMPLATES s i18n ---
templates = Jinja2Templates(directory="templates")
templates.env.add_extension('jinja2.ext.i18n') # Uključi ekstenziju za prijevod

def i18n_context_processor(request: Request):
    return {"_": request.state.gettext}

templates.context_processors.append(i18n_context_processor)
# -------------------------------

def b64encode_filter(data: bytes) -> str:
    if not data: return ""
    return base64.b64encode(data).decode('utf-8')
templates.env.filters['b64encode'] = b64encode_filter

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ===================================================================
# --- GLAVNE JAVNE RUTE (NASLOVNICA I REGISTRACIJA) - NA VRHU! ---
# ===================================================================

@app.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/register", response_class=HTMLResponse)
async def public_register_page(request: Request):
    return templates.TemplateResponse("public_register.html", {"request": request})

@app.post("/register", response_class=HTMLResponse)
async def public_register_submit(request: Request, name: str = Form(...), oib: str = Form(...), email: str = Form(...), db: Session = Depends(get_db)):
    try:
        oib_clean = oib.strip()
        if db.query(Client).filter(or_(Client.oib == oib_clean, Client.email == email)).first():
             return templates.TemplateResponse("public_register.html", {"request": request, "error": "Klijent već postoji."})
        if not len(oib_clean) == 11 or not oib_clean.isdigit():
             return templates.TemplateResponse("public_register.html", {"request": request, "error": "Neispravan OIB."})

        new_client = Client(name=name, oib=oib_clean, email=email, app_id=f"TEMP_{oib_clean}", api_key=generate_api_key(), is_active=True)
        db.add(new_client); db.flush()
        if not db.query(ClientSettings).filter_by(client_id=new_client.id).first():
            db.add(ClientSettings(client_id=new_client.id, client_obj=new_client))
        db.commit()

        logger.info(f"Novi klijent: {name}. Šaljem e-mail dobrodošlice...")
        try:
            base_url = str(request.base_url)
            login_url = f"{base_url}client/login"
            template_body = {"name": new_client.name, "oib": new_client.oib, "api_key": new_client.api_key, "login_url": login_url}
            message = MessageSchema(subject="Dobrodošli u FinaConnect - Vaš API ključ", recipients=[new_client.email], template_body=template_body, subtype=MessageType.html)
            await fm.send_message(message, template_name="email_template.html")
            logger.info(f"E-mail uspješno poslan na {new_client.email}.")
        except Exception as e:
            logger.error(f"GREŠKA KOD SLANJA E-MAILA: {e}")

        return templates.TemplateResponse("public_register_success_email.html", {"request": request, "email": new_client.email})

    except Exception as e:
        db.rollback(); logger.error(f"REG ERROR: {e}")
        return templates.TemplateResponse("public_register.html", {"request": request, "error": f"Greška: {e}"})

# ===================================================================
# --- OSTALE RUTE I POMOĆNE FUNKCIJE ---
# ===================================================================

if FINA_ROUTES_LOADED: app.include_router(fina_router)
if CLIENT_ROUTES_LOADED: app.include_router(client_router)
# UKLONJENA JE REGISTRACIJA GIT ROUTERA

api_key_header_client = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_client_api_key(api_key: str = Depends(api_key_header_client), db: Session = Depends(get_db)):
    if not api_key: raise HTTPException(status_code=401, detail="Nedostaje X-API-Key header.")
    client = db.query(Client).filter(Client.api_key == api_key).first()
    if not client or not client.is_active: raise HTTPException(status_code=401, detail="Neispravan API ključ.")
    return client

def call_grosmarkt_api(params: Optional[dict] = None, json_data: Optional[dict] = None, method: str = 'GET'):
    try:
        headers = {"X-Gateway-Secret": settings.GROSMARKT_SECRET_KEY, "Accept": "application/json", "User-Agent": "Fina-Broker/1.0"}
        if method == 'POST': r = requests.post(GROSMARKT_API_URL, headers=headers, json=json_data, timeout=10, verify=False)
        else: r = requests.get(GROSMARKT_API_URL, headers=headers, params=params, timeout=10, verify=False)
        r.raise_for_status(); data = r.json()
        if data.get('status') == 'success': return data.get('data', [])
        else: raise HTTPException(500, f"API greška: {data.get('message')}")
    except Exception as e:
        logger.error(f"Grosmarkt API greška: {e}"); raise HTTPException(500, "Interna greška servera pri API pozivu.")

@app.post("/api/v1/submit", response_model=EInvoiceResponse)
async def submit_einvoice(data: EInvoiceRequest, client: Client = Depends(verify_client_api_key), db: Session = Depends(get_db)):
    logger.info(f"API: Račun {data.client_invoice_id} od {client.name}")
    db.add(SentInvoice(client_id=client.id, client_invoice_id=data.client_invoice_id, xml_content=data.xml_content, status="PRIPREMA")); db.commit()
    return EInvoiceResponse(status="ZAPRIMLJENO", fina_message_id=f"test-id-{datetime.now().timestamp()}", server_timestamp=datetime.now(), message="Zaprimljeno.")

@app.get("/portal/racuni/novi")
def show_new_invoice_form_redirect(): return RedirectResponse(url="/portal/sati", status_code=303)

@app.get("/portal/lang/{lang_code}")
async def set_language(request: Request, lang_code: str):
    response = RedirectResponse(url=request.headers.get("referer", "/portal/sati"))
    response.set_cookie("lang", lang_code)
    return response

@app.get("/api/v1/get-grosmarkt-managers")
async def get_grosmarkt_managers(): return {"status": "success", "data": call_grosmarkt_api(params={'action': 'get_managers'})}

@app.get("/api/v1/get-grosmarkt-workers")
async def get_grosmarkt_workers(manager_id: int): return {"status": "success", "data": call_grosmarkt_api(params={'action': 'get_workers', 'manager_id': manager_id})}

@app.post("/api/v1/get-work-time-entries")
async def api_get_work_time_entries(filters: WorkTimeFilter): return {"status": "success", "data": call_grosmarkt_api(json_data=filters.dict() | {'action': 'get_hours'}, method='POST')}

@app.get("/portal/sati")
async def show_sati_dashboard(request: Request):
    try: return templates.TemplateResponse("sati_dashboard.html", {"request": request, "managers": call_grosmarkt_api(params={'action': 'get_managers'})})
    except Exception as e: return templates.TemplateResponse("error_page.html", {"request": request, "title": "Greška API", "message": str(e)}, status_code=500)

@app.post("/portal/sati/print")
async def export_sati_print(request: Request):
    form = await request.form()
    filters = WorkTimeFilter(start_date=form.get('start_date'), end_date=form.get('end_date'), keyword=form.get('keyword'), manager_id=form.get('manager_id'), user_ids=[int(uid) for uid in form.getlist('user_ids[]')])
    entries = call_grosmarkt_api(json_data=filters.dict() | {'action': 'get_hours'}, method='POST')
    return templates.TemplateResponse("print_report.html", {"request": request, "entries": entries, "total_hours": sum(float(e.get('total_hours', 0)) for e in entries), "total_earnings": sum(float(e.get('earnings', 0)) for e in entries), "start_date": filters.start_date, "end_date": filters.end_date, "keyword": filters.keyword, "now": datetime.now()})

@app.post("/portal/sati/export-csv")
async def export_sati_csv(request: Request):
    form = await request.form()
    filters = WorkTimeFilter(start_date=form.get('start_date'), end_date=form.get('end_date'), keyword=form.get('keyword'), manager_id=form.get('manager_id'), user_ids=[int(uid) for uid in form.getlist('user_ids[]')])
    entries = call_grosmarkt_api(json_data=filters.dict() | {'action': 'get_hours'}, method='POST')
    data = [{"Datum": e.get('date'), "Radnik": f"{e.get('first_name')} {e.get('last_name')}", "Početak": e.get('start_time', '')[:5], "Kraj": e.get('end_time', '')[:5], "Sati": e.get('total_hours'), "Zarada": e.get('earnings')} for e in entries]
    stream = io.StringIO(); pd.DataFrame(data).to_csv(stream, index=False, sep=';', encoding='utf-8-sig')
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=izvjestaj_sati.csv"})

# --- ADMIN RUTE ---
@app.get("/admin")
def admin_dashboard_get(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("dashboard.html", {"request": request, "clients": db.query(Client).all(), "cert_status": os.path.exists(CERT_FILE_PATH) and os.path.exists(KEY_FILE_PATH), "broker_config": db.query(BrokerConfig).filter(BrokerConfig.id == 1).first()})

# --- NOVA RUTA ZA PREGLED RAČUNA KLIJENTA ---
@app.get("/admin/client/{client_id}/invoices", response_class=HTMLResponse)
def show_client_invoices(request: Request, client_id: int, db: Session = Depends(get_db)):
    client = db.query(Client).get(client_id)
    if not client:
        raise HTTPException(404, "Klijent nije pronađen")

    # Dohvati sve račune samo za ovog klijenta
    racuni = db.query(IzlazniRacun).filter(IzlazniRacun.client_id == client_id).options(joinedload(IzlazniRacun.partner)).order_by(IzlazniRacun.datum_izdavanja.desc()).all()

    return templates.TemplateResponse("admin_client_invoices.html", {
        "request": request,
        "client": client,
        "racuni": racuni
    })
# -----------------------------------------------

@app.get("/admin/edit/{client_id}")
def edit_client_get(request: Request, client_id: int, db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client: raise HTTPException(404, "Klijent nije pronađen")
    return templates.TemplateResponse("edit_client.html", { "request": request, "client": client })

@app.get("/admin/settings/{client_id}")
def client_settings_get(request: Request, client_id: int, db: Session = Depends(get_db), status_message: str = None, status_message_class: str = ""):
    client = db.query(Client).get(client_id)
    if not client: raise HTTPException(404, "Klijent nije pronađen")
    if not client.settings: db.add(ClientSettings(client_id=client.id, client_obj=client)); db.commit(); db.refresh(client)
    return templates.TemplateResponse("client_settings.html", {"request": request, "client": client, "settings": client.settings, "status_message": status_message, "status_message_class": status_message_class})

@app.post("/admin/settings/{client_id}")
async def client_settings_post(request: Request, client_id: int, db: Session = Depends(get_db), logo_upload: UploadFile = File(None), remove_logo: Optional[str] = Form(None)):
    try:
        s = db.query(ClientSettings).filter(ClientSettings.client_id == client_id).first()
        if not s: raise HTTPException(404, "Postavke nisu pronađene.")
        f = await request.form()
        if remove_logo: s.logo_image, s.logo_mime_type = None, None
        elif isinstance(logo_upload, UploadFile) and logo_upload.filename: s.logo_image, s.logo_mime_type = await logo_upload.read(), logo_upload.content_type
        for k in ["invoice_template", "invoice_language", "invoice_currency", "invoice_number_format", "company_name", "company_address", "company_city", "company_oib", "company_iban", "company_swift", "company_signatory", "company_phone", "court_info"]: setattr(s, k, f.get(k))
        s.invoice_next_number = int(f.get("invoice_next_number")); s.default_pdv_rate = float(f.get("default_pdv_rate")); s.is_in_pdv = (f.get("is_in_pdv") == 'on')
        for m in ["warehouse", "projects", "recurring", "hours", "qr_code"]: setattr(s, f"module_{m}_enabled", (f.get(f"module_{m}_enabled") == 'on'))
        db.commit(); msg, cls = "Postavke spremljene.", "success"
    except Exception as e: db.rollback(); msg, cls = f"Greška: {e}", "error"
    return RedirectResponse(url=f"/admin/settings/{client_id}?status_message={msg}&status_message_class={cls}", status_code=303)

@app.post("/admin")
async def admin_dashboard_post(request: Request, db: Session = Depends(get_db), action: str = Form(...)):
    try:
        f = await request.form()
        if action == "register_client":
            c = Client(name=f.get("name"), app_id=f.get("app_id"), oib=f.get("oib"), api_key=generate_api_key(), email=f.get("email"))
            db.add(c); db.flush()
            db.add(ClientSettings(client_id=c.id, client_obj=c, company_address=f.get("company_address"), company_city=f.get("company_city"), company_iban=f.get("company_iban"), company_phone=f.get("company_phone"), court_info=f.get("court_info")))
            db.commit(); msg, cls = f"Klijent registriran.", "success"
        elif action == "save_update": c = db.query(Client).get(int(f.get("update_id"))); c.name, c.email, c.is_active = f.get("new_name"), f.get("new_email"), (f.get("new_is_active") == 'on'); db.commit(); msg, cls = "Ažurirano.", "success"
        elif action == "delete_client": db.query(Client).filter(Client.id == int(f.get("client_id"))).delete(); db.commit(); msg, cls = "Obrisano.", "success"
        elif action == "toggle_status": c = db.query(Client).get(int(f.get("client_id"))); c.is_active = not c.is_active; db.commit(); msg, cls = "Status promijenjen.", "success"
    except Exception as e: db.rollback(); msg, cls = f"Greška: {e}", "error"
    return RedirectResponse(url=f"/admin?status_message={msg}&status_message_class={cls}", status_code=303)

@app.post("/admin/update-config")
async def admin_update_config(request: Request, db: Session = Depends(get_db)):
    f = await request.form(); c = db.query(BrokerConfig).get(1)
    for k in ["broker_name", "broker_oib", "broker_address", "broker_city", "broker_iban", "broker_swift", "broker_signatory"]: setattr(c, k, f.get(k))
    db.commit(); return RedirectResponse(url="/admin?status_message=Konfiguracija ažurirana.&status_message_class=success", status_code=303)

# --- AŽURIRANA RUTA ZA RESETIRANJE KLJUČA ---
@app.post("/admin/reset-key")
async def admin_reset_key(request: Request, db: Session = Depends(get_db), client_id: int = Form(...)):
    c = db.query(Client).get(client_id)
    if not c:
        return RedirectResponse(url="/admin?status_message=Klijent nije pronađen.&status_message_class=error", status_code=303)

    c.api_key = generate_api_key()
    db.commit()

    # Vrati admina natrag s ključem u URL-u da ga JS može pročitati
    return RedirectResponse(url=f"/admin?new_key={c.api_key}&client_name={c.name}", status_code=303)
# ---------------------------------------------

# --- FAKTURIRANJE RUTE ---
@app.get("/portal/fakture")
def show_invoices_list(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("pregled_faktura.html", {"request": request, "racuni": db.query(IzlazniRacun).options(joinedload(IzlazniRacun.client), joinedload(IzlazniRacun.partner)).order_by(IzlazniRacun.datum_izdavanja.desc()).all()})

@app.get("/portal/fakture/nova")
def show_new_invoice_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("nova_faktura.html", {"request": request, "clients": db.query(Client).filter(Client.is_active == True).all(), "partners": db.query(Partner).all(), "kpd_list_data": json.dumps([{"sifra":k.sifra,"opis":k.opis} for k in db.query(KPDKlasifikacija).all()]), "datetime": datetime, "racun": None, "is_edit_mode": False, "stavke_data": "[]"})

@app.get("/portal/fakture/{invoice_id}/uredi", response_class=HTMLResponse)
async def edit_invoice_page(request: Request, invoice_id: int, db: Session = Depends(get_db)):
    r = db.query(IzlazniRacun).get(invoice_id);
    if not r: raise HTTPException(404)
    return templates.TemplateResponse("nova_faktura.html", {"request": request, "clients": db.query(Client).all(), "partners": db.query(Partner).filter(Partner.client_id==r.client_id).all(), "kpd_list_data": json.dumps([{"sifra":k.sifra,"opis":k.opis} for k in db.query(KPDKlasifikacija).all()]), "datetime": datetime, "racun": r, "stavke_data": json.dumps([{"opis":s.opis,"kolicina":s.kolicina,"jm":s.jedinica_mjere,"cijena":s.cijena_bez_pdv,"pdv":s.stopa_pdv,"kpd_sifra":s.kpd_sifra} for s in r.stavke]), "is_edit_mode": True})

@app.post("/portal/fakture/nova")
async def create_new_invoice(request: Request, db: Session = Depends(get_db)):
    try:
        f = await request.form(); cid, pid, s = int(f.get("client_id")), int(f.get("partner_id")), db.query(ClientSettings).get(int(f.get("client_id")))
        if f.get("invoice_id"): r = db.query(IzlazniRacun).get(int(f.get("invoice_id"))); db.query(StavkaRacuna).filter(StavkaRacuna.racun_id==r.id).delete(); r.broj_racuna = f.get("broj_racuna_sacuvan")
        else: r = IzlazniRacun(client_id=cid, partner_id=pid, broj_racuna=s.invoice_number_format.replace("{YYYY}", str(datetime.now().year)).replace("{NNNN}", f"{s.invoice_next_number:04d}"), datum_izdavanja=date.today()); s.invoice_next_number += 1; db.add(r)
        r.partner_id, r.datum_dospijeca, r.napomena, r.valuta, r.poslovni_prostor, r.naplatni_uredaj, r.operater = pid, datetime.strptime(f.get("datum_dospijeca") or str(date.today()), "%Y-%m-%d").date(), f.get("napomena"), s.invoice_currency, f.get("poslovni_prostor"), f.get("naplatni_uredaj"), f.get("operater")
        ops, kols, cijs, pdvs, jms, kpds = f.getlist("item_opis[]"), f.getlist("item_kolicina[]"), f.getlist("item_cijena[]"), f.getlist("item_pdv[]"), f.getlist("item_jm[]"), f.getlist("item_kpd[]"); tb, tp = 0.0, 0.0
        for i in range(len(ops)):
            izn, p_izn = float(kols[i])*float(cijs[i]), (float(kols[i])*float(cijs[i]))*(float(pdvs[i])/100)
            db.add(StavkaRacuna(racun=r, opis=ops[i], kolicina=float(kols[i]), jedinica_mjere=jms[i], cijena_bez_pdv=float(cijs[i]), stopa_pdv=float(pdvs[i]), iznos_pdv_stavka=p_izn, ukupno_stavka_sa_pdv=izn+p_izn, kpd_sifra=kpds[i] or None)); tb+=izn; tp+=p_izn
        r.ukupno_bez_pdv, r.iznos_pdv, r.ukupno_sa_pdv = tb, tp, tb+tp; db.commit(); return RedirectResponse(url="/portal/fakture?status_message=Račun spremljen.&status_message_class=success", status_code=303)
    except Exception as e: db.rollback(); logger.error(f"INV ERR: {e}"); return RedirectResponse(url=f"/portal/fakture?status_message=Greška: {e}&status_message_class=error", status_code=303)

@app.post("/portal/fakture/{invoice_id}/brisi", status_code=204)
async def delete_invoice(invoice_id: int, db: Session = Depends(get_db)): db.query(IzlazniRacun).filter(IzlazniRacun.id==invoice_id).delete(); db.commit(); return Response(status_code=204)

@app.get("/portal/fakture/{invoice_id}/pdf", response_class=StreamingResponse)
async def generate_invoice_pdf(request: Request, invoice_id: int, db: Session = Depends(get_db)):
    r = db.query(IzlazniRacun).options(joinedload(IzlazniRacun.client).joinedload(Client.settings), joinedload(IzlazniRacun.partner), joinedload(IzlazniRacun.stavke)).get(invoice_id)
    if not r: raise HTTPException(404)
    pdf = io.BytesIO(); HTML(string=templates.get_template("invoice_print_template.html").render({"request": request, "racun": r})).write_pdf(target=pdf); pdf.seek(0)
    return StreamingResponse(pdf, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename=Racun_{r.broj_racuna}.pdf"})

@app.get("/portal/partneri")
def show_partners(request: Request, db: Session = Depends(get_db)): return templates.TemplateResponse("partneri.html", {"request": request, "clients": db.query(Client).all(), "partners": db.query(Partner).options(joinedload(Partner.client)).all()})
@app.post("/portal/partneri")
async def manage_partners(request: Request, db: Session = Depends(get_db)):
    f = await request.form(); a = f.get("action")
    if a == "create_partner": db.add(Partner(client_id=int(f.get("client_id")), naziv=f.get("naziv"), oib=f.get("oib"), adresa=f.get("adresa"), postanski_broj=f.get("postanski_broj"), grad=f.get("grad"), email=f.get("email"))); db.commit()
    elif a == "delete_partner": db.query(Partner).filter(Partner.id==int(f.get("partner_id"))).delete(); db.commit()
    return RedirectResponse(url="/portal/partneri", status_code=303)

@app.get("/portal/kpd")
def show_kpd(request: Request, db: Session = Depends(get_db)): return templates.TemplateResponse("kpd.html", {"request": request, "kpd_list": db.query(KPDKlasifikacija).all()})
@app.post("/portal/kpd")
async def manage_kpd(request: Request, db: Session = Depends(get_db)):
    f = await request.form(); a = f.get("action")
    if a == "create_kpd": db.add(KPDKlasifikacija(sifra=f.get("kpd_sifra"), opis=f.get("opis"))); db.commit()
    elif a == "delete_kpd": db.query(KPDKlasifikacija).filter(KPDKlasifikacija.sifra==f.get("kpd_sifra")).delete(); db.commit()
    return RedirectResponse(url="/portal/kpd", status_code=303)

@app.get("/portal/artikli")
def show_products(request: Request, db: Session = Depends(get_db)): return templates.TemplateResponse("artikli.html", {"request": request, "clients": db.query(Client).all(), "kpd_list_data": json.dumps([{"sifra":k.sifra,"opis":k.opis} for k in db.query(KPDKlasifikacija).all()])})
@app.post("/portal/artikli")
async def manage_products(request: Request): return RedirectResponse(url="/portal/artikli?status_message=Privremeno onemogućeno.&status_message_class=error", status_code=303)

# --- GIT SETUP RUTE (DIREKTNO MAPIRANJE) ---

# Mock funkcija za provjeru admina
def check_is_admin(request: Request):
    """Placeholder za provjeru administrativnih ovlasti."""
    # U pravom kodu, ovdje provjeravate je li korisnik superuser ili prijavljen
    return True 


# RUTA 1: PRIKAZ FORME (GET) - Puna putanja: /setup/git/
@app.get("/setup/git/", response_class=HTMLResponse)
async def git_setup_form_direct(request: Request, is_admin: bool = Depends(check_is_admin)):
    if not is_admin: raise HTTPException(status_code=403, detail="Nedozvoljen pristup")
    # Rendering predloška iz templates/admin/git_setup_form.html
    return templates.TemplateResponse("admin/git_setup_form.html", {"request": request})


# RUTA 2: OBRADA SLANJA FORME (POST) - Puna putanja: /setup/git/run
@app.post("/setup/git/run", response_class=JSONResponse)
async def git_setup_run_direct(
    request: Request,
    remote_url: str = Form(...),
    commit_message: Optional[str] = Form('Initial setup via admin form'),
    is_admin: bool = Depends(check_is_admin)
):
    if not is_admin: raise HTTPException(status_code=403, detail="Nedozvoljen pristup")
    
    if not remote_url:
        return JSONResponse({'status': 'error', 'message': 'Git URL je obavezan.'}, status_code=400)

    # Pokretanje automatske skripte
    success, messages = initialize_git_repository(remote_url, commit_message)
    
    status_type = 'success' if success else 'warning'
    
    return JSONResponse({
        'status': status_type,
        'message': '<br>'.join(messages)
    })
# -----------------------------------------------
