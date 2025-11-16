import secrets
import os
from sqlalchemy import create_engine, Column, Integer, String, Boolean, DateTime, Text, ForeignKey, BLOB, Float, Date, Time
from sqlalchemy.orm import sessionmaker, DeclarativeBase, relationship
from sqlalchemy.sql import func
from datetime import datetime, date, time

# --- OSNOVNA KONFIGURACIJA BAZE ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_URL = f"sqlite:///{os.path.join(BASE_DIR, 'broker.db')}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class Base(DeclarativeBase):
    pass

def create_db_and_tables():
    Base.metadata.create_all(bind=engine)

def generate_api_key():
    return secrets.token_urlsafe(32)

# ===================================================================
# --- MODELI TABLICA ---
# ===================================================================

class BrokerConfig(Base):
    __tablename__ = "broker_config"
    id = Column(Integer, primary_key=True, index=True, default=1)
    broker_name = Column(String, default="FINA Connect Posrednik")
    broker_oib = Column(String(11), default="12345678901")
    broker_address = Column(String, nullable=True)
    broker_city = Column(String, nullable=True)
    broker_iban = Column(String, nullable=True)
    broker_swift = Column(String, nullable=True)
    broker_signatory = Column(String, nullable=True)

class Client(Base):
    __tablename__ = "clients"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    app_id = Column(String, unique=True, index=True, nullable=False)
    oib = Column(String(11), unique=True, index=True, nullable=False)
    email = Column(String, nullable=True)
    api_key = Column(String, unique=True, index=True, default=generate_api_key)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    settings = relationship("ClientSettings", back_populates="client_obj", uselist=False, cascade="all, delete-orphan")

class ClientSettings(Base):
    __tablename__ = "client_settings"
    client_id = Column(Integer, ForeignKey("clients.id"), primary_key=True)
    logo_image = Column(BLOB, nullable=True)
    logo_mime_type = Column(String, nullable=True)
    invoice_template = Column(String, default="default_template.html")
    invoice_language = Column(String, default="hr")
    invoice_currency = Column(String, default="EUR")
    invoice_next_number = Column(Integer, default=1)
    invoice_number_format = Column(String, default="{YYYY}-{MM}-{NNNN}")

    company_name = Column(String, nullable=True)
    company_address = Column(String, nullable=True)
    company_city = Column(String, nullable=True)
    company_oib = Column(String, nullable=True)
    company_iban = Column(String, nullable=True)
    company_swift = Column(String, nullable=True)
    company_signatory = Column(String, nullable=True)
    company_phone = Column(String, nullable=True)
    court_info = Column(Text, nullable=True)

    is_in_pdv = Column(Boolean, default=True)
    default_pdv_rate = Column(Float, default=25.0)
    module_warehouse_enabled = Column(Boolean, default=False)
    module_projects_enabled = Column(Boolean, default=False)
    module_recurring_enabled = Column(Boolean, default=False)
    module_hours_enabled = Column(Boolean, default=True)
    module_qr_code_enabled = Column(Boolean, default=True)
    client_obj = relationship("Client", back_populates="settings")
    def __init__(self, client_obj: Client, **kwargs):
        super().__init__(**kwargs)
        if client_obj:
            self.client_id = client_obj.id
            self.company_name = client_obj.name
            self.company_oib = client_obj.oib

class SentInvoice(Base):
    __tablename__ = "sent_invoices"
    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    client_invoice_id = Column(String, index=True)
    status = Column(String, index=True, default="PRIPREMA")
    fina_message_id = Column(String, index=True, nullable=True)
    xml_content = Column(Text)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    sent_at = Column(DateTime(timezone=True), nullable=True)
    # --- OVO JE NEDOSTAJALO ---
    client = relationship("Client")
    # --------------------------

