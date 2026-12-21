"""
Geocodificación de direcciones mediante la API pública de CartoCiudad.
Caché en DynamoDB con TTL de 30 días.

Endpoint CartoCiudad:
  GET https://www.cartociudad.es/geocoder/api/geocoder/find?q=<direccion>
  Respuesta: JSON con campos 'lat', 'lng', 'state' (0 = OK, otro = no encontrado)

Variables de entorno requeridas:
  GEOCACHE_TABLE — nombre de la tabla DynamoDB de caché.
"""

import os
import time
from typing import Optional, Tuple

import boto3
import httpx

# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------

CARTOCIUDAD_URL = "https://www.cartociudad.es/geocoder/api/geocoder/find"
CARTOCIUDAD_TIMEOUT = 5  # segundos
TTL_SECONDS = 30 * 86400  # 30 días

# Cliente DynamoDB — se inicializa una sola vez (fuera del handler).
# En Lambda, AWS_REGION es inyectada automáticamente por el runtime; no hace
# falta declararla en el template (y hacerlo violaría la regla E3663 de cfn-lint).
_ddb = boto3.resource("dynamodb", region_name=os.environ.get("AWS_REGION", "eu-north-1"))


def _get_table():
    """Devuelve el objeto Table de DynamoDB. Lazy para facilitar tests con reload."""
    return _ddb.Table(os.environ["GEOCACHE_TABLE"])


def geocode(direccion: str) -> Optional[Tuple[float, float]]:
    """
    Convierte una dirección de Madrid en coordenadas (lat, lon).

    Flujo:
      1. Normalizar la clave (lower + strip).
      2. Consultar DynamoDB (GetItem).
         - Cache hit  → devolver (lat, lon).
         - Cache miss → llamar CartoCiudad.
      3. CartoCiudad:
         - 5xx / timeout → lanzar IOError.
         - Sin resultado  → devolver None.
         - OK             → guardar en DynamoDB con TTL → devolver (lat, lon).

    Parámetros:
        direccion — cadena libre con la dirección de Madrid.

    Devuelve:
        (lat, lon) si se encontró, None si no existe.

    Lanza:
        IOError si CartoCiudad devuelve 5xx o timeout.
    """
    clave = direccion.lower().strip()
    table = _get_table()

    # --- 1. Consultar caché ---
    response = table.get_item(Key={"direccion": clave})
    item = response.get("Item")
    if item:
        return float(item["lat"]), float(item["lon"])

    # --- 2. Llamar CartoCiudad ---
    try:
        resp = httpx.get(CARTOCIUDAD_URL, params={"q": direccion}, timeout=CARTOCIUDAD_TIMEOUT)
        resp.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise IOError(f"CartoCiudad devolvió error HTTP {exc.response.status_code}") from exc
    except httpx.TimeoutException as exc:
        raise IOError("CartoCiudad no respondió en el tiempo límite") from exc

    data = resp.json()

    # state != 0 significa sin resultado
    if data.get("state", 1) != 0 or data.get("lat") is None:
        return None

    lat = float(data["lat"])
    lon = float(data["lng"])

    # --- 3. Guardar en caché ---
    table.put_item(
        Item={
            "direccion": clave,
            "lat": str(lat),
            "lon": str(lon),
            "ttl": int(time.time()) + TTL_SECONDS,
        }
    )

    return lat, lon
