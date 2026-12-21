"""
Fixtures compartidos para todos los tests de madenv-lite.

Coordenadas de referencia:
  Puerta del Sol: 40.4168, -3.7038
  Centro a ~300 m: Calle Mayor 1 aprox → 40.4154, -3.7074  (~340 m)
  Centro a ~700 m: Plaza de Oriente → 40.4182, -3.7141     (~720 m)
  Centro a >1 km: Retiro → 40.4153, -3.6844               (~1.7 km)
"""

import json
import os

import boto3
import pytest
from moto import mock_aws

# ---------------------------------------------------------------------------
# Respuesta real de CartoCiudad /find (grabada el 2026-12-21):
# GET https://www.cartociudad.es/geocoder/api/geocoder/find?q=Gran+Via+1+Madrid
# ---------------------------------------------------------------------------
_CARTOCIUDAD_FIND_RESPONSE = {
    "id": "13.PV.MUN_280790753478",
    "province": "Madrid",
    "provinceCode": "28",
    "muni": "Madrid",
    "muniCode": "28079",
    "type": "portal",
    "tip_via": "CALLE",
    "address": "GRAN VIA",
    "postalCode": "28013",
    "lat": 40.4168,
    "lng": -3.7038,
    "portalNumber": 1,
    "noNumber": False,
    "state": 0,
}

_CARTOCIUDAD_NOT_FOUND_RESPONSE = {
    "state": 1,
    "stateMsg": "No results found",
    "lat": None,
    "lng": None,
}

# Respuesta real cuando la dirección no existe: CartoCiudad devuelve cuerpo vacío
_CARTOCIUDAD_EMPTY_BODY = ""

# Respuesta de CartoCiudad para una dirección fuera de Madrid capital
_CARTOCIUDAD_NOT_MADRID_RESPONSE = {
    "id": "13.PV.MUN_280650012345",
    "province": "Madrid",
    "provinceCode": "28",
    "muni": "Alcobendas",
    "muniCode": "28006",
    "type": "portal",
    "tip_via": "CALLE",
    "address": "REAL",
    "postalCode": "28100",
    "lat": 40.5345,
    "lng": -3.6435,
    "portalNumber": 1,
    "noNumber": False,
    "state": 0,
}


# ---------------------------------------------------------------------------
# Colegios mock — coordenadas calculadas desde la Puerta del Sol (40.4168, -3.7038)
# ---------------------------------------------------------------------------
COLEGIOS_MOCK_DATA = {
    "fuente": "Portal de Datos Abiertos del Ayuntamiento de Madrid — Centros educativos en Madrid",
    "url_origen": "https://datos.madrid.es/egob/catalogo/300614-0-centros-educativos.csv",
    "licencia": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
    "fecha_descarga": "2026-12-21",
    "centros": [
        # ~340 m de Puerta del Sol  → debe aparecer en colegios_500m
        {
            "nombre": "CEIP Cercano",
            "tipo": "/contenido/entidadesYorganismos/CentrosEducacion/ColegiosPublicos",
            "latitud": 40.4154,
            "longitud": -3.7074,
        },
        # ~720 m de Puerta del Sol  → debe aparecer en colegios_1km
        {
            "nombre": "IES Medio",
            "tipo": "/contenido/entidadesYorganismos/CentrosEducacion/Institutos",
            "latitud": 40.4182,
            "longitud": -3.7141,
        },
        # ~1.7 km de Puerta del Sol → fuera de ambos radios
        {
            "nombre": "Colegio Retiro",
            "tipo": "/contenido/entidadesYorganismos/CentrosEducacion/ColegiosPublicos",
            "latitud": 40.4153,
            "longitud": -3.6844,
        },
        # ~2.1 km → fuera
        {
            "nombre": "Escuela Norte",
            "tipo": "/contenido/entidadesYorganismos/CentrosEducacion/EscuelasInfantiles",
            "latitud": 40.4350,
            "longitud": -3.6980,
        },
        # ~2.5 km → fuera
        {
            "nombre": "Colegio Sur",
            "tipo": "/contenido/entidadesYorganismos/CentrosEducacion/ColegiosPrivadosConcertados",
            "latitud": 40.3950,
            "longitud": -3.6980,
        },
    ],
}


@pytest.fixture
def apigw_event():
    """
    Factory de eventos API Gateway HTTP API proxy.
    Uso: apigw_event("Calle Mayor 1")  o  apigw_event(None) para sin parámetro.
    """

    def _make(direccion=None):
        params = {}
        if direccion is not None:
            params["direccion"] = direccion
        return {
            "version": "2.0",
            "routeKey": "GET /entorno",
            "rawPath": "/entorno",
            "rawQueryString": f"direccion={direccion}" if direccion else "",
            "queryStringParameters": params if params else None,
            "requestContext": {
                "accountId": "123456789012",
                "apiId": "testapi",
                "http": {
                    "method": "GET",
                    "path": "/entorno",
                    "sourceIp": "127.0.0.1",
                    "userAgent": "pytest",
                },
                "requestId": "test-request-id",
                "stage": "$default",
            },
            "isBase64Encoded": False,
        }

    return _make


