"""
Descarga el dataset "Centros educativos en Madrid" del Portal de Datos Abiertos
del Ayuntamiento de Madrid y guarda una muestra de 20-50 centros en data/colegios_madrid.json.

Fuente:
    https://datos.madrid.es/egob/catalogo/300614-0-centros-educativos.csv
Licencia:
    Creative Commons Attribution 4.0 International (CC BY 4.0)

Uso:
    python scripts/fetch_colegios.py [--seed SEED] [--sample N] [--out RUTA]
"""

import argparse
import csv
import io
import json
import os
import random
import sys
import urllib.request
from datetime import date

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

DATASET_URL = "https://datos.madrid.es/egob/catalogo/300614-0-centros-educativos.csv"
DATASET_ENCODING = "latin-1"
DATASET_DELIMITER = ";"

FUENTE = "Portal de Datos Abiertos del Ayuntamiento de Madrid — Centros educativos en Madrid"
LICENCIA = "Creative Commons Attribution 4.0 International (CC BY 4.0)"

# Subcadenas que identifican centros educativos propiamente dichos
# (campo TIPO del CSV, que es una ruta de categoría)
TIPOS_VALIDOS = [
    "ColegiosPublicos",
    "ColegiosPrivadosConcertados",
    "ColegiosPrivados",
    "Institutos",
    "EscuelasInfantiles",
]

SAMPLE_MIN = 20
SAMPLE_MAX = 50


# ---------------------------------------------------------------------------
# Lógica principal
# ---------------------------------------------------------------------------


def descargar_csv(url: str) -> str:
    """Descarga el CSV y devuelve el contenido como str (latin-1)."""
    print(f"Descargando {url} ...")
    with urllib.request.urlopen(url) as response:
        raw_bytes = response.read()
    return raw_bytes.decode(DATASET_ENCODING)


def parsear_centros(contenido_csv: str) -> list[dict]:
    """
    Parsea el CSV y devuelve la lista de centros que superan el filtro:
    - LATITUD y LONGITUD no vacíos y convertibles a float.
    - TIPO contiene alguna de las subcadenas en TIPOS_VALIDOS.
    """
    reader = csv.DictReader(
        io.StringIO(contenido_csv),
        delimiter=DATASET_DELIMITER,
        quotechar='"',
    )

    centros = []
    total = 0

    for fila in reader:
        total += 1

        # Filtro de coordenadas
        lat_str = fila.get("LATITUD", "").strip()
        lon_str = fila.get("LONGITUD", "").strip()
        if not lat_str or not lon_str:
            continue
        try:
            latitud = float(lat_str)
            longitud = float(lon_str)
        except ValueError:
            continue

        # Filtro de tipo
        tipo = fila.get("TIPO", "").strip()
        if not any(t.lower() in tipo.lower() for t in TIPOS_VALIDOS):
            continue

        nombre = fila.get("NOMBRE", "").strip()
        if not nombre:
            continue

        centros.append(
            {
                "nombre": nombre,
                "tipo": tipo,
                "latitud": latitud,
                "longitud": longitud,
            }
        )

    return centros, total


def tomar_muestra(centros: list[dict], n: int, seed: int | None) -> list[dict]:
    """Devuelve una muestra aleatoria de n centros."""
    rng = random.Random(seed)
    n = min(n, len(centros))
    return rng.sample(centros, n)


def guardar_json(centros: list[dict], ruta_salida: str) -> None:
    """Guarda los centros en el JSON con el esquema requerido por el handler."""
    os.makedirs(os.path.dirname(ruta_salida), exist_ok=True)
    payload = {
        "fuente": FUENTE,
        "url_origen": DATASET_URL,
        "licencia": LICENCIA,
        "fecha_descarga": date.today().isoformat(),
        "centros": centros,
    }
    with open(ruta_salida, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="Descarga y muestrea centros educativos de Madrid")
    parser.add_argument("--seed", type=int, default=42, help="Semilla aleatoria (default: 42)")
    parser.add_argument(
        "--sample",
        type=int,
        default=SAMPLE_MAX,
        help=f"Número de centros a guardar (default: {SAMPLE_MAX}, rango: {SAMPLE_MIN}-{SAMPLE_MAX})",
    )
    parser.add_argument(
        "--out",
        default=os.path.join(os.path.dirname(__file__), "..", "data", "colegios_madrid.json"),
        help="Ruta de salida del JSON (default: data/colegios_madrid.json)",
    )
    args = parser.parse_args()

    if not (SAMPLE_MIN <= args.sample <= SAMPLE_MAX):
        print(f"ERROR: --sample debe estar entre {SAMPLE_MIN} y {SAMPLE_MAX}", file=sys.stderr)
        sys.exit(1)

    try:
        contenido = descargar_csv(DATASET_URL)
    except Exception as e:
        print(f"ERROR al descargar el dataset: {e}", file=sys.stderr)
        sys.exit(1)

    centros_filtrados, total = parsear_centros(contenido)
    muestra = tomar_muestra(centros_filtrados, args.sample, args.seed)

    ruta_salida = os.path.normpath(args.out)
    guardar_json(muestra, ruta_salida)

    print(f"  Total filas descargadas : {total}")
    print(f"  Centros tras filtro     : {len(centros_filtrados)}")
    print(f"  Centros guardados       : {len(muestra)}")
    print(f"  Guardado en             : {ruta_salida}")


if __name__ == "__main__":
    main()
