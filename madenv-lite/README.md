# madenv-lite

Laboratorio AWS serverless. Dada una dirección de Madrid, devuelve los colegios cercanos a 500 m y a 1 km, ordenados por distancia.

> ⚠️ **Los resultados muestran proximidad geográfica, no un ranking ni criterio de admisión.**

Tecnologías: API Gateway HTTP API · Lambda Python 3.12 arm64 · DynamoDB · S3 · CartoCiudad · AWS SAM · eu-north-1.

---

## Prerrequisitos

- AWS CLI v2 con `aws login` (perfil `default` configurado)
- SAM CLI (`sam --version` ≥ 1.100)
- Python 3.12

---

## Despliegue paso a paso

### 1. Generar el JSON de colegios

```bash
python scripts/fetch_colegios.py --seed 42
```

Descarga el dataset público de `datos.madrid.es` y guarda una muestra de 50 centros en `data/colegios_madrid.json`.

### 2. Compilar

```bash
sam build
```

SAM instala las dependencias de `src/entorno/requirements.txt` y prepara el artefacto para arm64.

### 3. Desplegar

**Primera vez** (crea `samconfig.toml` si no existe):
```bash
sam deploy --guided
```
Acepta los valores por defecto; confirma cuando pregunte por el changeset.

**Siguientes veces** (usa `samconfig.toml`):
```bash
sam deploy
```

Al final del despliegue verás los outputs:
```
ApiEndpoint        → https://<id>.execute-api.eu-north-1.amazonaws.com/prod/entorno
ColegiosBucketName → madenv-lite-colegiosbucket-<sufijo>
GeoCacheTableName  → madenv-lite-GeoCacheTable-<sufijo>
```

### 4. Subir el JSON de colegios al bucket S3

```bash
aws s3 cp data/colegios_madrid.json \
  s3://<ColegiosBucketName>/colegios_madrid.json \
  --region eu-north-1
```

Sustituye `<ColegiosBucketName>` con el valor del output del paso anterior.

### 5. Probar el endpoint

```bash
curl "https://<id>.execute-api.eu-north-1.amazonaws.com/prod/entorno?direccion=Calle+Gran+Vía+1,+Madrid"
```

O importa `postman_collection.json` en Postman y actualiza la variable `base_url`.

---

## Tests locales

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

Todos los tests usan mocks (moto, pytest-mock); no se conectan a AWS ni a CartoCiudad.

---

## Destrucción de recursos

Cuando termines el laboratorio, elimina todos los recursos para evitar costes:

```bash
# 1. Vaciar el bucket S3 (sam delete no puede borrar un bucket con objetos)
aws s3 rm s3://<ColegiosBucketName> --recursive --region eu-north-1

# 2. Eliminar el stack completo
sam delete --stack-name madenv-lite --region eu-north-1
```

Esto elimina: la función Lambda, la API Gateway, la tabla DynamoDB, los log groups y los roles IAM.

---

## Estructura del proyecto

```
madenv-lite/
├── src/entorno/
│   ├── handler.py        # Lambda handler
│   ├── geocoder.py       # CartoCiudad + caché DynamoDB
│   ├── distances.py      # Fórmula haversine
│   └── requirements.txt  # Dependencias de producción
├── scripts/
│   └── fetch_colegios.py # Descarga el dataset de datos.madrid.es
├── data/
│   └── colegios_madrid.json  # (generado por fetch_colegios.py)
├── tests/
│   ├── conftest.py
│   ├── test_distances.py
│   ├── test_geocoder.py
│   └── test_handler.py
├── template.yaml         # Infraestructura SAM
├── samconfig.toml        # Parámetros de despliegue (versionado)
├── postman_collection.json
└── requirements-dev.txt
```

---

## Datos

Dataset: **Centros educativos en Madrid** del [Portal de Datos Abiertos del Ayuntamiento de Madrid](https://datos.madrid.es/portal/site/egob/).  
Licencia: [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
