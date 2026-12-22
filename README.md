<!-- prettier-ignore -->
<div align="center">

# Wallapop Bot

*Bot de Telegram que vigila tus búsquedas de Wallapop y te avisa de anuncios nuevos y bajadas de precio*

[![Build Status](https://img.shields.io/github/actions/workflow/status/Puntzi/wallapop-bot/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/Puntzi/wallapop-bot/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![aiogram](https://img.shields.io/badge/aiogram-3.x-26A5E4?style=flat-square&logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![Docker](https://img.shields.io/badge/docker-amd64%20%7C%20arm64-2496ED?style=flat-square&logo=docker&logoColor=white)](Dockerfile)
[![License](https://img.shields.io/badge/license-GPL--3.0-blue?style=flat-square)](LICENSE)

⭐ Si te resulta útil, dale una estrella en GitHub.

[Características](#características) • [Empezar](#empezar) • [Configuración](#configuración) • [Uso](#uso) • [Actualizar desde v1](#actualizar-desde-v1) • [Desarrollo](#desarrollo)

</div>

Escríbele lo que buscas, por ejemplo `iphone 15 hasta 400 -funda`, y ajústalo con botones. Cada pocos minutos el bot consulta la API de Wallapop y te manda un mensaje con foto, precio y valoración del vendedor cuando aparece algo nuevo, y también si baja de precio un anuncio que sigues. Está pensado para funcionar en una Raspberry Pi con 256 MB de RAM.

## Características

- **Alta en un mensaje**: escribe producto, precio y palabras que no quieres ver, sin comandos. Antes de crear la búsqueda ves cuántos anuncios encajan ahora y cuál es el más barato.
- **Filtrado por título**: todas las palabras clave tienen que aparecer en el título, y ninguna de las excluidas. No distingue mayúsculas ni, por defecto, tildes.
- **Sin huecos**: lee todas las páginas de resultados publicadas desde el último ciclo (hasta 400 anuncios por búsqueda).
- **Seguir precio**: pulsa el botón de un aviso y el bot comprueba ese anuncio cada media hora. Te avisa si baja, con historial (`120,00 € < 150,00 €`), o si se vende.
- **Filtros opcionales**: zona (unos kilómetros alrededor de un punto), categoría, estado del producto y solo con envío.
- **Acceso restringido**: solo responde a los usuarios que autorices.
- **Información del vendedor**: valoración media, número de reseñas, ventas y si es perfil destacado. Solo se consulta cuando hay que avisar, y se guarda en caché.
- **Interfaz con botones**: una ficha para ajustar cada búsqueda y un listado desde el que editarlas, pausarlas, activarlas o borrarlas.
- **Sin avalanchas**: al crear o reanudar una búsqueda, los anuncios que ya existen se registran sin avisarte.
- **Preparado para producción**: SQLite en modo WAL, reintentos con backoff ante errores de Wallapop y de Telegram, healthcheck real, cierre limpio con `SIGTERM` y logs en stdout y en archivo rotativo.

## Empezar

Necesitas [Docker](https://docs.docker.com/get-docker/) con Compose y un token de bot de [@BotFather](https://t.me/botfather).

```bash
git clone https://github.com/Puntzi/wallapop-bot.git
cd wallapop-bot
cp .env.example .env        # pon tu BOT_TOKEN y ALLOWED_USER_IDS
docker compose up -d --build
docker compose logs -f wallbot
```

Abre el chat con tu bot y escribe `/start`.

> [!TIP]
> La imagen se construye para `amd64` y `arm64`, así que el mismo `docker compose up` funciona en un PC y en una Raspberry Pi 4/5.

### Actualización automática

Cada push a `main` que pasa el CI publica la imagen en `ghcr.io/puntzi/wallapop-bot:latest`. Para que la Raspberry se actualice sola, añade esta línea con `crontab -e` (ajusta la ruta):

```cron
*/5 * * * * cd $HOME/wallapop-bot && docker compose pull -q && docker compose up -d && docker image prune -f
```

El contenedor solo se recrea si hay una imagen nueva. Los cambios en `docker-compose.yml` no van en la imagen: requieren un `git pull`.

## Configuración

Todo se configura con variables de entorno, en `.env` o en `docker-compose.yml`. Solo `BOT_TOKEN` es obligatoria.

| Variable | Por defecto | Descripción |
|---|---|---|
| `BOT_TOKEN` | — | Token del bot de Telegram |
| `ALLOWED_USER_IDS` | vacío | IDs de Telegram que pueden usar el bot, separados por comas. Vacío: cualquiera |
| `ADMIN_CHAT_ID` | vacío | Chat al que avisar si Wallapop deja de responder |
| `POLL_INTERVAL_SECONDS` | `300` | Segundos entre ciclos de búsqueda (mínimo 30) |
| `NORMALIZE_ACCENTS` | `true` | Con `false`, «camara» deja de coincidir con «Cámara» |
| `MAX_SEARCHES_PER_CHAT` | `20` | Número máximo de búsquedas por chat |
| `ITEM_RETENTION_DAYS` | `30` | Los anuncios que no se ven en este tiempo se borran de la BD, salvo los seguidos |
| `HTTP_TIMEOUT` | `15` | Timeout de las peticiones a Wallapop, en segundos |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`… |
| `DB_DIR` | `/app/data` | Carpeta de `db.sqlite` |
| `LOG_DIR` | `/app/logs` | Carpeta de `wallbot.log` |
| `PROFILE` | `docker` en la imagen | Sin definir, las rutas por defecto pasan a ser `/data` y `/logs`, como en la v1 |
| `HEARTBEAT_FILE` | `/tmp/wallapop-bot.heartbeat` | Archivo que vigila el healthcheck |

## Uso

### Crear una búsqueda

En el chat privado con el bot, escribe lo que buscas:

```text
iphone 15 hasta 400 -funda
nintendo switch 150-250
bicicleta desde 100 hasta 300 -niño
```

- **Precio**: `hasta 400`, `desde 100`, `entre 100 y 400`, `100-400` o `400€`. Un número suelto se toma como parte del nombre (`iphone 15`).
- **Excluir**: `-palabra` descarta los anuncios con una palabra del título que empiece así (`-funda` también quita «fundas»).

El bot responde con una ficha: lo que ha entendido, los anuncios que encajan ahora mismo y botones para cambiar precio, palabras excluidas, zona, categoría, estado y envío. Nada se guarda hasta pulsar **Crear búsqueda**. Mientras la ficha está abierta también puedes escribir `hasta 300` o `-caja` para retocarla. Se descarta tras una hora sin usarla.

Con **Mis búsquedas** puedes editarlas con la misma ficha, pausarlas, activarlas o borrarlas. La ubicación se envía desde el móvil y se guarda redondeada a 1 km.

### Comandos

| Comando | Alias | Descripción |
|---|---|---|
| `/start` | `/s` | Menú principal |
| `/help` | `/h` | Ayuda |
| `/add iphone 15 hasta 400` | `/a`, `/añadir` | Añade una búsqueda. En grupos es la única forma |
| `/list` | `/l`, `/listar` | Muestra tus búsquedas con su ID |
| `/del ID` o `/del producto` | `/d`, `/borrar` | Borra una búsqueda |

`/add` también acepta el formato `producto,min-max,categoría`, con precio y categoría opcionales. Ahora abre la ficha en lugar de crear la búsqueda directamente:

```text
/add nintendo switch,150-250
/add bicicleta,-300,17000
```

Las palabras clave son obligatorias. En una categoría entera se publican decenas de anuncios por minuto, más de los que el bot puede revisar.

### Categorías

| ID | Categoría | ID | Categoría |
|---|---|---|---|
| `24200` | Tecnología (móviles, informática, consolas) | `12465` | Moda |
| `100` | Coches | `12463` | Libros y música |
| `14000` | Motos | `12579` | Deporte |
| `12800` | Motor y accesorios | `17000` | Bicicletas |
| `12467` | Hogar | `12461` | Niños y bebés |

> [!NOTE]
> La API de Wallapop solo filtra por una categoría a la vez, así que cada búsqueda admite como mucho una.

## Actualizar desde v1

La v2 es una reescritura completa (aiogram 3 async en lugar de pyTelegramBotAPI). La base de datos se migra sola al primer arranque, y solo una vez:

- Las búsquedas activas conservan su configuración y reciben un ID. Las borradas en la v1 no se migran.
- Se conservan los anuncios vistos y su historial de precios, así que no recibirás avisos repetidos.
- Se corrigen las categorías. La v1 enviaba `category_ids`, un parámetro que la API ignora, y su menú usaba IDs que no existen. Las búsquedas rápidas antiguas pasan a ser búsquedas sin palabras clave en la categoría correcta.

> [!IMPORTANT]
> Antes de actualizar, haz una copia de `data/db.sqlite`. La v1 sigue disponible en el tag [`v1.0.7`](https://github.com/Puntzi/wallapop-bot/tree/v1.0.7).

Hay un cambio de comportamiento: en `/add` un único precio (`/add ps5,300`) ahora significa *hasta* 300 €.

## Desarrollo

Requiere Python 3.12 o superior.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                                         # tests
ruff check . && ruff format --check . && mypy  # lint y tipos (mypy en modo estricto)

BOT_TOKEN=... DB_DIR=./data LOG_DIR=./logs python -m wallapop_bot
```

El CI ejecuta lo mismo en cada push y además construye la imagen Docker para `amd64` y `arm64`. En `main`, también la publica en GHCR.

<details>
<summary><strong>Estructura del proyecto</strong></summary>

```text
src/wallapop_bot/
├── __main__.py        arranque, señales y cierre limpio
├── config.py          variables de entorno
├── healthcheck.py     HEALTHCHECK de Docker (edad del heartbeat)
├── domain/            modelos, filtro de títulos, precios en euros, lectura de mensajes
├── storage/           SQLite (WAL) y migraciones versionadas
├── wallapop/          cliente HTTP con reintentos y caché de vendedores
├── services/          monitor periódico y envío de avisos a Telegram
└── bot/               textos, teclados, estados de la ficha y handlers
tests/                 un paquete de tests por capa
```

</details>

## Solución de problemas

**`BOT_TOKEN no está definido`**: falta el token en `.env` o en el entorno. El contenedor sale con código 2.

**El contenedor aparece como `unhealthy`**: hace más de 3 intervalos que Wallapop no responde a ninguna búsqueda. Revisa `docker compose logs wallbot`; suele ser un problema de red o un bloqueo temporal. Docker no lo reinicia solo: define `ADMIN_CHAT_ID` para recibir un mensaje cuando pase.

**Errores de permisos en `data/` o `logs/`**: el contenedor se ejecuta con el UID 1000.

```bash
sudo chown -R 1000:1000 data logs
```

**`Búsqueda demasiado amplia` en los logs**: se publican más de 400 anuncios por ciclo y algunos se quedan sin revisar. Añade palabras clave, acota el precio o elige una zona.
