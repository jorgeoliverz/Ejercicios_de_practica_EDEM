# EDEM · dbt Northwind

Repositorio de partida para las prácticas de dbt del Máster en IA, Big Data y Cloud de EDEM.

Durante el curso construiremos un proyecto de dbt Core desde cero utilizando el dataset Northwind. Trabajaremos inicialmente con PostgreSQL en un entorno local con Docker y, posteriormente, ejecutaremos el proyecto en BigQuery.

## Estructura del repositorio

```text
.
├── setup/
│   ├── sql/
│   │   └── postgres/
│   │       └── 01-northwind.sql
│   └── bootstrap.py
├── .gitignore
├── docker-compose.yml
├── Dockerfile
└── README.md
```

- `setup/`: scripts necesarios para preparar y cargar los datos de Northwind.
- `docker-compose.yml`: define los servicios de PostgreSQL y dbt.
- `Dockerfile`: define la imagen Docker utilizada para ejecutar dbt Core.

## Requisitos

- Docker y Docker Compose.
- Python 3, para ejecutar el script de bootstrap.

## Setup local

Ejecutar los siguientes pasos desde la raíz del repositorio.

### 1. Configurar las variables de entorno

Crear un archivo `.env` con las credenciales de PostgreSQL:

```dotenv
POSTGRES_USER=dbt_user
POSTGRES_PASSWORD=dbt_password
POSTGRES_DB=dbt_warehouse
```

Estas credenciales son únicamente para el entorno local de prácticas. El archivo `.env` está excluido del repositorio mediante `.gitignore`.

### 2. Preparar el entorno Docker

```bash
docker compose up -d postgres
docker compose build dbt
docker compose ps
```

PostgreSQL permanecerá en ejecución. dbt se ejecutará en contenedores temporales mediante `docker compose run --rm dbt`.

### 3. Cargar los datos de Northwind

El directorio `setup/` contiene el script `bootstrap.py` y el SQL de inicialización de PostgreSQL (`setup/sql/postgres/01-northwind.sql`). Su finalidad es dejar los datos de origen disponibles en el esquema `raw` antes de comenzar a modelar con dbt.

Si los datos todavía no están cargados, ejecutar:

```bash
python setup/bootstrap.py --target postgres
```

### 4. Comprobar la conexión y los datos

```bash
docker compose exec postgres psql -U dbt_user -d dbt_warehouse
```

Una vez dentro de PostgreSQL:

```sql
\dt raw.*
select * from raw.orders limit 5;
```

Para salir de `psql`, utilizar `\q`.

También es posible conectarse desde un cliente SQL externo, como DBeaver, utilizando `localhost`, el puerto `15432` y las credenciales del archivo `.env`.

## Prácticas

El proyecto dbt no está incluido en el repositorio inicial: lo crearemos y ampliaremos progresivamente durante las prácticas del curso.
