"""
Tests de geocoder.py — TDD.

CartoCiudad devuelve un objeto JSON con 'lat', 'lng' y 'state' (0 = OK).
Los fixtures de httpx viven en conftest.py.
"""

import json
import os
import time

import boto3
import pytest
from moto import mock_aws

# El módulo bajo test se importa después de parchearlo, dentro de cada test,
# para que las variables de entorno ya estén en su sitio cuando se importe.


def _make_table(table_name: str = "geocache-test"):
    """Crea la tabla DynamoDB de caché en moto y devuelve el recurso."""
    ddb = boto3.resource("dynamodb", region_name="eu-north-1")
    table = ddb.create_table(
        TableName=table_name,
        KeySchema=[{"AttributeName": "direccion", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "direccion", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    return table


# ---------------------------------------------------------------------------
# Importación del módulo bajo test dentro del contexto de moto
# ---------------------------------------------------------------------------


@mock_aws
def test_cache_miss_calls_cartociudad(monkeypatch, cartociudad_ok):
    """Cache miss → llama a CartoCiudad, guarda en DynamoDB, devuelve (lat, lon)."""
    table_name = "geocache-miss-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    result = geocoder_mod.geocode("Gran Vía 1, Madrid")

    assert result is not None
    assert result["lat"] == pytest.approx(40.4168, abs=0.001)
    assert result["lng"] == pytest.approx(-3.7038, abs=0.001)
    # CartoCiudad debe haberse llamado una vez
    cartociudad_ok.assert_called_once()


@mock_aws
def test_cache_hit_skips_cartociudad(monkeypatch, cartociudad_ok):
    """Cache hit → no llama a CartoCiudad, devuelve las coords almacenadas."""
    table_name = "geocache-hit-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    table = _make_table(table_name)

    table.put_item(
        Item={
            "direccion": "calle mayor 1",
            "geo_data": json.dumps({
                "lat": 40.4154,
                "lng": -3.7074,
                "tip_via": "CALLE",
                "address": "MAYOR",
                "portalNumber": 1,
                "postalCode": "28012",
                "muniCode": "28079",
            }),
            "ttl": int(time.time()) + 30 * 86400,
        }
    )

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    result = geocoder_mod.geocode("Calle Mayor 1")

    assert result is not None
    # Debe devolver las coordenadas de la caché (Calle Mayor), no las de CartoCiudad
    assert result["lat"] == pytest.approx(40.4154, abs=0.001)
    assert result["lng"] == pytest.approx(-3.7074, abs=0.001)
    cartociudad_ok.assert_not_called()


@mock_aws
def test_ttl_is_30_days(monkeypatch, cartociudad_ok):
    """El TTL guardado en DynamoDB está en el rango [now+29d, now+31d]."""
    table_name = "geocache-ttl-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    table = _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    before = int(time.time())
    geocoder_mod.geocode("Gran Vía 1, Madrid")
    after = int(time.time())

    item = table.get_item(Key={"direccion": "gran vía 1, madrid"}).get("Item", {})
    assert "ttl" in item
    assert "geo_data" in item
    ttl = int(item["ttl"])
    assert before + 29 * 86400 <= ttl <= after + 31 * 86400


@mock_aws
def test_normalizes_key(monkeypatch, cartociudad_ok):
    """'Gran Vía 1' y 'gran vía 1' deben producir el mismo cache hit."""
    table_name = "geocache-norm-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    # Primera llamada: cache miss → guarda en DynamoDB
    geocoder_mod.geocode("Gran Vía 1, Madrid")
    # Segunda llamada con distinta capitalización: debe ser cache hit
    geocoder_mod.geocode("gran vía 1, madrid")

    # CartoCiudad solo debe haberse llamado una vez (la segunda fue hit)
    assert cartociudad_ok.call_count == 1


@mock_aws
def test_not_found_returns_none(monkeypatch, cartociudad_not_found):
    """CartoCiudad sin resultado (state != 0) → devuelve None."""
    table_name = "geocache-notfound-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    result = geocoder_mod.geocode("Dirección Inexistente 99999")
    assert result is None


@mock_aws
def test_5xx_raises_ioerror(monkeypatch, cartociudad_error):
    """CartoCiudad 5xx → lanza IOError."""
    table_name = "geocache-5xx-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    with pytest.raises(IOError):
        geocoder_mod.geocode("Gran Vía 1, Madrid")


@mock_aws
def test_empty_body_returns_none(monkeypatch, cartociudad_empty_body):
    """CartoCiudad devuelve cuerpo vacío (dirección inexistente) → None, no excepción."""
    table_name = "geocache-empty-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    result = geocoder_mod.geocode("xyzzy inexistente qwerty")
    assert result is None


@mock_aws
def test_not_madrid_raises_error(monkeypatch, cartociudad_not_madrid):
    """muniCode != '28079' → lanza NotMadridError."""
    table_name = "geocache-notmadrid-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    with pytest.raises(geocoder_mod.NotMadridError):
        geocoder_mod.geocode("Calle Real 1, Alcobendas")


@mock_aws
def test_cache_stores_and_returns_full_geo_data(monkeypatch, cartociudad_ok):
    """El dict devuelto contiene lat, lng, tip_via, address, portalNumber, postalCode."""
    table_name = "geocache-fulldata-test"
    monkeypatch.setenv("GEOCACHE_TABLE", table_name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-north-1")
    _make_table(table_name)

    import importlib
    import src.entorno.geocoder as geocoder_mod
    importlib.reload(geocoder_mod)

    result = geocoder_mod.geocode("Gran Vía 1, Madrid")

    assert result is not None
    for campo in ("lat", "lng", "tip_via", "address", "portalNumber", "postalCode"):
        assert campo in result, f"Falta campo '{campo}' en el resultado"
    assert result["lat"] == pytest.approx(40.4168, abs=0.001)
    assert result["lng"] == pytest.approx(-3.7038, abs=0.001)
