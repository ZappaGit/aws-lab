"""
Tests de distances.py — TDD: estos tests se escriben antes de la implementación.

Referencia geográfica:
  Puerta del Sol:  40.4168, -3.7038
  Plaza Mayor:     40.4154, -3.7074  → ~340 m
"""

import math

import pytest

from src.entorno.distances import find_nearby, haversine


class TestHaversine:
    def test_known_points_sol_to_mayor(self):
        """Puerta del Sol → Plaza Mayor: distancia real ~340 m."""
        d = haversine(40.4168, -3.7038, 40.4154, -3.7074)
        assert 330 <= d <= 350, f"Esperado ~340 m, obtenido {d:.1f} m"

    def test_same_point_is_zero(self):
        d = haversine(40.4168, -3.7038, 40.4168, -3.7038)
        assert d == pytest.approx(0.0, abs=1e-6)

    def test_returns_float(self):
        d = haversine(40.0, -3.0, 41.0, -4.0)
        assert isinstance(d, float)

    def test_symmetry(self):
        """haversine(A, B) == haversine(B, A)."""
        d1 = haversine(40.4168, -3.7038, 40.4154, -3.7074)
        d2 = haversine(40.4154, -3.7074, 40.4168, -3.7038)
        assert d1 == pytest.approx(d2, rel=1e-9)


class TestFindNearby:
    # Puerta del Sol
    LAT = 40.4168
    LON = -3.7038

    def test_splits_radii_correctly(self, colegios_mock):
        """
        CEIP Cercano a ~340 m → colegios_500m.
        IES Medio a ~720 m    → colegios_1km.
        Los demás (>1 km)     → no aparecen.
        """
        result = find_nearby(self.LAT, self.LON, colegios_mock)

        nombres_500 = [c["nombre"] for c in result["500m"]]
        nombres_1km = [c["nombre"] for c in result["1km"]]

        assert "CEIP Cercano" in nombres_500
        assert "IES Medio" in nombres_1km
        assert "Colegio Retiro" not in nombres_500
        assert "Colegio Retiro" not in nombres_1km

    def test_empty_when_no_nearby(self, colegios_mock):
        """Punto en el Atlántico → ambos arrays vacíos."""
        result = find_nearby(43.0, -20.0, colegios_mock)
        assert result["500m"] == []
        assert result["1km"] == []

    def test_sorted_by_distance_ascending(self, colegios_mock):
        """Los resultados dentro de cada radio están ordenados por distancia asc."""
        # Usamos un punto más centrado para tener varios en 1 km
        result = find_nearby(40.4165, -3.7090, colegios_mock)
        for key in ("500m", "1km"):
            distancias = [c["distancia_metros"] for c in result[key]]
            assert distancias == sorted(distancias), f"Radio {key} no está ordenado"

    def test_exactly_500m_goes_to_500m_bucket(self):
        """Un colegio exactamente a 500 m va a '500m', no a '1km'."""
        # Calculamos un punto que esté a 500 m al norte del origen
        # 500 m en latitud ≈ 500/111320 grados
        offset_lat = 500 / 111_320
        centro_en_500m = {
            "fuente": "test",
            "url_origen": "test",
            "licencia": "test",
            "fecha_descarga": "2026-01-01",
            "centros": [
                {
                    "nombre": "Colegio 500m",
                    "tipo": "test",
                    "latitud": self.LAT + offset_lat,
                    "longitud": self.LON,
                }
            ],
        }
        result = find_nearby(self.LAT, self.LON, centro_en_500m)
        nombres_500 = [c["nombre"] for c in result["500m"]]
        nombres_1km = [c["nombre"] for c in result["1km"]]
        assert "Colegio 500m" in nombres_500
        assert "Colegio 500m" not in nombres_1km

    def test_result_includes_distancia_metros(self, colegios_mock):
        """Cada elemento del resultado incluye el campo distancia_metros (int)."""
        result = find_nearby(self.LAT, self.LON, colegios_mock)
        for entry in result["500m"] + result["1km"]:
            assert "distancia_metros" in entry
            assert isinstance(entry["distancia_metros"], int)

    def test_result_preserves_original_fields(self, colegios_mock):
        """Los campos originales del colegio (nombre, tipo, lat, lon) se conservan."""
        result = find_nearby(self.LAT, self.LON, colegios_mock)
        for entry in result["500m"] + result["1km"]:
            assert "nombre" in entry
            assert "tipo" in entry
            assert "latitud" in entry
            assert "longitud" in entry
