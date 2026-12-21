# madenv-lite — Design

## 1. Arquitectura general

```
Cliente
  │
  │  GET /entorno?direccion=...
  ▼
┌─────────────────────────────────┐
│   API Gateway HTTP API          │
│   Stage: $default               │
│   Ruta: GET /entorno            │
└────────────────┬────────────────┘
                 │ Lambda proxy integration
                 ▼
┌─────────────────────────────────┐
│   Lambda: entorno-handler       │
│   Python 3.12 · arm64           │
│   512 MB · timeout 15 s         │
│   X-Ray tracing: Active         │
└──┬──────────────────────────┬───┘
   │                          │
   │ (arranque)               │ (cada petición)
   ▼                          ▼
┌──────────────┐    ┌───────────────────────────┐
│  S3 Bucket   │    │  DynamoDB Table (caché)    │
│  colegios    │    │  geocodificacion-cache      │
│  .json       │    │  PK: direccion (String)     │
└──────────────┘    │  TTL: 30 días               │
                    └────────────┬──────────────┘
                                 │ miss
                                 ▼
                    ┌────────────────────────────┐
                    │  CartoCiudad API (externa) │
                    │  HTTPS · timeout 5 s       │
                    └────────────────────────────┘
```

**Flujo de una petición:**

1. API Gateway recibe `GET /entorno?direccion=...` y la reenvía a Lambda como evento proxy.
2. Lambda valida el parámetro (RF-01, RE-01).
3. Lambda consulta DynamoDB por la dirección normalizada (RF-02).
   - **Cache hit:** usa las coordenadas almacenadas.
   - **Cache miss:** llama a CartoCiudad, guarda el resultado en DynamoDB con TTL = ahora + 30 días.
4. Lambda filtra el array de colegios en memoria con haversine y separa los dos radios (RF-03).
5. Lambda devuelve la respuesta JSON (RF-01).

---

## 2. Estructura de ficheros

```
madenv-lite/
├── template.yaml                  # SAM — infraestructura completa
├── samconfig.toml                 # Parámetros de despliegue (región, stack name)
├── data/
│   └── colegios_madrid.json       # Muestra de colegios (se sube a S3 manualmente)
├── src/
│   └── entorno/
│       ├── handler.py             # Lambda handler
│       ├── geocoder.py            # Lógica CartoCiudad + caché DynamoDB
│       ├── distances.py           # Fórmula haversine
│       └── requirements.txt       # httpx, aws-lambda-powertools, boto3
├── tests/
│   ├── conftest.py                # Fixtures: evento API GW, colegios mock, DynamoDB mock
│   ├── test_handler.py            # Tests del handler (casos RF + RE)
│   ├── test_geocoder.py           # Tests del geocoder (caché hit/miss, errores)
│   └── test_distances.py          # Tests de haversine
├── postman_collection.json        # Colección Postman (RT-02)
└── README.md
```

---

## 3. Recursos AWS (SAM `template.yaml`)

### 3.1 Parámetros

| Parámetro | Tipo | Valor por defecto | Uso |
|---|---|---|---|
| `StageName` | String | `prod` | Stage de API Gateway |
| `ColegiosS3Key` | String | `colegios_madrid.json` | Clave del objeto en S3 |

### 3.2 Recursos

#### `ColegiosBucket` — S3

```yaml
Type: AWS::S3::Bucket
Properties:
  BucketEncryption:
    ServerSideEncryptionConfiguration:
      - ServerSideEncryptionByDefault:
          SSEAlgorithm: AES256
  PublicAccessBlockConfiguration:
    BlockPublicAcls: true
    BlockPublicPolicy: true
    IgnorePublicAcls: true
    RestrictPublicBuckets: true
  VersioningConfiguration:
    Status: Enabled
```

> El nombre del bucket lo genera SAM automáticamente para garantizar unicidad. Se expone como output para poder subirle el JSON.

#### `GeoCacheTable` — DynamoDB

