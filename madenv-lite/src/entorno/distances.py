"""
Cálculo de distancias geográficas con la fórmula haversine.
Sin dependencias externas: solo math de la biblioteca estándar.
"""

import math

EARTH_RADIUS_M = 6_371_000  # Radio medio de la Tierra en metros

RADIO_500M = 500
RADIO_1KM = 1_000


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Distancia en metros entre dos puntos expresados en grados decimales (WGS84).

    Fórmula haversine:
        a = sin²(Δlat/2) + cos(lat1) · cos(lat2) · sin²(Δlon/2)
        c = 2 · atan2(√a, √(1−a))
        d = R · c
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)

    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return EARTH_RADIUS_M * c


def find_nearby(lat: float, lon: float, colegios: dict) -> dict:
    """
    Filtra los colegios dentro de los radios de 500 m y 1 km del punto dado.

    Parámetros:
        lat, lon   — coordenadas del punto de búsqueda (WGS84).
        colegios   — dict con clave "centros" (lista de dicts con latitud/longitud).

    Devuelve:
        {
            "500m": [lista de colegios a ≤ 500 m, ordenados por distancia asc],
            "1km":  [lista de colegios a > 500 m y ≤ 1000 m, ordenados por distancia asc],
        }
    Cada elemento de las listas incluye todos los campos originales del colegio
    más el campo "distancia_metros" (int, redondeado).
    """
    dentro_1km: list[dict] = []

    for centro in colegios.get("centros", []):
        d = haversine(lat, lon, centro["latitud"], centro["longitud"])
        if d <= RADIO_1KM:
            entrada = {**centro, "distancia_metros": round(d)}
            dentro_1km.append(entrada)

    dentro_1km.sort(key=lambda x: x["distancia_metros"])

    return {
        "500m": [c for c in dentro_1km if c["distancia_metros"] <= RADIO_500M],
        "1km": [c for c in dentro_1km if c["distancia_metros"] > RADIO_500M],
    }
