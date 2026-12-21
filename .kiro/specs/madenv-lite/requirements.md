# madenv-lite — Requirements

## Visión general

Laboratorio de aprendizaje de AWS serverless. Dado una dirección de Madrid, devuelve los colegios cercanos a 500 m y a 1 km, ordenados por distancia. Inspirado en [MadEnv](https://github.com/ZappaGit/MadEnv).

La respuesta es de **proximidad geográfica**, no un ranking de calidad ni un criterio de admisión.

---

## Requisitos funcionales

### RF-01 — Endpoint principal

- **Ruta:** `GET /entorno`
- **Parámetro de query:** `direccion` (string, obligatorio)
- **Respuesta exitosa (200):**

```json
{
  "query": "Calle Mayor 1, Madrid",
  "advertencia": "Los resultados muestran proximidad geográfica, no un ranking ni criterio de admisión.",
  "colegios_500m": [
    {
      "nombre": "CEIP Ejemplo",
      "tipo": "Centro de Educación Infantil y Primaria",
      "distancia_metros": 234,
      "fuente": "datos.madrid.es — Equipamientos educativos",
      "licencia": "Creative Commons Reconocimiento 4.0 Internacional",
      "fecha_descarga": "2025-01-15"
    }
  ],
  "colegios_1km": [
    { "...mismo esquema..." }
  ]
}
```

- `colegios_500m`: colegios con distancia ≤ 500 m, ordenados por `distancia_metros` ascendente.
- `colegios_1km`: colegios con distancia > 500 m y ≤ 1 000 m, ordenados por `distancia_metros` ascendente.
- Si no hay colegios en un radio, el array correspondiente es `[]`.
- El campo `advertencia` aparece siempre en la respuesta 200.

### RF-02 — Geocodificación de la dirección

- La Lambda usa la **API pública de CartoCiudad** (`https://www1.sedecatastro.gob.es` / endpoint oficial de CartoCiudad) para convertir la dirección en coordenadas (latitud, longitud).
- Si CartoCiudad devuelve un resultado válido, se cachea en DynamoDB con TTL de 30 días.
- Si la dirección ya está en caché, se usa directamente sin llamar a CartoCiudad.

### RF-03 — Cálculo de distancias

- La Lambda carga el archivo de colegios desde S3 **en el arranque** (fuera del handler), no en cada invocación.
- Las distancias se calculan con la **fórmula haversine** en memoria.
- No se usa PostGIS ni ninguna base de datos geoespacial.

### RF-04 — Datos de colegios

- Archivo JSON en S3 con una muestra de equipamientos educativos de `datos.madrid.es`.
- Cada entrada incluye al menos: `nombre`, `tipo`, `latitud`, `longitud`.
- La Lambda incluye en cada resultado los campos `fuente`, `licencia` y `fecha_descarga` tomados del propio archivo o de una constante en el código.

---

## Requisitos de errores

### RE-01 — Parámetro ausente o demasiado largo

- **Condición:** `direccion` no está presente, es cadena vacía, o supera 200 caracteres.
- **Respuesta:** `400 Bad Request`

```json
{
  "error": "Parámetro 'direccion' inválido.",
  "sugerencia": "Incluye el parámetro 'direccion' con una dirección de Madrid de menos de 200 caracteres."
}
```

### RE-02 — Dirección no encontrada

- **Condición:** CartoCiudad no devuelve coordenadas para la dirección indicada.
- **Respuesta:** `422 Unprocessable Entity`

```json
{
  "error": "No se ha encontrado la dirección.",
  "sugerencia": "Prueba con un formato más completo, por ejemplo: 'Calle Gran Vía 1, Madrid'."
}
```

### RE-03 — Fallo de CartoCiudad

- **Condición:** CartoCiudad devuelve un error HTTP (5xx) o la conexión supera el timeout.
- **Respuesta:** `502 Bad Gateway`

```json
{
  "error": "El servicio de geocodificación no está disponible.",
  "sugerencia": "Inténtalo de nuevo en unos minutos."
}
```

---

## Requisitos no funcionales

### RNF-01 — Plataforma y runtime

- **Compute:** AWS Lambda, Python 3.12, arquitectura `arm64` (Graviton2).
- **API:** API Gateway HTTP API (no REST API).
- **Despliegue:** AWS SAM (`template.yaml`).
- **Región:** `eu-north-1`.

> **Por qué HTTP API:** hasta ~70 % más barata por petición que REST API y latencia menor. Las funciones exclusivas de REST API (WAF, caché, usage plans) no se necesitan en este laboratorio.

> **Por qué arm64:** Graviton2 ofrece hasta un 20 % mejor precio/rendimiento que x86_64 en Lambda, y Python 3.12 es compatible.

### RNF-02 — Almacenamiento

- **S3:** un bucket privado que contiene el JSON de colegios. La Lambda tiene acceso de solo lectura (`s3:GetObject`) a ese bucket y solo a ese objeto.
- **DynamoDB:** una tabla on-demand para la caché de geocodificación, con TTL habilitado en el atributo `ttl`. La Lambda tiene permisos mínimos (`dynamodb:GetItem`, `dynamodb:PutItem`) solo a esa tabla.

> **Por qué DynamoDB on-demand:** tráfico de laboratorio es esporádico; on-demand elimina el coste de capacidad aprovisionada en reposo.

### RNF-03 — IAM de mínimo privilegio

- El rol de ejecución de la Lambda incluye solo:
  - `s3:GetObject` sobre el ARN exacto del objeto JSON de colegios.
  - `dynamodb:GetItem` y `dynamodb:PutItem` sobre el ARN exacto de la tabla de caché.
  - `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` (gestionados por SAM con `AWSLambdaBasicExecutionRole`).

### RNF-04 — Observabilidad

- Logs en CloudWatch Logs con **retención de 7 días**.
- Formato de log estructurado (JSON) mediante AWS Lambda Powertools for Python.
- Tracing con AWS X-Ray habilitado en la función y en el stage de API Gateway.

### RNF-05 — Sin autenticación

- El endpoint es público en esta versión. No se configura ningún autorizador en API Gateway.

### RNF-06 — Seguridad básica

- El bucket S3 bloquea el acceso público (`BlockPublicAcls: true`, etc.).
- La tabla DynamoDB está cifrada con la clave gestionada por AWS por defecto.
- Ningún secreto, token ni clave aparece en el código ni en el repositorio.

---

## Tests

### RT-01 — Tests unitarios con pytest

- CartoCiudad se simula con fixtures (no se hacen llamadas reales a la red).
- Casos mínimos a cubrir:
  - Dirección válida → respuesta 200 con los campos correctos.
  - `direccion` ausente → 400.
  - `direccion` demasiado larga → 400.
  - CartoCiudad no encuentra la dirección → 422.
  - CartoCiudad falla con 5xx → 502.
  - Dirección ya en caché DynamoDB → se usa la caché (CartoCiudad no se llama).
  - Dirección con colegios a ambos radios → arrays separados correctamente.
  - Dirección sin colegios en ningún radio → ambos arrays vacíos.

### RT-02 — Colección de Postman

- Archivo `postman_collection.json` en la raíz del proyecto.
- Requests mínimos:
  - `GET /entorno?direccion=Calle Gran Vía 1, Madrid` → espera 200.
  - `GET /entorno` (sin parámetro) → espera 400.
  - `GET /entorno?direccion=` (vacío) → espera 400.

---

## Coste esperado (Free Tier y más allá)

| Servicio | Uso estimado (laboratorio) | Coste aproximado |
|---|---|---|
| Lambda | < 1 M invocaciones/mes, < 400 GB·s | **Gratis** (Free Tier permanente) |
| API Gateway HTTP API | < 1 M peticiones/mes | **Gratis** (Free Tier 12 meses; luego ~0,001 $/petición) |
| DynamoDB on-demand | < 1 M lecturas + escrituras/mes | **Gratis** (Free Tier permanente) |
| S3 | < 5 GB almacenamiento, < 20 000 GET/mes | **Gratis** (Free Tier 12 meses) |
| CloudWatch Logs | < 5 GB ingestión/mes | **Gratis** (Free Tier) |
| X-Ray | < 100 000 trazas/mes | **Gratis** (Free Tier permanente) |

**Coste real esperado: 0 € al mes** con uso de laboratorio dentro del Free Tier.

> Ningún servicio de este proyecto tiene coste **por hora** (no hay instancias EC2, RDS, NAT Gateway ni similares). El único riesgo de coste sería un bucle de llamadas masivo accidental.

---

## Destrucción de recursos

Al terminar el laboratorio, ejecuta:

```bash
sam delete --stack-name madenv-lite --region eu-north-1
```

Esto elimina la función Lambda, la API Gateway, la tabla DynamoDB, el log group y los roles IAM creados por SAM. El bucket S3 **no se elimina automáticamente** si tiene objetos; vacíalo primero:

```bash
aws s3 rm s3://<nombre-del-bucket> --recursive --region eu-north-1
sam delete --stack-name madenv-lite --region eu-north-1
```

---

## Fuera de alcance (esta versión)

- Autenticación o autorización.
- Otros tipos de equipamiento (parques, centros de salud, etc.).
- Paginación.
- Cobertura fuera de Madrid.
- Pipeline CI/CD.