```yaml
Type: AWS::DynamoDB::Table
Properties:
  BillingMode: PAY_PER_REQUEST
  AttributeDefinitions:
    - AttributeName: direccion
      AttributeType: S
  KeySchema:
    - AttributeName: direccion
      KeyType: HASH
  TimeToLiveSpecification:
    AttributeName: ttl
    Enabled: true
  SSESpecification:
    SSEEnabled: true
```

> `PAY_PER_REQUEST` = on-demand. Sin capacidad aprovisionada que cobrar en reposo.

#### `EntornoFunction` — Lambda

```yaml
Type: AWS::Serverless::Function
Properties:
  Handler: handler.lambda_handler
  Runtime: python3.12
  Architectures: [arm64]
  MemorySize: 512
  Timeout: 15
  Tracing: Active
  Environment:
    Variables:
      COLEGIOS_BUCKET: !Ref ColegiosBucket
      COLEGIOS_KEY: !Ref ColegiosS3Key
      GEOCACHE_TABLE: !Ref GeoCacheTable
      POWERTOOLS_SERVICE_NAME: madenv-lite
      LOG_LEVEL: INFO
  Policies:
    - S3ReadPolicy:
        BucketName: !Ref ColegiosBucket
    - DynamoDBCrudPolicy:          # SAM managed policy; se restringe más abajo
        TableName: !Ref GeoCacheTable
  Events:
    GetEntorno:
      Type: HttpApi
      Properties:
        Path: /entorno
        Method: GET
        ApiId: !Ref EntornoApi
```

> **Nota IAM:** `DynamoDBCrudPolicy` de SAM otorga más permisos de los necesarios. En el rol generado se sobreescribe con una política inline que restringe a `GetItem` y `PutItem` únicamente. Ver sección 3.3.

#### `EntornoApi` — API Gateway HTTP API

```yaml
Type: AWS::Serverless::HttpApi
Properties:
  StageName: !Ref StageName
  AccessLogSettings:
    DestinationArn: !GetAtt ApiAccessLogGroup.Arn
    Format: >-
      {"requestId":"$context.requestId","ip":"$context.identity.sourceIp",
       "method":"$context.httpMethod","path":"$context.path",
       "status":"$context.status","responseLength":"$context.responseLength",
       "integrationLatency":"$context.integrationLatency"}
  DefaultRouteSettings:
    ThrottlingBurstLimit: 50
    ThrottlingRateLimit: 20
```

> Throttling conservador para un laboratorio: 20 rps sostenidas, burst de 50. Evita sorpresas de coste.

#### Log groups

```yaml
# Lambda
EntornoFunctionLogGroup:
  Type: AWS::Logs::LogGroup
  Properties:
    LogGroupName: !Sub /aws/lambda/${EntornoFunction}
    RetentionInDays: 7

# API Gateway access logs
ApiAccessLogGroup:
  Type: AWS::Logs::LogGroup
  Properties:
    LogGroupName: !Sub /aws/apigateway/madenv-lite-${StageName}
    RetentionInDays: 7
```

### 3.3 Política IAM inline (mínimo privilegio real)

SAM genera el rol automáticamente. Añadimos una `AWS::IAM::Policy` adicional con `Condition` para restringir al ARN exacto:

```yaml
EntornoFunctionExtraPolicy:
  Type: AWS::IAM::Policy
  Properties:
    PolicyName: madenv-lite-minimal
    PolicyDocument:
      Version: "2012-10-17"
      Statement:
        - Sid: S3ReadColegios
          Effect: Allow
          Action: s3:GetObject
          Resource: !Sub "arn:aws:s3:::${ColegiosBucket}/${ColegiosS3Key}"
        - Sid: DynamoGeoCacheRW
          Effect: Allow
          Action:
            - dynamodb:GetItem
            - dynamodb:PutItem
          Resource: !GetAtt GeoCacheTable.Arn
    Roles:
      - !Ref EntornoFunctionRole
```

> SAM crea `EntornoFunctionRole` automáticamente cuando se usa `Policies:`. La política inline añade las restricciones de ARN exacto que las managed policies de SAM no expresan.

### 3.4 Outputs

