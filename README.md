# 🤖 Wallapop Bot

[![License](https://img.shields.io/badge/license-GPLv3-blue.svg)](LICENSE)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue.svg)](https://www.python.org/downloads/)
[![Docker](https://img.shields.io/badge/docker-amd64%20%7C%20arm64-0db7ed.svg)](https://www.docker.com/)

Bot de Telegram que vigila tus búsquedas de Wallapop y te avisa de anuncios nuevos y bajadas de precio, con información del vendedor.

## ✨ Características

- 🔍 **Filtrado en títulos**: todas las palabras clave deben aparecer en el título (sin distinguir mayúsculas ni tildes).
- 📂 **Búsquedas por categoría**, con o sin palabras clave.
- 💰 **Rangos de precio**: predefinidos, personalizados o sin límite.
- 🔔 **Avisos** de anuncios nuevos y **bajadas de precio**, con historial (`120,00 € < 150,00 €`) y **foto** del anuncio.
- 🤫 **Primer ciclo silencioso**: al crear una búsqueda, los anuncios que ya existen se registran sin avisar.
- 👤 **Vendedor**: valoración media, número de reseñas y perfil destacado 🌟 (consultado solo cuando hay aviso, con caché).
- ⏸️ **Pausar/reanudar** o borrar búsquedas desde `/list`.
- 🐳 Docker multi-arch (Raspberry Pi), healthcheck real y cierre limpio con `SIGTERM`.

## 🚀 Instalación con Docker

```bash
git clone https://github.com/Puntzi/wallapop-bot.git
cd wallapop-bot
cp .env.example .env       # y pon tu BOT_TOKEN de @BotFather
docker compose up -d --build
docker compose logs -f wallbot
```

## ⚙️ Variables de entorno

| Variable | Por defecto | Descripción |
|---|---|---|
| `BOT_TOKEN` | — (obligatoria) | Token del bot de Telegram |
| `PROFILE` | — | Si está definida, las rutas por defecto son `/app/data` y `/app/logs` (si no, `/data` y `/logs`) |
| `DB_DIR` | `/app/data` | Carpeta de `db.sqlite` |
| `LOG_DIR` | `/app/logs` | Carpeta de `wallbot.log` (rotativo; además siempre se loguea a stdout) |
| `POLL_INTERVAL_SECONDS` | `300` | Segundos entre ciclos de búsqueda (mínimo 30) |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`... |
| `HTTP_TIMEOUT` | `15` | Timeout de las peticiones a Wallapop, en segundos |
| `NORMALIZE_ACCENTS` | `true` | `false` para que «camara» no coincida con «Cámara» |
| `ITEM_RETENTION_DAYS` | `30` | Se olvidan los anuncios no vistos en estos días |
| `MAX_SEARCHES_PER_CHAT` | `20` | Límite de búsquedas por chat |
| `HEARTBEAT_FILE` | `/tmp/wallapop-bot.heartbeat` | Archivo que el healthcheck vigila |

## 💬 Uso

IDs de categoría útiles: `24200` Tecnología (móviles, informática, consolas), `100` Coches, `14000` Motos, `12800` Motor y accesorios, `12467` Hogar, `12465` Moda, `12463` Libros y música, `12579` Deporte, `17000` Bicicletas, `12461` Niños y bebés.


| Comando | Alias | Descripción |
|---|---|---|
| `/start` | `/s` | Menú principal |
| `/help` | `/h` | Ayuda |
| `/add producto,min-max,categoría` | `/a`, `/añadir`, `/append` | Añadir búsqueda |
| `/list` | `/l`, `/listar` | Ver búsquedas con su ID, pausar, reanudar o borrar |
| `/del ID` o `/del producto` | `/d`, `/borrar` | Borrar búsqueda |

Formato del precio: `100-500` (entre), `200-` (desde), `-300` o `300` (hasta).

```
/add nintendo switch,150-250
/add bicicleta,-300,17000
/add ,0-50,24200        ← solo categoría (Tecnología), sin palabras clave
```

En el menú: **➕ Añadir búsqueda** (palabras → precio → categoría opcional), **📋 Mis búsquedas**, **📂 Categorías** (búsqueda rápida: categoría → precio) y **❓ Ayuda**.

## 🔄 Actualizar desde la v1.0.x

La base de datos `db.sqlite` existente se migra sola al arrancar (y solo una vez):

- Las búsquedas activas conservan su configuración y reciben un ID; las borradas (`active=0`) se descartan.
- Las búsquedas rápidas de categoría de la v1 (que exigían «móviles», «motor»... en el título) pasan a ser búsquedas sin palabras clave.
- Las categorías se corrigen: la v1 enviaba `category_ids`, que la API ignora, y usaba IDs que no existen (24103 «Móviles», 12543 «Consolas») o que eran otra cosa (12800 «Informática» es *Motor y accesorios*). Ahora se usa `category_id`, una sola categoría por búsqueda.
- Precios a `REAL` e historial de precios conservado.

Haz una copia de `data/db.sqlite` antes de actualizar por si acaso.

## 🧑‍💻 Desarrollo

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest              # tests
ruff check . && ruff format --check . && mypy
BOT_TOKEN=... DB_DIR=./data LOG_DIR=./logs python -m wallapop_bot
```

```
src/wallapop_bot/
├── __main__.py        arranque, señales y cierre limpio
├── config.py          variables de entorno
├── logging_setup.py   stdout + archivo rotativo
├── healthcheck.py     HEALTHCHECK de Docker
├── domain/            modelos, filtro de títulos, precios
├── storage/           SQLite (WAL) y migraciones
├── wallapop/          cliente HTTP con reintentos y caché de vendedores
├── services/          monitor periódico y envío de avisos
└── bot/               textos, teclados, FSM y handlers
```

## 🐛 Problemas comunes

- **`BOT_TOKEN no está definido`**: revisa `.env`.
- **Contenedor `unhealthy`**: el monitor lleva más de 3 intervalos sin completar un ciclo; mira `docker compose logs wallbot`.
- **Permisos en `./data` o `./logs`**: el contenedor usa el UID 1000 → `sudo chown -R 1000:1000 data logs`.
