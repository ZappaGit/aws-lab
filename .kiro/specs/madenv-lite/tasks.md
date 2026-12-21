# madenv-lite — Tasks

Orden de ejecución: de arriba a abajo. Cada tarea indica sus dependencias, el fichero o recurso que produce y cómo verificar que está bien.

---

## Tarea 1 — Scaffolding del proyecto

**Dependencias:** ninguna

**Qué hacer:**
- Crear la estructura de directorios:
  ```
  madenv-lite/
  ├── src/entorno/
  ├── data/
  ├── scripts/
  └── tests/
  ```
- Crear `samconfig.toml` con los valores de `design.md` §6. Este fichero **se versiona** (no añadir a `.gitignore`); no contiene secretos, solo región y nombre del stack.
- Crear `src/entorno/requirements.txt` con:
  ```
  aws-lambda-powertools[tracer]>=2.30.0
  httpx>=0.27.0
  ```
  (`boto3` lo provee el runtime de Lambda; no hace falta declararlo aquí, pero sí en `requirements-dev.txt` para los tests locales).
- Crear `requirements-dev.txt` en la raíz:
  ```
  pytest
  pytest-mock
  moto[s3,dynamodb]>=5.0.0
  boto3>=1.34.0
  httpx>=0.27.0
  aws-lambda-powertools[tracer]>=2.30.0
  ```
- Crear `.gitignore` que excluya `__pycache__/`, `*.pyc`, `.aws-sam/`, `.env` y `*.egg-info/`. **No incluir `samconfig.toml`**.
- Crear `README.md` con título y sección de "Cómo desplegar" vacía (se rellena en Tarea 9).

**Verifica:** `tree madenv-lite` muestra la estructura esperada; `samconfig.toml` tiene `region = "eu-north-1"` y `stack_name = "madenv-lite"`; `samconfig.toml` no aparece en `.gitignore`.

---

## Tarea 2 — Script de descarga de datos (`scripts/fetch_colegios.py`)

**Dependencias:** Tarea 1

**Qué hacer:**
- Crear `scripts/fetch_colegios.py` que:
  1. Descargue el dataset **"Centros educativos en Madrid"** desde su URL de descarga directa:
     ```
     https://datos.madrid.es/egob/catalogo/300614-0-centros-educativos.csv
     ```
     CSV separado por `;`, codificación `latin-1`. Licencia CC BY 4.0.
  2. Filtre las filas que tengan valores válidos en `LATITUD` y `LONGITUD` (no vacíos, convertibles a float).
  3. Filtre solo las filas cuya columna `TIPO` contenga alguna de las siguientes subcadenas (case-insensitive), que corresponden a centros educativos propiamente dichos:
     - `ColegiosPublicos`
     - `ColegiosPrivadosConcertados`
     - `ColegiosPrivados`
     - `Institutos`
     - `EscuelasInfantiles`
  4. Tome una muestra aleatoria de entre 20 y 50 centros (con `random.sample`, semilla fijable por argumento `--seed` para reproducibilidad).
  5. Guarde `data/colegios_madrid.json` con el esquema de `design.md` §4.4:
     ```json
     {
       "fuente": "Portal de Datos Abiertos del Ayuntamiento de Madrid — Centros educativos en Madrid",
       "url_origen": "https://datos.madrid.es/egob/catalogo/300614-0-centros-educativos.csv",
       "licencia": "Creative Commons Attribution 4.0 International (CC BY 4.0)",
       "fecha_descarga": "<fecha de hoy en ISO 8601>",
       "centros": [
         {
           "nombre": "...",
           "tipo": "...",
           "latitud": 40.123,
           "longitud": -3.456
         }
       ]
     }
     ```
     - `nombre`: columna `NOMBRE` del CSV.
     - `tipo`: columna `TIPO` del CSV (el valor completo, que es una ruta de categoría como `/contenido/entidadesYorganismos/CentrosEducacion/ColegiosPublicos`).
     - `latitud` / `longitud`: columnas `LATITUD` / `LONGITUD` convertidas a float.
  6. Imprimir por stdout cuántos centros se descargaron, cuántos pasaron el filtro y cuántos se guardaron.
- El script no tiene dependencias externas fuera de la biblioteca estándar de Python 3.12 (usar `urllib.request` para la descarga y `csv` para el parsing).

**Verifica:**
```bash
python scripts/fetch_colegios.py --seed 42
python -c "import json; d=json.load(open('data/colegios_madrid.json')); print(len(d['centros']), 'centros,', d['fecha_descarga'])"
```
Imprime entre 20 y 50 centros y la fecha de hoy.

