"""
Geocodificación de direcciones mediante la API pública de CartoCiudad.
Caché en DynamoDB con TTL de 30 días.

Endpoint CartoCiudad:
  GET https://www.cartociudad.es/geocoder/api/geocoder/find?q=<direccion>
  Respuesta normal: JSON con 'lat', 'lng', 'state' (0 = OK), 'muniCode', etc.
  Respuesta sin resultado: cuerpo vacío (b"") o JSON inválido.

Variables de entorno requeridas:
  GEOCACHE_TABLE — nombre de la tabla DynamoDB de caché.
"""

import json as _json
import os
import time
from typing import Optional

import boto3
import httpx

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

CARTOCIUDAD_URL = "https://www.cartociudad.es/geocoder/api/geocoder/find"
CARTOCIUDAD_TIMEOUT = 5  # segundos
TTL_SECONDS = 30 * 86400  # 30 días
MADRID_MUNI_CODE = "28079"

# Cliente DynamoDB — se inicializa una sola vez (fuera del handler).
# En Lambda, AWS_REGION es inyectada automáticamente por el runtime.
_ddb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "eu-north-1"))


class NotMadridError(ValueError):
    """La dirección geocodificada no pertenece al municipio de Madrid capital."""


def _get_table():
    """Devuelve el objeto Table de DynamoDB. Lazy para facilitar tests con reload."""
    return _ddb.Table(os.environ["GEOCACHE_TABLE"])


def geocode(direccion: str) -> Optional[dict]:
    """
    Convierte una dirección en un dict con los datos de CartoCiudad, o None.

    Devuelve un dict con al menos:
        lat, lng, tip_via, address, portalNumber, postalCode, muniCode

    Devuelve None si:
      - CartoCiudad devuelve cuerpo vacío o JSON inválido.
      - CartoCiudad devuelve state != 0.
      - lat/lng son None.

    Lanza NotMadridError si muniCode != "28079" (Madrid capital).
    Lanza IOError si CartoCiudad devuelve 5xx o supera el timeout.
    """
    clave = direccion.lower().strip()
    table = _get_table()

    # --- 1. Consultar caché ---
    response = table.get_item(Key={"direccion": clave})
    item = response.get("Item")
    if item:
        # La caché almacena el dict completo serializado en "geo_data"
        return _json.loads(item["geo_data"])

    # --- 2. Llamar CartoCiudad ---
    try:
        resp = httpx.get(CARTOCIUDAD_URL, params={"q": direccion}, timeout=CARTOCIUDAD_TIMEOUT)
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise IOError(f"CartoCiudad devolvió error HTTP {exc.response.status_code}") from exc
    except httpx.TimeoutException as exc:
        raise IOError("CartoCiudad no respondió en el tiempo límite") from exc

    # Cuerpo vacío o JSON inválido → no encontrado
    try:
        raw = resp.text.strip()
        if not raw:
            return None
        data = _json.loads(raw)
    except _json.JSONDecodeError:
        return None

    # state != 0 o coordenadas ausentes → no encontrado
    if data.get("state", 1) != 0 or data.get("lat") is None:
        return None

    # Solo Madrid capital
    muni_code = str(data.get("muniCode", ""))
    if muni_code != MADRID_MUNI_CODE:
        raise NotMadridError(
            f"La dirección pertenece al municipio '{data.get('muni', muni_code)}', "
            f"no a Madrid capital (28079)."
        )

    geo_data = {
        "lat": float(data["lat"]),
        "lng": float(data["lng"]),
        "tip_via": data.get("tip_via", ""),
        "address": data.get("address", ""),
        "portalNumber": data.get("portalNumber"),
        "postalCode": data.get("postalCode", ""),
        "muniCode": muni_code,
    }

    # --- 3. Guardar en caché ---
    table.put_item(
        Item={
            "direccion": clave,
            "geo_data": _json.dumps(geo_data),
            "ttl": int(time.time()) + TTL_SECONDS,
        }
    )

    return geo_data
