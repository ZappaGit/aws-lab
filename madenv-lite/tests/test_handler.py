"""
Tests de handler.py — TDD.

El handler carga COLEGIOS desde S3 en el arranque del módulo.
Los tests usan el fixture colegios_s3_mock (moto) para simular eso.

Coordenadas de referencia (conftest.py):
  Puerta del Sol: 40.4168, -3.7038  ← cartociudad_ok devuelve estas
  CEIP Cercano  : ~340 m (en colegios_500m)
  IES Medio     : ~720 m (en colegios_1km)
"""

import importlib
import json
import os
from types import SimpleNamespace

import boto3
import pytest
from moto import mock_aws


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_FAKE_CONTEXT = SimpleNamespace(
    function_name="madenv-lite-test",
    function_version="$LATEST",
    invoked_function_arn="arn:aws:lambda:eu-north-1:123456789012:function:madenv-lite-test",
    memory_limit_in_mb=512,
    aws_request_id="test-request-id",
    log_group_name="/aws/lambda/madenv-lite-test",
    log_stream_name="2026/01/01/[$LATEST]test",
    remaining_time_in_millis=lambda: 10000,
)


def _invoke(handler_mod, event):
    """Invoca el lambda_handler con un contexto Lambda dummy."""
    return handler_mod.lambda_handler(event, _FAKE_CONTEXT)


def _body(response):
    return json.loads(response["body"])


# ---------------------------------------------------------------------------
# Tests de validación (RE-01) — no necesitan S3 ni geocoder
# ---------------------------------------------------------------------------


def test_400_missing_param(monkeypatch):
    """Sin parámetro 'direccion' → 400."""
    monkeypatch.setenv("COLEGIOS_BUCKET", "dummy")
    monkeypatch.setenv("COLEGIOS_KEY", "dummy.json")
    monkeypatch.setenv("GEOCACHE_TABLE", "dummy-table")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")

    # Parchear S3 para que el arranque del módulo no falle
    with mock_aws():
        import boto3 as b3
        s3 = b3.client("s3", region_name="eu-north-1")
        s3.create_bucket(
            Bucket="dummy",
            CreateBucketConfiguration={"LocationConstraint": "eu-north-1"},
        )
        s3.put_object(
            Bucket="dummy",
            Key="dummy.json",
            Body=json.dumps({"fuente": "t", "url_origen": "t", "licencia": "t",
                             "fecha_descarga": "2026-01-01", "centros": []}).encode(),
        )
        import src.entorno.handler as handler_mod
        importlib.reload(handler_mod)

        event = {"queryStringParameters": None, "requestContext": {}}
        resp = _invoke(handler_mod, event)
        assert resp["statusCode"] == 400
        body = _body(resp)
        assert "sugerencia" in body


def test_400_empty_param(monkeypatch):
    """Parámetro 'direccion' vacío → 400."""
    monkeypatch.setenv("COLEGIOS_BUCKET", "dummy2")
    monkeypatch.setenv("COLEGIOS_KEY", "dummy.json")
    monkeypatch.setenv("GEOCACHE_TABLE", "dummy-table")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")

    with mock_aws():
        import boto3 as b3
        s3 = b3.client("s3", region_name="eu-north-1")
        s3.create_bucket(
            Bucket="dummy2",
            CreateBucketConfiguration={"LocationConstraint": "eu-north-1"},
        )
        s3.put_object(
            Bucket="dummy2", Key="dummy.json",
            Body=json.dumps({"fuente": "t", "url_origen": "t", "licencia": "t",
                             "fecha_descarga": "2026-01-01", "centros": []}).encode(),
        )
        import src.entorno.handler as handler_mod
        importlib.reload(handler_mod)

        event = {"queryStringParameters": {"direccion": ""}, "requestContext": {}}
        resp = _invoke(handler_mod, event)
        assert resp["statusCode"] == 400


def test_400_too_long(monkeypatch):
    """'direccion' de 201 caracteres → 400."""
    monkeypatch.setenv("COLEGIOS_BUCKET", "dummy3")
    monkeypatch.setenv("COLEGIOS_KEY", "dummy.json")
    monkeypatch.setenv("GEOCACHE_TABLE", "dummy-table")
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")

    with mock_aws():
        import boto3 as b3
        s3 = b3.client("s3", region_name="eu-north-1")
        s3.create_bucket(
            Bucket="dummy3",
            CreateBucketConfiguration={"LocationConstraint": "eu-north-1"},
        )
        s3.put_object(
            Bucket="dummy3", Key="dummy.json",
            Body=json.dumps({"fuente": "t", "url_origen": "t", "licencia": "t",
                             "fecha_descarga": "2026-01-01", "centros": []}).encode(),
        )
        import src.entorno.handler as handler_mod
        importlib.reload(handler_mod)

        event = {"queryStringParameters": {"direccion": "a" * 201}, "requestContext": {}}
        resp = _invoke(handler_mod, event)
        assert resp["statusCode"] == 400


# ---------------------------------------------------------------------------
# Tests que necesitan S3 + geocoder + DynamoDB
# ---------------------------------------------------------------------------


@mock_aws
def test_200_valid(monkeypatch, colegios_mock, cartociudad_ok):
    """Dirección válida → 200 con estructura completa."""
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Gran Vía 1, Madrid"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    assert resp["statusCode"] == 200
    body = _body(resp)
    assert "colegios_500m" in body
    assert "colegios_1km" in body
    assert "advertencia" in body
    assert "query" in body
    assert "direccion_geocodificada" in body