---

## Tarea 3 — Módulo `distances.py` (TDD)

**Dependencias:** Tarea 1

**Qué hacer:**

**Primero, los tests** (`tests/test_distances.py`):
- `test_haversine_known_points`: distancia entre la Puerta del Sol (40.4168, -3.7038) y la Plaza Mayor (40.4154, -3.7074), que es ~340 m (tolerancia ±10 m).
- `test_haversine_same_point`: distancia de un punto a sí mismo es 0.
- `test_find_nearby_splits_radii`: con un colegio a ~300 m y otro a ~700 m de la Puerta del Sol, verificar que el primero aparece en `500m` y el segundo en `1km`.
- `test_find_nearby_empty`: punto en el Atlántico (43.0, -20.0) con colegios en Madrid → ambos arrays vacíos.
- `test_find_nearby_sorted`: varios colegios en el mismo radio → ordenados por `distancia_metros` ascendente.
- `test_find_nearby_exactly_500m`: un colegio exactamente a 500 m → aparece en `500m`, no en `1km`.

**Después, la implementación** (`src/entorno/distances.py`):
- `haversine(lat1, lon1, lat2, lon2) -> float` — distancia en metros.
- `find_nearby(lat, lon, colegios: dict) -> dict` — devuelve `{"500m": [...], "1km": [...]}` según `design.md` §4.3.
- Sin dependencias externas (solo `math`).

**Verifica:** `pytest tests/test_distances.py -v` — todos los tests en verde.

---

## Tarea 4 — Módulo `geocoder.py` (TDD)

**Dependencias:** Tarea 1

**Qué hacer:**

**Primero, los tests** (`tests/test_geocoder.py`):

Estos tests necesitan los fixtures `dynamo_mock`, `cartociudad_ok`, `cartociudad_not_found` y `cartociudad_error` de `conftest.py` (Tarea 6). Crear primero los fixtures necesarios antes de escribir los tests, o usar `pytest.importorskip` si se prefiere orden estricto.

- `test_cache_miss_calls_cartociudad`: sin entrada en DynamoDB, llama a CartoCiudad y guarda el resultado.
- `test_cache_hit_skips_cartociudad`: con entrada en DynamoDB, no llama a CartoCiudad y devuelve las coordenadas cacheadas.
- `test_ttl_is_30_days`: el `ttl` guardado en DynamoDB está entre `now + 29*86400` y `now + 31*86400`.
- `test_normalizes_key`: llamar con `"Calle Mayor 1"` y luego con `"calle mayor 1"` → la segunda llamada es cache hit.
- `test_not_found_returns_none`: `cartociudad_not_found` → la función devuelve `None`.
- `test_5xx_raises_ioerror`: `cartociudad_error` → la función lanza `IOError`.

**Después, la implementación** (`src/entorno/geocoder.py`):
- `geocode(direccion: str) -> tuple[float, float] | None` según `design.md` §4.2:
  - Normalizar la clave (`.lower().strip()`).
  - `GetItem` en DynamoDB. Cache hit → devolver `(lat, lon)`.
  - Cache miss → llamar CartoCiudad con `httpx`, timeout 5 s.
  - CartoCiudad 5xx o `httpx.TimeoutException` → lanzar `IOError`.
  - CartoCiudad sin resultado → devolver `None`.
  - Resultado válido → `PutItem` en DynamoDB con `ttl = int(time.time()) + 30*86400` → devolver `(lat, lon)`.
- Leer el nombre de la tabla de `os.environ["GEOCACHE_TABLE"]`.
- Usar `boto3.resource("dynamodb")`.

**Verifica:** `pytest tests/test_geocoder.py -v` — todos los tests en verde.

---

## Tarea 5 — Handler principal (`handler.py`) (TDD)

**Dependencias:** Tareas 2, 3, 4

**Qué hacer:**

**Primero, los tests** (`tests/test_handler.py`):

Estos tests usan los fixtures de `conftest.py` (Tarea 6). Crearlos antes si no existen aún.

