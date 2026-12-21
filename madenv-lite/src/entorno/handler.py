"""
Lambda handler para madenv-lite.
GET /entorno?direccion=<dirección> → colegios cercanos a 500 m y 1 km.

Variables de entorno requeridas:
  COLEGIOS_BUCKET — nombre del bucket S3 con el JSON de colegios.
  COLEGIOS_KEY    — clave del objeto JSON en S3.
  GEOCACHE_TABLE  — nombre de la tabla DynamoDB de caché de geocodificación.
"""

import json
import os

import boto3
from aws_lambda_powertools import Logger, Tracer

from .distances import find_nearby
from .geocoder import NotMadridError, geocode

# ---------------------------------------------------------------------------
# Observabilidad
# ---------------------------------------------------------------------------

logger = Logger()
tracer = Tracer()

# ---------------------------------------------------------------------------
# Carga del JSON de colegios en arranque (fuera del handler)
# Se ejecuta una sola vez por ejecución en frío; las invocaciones en caliente
# reutilizan COLEGIOS y METADATA sin pagar latencia de S3.
# ---------------------------------------------------------------------------

_s3 = boto3.client("s3")
_raw = _s3.get_object(
    Bucket=os.environ["COLEGIOS_BUCKET"],
    Key=os.environ["COLEGIOS_KEY"],
)
COLEGIOS: dict = json.loads(_raw["Body"].read())

METADATA: dict = {
    "fuente": COLEGIOS.get("fuente", ""),
    "licencia": COLEGIOS.get("licencia", ""),
    "fecha_descarga": COLEGIOS.get("fecha_descarga", ""),
}

# ---------------------------------------------------------------------------
# Constantes de respuesta
# ---------------------------------------------------------------------------

ADVERTENCIA = (
    "Los resultados muestran proximidad geográfica, "
    "no un ranking ni criterio de admisión."
)
MAX_DIRECCION_LEN = 200

_HEADERS = {"Content-Type": "application/json"}


def _response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": _HEADERS,
        "body": json.dumps(body, ensure_ascii=False),
    }


# ---------------------------------------------------------------------------
# Handler principal
# ---------------------------------------------------------------------------


@logger.inject_lambda_context(log_event=False)
@tracer.capture_lambda_handler
def lambda_handler(event: dict, context) -> dict:
    """Punto de entrada de la Lambda."""

    # --- Validación (RE-01) ---
    params = event.get("queryStringParameters") or {}
    direccion = params.get("direccion", "")

    if not direccion or len(direccion) > MAX_DIRECCION_LEN:
        logger.warning("Parámetro direccion inválido", extra={"direccion_len": len(direccion)})
        return _response(
            400,
            {
                "error": "Parámetro 'direccion' inválido.",
                "sugerencia": (
                    "Incluye el parámetro 'direccion' con una dirección de Madrid "
                    f"de menos de {MAX_DIRECCION_LEN} caracteres."
                ),
            },
        )

    logger.info("Petición recibida", extra={"direccion": direccion})

    # --- Geocodificación (RF-02) ---
    try:
        geo = geocode(direccion)
    except NotMadridError:
        logger.info("Dirección fuera de Madrid capital", extra={"direccion": direccion})
        return _response(
            422,
            {
                "error": "La dirección no pertenece a Madrid capital.",
                "sugerencia": (
                    "Este servicio solo cubre el municipio de Madrid capital (código 28079). "
                    "Prueba con una dirección dentro de Madrid, "
                    "por ejemplo: 'Calle Gran Vía 1, Madrid'."
                ),
            },
        )
    except IOError as exc:
        logger.error("CartoCiudad no disponible", extra={"error": str(exc)})
        return _response(
            502,
            {
                "error": "El servicio de geocodificación no está disponible.",
                "sugerencia": "Inténtalo de nuevo en unos minutos.",
            },
        )

    if geo is None:
        logger.info("Dirección no encontrada", extra={"direccion": direccion})
        return _response(
            422,
            {
                "error": "No se ha encontrado la dirección.",
                "sugerencia": (
                    "Prueba con un formato más completo, "
                    "por ejemplo: 'Calle Gran Vía 1, Madrid'."
                ),
            },
        )

    lat = geo["lat"]
    lon = geo["lng"]

    # --- Cálculo de distancias (RF-03) ---
    nearby = find_nearby(lat, lon, COLEGIOS)

    # --- Enriquecer con metadatos (RF-04) ---
    def _enrich(centros: list) -> list:
        return [{**c, **METADATA} for c in centros]

    # --- Respuesta 200 (RF-01) ---
    return _response(
        200,
        {
            "query": direccion,
            "advertencia": ADVERTENCIA,
            "direccion_geocodificada": {
                "tip_via": geo.get("tip_via", ""),
                "address": geo.get("address", ""),
                "portalNumber": geo.get("portalNumber"),
                "postalCode": geo.get("postalCode", ""),
                "lat": lat,
                "lng": lon,
            },
            "colegios_500m": _enrich(nearby["500m"]),
            "colegios_1km": _enrich(nearby["1km"]),
        },
    )