@mock_aws
def test_200_has_direccion_geocodificada(monkeypatch, colegios_mock, cartociudad_ok):
    """La respuesta 200 incluye direccion_geocodificada con tip_via, address, portalNumber, postalCode, lat, lng."""
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Gran Vía 1, Madrid"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    body = _body(resp)

    geo = body["direccion_geocodificada"]
    for campo in ("tip_via", "address", "portalNumber", "postalCode", "lat", "lng"):
        assert campo in geo, f"Falta campo '{campo}' en direccion_geocodificada"
    assert geo["lat"] == pytest.approx(40.4168, abs=0.001)
    assert geo["lng"] == pytest.approx(-3.7038, abs=0.001)


@mock_aws
def test_200_has_metadata_fields(monkeypatch, colegios_mock, cartociudad_ok):
    """Cada colegio en el resultado incluye fuente, licencia, fecha_descarga."""
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Gran Vía 1, Madrid"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    body = _body(resp)

    for colegio in body["colegios_500m"] + body["colegios_1km"]:
        assert "fuente" in colegio
        assert "licencia" in colegio
        assert "fecha_descarga" in colegio


@mock_aws
def test_422_not_found(monkeypatch, colegios_mock, cartociudad_not_found):
    """CartoCiudad sin resultado → 422."""
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Calle Inventada 999"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    assert resp["statusCode"] == 422
    assert "sugerencia" in _body(resp)


@mock_aws
def test_422_not_madrid(monkeypatch, colegios_mock, cartociudad_not_madrid):
    """Dirección fuera de Madrid capital → 422 con sugerencia sobre cobertura."""
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Calle Real 1, Alcobendas"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    assert resp["statusCode"] == 422
    body = _body(resp)
    assert "sugerencia" in body
    assert "28079" in body["sugerencia"]


@mock_aws
def test_502_geocoder_error(monkeypatch, colegios_mock, cartociudad_error):
    """CartoCiudad 5xx → 502."""
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Gran Vía 1, Madrid"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    assert resp["statusCode"] == 502
    assert "sugerencia" in _body(resp)


@mock_aws
def test_cache_hit_used(monkeypatch, colegios_mock, cartociudad_ok):
    """Cuando hay cache hit, CartoCiudad no se llama."""
    import time
    _setup_aws(monkeypatch, colegios_mock)

    import boto3 as b3
    table_name = os.environ.get("GEOCACHE_TABLE", "geocache-handler-test")
    ddb = b3.resource("dynamodb", region_name="eu-north-1")
    table = ddb.Table(table_name)
    geo_data = {
        "lat": 40.4168, "lng": -3.7038,
        "tip_via": "CALLE", "address": "GRAN VIA",
        "portalNumber": 1, "postalCode": "28013", "muniCode": "28079",
    }
    table.put_item(Item={
        "direccion": "gran vía 1, madrid",
        "geo_data": json.dumps(geo_data),
        "ttl": int(time.time()) + 30 * 86400,
    })

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Gran Vía 1, Madrid"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    assert resp["statusCode"] == 200
    cartociudad_ok.assert_not_called()


@mock_aws
def test_two_radii_correct(monkeypatch, colegios_mock, cartociudad_ok):
    """
    Con cartociudad_ok devolviendo Puerta del Sol:
      CEIP Cercano (~340 m) → colegios_500m
      IES Medio (~720 m)    → colegios_1km
    """
    _setup_aws(monkeypatch, colegios_mock)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Gran Vía 1, Madrid"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    body = _body(resp)

    nombres_500 = [c["nombre"] for c in body["colegios_500m"]]
    nombres_1km = [c["nombre"] for c in body["colegios_1km"]]
    assert "CEIP Cercano" in nombres_500
    assert "IES Medio" in nombres_1km


@mock_aws
def test_no_nearby_empty_arrays(monkeypatch, colegios_mock, mocker):
    """Coordenadas en el Atlántico → ambos arrays vacíos."""
    _setup_aws(monkeypatch, colegios_mock)

    # cartociudad devuelve coordenadas del Atlántico, pero dentro de "Madrid capital"
    # para pasar la validación de muniCode
    mock_response = mocker.MagicMock()
    mock_response.status_code = 200
    mock_response.text = json.dumps({
        "state": 0, "lat": 43.0, "lng": -20.0,
        "tip_via": "CALLE", "address": "TEST", "portalNumber": 1,
        "postalCode": "28000", "muniCode": "28079",
        "address": "TEST", "noNumber": False,
    })
    mock_response.raise_for_status.return_value = None
    mocker.patch("httpx.get", return_value=mock_response)

    import src.entorno.handler as handler_mod
    importlib.reload(handler_mod)

    event = {"queryStringParameters": {"direccion": "Lugar Lejano"}, "requestContext": {}}
    resp = _invoke(handler_mod, event)
    body = _body(resp)
    assert body["colegios_500m"] == []
    assert body["colegios_1km"] == []


# ---------------------------------------------------------------------------
# Helper interno para setup de AWS mock
# ---------------------------------------------------------------------------

import os


def _setup_aws(monkeypatch, colegios_mock):
    """Crea bucket S3 y tabla DynamoDB en moto y parchea variables de entorno."""
    bucket_name = "handler-test-bucket"
    key = "colegios_madrid.json"
    table_name = "geocache-handler-test"

    monkeypatch.setenv("COLEGIOS_BUCKET", bucket_name)
    monkeypatch.setenv("COLEGIOS_KEY", key)
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("POWERTOOLS_SERVICE_NAME", "test")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")

    import boto3 as b3

    s3 = b3.client("s3", region_name="eu-north-1")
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

    ddb = b3.resource("dynamodb", region_name="eu-north-1")
    ddb.create_table(
        TableName=table_name,
        KeySchema=[{"AttributeName": "direccion", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "direccion", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