```yaml
Outputs:
  ApiEndpoint:
    Value: !Sub "https://${EntornoApi}.execute-api.${AWS::Region}.amazonaws.com/${StageName}/entorno"
  ColegiosBucketName:
    Value: !Ref ColegiosBucket
  GeoCacheTableName:
    Value: !Ref GeoCacheTable
```

---

## 4. Diseño del código

### 4.1 `handler.py`

```
lambda_handler(event, context)
  │
  ├─ Validación (RE-01)
  │    direccion = event["queryStringParameters"].get("direccion", "")
  │    len == 0 or len > 200 → 400
  │
  ├─ geocode(direccion)   ← geocoder.py
  │    None   → 422
  │    IOError → 502
  │
  ├─ find_nearby(lat, lon, COLEGIOS)  ← distances.py
  │    → { "500m": [...], "1km": [...] }
  │
  └─ Respuesta 200 JSON
```

Variables de módulo (se cargan en arranque, fuera del handler):

```python
import boto3, json, os

s3 = boto3.client("s3")
_raw = s3.get_object(Bucket=os.environ["COLEGIOS_BUCKET"],
                     Key=os.environ["COLEGIOS_KEY"])
COLEGIOS = json.loads(_raw["Body"].read())
METADATA = {
    "fuente": COLEGIOS["fuente"],
    "licencia": COLEGIOS["licencia"],
    "fecha_descarga": COLEGIOS["fecha_descarga"],
}
```

> Cargar en arranque hace que las invocaciones en caliente no paguen la latencia de S3. En frío, el coste es una sola llamada a S3 que luego se reutiliza.

### 4.2 `geocoder.py`

```python
def geocode(direccion: str) -> tuple[float, float] | None:
    """
    Devuelve (lat, lon) o None si no se encuentra.
    Lanza IOError si CartoCiudad falla con 5xx o timeout.
    """
    # 1. Buscar en DynamoDB
    # 2. Cache hit → return (lat, lon)
    # 3. Cache miss → llamar CartoCiudad (httpx, timeout=5 s)
    # 4. 5xx / timeout → raise IOError
    # 5. Sin resultado → return None
    # 6. Resultado → guardar en DynamoDB con ttl = now + 30d → return (lat, lon)
```

**Esquema del ítem DynamoDB:**

```json
{
  "direccion": "calle gran via 1 madrid",   // PK — normalizada a minúsculas
  "lat": 40.4200,
  "lon": -3.7025,
  "ttl": 1760000000                          // Unix timestamp epoch + 30 días
}
```

La clave se normaliza (`.lower().strip()`) antes de guardar y consultar, para maximizar los cache hits.

**Endpoint CartoCiudad:**

```
GET https://www1.sedecatastro.gob.es/Cartografia/mapa.aspx
    ?url=geocodermagico&...
```

> Se usa el endpoint oficial de CartoCiudad / Catastro. Sin autenticación, sin API key. El timeout de 5 s protege al handler del timeout de 15 s.

### 4.3 `distances.py`

```python
import math

EARTH_RADIUS_M = 6_371_000

def haversine(lat1, lon1, lat2, lon2) -> float:
    """Distancia en metros entre dos puntos."""
    ...

def find_nearby(lat: float, lon: float, colegios: list) -> dict:
    """
    Devuelve {"500m": [...], "1km": [...]}.
    Cada entrada incluye todos los campos del colegio + distancia_metros.
    """
    results = []
    for c in colegios["centros"]:
        d = haversine(lat, lon, c["latitud"], c["longitud"])
        if d <= 1000:
            results.append({**c, "distancia_metros": round(d)})
    results.sort(key=lambda x: x["distancia_metros"])
    return {
        "500m":  [r for r in results if r["distancia_metros"] <= 500],
        "1km":   [r for r in results if r["distancia_metros"] >  500],
    }
```

### 4.4 Formato del JSON de colegios (`colegios_madrid.json`)

```json
{
  "fuente": "datos.madrid.es — Equipamientos educativos",
  "licencia": "Creative Commons Reconocimiento 4.0 Internacional",
  "fecha_descarga": "2025-01-15",
  "centros": [
    {
      "nombre": "CEIP Lope de Vega",
      "tipo": "Centro de Educación Infantil y Primaria",
      "latitud": 40.4123,
      "longitud": -3.7001
    }
  ]
}
```