| Test | Fixtures necesarios | Espera |
|---|---|---|
| `test_200_valid` | `cartociudad_ok`, `colegios_s3_mock` | status 200, campos `colegios_500m`, `colegios_1km`, `advertencia` presentes |
| `test_200_has_metadata_fields` | `cartociudad_ok`, `colegios_s3_mock` | cada colegio en resultado tiene `fuente`, `licencia`, `fecha_descarga` |
| `test_400_missing_param` | — | status 400, campo `sugerencia` presente |
| `test_400_empty_param` | — | status 400 |
| `test_400_too_long` | — | status 400 (dirección de 201 caracteres) |
| `test_422_not_found` | `cartociudad_not_found`, `colegios_s3_mock` | status 422, campo `sugerencia` presente |
| `test_502_geocoder_error` | `cartociudad_error`, `colegios_s3_mock` | status 502, campo `sugerencia` presente |
| `test_cache_hit_used` | `dynamo_mock` con hit, `colegios_s3_mock` | status 200; CartoCiudad no se llama |
| `test_two_radii_correct` | `cartociudad_ok`, `colegios_s3_mock` con centro a 300 m y otro a 700 m | centro 300 m en `colegios_500m`; centro 700 m en `colegios_1km` |
| `test_no_nearby_empty_arrays` | `cartociudad_ok` (coords Atlántico), `colegios_s3_mock` | `colegios_500m == []` y `colegios_1km == []` |

**Después, la implementación** (`src/entorno/handler.py`) según `design.md` §4.1:
- Variables de módulo (arranque): cargar `COLEGIOS` desde S3, extraer `METADATA`.
- `lambda_handler(event, context)`: validar → geocodificar → calcular → responder.
- Usar `aws_lambda_powertools.Logger` y `aws_lambda_powertools.Tracer`.
- Cada respuesta de error incluye `error` y `sugerencia`.

**Verifica:** `pytest tests/test_handler.py -v` — todos los tests en verde.

---

## Tarea 6 — Fixtures y `conftest.py`

**Dependencias:** Tarea 1

**Nota:** Esta tarea puede hacerse en paralelo con las Tareas 3 y 4, o antes de ellas si se prefiere un TDD estricto. Los tests de las Tareas 3–5 dependen de estos fixtures.

**Qué hacer:**
- Crear `tests/conftest.py` con los fixtures de `design.md` §5.1:

  - `apigw_event` — factory (función que devuelve función) que genera eventos proxy de API Gateway HTTP API con `queryStringParameters`:
    ```python
    @pytest.fixture
    def apigw_event():
        def _make(direccion=None):
            params = {"direccion": direccion} if direccion is not None else {}
            return {"queryStringParameters": params, "requestContext": {...}}
        return _make
    ```

  - `colegios_mock` — dict con el esquema del JSON de colegios, con 5 centros ficticios en el centro de Madrid con coordenadas reales conocidas. Incluir:
    - Un centro a ~300 m de la Puerta del Sol (40.4168, -3.7038).
    - Un centro a ~700 m de la Puerta del Sol.
    - Tres centros a más de 1 km (para el test de arrays vacíos con otra query).

  - `colegios_s3_mock` — fixture que usa `moto` para crear un bucket S3 falso, sube `colegios_mock` como JSON y parchea las variables de entorno `COLEGIOS_BUCKET` y `COLEGIOS_KEY`. El handler cargará el JSON desde este bucket mock durante los tests.

  - `dynamo_mock` — fixture que usa `moto` para crear la tabla DynamoDB de caché con `PAY_PER_REQUEST` y TTL, y parchea `GEOCACHE_TABLE`. Variante `dynamo_mock_with_hit`: igual pero con un ítem precargado para simular cache hit.

  - `cartociudad_ok` — mock de `httpx.get` que devuelve una respuesta con las coordenadas de la Puerta del Sol (40.4168, -3.7038) en el formato que devuelve la API real de CartoCiudad.

  - `cartociudad_not_found` — mock de `httpx.get` que devuelve una respuesta válida (HTTP 200) pero sin candidatos en el resultado (array vacío o campo que indica sin resultado).

  - `cartociudad_error` — mock de `httpx.get` que lanza `httpx.HTTPStatusError` con status 503.

**Verifica:** `pytest tests/ --collect-only` lista todos los tests sin errores de importación.

---

## Tarea 7 — `template.yaml` (SAM)

**Dependencias:** Tarea 1

**Qué hacer:**
- Crear `template.yaml` con todos los recursos de `design.md` §3:
  - `ColegiosBucket` (S3 privado, cifrado, block public access, versionado).
  - `GeoCacheTable` (DynamoDB on-demand, TTL en `ttl`, SSE habilitado).
  - `EntornoFunction` (Python 3.12, arm64, 512 MB, timeout 15 s, tracing Active, variables de entorno, eventos HTTP API).
  - `EntornoApi` (HTTP API, access logs, throttling 20 rps / burst 50).
  - `EntornoFunctionLogGroup` y `ApiAccessLogGroup` (retención 7 días).
  - `EntornoFunctionExtraPolicy` (política IAM inline con ARN exacto de S3 y DynamoDB).
  - `Outputs`: `ApiEndpoint`, `ColegiosBucketName`, `GeoCacheTableName`.
