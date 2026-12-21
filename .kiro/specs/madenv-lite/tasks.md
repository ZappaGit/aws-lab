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
  └── tests/
  ```
- Crear `samconfig.toml` con los valores de `design.md` §6.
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
- Crear `README.md` con título y sección de "Cómo desplegar" vacía (se rellena en Tarea 8).

**Verifica:** `tree madenv-lite` muestra la estructura esperada; `samconfig.toml` tiene `region = "eu-north-1"` y `stack_name = "madenv-lite"`.

---

## Tarea 2 — Datos de colegios (`colegios_madrid.json`)

**Dependencias:** Tarea 1

**Qué hacer:**
- Crear `data/colegios_madrid.json` con el esquema de `design.md` §4.4.
- Incluir una muestra de **al menos 20 centros** con coordenadas reales del municipio de Madrid, tomados o adaptados del dataset público de equipamientos educativos de `datos.madrid.es` (licencia CC-BY 4.0).
- Asegurarse de que hay centros en distintas zonas (centro, norte, sur) para que los tests de radios tengan variedad.
- Los campos obligatorios por centro: `nombre`, `tipo`, `latitud`, `longitud`.

**Verifica:** `python -c "import json; d=json.load(open('data/colegios_madrid.json')); print(len(d['centros']), 'centros')"` imprime ≥ 20.

---

## Tarea 3 — Módulo `distances.py`

**Dependencias:** Tarea 1

**Qué hacer:**
- Implementar `src/entorno/distances.py` con:
  - `haversine(lat1, lon1, lat2, lon2) -> float` — distancia en metros.
  - `find_nearby(lat, lon, colegios: dict) -> dict` — devuelve `{"500m": [...], "1km": [...]}` según `design.md` §4.3.
- Sin dependencias externas (solo `math`).

**Verifica:** ejecutar `pytest tests/test_distances.py -v`; todos los tests pasan.

---

## Tarea 4 — Módulo `geocoder.py`

**Dependencias:** Tarea 1

**Qué hacer:**
- Implementar `src/entorno/geocoder.py` con la función `geocode(direccion: str)` según `design.md` §4.2:
  - Normalizar la clave (`.lower().strip()`).
  - Consultar DynamoDB (`GetItem`). Cache hit → devolver `(lat, lon)`.
  - Cache miss → llamar CartoCiudad con `httpx`, timeout 5 s.
  - CartoCiudad 5xx o timeout → lanzar `IOError`.
  - CartoCiudad sin resultado → devolver `None`.
  - Resultado válido → guardar en DynamoDB (`PutItem`) con `ttl = int(time.time()) + 30*86400` → devolver `(lat, lon)`.
- Leer el nombre de la tabla de `os.environ["GEOCACHE_TABLE"]`.
- Usar `boto3.resource("dynamodb")` para DynamoDB.

**Verifica:** ejecutar `pytest tests/test_geocoder.py -v`; todos los tests pasan.

---

## Tarea 5 — Handler principal (`handler.py`)

**Dependencias:** Tareas 2, 3, 4

**Qué hacer:**
- Implementar `src/entorno/handler.py` según `design.md` §4.1:
  - En el módulo (fuera del handler): cargar `COLEGIOS` desde S3 y extraer `METADATA`.
  - `lambda_handler(event, context)`:
    - Extraer `direccion` de `event["queryStringParameters"]`.
    - Validar (RE-01): ausente, vacío o > 200 caracteres → 400.
    - Llamar `geocode(direccion)`:
      - `None` → 422.
      - `IOError` → 502.
    - Llamar `find_nearby(lat, lon, COLEGIOS)`.
    - Enriquecer cada resultado con `METADATA` (`fuente`, `licencia`, `fecha_descarga`).
    - Devolver respuesta 200 con el esquema de RF-01.
  - Usar `aws_lambda_powertools.Logger` para logs estructurados y `aws_lambda_powertools.Tracer` para X-Ray.
  - Cada respuesta de error incluye `error` y `sugerencia`.

**Verifica:** ejecutar `pytest tests/test_handler.py -v`; los 8 casos pasan.

---

## Tarea 6 — Tests completos

**Dependencias:** Tareas 3, 4, 5

**Qué hacer:**
- Crear `tests/conftest.py` con los fixtures de `design.md` §5.1:
  - `apigw_event(direccion)` — factory que genera el evento proxy de HTTP API.
  - `colegios_mock` — 5 centros ficticios en el centro de Madrid con coordenadas conocidas (incluir uno a ~300 m y otro a ~700 m de la Puerta del Sol para los tests de radios).
  - `dynamo_mock` — mock de `boto3` vía `moto` que simula la tabla `GeoCacheTable`.
  - `cartociudad_ok` — mock de `httpx.get` que devuelve coordenadas de Puerta del Sol.
  - `cartociudad_not_found` — mock que devuelve respuesta válida pero sin candidatos.
  - `cartociudad_error` — mock que lanza `httpx.HTTPStatusError` con status 503.
- Crear `tests/test_distances.py`:
  - `test_haversine_known_points`: distancia entre dos puntos cuya distancia real es conocida (tolerancia ±5 m).
  - `test_find_nearby_splits_radii`: con `colegios_mock`, verificar que los arrays 500m y 1km son correctos.
  - `test_find_nearby_empty`: punto en el Atlántico → ambos arrays vacíos.
- Crear `tests/test_geocoder.py`:
  - `test_cache_miss_calls_cartociudad`: sin entrada en DynamoDB, llama a CartoCiudad y guarda.
  - `test_cache_hit_skips_cartociudad`: con entrada en DynamoDB, no llama a CartoCiudad.
  - `test_ttl_is_30_days`: el TTL guardado está entre `now + 29d` y `now + 31d`.
  - `test_normalizes_key`: "Calle Mayor 1" y "calle mayor 1" producen el mismo hit.
  - `test_not_found_returns_none`: CartoCiudad sin resultado → `None`.
  - `test_5xx_raises_ioerror`: CartoCiudad 5xx → `IOError`.
- Crear `tests/test_handler.py` con los 8 casos de `design.md` §5.2.

**Verifica:** `pytest tests/ -v` → todos los tests en verde. `pytest --tb=short` sin errores de importación.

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
  ├── Tarea 2 (datos JSON)
  │     └── Tarea 5 (handler) ◄─┐
  ├── Tarea 3 (distances)  ──────┤
  ├── Tarea 4 (geocoder)   ──────┤
  │                              │
  │     Tarea 6 (tests) ◄────────┘
  │
  └── Tarea 7 (template.yaml)
        └── [despliegue manual, fuera del spec]

Tarea 5 → Tarea 8 (Postman)
Tareas 1-8 → Tarea 9 (README)
```

---

## Checklist final antes de desplegar

- [ ] `sam validate --lint --region eu-north-1` sin errores.
- [ ] `pytest tests/ -v` — todos en verde.
- [ ] `data/colegios_madrid.json` tiene ≥ 20 centros con lat/lon válidas.
- [ ] Ningún secreto, token ni clave hardcodeada en el código.
- [ ] Variables de entorno en `template.yaml`, no en el código.
- [ ] `samconfig.toml` tiene `region = "eu-north-1"`.
- [ ] Log groups con `RetentionInDays: 7`.
- [ ] Política IAM usa ARN exacto (no `*`) para S3 y DynamoDB.
