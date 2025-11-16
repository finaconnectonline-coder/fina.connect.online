from fastapi import APIRouter, Depends, HTTPException, Request, Response, File, UploadFile, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
import logging
from datetime import datetime
import uuid
from lxml import etree
import xmlsec

# Importamo SessionLocal i modele
from database import SessionLocal, IzlazniRacun, Client, Partner, BrokerConfig, StavkaRacuna, SentInvoice

# Konfiguracija loggera
logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/portal/fina",
    tags=["fina"]
)

templates = Jinja2Templates(directory="templates")

# --- KONFIGURACIJA CERTIFIKATA ---
KEY_PATH = "/home/dzokic/broker_app/certs/konjik_privatni_kljuc_DEKRIPTIRAN.pem"
CERT_PATH = "/home/dzokic/broker_app/certs/konjik_javni_certifikat.pem"

# --- KLASA ZA POTPISIVANJE (FinaSigner) ---
class FinaSigner:
    def __init__(self, key_path, cert_path):
        self.key_path = key_path
        self.cert_path = cert_path
        self.NS = {
            'ds': 'http://www.w3.org/2000/09/xmldsig#',
            'ext': 'urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2',
            'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
            'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
            'inv': 'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2'
        }

    def sign_xml(self, xml_content_bytes):
        xmlsec.init() 
        try:
            parser = etree.XMLParser(remove_blank_text=True, ns_clean=True)
            root = etree.fromstring(xml_content_bytes, parser)
            
            existing_ext = root.find(f"{{{self.NS['ext']}}}UBLExtensions")
            if existing_ext is not None:
                root.remove(existing_ext)

            extensions = etree.Element(f"{{{self.NS['ext']}}}UBLExtensions")
            extension = etree.SubElement(extensions, f"{{{self.NS['ext']}}}UBLExtension")
            ext_content = etree.SubElement(extension, f"{{{self.NS['ext']}}}ExtensionContent")
            root.insert(0, extensions)

            signature_id = f"Signature-{uuid.uuid4()}"
            signature_node = xmlsec.template.create(root, xmlsec.Transform.EXCL_C14N, xmlsec.Transform.RSA_SHA256, ns="ds")
            signature_node.set("Id", signature_id)
            ext_content.append(signature_node)

            ref = xmlsec.template.add_reference(signature_node, xmlsec.Transform.SHA256, uri="")
            xmlsec.template.add_transform(ref, xmlsec.Transform.ENVELOPED)
            xmlsec.template.add_transform(ref, xmlsec.Transform.EXCL_C14N)

            key_info = xmlsec.template.ensure_key_info(signature_node)
            xmlsec.template.add_x509_data(key_info)

            ctx = xmlsec.SignatureContext()
            key = xmlsec.Key.from_file(self.key_path, xmlsec.KeyFormat.PEM, None)
            key.load_cert_from_file(self.cert_path, xmlsec.KeyFormat.PEM)
            ctx.key = key
            ctx.sign(signature_node)

            return etree.tostring(root, xml_declaration=True, encoding="UTF-8")
        finally:
            xmlsec.shutdown() 

# --- Lokalna get_db funkcija ---
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- 1. DASHBOARD (MONITOR) ---
@router.get("/", response_class=HTMLResponse)
async def fina_monitor(request: Request, db: Session = Depends(get_db), status_message: str = None, status_message_class: str = ""):
    logger.info("FINA Monitor: Dohvaćanje računa...")
    try:
        interni_racuni = db.query(IzlazniRacun).options(joinedload(IzlazniRacun.client), joinedload(IzlazniRacun.partner)).order_by(IzlazniRacun.id.desc()).limit(20).all()
        vanjski_racuni = db.query(SentInvoice).options(joinedload(SentInvoice.client)).order_by(SentInvoice.id.desc()).limit(20).all()
        clients = db.query(Client).filter(Client.is_active == True).all()
        return templates.TemplateResponse("fina_monitor.html", {"request": request, "interni_racuni": interni_racuni, "vanjski_racuni": vanjski_racuni, "clients": clients, "status_message": status_message, "status_message_class": status_message_class})
    except Exception as e:
        logger.error(f"FINA Monitor GREŠKA: {e}")
        return templates.TemplateResponse("fina_monitor.html", {"request": request, "interni_racuni": [], "vanjski_racuni": [], "clients": [], "status_message": f"Greška: {e}", "status_message_class": "danger"})