class ReceivedInvoice(Base):
    __tablename__ = "received_invoices"
    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    fina_message_id = Column(String, index=True, unique=True)
    status = Column(String, index=True, default="PRIMLJENO")
    xml_content = Column(Text)
    error_message = Column(Text, nullable=True)
    received_at = Column(DateTime(timezone=True), server_default=func.now())
    processed_at = Column(DateTime(timezone=True), nullable=True)
    # --- Dodajem i ovdje za svaki slučaj ---
    client = relationship("Client")
    # ---------------------------------------

class KPDKlasifikacija(Base):
    __tablename__ = "kpd_klasifikacija"
    sifra = Column(String(10), primary_key=True, index=True, nullable=False)
    opis = Column(String, nullable=False)

class Partner(Base):
    __tablename__ = "partneri"
    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    naziv = Column(String, nullable=False)
    oib = Column(String(11), nullable=False, index=True)
    adresa = Column(String, nullable=True)
    postanski_broj = Column(String(10), nullable=True)
    grad = Column(String, nullable=True)
    drzava = Column(String(2), default="HR", nullable=False)
    email = Column(String, nullable=True)
    client = relationship("Client")
    racuni = relationship("IzlazniRacun", back_populates="partner")

class IzlazniRacun(Base):
    __tablename__ = "izlazni_racuni"
    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    partner_id = Column(Integer, ForeignKey("partneri.id"), nullable=False, index=True)
    broj_racuna = Column(String, nullable=False, index=True)

    datum_izdavanja = Column(Date, nullable=False, default=datetime.utcnow)
    vrijeme_izdavanja = Column(String(8), nullable=False, default="00:00:00")
    datum_dospijeca = Column(Date, nullable=False, default=date.today())
    datum_isporuke = Column(Date, nullable=True)

    poslovni_prostor = Column(String, default="P1")
    naplatni_uredaj = Column(String, default="1")
    operater = Column(String, default="Admin")

    # --- NOVA POLJA ---
    nacin_placanja = Column(String, default="T") # T=Transakcijski, G=Gotovina, K=Kartica
    poziv_na_broj = Column(String, nullable=True)
    zki = Column(String, nullable=True)
    jir = Column(String, nullable=True)

    valuta = Column(String(3), default="EUR", nullable=False)
    ukupno_bez_pdv = Column(Float, default=0.0)
    iznos_pdv = Column(Float, default=0.0)
    ukupno_sa_pdv = Column(Float, default=0.0)
    status = Column(String, default="NACRT", index=True)
    napomena = Column(Text, nullable=True)
    client = relationship("Client")
    partner = relationship("Partner", back_populates="racuni")
    stavke = relationship("StavkaRacuna", back_populates="racun", cascade="all, delete-orphan")

class StavkaRacuna(Base):
    __tablename__ = "stavke_racuna"
    id = Column(Integer, primary_key=True, index=True)
    racun_id = Column(Integer, ForeignKey("izlazni_racuni.id"), nullable=False, index=True)
    opis = Column(Text, nullable=False)
    kolicina = Column(Float, default=1.0)
    jedinica_mjere = Column(String, default="kom")
    cijena_bez_pdv = Column(Float, nullable=False)
    stopa_pdv = Column(Float, default=25.0)
    kpd_sifra = Column(String(10), ForeignKey("kpd_klasifikacija.sifra"), nullable=True)
    iznos_pdv_stavka = Column(Float, default=0.0)
    ukupno_stavka_sa_pdv = Column(Float, default=0.0)
    racun = relationship("IzlazniRacun", back_populates="stavke")
    kpd_klasifikacija = relationship("KPDKlasifikacija")

class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    sifra_artikla = Column(String, index=True, nullable=True)
    naziv = Column(String, nullable=False)
    jedinica_mjere = Column(String, default="kom")
    cijena_bez_pdv = Column(Float, default=0.0)
    stopa_pdv = Column(Float, default=25.0)
    kpd_sifra = Column(String(10), ForeignKey("kpd_klasifikacija.sifra"), nullable=True)
    client = relationship("Client")
    kpd_klasifikacija = relationship("KPDKlasifikacija")
