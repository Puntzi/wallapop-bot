"""Textos del bot (HTML de Telegram). Lo dinámico se escapa en formatter.py."""

from __future__ import annotations

# IDs de `category_id` de la API v3 (comprobados en vivo). La API solo admite uno por búsqueda.
POPULAR_CATEGORIES: list[tuple[str, str]] = [
    ("📱 Tecnología", "24200"),  # móviles, informática, consolas, TV...
    ("🚗 Coches", "100"),
    ("🏍️ Motos", "14000"),
    ("🔧 Motor y accesorios", "12800"),
    ("🏠 Hogar", "12467"),
    ("👔 Moda", "12465"),
    ("📚 Libros y música", "12463"),
    ("⚽ Deporte", "12579"),
    ("🚲 Bicicletas", "17000"),
    ("🧸 Niños y bebés", "12461"),
]
CATEGORY_NAMES = {cat_id: label for label, cat_id in POPULAR_CATEGORIES}

PRICE_RANGES: list[tuple[str, str]] = [
    ("Hasta 50 €", "0-50"),
    ("50 € - 100 €", "50-100"),
    ("100 € - 200 €", "100-200"),
    ("200 € - 500 €", "200-500"),
    ("500 € - 1000 €", "500-1000"),
    ("Más de 1000 €", "1000-"),
]

# Parámetro `condition` de la API -> etiqueta. "new" incluye también sin abrir y en su caja.
CONDITION_NAMES = {
    "new": "Nuevo",
    "new,as_good_as_new": "Como nuevo o mejor",
    "new,as_good_as_new,good": "Buen estado o mejor",
}

_EXAMPLE = "<code>iphone 15 hasta 400 -funda</code>"

WELCOME = (
    "🤖 ¡Hola! Soy <b>WallBot</b> y vigilo Wallapop por ti.\n\n"
    f"✍️ <b>Escríbeme lo que buscas</b>, por ejemplo:\n{_EXAMPLE}\n\n"
    "Te enseño qué hay ahora, lo ajustas con botones y te aviso en cuanto salga algo nuevo."
)

MAIN_MENU = "🏠 <b>Menú principal</b>\n\nEscríbeme lo que buscas o elige una opción:"

ADD_PROMPT = (
    "✍️ <b>¿Qué buscas?</b> Escríbelo tal cual:\n\n"
    f"• {_EXAMPLE}\n"
    "• <code>nintendo switch 150-250</code>\n"
    "• <code>bicicleta desde 100 hasta 300 -niño</code>\n\n"
    "Con <code>-palabra</code> quitas los anuncios que la llevan en el título."
)

HELP = (
    "❓ <b>Ayuda</b>\n\n"
    f"✍️ <b>Crear una búsqueda:</b> escríbeme lo que buscas, sin comandos. Por ejemplo {_EXAMPLE}. "
    "Todas las palabras tienen que estar en el título del anuncio.\n\n"
    "💰 <b>Precio:</b> <code>hasta 400</code>, <code>desde 100</code>, <code>100-400</code> o <code>400€</code>\n"
    "🚫 <b>Quitar anuncios:</b> <code>-funda</code>\n"
    "🎛️ <b>Zona, categoría, estado y envío:</b> con los botones de la ficha. "
    "Mientras está abierta también puedes escribir <code>hasta 300</code> para retocarla.\n\n"
    "🔔 <b>Seguir precio:</b> pulsa ese botón en un aviso y te diré si el anuncio baja o se vende.\n\n"
    "📋 /list - Ver, editar, pausar o borrar tus búsquedas\n"
    "➕ /add - Añadir una búsqueda (en grupos, <code>/add iphone 15 hasta 400</code>)\n"
    "🗑️ /del - Borrar por ID o por nombre"
)

CARD_PRICE = "💰 <b>¿Qué precio te interesa?</b>\nElige uno o escríbelo: <code>100-400</code>, <code>hasta 300</code>…"
CARD_EXCLUDE = (
    "🚫 <b>¿Qué palabras no quieres ver en el título?</b>\nEscríbelas con espacios: <code>funda carcasa</code>"
)
CARD_CATEGORY = "📂 <b>¿En qué categoría?</b>"
CARD_CONDITION = "✨ <b>¿En qué estado, como mínimo?</b>"
CARD_CANCELLED = "👌 Descartada. Escríbeme otra cosa cuando quieras."
CARD_EXPIRED = "⌛ Esta ficha ya no está activa. Escríbeme otra vez lo que buscas."
KEYWORDS_NEEDED = "Escríbeme antes qué producto buscas"
LINKS_UNSUPPORTED = f"🔗 Todavía no sé leer enlaces. Escríbeme lo que buscas, por ejemplo {_EXAMPLE}"