Los metadatos (`fuente`, `licencia`, `fecha_descarga`) están en el propio archivo para que sean fáciles de actualizar sin tocar el código.

---

## 5. Estrategia de tests

### 5.1 Estructura de fixtures (`conftest.py`)

```python
@pytest.fixture
def apigw_event():
    """Evento mínimo de API Gateway HTTP API con queryStringParameters."""

@pytest.fixture
def colegios_mock():
    """Lista de ~5 colegios con coordenadas reales del centro de Madrid."""

@pytest.fixture
def dynamo_mock(mocker):
    """Mock de boto3 DynamoDB que simula GetItem (miss) y PutItem."""

@pytest.fixture
def cartociudad_ok(mocker):
    """Mock de httpx que devuelve coordenadas válidas."""

@pytest.fixture
def cartociudad_not_found(mocker):
    """Mock de httpx que devuelve respuesta sin resultado."""

@pytest.fixture
def cartociudad_error(mocker):
    """Mock de httpx que lanza httpx.HTTPStatusError con status 500."""
```

### 5.2 Casos por archivo

**`test_handler.py`**

| Test | Fixture | Espera |
|---|---|---|
| `test_200_valid` | `cartociudad_ok`, `colegios_mock` | status 200, campos correctos |
| `test_400_missing` | — | status 400, campo `sugerencia` |
| `test_400_too_long` | — | status 400 |
| `test_422_not_found` | `cartociudad_not_found` | status 422 |
| `test_502_geocoder_error` | `cartociudad_error` | status 502 |
| `test_cache_hit` | `dynamo_mock` con hit | CartoCiudad no se llama |
| `test_two_radii` | colegios a 300 m y 700 m | arrays separados correctamente |
| `test_no_nearby` | colegios muy lejos | ambos arrays `[]` |

**`test_geocoder.py`**

- TTL calculado correctamente (≈ ahora + 30 días).
- Normalización de la clave (mayúsculas → minúsculas).
- DynamoDB `PutItem` se llama solo en cache miss.

**`test_distances.py`**

- `haversine` sobre dos puntos conocidos (tolerancia ±1 m).
- `find_nearby` con punto dentro del Retiro devuelve colegios esperados del mock.

### 5.3 Dependencias de test

```
pytest
pytest-mock
moto[s3,dynamodb]   # mock de AWS SDK sin infraestructura real
```

---

## 6. `samconfig.toml`

```toml
version = 0.1

[default.deploy.parameters]
stack_name     = "madenv-lite"
region         = "eu-north-1"
confirm_changeset = true
capabilities   = "CAPABILITY_IAM"
resolve_s3     = true
```

---

## 7. Decisiones de diseño relevantes para el aprendizaje

| Decisión | Alternativa descartada | Razón |
|---|---|---|
| Cargar colegios en arranque (módulo) | Cargar en cada invocación | Evita latencia S3 en caliente; el archivo es estático |
| DynamoDB como caché de geocodificación | ElastiCache / sin caché | On-demand es más barato que ElastiCache; sin caché se llama siempre a CartoCiudad |
| TTL nativo de DynamoDB | Lambda que borra ítems | DynamoDB borra los ítems caducados automáticamente; sin código extra |
| httpx (async-compatible) en vez de requests | requests | httpx permite migrar a async en el futuro sin cambiar la API |
| Normalizar la clave antes de guardar en caché | Guardar tal cual | "Calle Mayor 1" y "calle mayor 1" son la misma dirección; sin normalización se duplican entradas |
| Dos arrays en la respuesta (`colegios_500m`, `colegios_1km`) | Un array con campo `radio` | Más fácil de consumir por el cliente; no requiere filtrado en frontend |
| `arm64` + Python 3.12 | `x86_64` | Graviton2: ~20 % mejor precio/rendimiento; sin dependencias nativas que lo impidan |
| HTTP API (no REST API) | REST API | HTTP API es ~70 % más barata por petición; no necesitamos WAF ni usage plans en el laboratorio |