- Declarar `Globals` para Lambda:
  ```yaml
  Globals:
    Function:
      CodeUri: src/entorno/
      Runtime: python3.12
      Architectures: [arm64]
      Environment:
        Variables:
          POWERTOOLS_SERVICE_NAME: madenv-lite
          LOG_LEVEL: INFO
  ```

**Verifica:** `sam validate --lint --region eu-north-1` termina sin errores ni advertencias.

---

## Tarea 8 — Colección Postman

**Dependencias:** Tarea 5

**Qué hacer:**
- Crear `postman_collection.json` en la raíz del proyecto (formato Postman Collection v2.1).
- Incluir una variable de colección `base_url` con valor por defecto `https://TODO.execute-api.eu-north-1.amazonaws.com/prod` (se actualiza tras el despliegue).
- Requests mínimos (RT-02):
  1. `GET {{base_url}}/entorno?direccion=Calle Gran Vía 1, Madrid` — test: status 200, body tiene `colegios_500m`.
  2. `GET {{base_url}}/entorno` — test: status 400, body tiene `sugerencia`.
  3. `GET {{base_url}}/entorno?direccion=` — test: status 400.
- Añadir dos requests extra para completar la cobertura manual:
  4. `GET {{base_url}}/entorno?direccion=Calle Desconocida 999999` — descripción: espera 422.
  5. `GET {{base_url}}/entorno?direccion=` + 201 caracteres — descripción: espera 400.

**Verifica:** importar la colección en Postman; los tests de los requests 1-3 aparecen correctamente definidos.

---

## Tarea 9 — README

**Dependencias:** Tareas 1–8

**Qué hacer:**
- Completar `README.md` con:
  - Descripción de una línea del proyecto.
  - **Prerrequisitos:** AWS CLI v2, SAM CLI, Python 3.12, perfil `default` con `aws login`.
  - **Despliegue paso a paso:**
    1. `sam build`
    2. `sam deploy` (primera vez usa `--guided`; las siguientes usa `samconfig.toml`).
    3. Subir el JSON de colegios al bucket: `aws s3 cp data/colegios_madrid.json s3://<ColegiosBucketName>/colegios_madrid.json --region eu-north-1`.
    4. Probar con el endpoint del output `ApiEndpoint`.
  - **Tests locales:** `pip install -r requirements-dev.txt` + `pytest tests/ -v`.
  - **Destrucción de recursos** (igual que `requirements.md`): vaciar bucket + `sam delete`.
  - **Advertencia de proximidad:** copiar el texto de RF-01.

**Verifica:** leer el README y seguir los pasos de despliegue sin consultar otro fichero.

---

## Resumen de dependencias

```
Tarea 1 (scaffolding)
  ├── Tarea 2 (script fetch_colegios.py)
  │     └── Tarea 5 (handler) ◄──────────────┐
  ├── Tarea 6 (conftest + fixtures) ──────────┤
  ├── Tarea 3 (distances, TDD) ───────────────┤
  ├── Tarea 4 (geocoder, TDD)  ───────────────┘
  │
  └── Tarea 7 (template.yaml)
        └── [despliegue manual, fuera del spec]

Tarea 5 → Tarea 8 (Postman)
Tareas 1-8 → Tarea 9 (README)
```

Las Tareas 3, 4 y 6 son independientes entre sí y pueden hacerse en paralelo. La Tarea 7 también es independiente del código.

---

## Checklist final antes de desplegar

- [ ] `sam validate --lint --region eu-north-1` sin errores.
- [ ] `pytest tests/ -v` — todos en verde.
- [ ] `data/colegios_madrid.json` generado con `scripts/fetch_colegios.py`, con 20–50 centros reales y coordenadas válidas.
- [ ] `data/colegios_madrid.json` tiene `url_origen`, `licencia` y `fecha_descarga`.
- [ ] Ningún secreto, token ni clave hardcodeada en el código.
- [ ] Variables de entorno en `template.yaml`, no en el código.
- [ ] `samconfig.toml` tiene `region = "eu-north-1"` y está versionado (no en `.gitignore`).
- [ ] Log groups con `RetentionInDays: 7`.
- [ ] Política IAM usa ARN exacto (no `*`) para S3 y DynamoDB.