PREVIEW = "👀 Encajan <b>{count}</b> de los {total} anuncios más recientes. El más barato, {price}: {link}"
PREVIEW_NO_MATCH = (
    "👀 Ninguno de los {total} anuncios más recientes encaja. Si esperabas alguno, prueba con menos palabras."
)
PREVIEW_EMPTY = "👀 Ahora mismo no hay ninguno. Te avisaré en cuanto salga."
PREVIEW_FAILED = "⚠️ No he podido consultar Wallapop para enseñarte qué hay, pero puedes crear la búsqueda igual."

CANCEL = "❌ Cancelar"
ZONE_SHARE = "📍 Enviar mi ubicación"
ZONE_EVERYWHERE = "🇪🇸 Toda España"
ZONE_RADII = (10, 25, 50, 100, 200)
ZONE_LOCATION = (
    "📍 <b>¿Dónde busco?</b>\n\n"
    "Envíame tu ubicación desde el móvil. Para buscar en otro sitio, usa 📎 → Ubicación y mueve el mapa.\n\n"
    "🔒 Solo guardo el punto aproximado (1 km)."
)
ZONE_LOCATION_ERROR = "❌ Necesito una ubicación: usa el botón de abajo o 📎 → Ubicación"
ZONE_RADIUS = "📏 <b>¿A cuántos kilómetros como mucho?</b>\n\nElige una opción o escribe un número:"
ZONE_RADIUS_ERROR = "❌ Escribe un número de kilómetros entre 1 y 500"
ZONE_SAVED = "✅ Zona cambiada"
ZONE_CANCELLED = "👌 No he cambiado la zona"

PRICE_ERROR = "❌ <b>Formato no válido:</b> {error}\n\n💡 Vuelve a escribir el precio (ej. <code>100-500</code>):"
LIMIT_REACHED = "⚠️ Has llegado al límite de {limit} búsquedas. Borra alguna con /list antes de añadir otra."
NO_SEARCHES = (
    "📋 <b>Mis búsquedas</b>\n\nTodavía no tienes ninguna.\n\n✍️ Escríbeme lo que buscas para crear la primera."
)
ADD_USAGE = "ℹ️ Escribe el comando y lo que buscas: <code>/add iphone 15 hasta 400 -funda</code>"
DEL_USAGE = "ℹ️ Uso: <code>/del ID</code> o <code>/del producto</code> (mira los ID con /list)"
DEL_NOT_FOUND = "❌ No encontré ninguna búsqueda con «{query}»"
DEL_OK = "🗑️ Búsqueda eliminada: {what}"
SEARCH_NOT_FOUND = "Esa búsqueda ya no existe"

FOLLOW_ON = "🔔 Te avisaré si baja de precio o se vende"
FOLLOW_OFF = "🔕 Ya no sigues este anuncio"
FOLLOW_NOT_FOUND = "Ya no tengo guardado ese anuncio"
FOLLOW_LIMIT = "Ya sigues {limit} anuncios. Deja de seguir alguno antes."

PRIVATE_BOT = (
    "🔒 Este bot es privado.\n\nTu ID es <code>{id}</code>: pásaselo a quien lo administra para que te dé acceso."
)
STALE_BUTTON = "Este botón ya no funciona. Escribe /start"
OUTAGE = "⚠️ Wallapop no responde desde hace varios ciclos. Ahora mismo no llegan avisos; te escribo cuando vuelva."
OUTAGE_OVER = "✅ Wallapop vuelve a responder. Los avisos siguen con normalidad."
GENERIC_ERROR = "❌ Error procesando la solicitud"

COMMANDS: list[tuple[str, str]] = [
    ("start", "Menú principal"),
    ("add", "Añadir una búsqueda"),
    ("list", "Ver mis búsquedas"),
    ("del", "Borrar búsqueda por ID o texto"),
    ("help", "Ayuda"),
]
