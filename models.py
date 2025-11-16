from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

# Model koji klijent (ERP) šalje našem API-ju
class EInvoiceRequest(BaseModel):
    client_invoice_id: str = Field(..., description="Jedinstveni ID računa iz klijentovog sustava (npr. 'RAC-2025-123')")
    xml_content: str = Field(..., description="Cijeli eRačun u UBL 2.1 (PEPPOL) XML formatu, kao string.")

# Model koji naš API vraća klijentu
class EInvoiceResponse(BaseModel):
    status: str = Field(..., description="Status operacije: 'POSLANO' ili 'GREŠKA'.")
    fina_message_id: Optional[str] = Field(None, description="Jedinstveni ID poruke koji je vratila FINA.")
    server_timestamp: datetime
    message: str = Field(..., description="Opisna poruka o statusu.")

# Model koji se koristi u staroj (sada obrisanoj) logici
# Ostavljamo ih zakomentirane za svaki slučaj, ali se više ne koriste.
# class TransactionRequest(BaseModel):
#     oib_posiljatelja: str = Field(..., max_length=11, min_length=11, description="OIB posiljatelja, mora biti tocno 11 znamenki.")
#     iznos: float = Field(..., gt=0, description="Iznos transakcije, mora biti veci od nule.")
#     valuta: str = Field("HRK", max_length=3, description="Valuta transakcije (npr. HRK, EUR).")
#     svrha_placanja: Optional[str] = Field(None, max_length=255, description="Svrha placanja (opcionalno).")

# class TransactionResponse(BaseModel):
#     status: str = Field(..., description="Status operacije: Uspješno ili Greška.")
#     potvrda_ID: str = Field(..., description="Jedinstveni ID potvrde iz ciljnog sustava.")
#     timestamp_servera: str
#     poruka: str