# --- HELPER ZA GENERIRANJE XML-a ---
def _generate_xml_internal(invoice_id: int, db: Session) -> bytes:
    racun = db.query(IzlazniRacun).options(
            joinedload(IzlazniRacun.client).joinedload(Client.settings),
            joinedload(IzlazniRacun.partner),
            joinedload(IzlazniRacun.stavke)
        ).filter(IzlazniRacun.id == invoice_id).first()
    if not racun: raise ValueError("Račun nije pronađen")

    context = {
        "racun": {
            "broj_racuna": racun.broj_racuna, "datum_izdavanja": str(racun.datum_izdavanja), "datum_dospijeca": str(racun.datum_dospijeca),
            "valuta": racun.valuta, "oib_izdavatelja": racun.client.oib, "ukupno_bez_pdv": f"{racun.ukupno_bez_pdv:.2f}",
            "ukupno_pdv": f"{racun.iznos_pdv:.2f}", "ukupno_sa_pdv": f"{racun.ukupno_sa_pdv:.2f}", "ukupno_za_platiti": f"{racun.ukupno_sa_pdv:.2f}",
            "napomena": racun.napomena, "stavke": [],
            "porezne_stavke": [{"oznaka": "S", "postotak": "25.00", "osnovica": f"{racun.ukupno_bez_pdv:.2f}", "iznos": f"{racun.iznos_pdv:.2f}"}]
        },
        "izdavatelj": {
            "naziv": racun.client.settings.company_name if racun.client.settings else racun.client.name,
            "adresa_ulica": racun.client.settings.company_address if racun.client.settings else "",
            "grad": racun.client.settings.company_city if racun.client.settings else "",
            "postanski_broj": "", "drzava_kod": "HR", "oib": racun.client.oib,
            "iban": racun.client.settings.company_iban if racun.client.settings else ""
        },
        "kupac": {
            "naziv": racun.partner.naziv if racun.partner else "Nepoznat kupac",
            "adresa_ulica": racun.partner.adresa if racun.partner else "",
            "grad": racun.partner.grad if racun.partner else "",
            "postanski_broj": racun.partner.postanski_broj if racun.partner else "",
            "drzava_kod": racun.partner.drzava if racun.partner else "HR", "oib": racun.partner.oib if racun.partner else ""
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
    
    template = templates.get_template("ubl/invoice.xml")
    return template.render(context).encode('utf-8')

# --- 2. RUTA ZA GENERIRANJE XML-a (View) ---
@router.get("/generate-xml/{invoice_id}")
async def generate_ubl_xml_route(invoice_id: int, db: Session = Depends(get_db)):
    try:
        xml_bytes = _generate_xml_internal(invoice_id, db)
        return Response(content=xml_bytes, media_type="application/xml")
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

# --- 4. NOVA RUTA: POTPIŠI I PRIPREMI ZA SLANJE ---
@router.get("/send/{invoice_id}")
async def sign_and_send_invoice(invoice_id: int, db: Session = Depends(get_db)):
    try:
        raw_xml = _generate_xml_internal(invoice_id, db)
        signer = FinaSigner(KEY_PATH, CERT_PATH)
        signed_xml = signer.sign_xml(raw_xml)
        
        racun = db.query(IzlazniRacun).get(invoice_id)
        novi_poslani = SentInvoice(
            client_id=racun.client_id,
            client_invoice_id=racun.broj_racuna,
            xml_content=signed_xml.decode('utf-8'),
            status="POTPISANO_SPREMNO"
        )
        db.add(novi_poslani)
        racun.status = "U PROCESU"
        db.commit()

        msg = f"Račun {racun.broj_racuna} je uspješno potpisan i spreman za slanje na FINU!"
        return RedirectResponse(url=f"/portal/fina?status_message={msg}&status_message_class=success", status_code=303)

    except Exception as e:
        logger.error(f"Greška pri potpisivanju računa {invoice_id}: {e}")
        return RedirectResponse(url=f"/portal/fakture?status_message=Greška pri potpisivanju: {e}&status_message_class=danger", status_code=303)

# --- 3. RUTA: UPLOAD VANJSKOG XML-a ---
@router.post("/upload-xml")
async def upload_external_xml(request: Request, xml_file: UploadFile = File(...), client_id: int = Form(...), db: Session = Depends(get_db)):
    try:
        content = await xml_file.read()
        try: xml_text = content.decode('utf-8')
        except: xml_text = content.decode('cp1250', errors='replace')

        novi_vanjski = SentInvoice(client_id=client_id, client_invoice_id=f"UPLOAD-{int(datetime.now().timestamp())}", xml_content=xml_text, status="PRIPREMA")
        db.add(novi_vanjski)
        db.commit()
        msg, cls = "XML uspješno učitan!", "success"
    except Exception as e:
        msg, cls = f"Greška: {e}", "danger"
        logger.error(msg)

    return RedirectResponse(url=f"/portal/fina?status_message={msg}&status_message_class={cls}", status_code=303)
