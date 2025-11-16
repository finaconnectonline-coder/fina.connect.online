import httpx
import logging
from fastapi import HTTPException
from datetime import datetime

from models import TransactionRequest

logger = logging.getLogger(__name__)

# --- KONFIGURACIJA ZA KLIJENTSKI CERTIFIKAT ---
# Ovo su putanje gdje CETE POSLIJE STAVITI .crt i .key datoteke
CERT_FILE = "/home/dzokic/broker_app/certs/fina_client.crt"
KEY_FILE = "/home/dzokic/broker_app/certs/fina_client.key"

TARGET_API_URL = "https://jsonplaceholder.typicode.com/posts" # PRIVREMENO OSTAVLJAMO ZA TEST
# -----------------------------------------------

async def process_fina_request(data: TransactionRequest): 
    """
    Glavna funkcija za slanje zahtjeva FINA-i.
    """

    payload = data.model_dump()
    timestamp = datetime.now().isoformat()
    logger.info(f"FinaService: Pokusaj slanja za OIB: {data.oib_posiljatelja}")

    try:
        # httpx.AsyncClient ce automatski koristiti ove datoteke za autorizaciju
        # Tu se koristi putanja do CERT_FILE i KEY_FILE
        async with httpx.AsyncClient(timeout=10.0) as client:

            response = await client.post(TARGET_API_URL, json=payload)
            response.raise_for_status()

            fina_response = response.json()
            fina_response_id = fina_response.get("id", "N/A")

            logger.info(f"FinaService: Uspjesno, ID potvrde: {fina_response_id}")

            return {
                "status": "Uspješno proslijeđeno",
                "potvrda_ID": str(fina_response_id),
                "timestamp_servera": timestamp,
            }

    except httpx.HTTPStatusError as e:
        logger.error(f"FinaService: HTTP GRESKA {e.response.status_code}. Detalji: {e.response.text}")
        raise HTTPException(
            status_code=503, 
            detail=f"Ciljni servis vratio je grešku {e.response.status_code}. Provjerite logove."
        )
    except httpx.RequestError as e:
        # Sada ce ova greska biti uhvacena ako certifikat NIJE postavljen!
        if "No such file or directory" in str(e):
            logger.critical("KRITICNA GRESKA: Nisu pronadene datoteke klijentskog certifikata!")
            raise HTTPException(status_code=500, detail="Certifikat za FINA komunikaciju nije pronađen na serveru.")

        logger.critical(f"FinaService: KRITICNA GRESKA u komunikaciji. Greska: {e}")
        raise HTTPException(
            status_code=503,
            detail="Greška u komunikaciji s ciljnim servisom. Provjerite logove."
        )