@pytest.fixture
def colegios_mock():
    """Dict con el esquema completo del JSON de colegios (5 centros)."""
    return COLEGIOS_MOCK_DATA


@pytest.fixture
def colegios_s3_mock(colegios_mock, monkeypatch):
    """
    Bucket S3 falso (moto) con el JSON de colegios subido.
    Parchea COLEGIOS_BUCKET y COLEGIOS_KEY en las variables de entorno
    para que el handler las lea sin tocar AWS real.
    """
    bucket_name = "madenv-lite-test-bucket"
    key = "colegios_madrid.json"

    monkeypatch.setenv("COLEGIOS_BUCKET", bucket_name)
    monkeypatch.setenv("COLEGIOS_KEY", key)
    monkeypatch.setenv("GEOCACHE_TABLE", "geocache-test-table")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "madenv-lite-test")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    with mock_aws():
        s3 = boto3.client("s3", region_name="eu-north-1")
        s3.create_bucket(
            Bucket=bucket_name,
            CreateBucketConfiguration={"LocationConstraint": "eu-north-1"},
        )
        s3.put_object(
            Bucket=bucket_name,
            Key=key,
            Body=json.dumps(colegios_mock).encode("utf-8"),
            ContentType="application/json",
        )
        yield {"bucket": bucket_name, "key": key}


@pytest.fixture
def dynamo_mock(monkeypatch):
    """
    Tabla DynamoDB falsa (moto) para la caché de geocodificación.
    Parchea GEOCACHE_TABLE.
    """
    table_name = "geocache-test-table"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)

    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="eu-north-1")
        table = ddb.create_table(
            TableName=table_name,
            KeySchema=[{"AttributeName": "direccion", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "direccion", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield table


@pytest.fixture
def dynamo_mock_with_hit(dynamo_mock):
    """
    Como dynamo_mock pero con un ítem precargado para simular cache hit.
    La dirección normalizada 'calle mayor 1' apunta a Puerta del Sol.
    """
    import json
    import time

    geo_data = {
        "lat": 40.4168,
        "lng": -3.7038,
        "tip_via": "CALLE",
        "address": "MAYOR",
        "portalNumber": 1,
        "postalCode": "28012",
        "muniCode": "28079",
    }
    dynamo_mock.put_item(
        Item={
            "direccion": "calle mayor 1",
            "geo_data": json.dumps(geo_data),
            "ttl": int(time.time()) + 30 * 86400,
        }
    )
    yield dynamo_mock


@pytest.fixture
def cartociudad_ok(mocker):
    """
    Mock de httpx.get que devuelve la respuesta real de CartoCiudad /find
    con coordenadas de la Puerta del Sol (40.4168, -3.7038).
    """
    import json as _j
    mock_response = mocker.MagicMock()
    mock_response.status_code = 200
    mock_response.text = _j.dumps(_CARTOCIUDAD_FIND_RESPONSE)
    mock_response.raise_for_status.return_value = None
    return mocker.patch("httpx.get", return_value=mock_response)


@pytest.fixture
def cartociudad_not_found(mocker):
    """
    Mock de httpx.get que devuelve HTTP 200 pero sin coordenadas válidas
    (state != 0, lat/lng None), simulando una dirección no encontrada.
    """
    import json as _j
    mock_response = mocker.MagicMock()
    mock_response.status_code = 200
    mock_response.text = _j.dumps(_CARTOCIUDAD_NOT_FOUND_RESPONSE)
    mock_response.raise_for_status.return_value = None
    return mocker.patch("httpx.get", return_value=mock_response)


@pytest.fixture
def cartociudad_error(mocker):
    """
    Mock de httpx.get que lanza HTTPStatusError con status 503,
    simulando un fallo del servicio de CartoCiudad.
    """
    import httpx

    mock_request = mocker.MagicMock(spec=httpx.Request)
    mock_response = mocker.MagicMock(spec=httpx.Response)
    mock_response.status_code = 503

    error = httpx.HTTPStatusError(
        "503 Service Unavailable",
        request=mock_request,
        response=mock_response,
    )
    return mocker.patch("httpx.get", side_effect=error)


@pytest.fixture
def cartociudad_empty_body(mocker):
    """
    Mock de httpx.get que devuelve HTTP 200 con cuerpo vacío,
    tal como hace CartoCiudad cuando la dirección no existe.
    Verificado con: find?q=xyzzy+inexistente+qwerty
    """
    mock_response = mocker.MagicMock()
    mock_response.status_code = 200
    mock_response.text = _CARTOCIUDAD_EMPTY_BODY
    mock_response.raise_for_status.return_value = None
    return mocker.patch("httpx.get", return_value=mock_response)


@pytest.fixture
def cartociudad_not_madrid(mocker):
    """
    Mock de httpx.get que devuelve una dirección fuera de Madrid capital
    (muniCode != '28079'), por ejemplo Alcobendas.
    """
    import json as _j
    mock_response = mocker.MagicMock()
    mock_response.status_code = 200
    mock_response.text = _j.dumps(_CARTOCIUDAD_NOT_MADRID_RESPONSE)
    mock_response.raise_for_status.return_value = None
    return mocker.patch("httpx.get", return_value=mock_response)
