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
    ("💰 Hasta 50 €", "0-50"),
    ("💵 50 € - 100 €", "50-100"),
    ("💴 100 € - 200 €", "100-200"),
    ("💶 200 € - 500 €", "200-500"),
    ("💷 500 € - 1000 €", "500-1000"),
    ("💸 Más de 1000 €", "1000-"),
]

FEATURES = (
    "✨ <b>Características:</b>\n"
    "• 🎯 Búsqueda inteligente solo en títulos\n"
    "• ⭐ Información de valoraciones del vendedor\n"
    "• 💰 Alertas de bajadas de precio\n"
    "• 📸 Foto del anuncio en cada aviso\n"
    "• 📱 Interfaz visual fácil de usar\n"
)

WELCOME = (
    "🤖 ¡Hola! Soy <b>WallBot</b>\n\n"
    "🔍 Tu asistente para búsquedas en Wallapop\n\n"
    f"{FEATURES}\n"
    "👇 <b>Usa los botones para empezar:</b>"
)

MAIN_MENU = "🏠 <b>Menú principal</b>\n\nSelecciona una opción:"

HELP = (
    "❓ <b>Ayuda - WallBot</b>\n\n"
    "🤖 <b>¿Qué hace este bot?</b>\n"
    "Busca productos en Wallapop y te avisa cuando aparecen anuncios nuevos o bajan de precio.\n"
    "Al crear una búsqueda, los anuncios que ya existen se registran sin avisar: "
    "solo recibirás lo realmente nuevo.\n\n"
    f"{FEATURES}\n"
    "📝 <b>Comandos:</b>\n"
    "• <code>/add producto,min-max,categoría</code>\n"
    "   ej. <code>/add nintendo switch,150-250</code>\n"
    "   ej. <code>/add bicicleta,-300,12579</code>\n"
    "• <code>/list</code> - Ver búsquedas (con su ID)\n"
    "• <code>/del ID</code> o <code>/del producto</code> - Borrar búsqueda\n\n"
    "💰 <b>Formato de precio:</b> <code>100-500</code>, <code>200-</code> (desde), "
    "<code>-300</code> o <code>300</code> (hasta)\n\n"
    "💡 <b>Tip:</b> usa palabras específicas para mejores resultados"
)

WIZARD_KEYWORDS = (
    "➕ <b>Nueva búsqueda - Paso 1/3</b>\n\n"
    "🔍 <b>¿Qué quieres buscar?</b>\n"
    "Escribe las palabras clave del producto:\n\n"
    "📝 <i>Ejemplo: iPhone 15 Pro Max</i>\n\n"
    "💡 <b>Tip:</b> todas las palabras deben aparecer en el título del anuncio"
)
WIZARD_PRICE = "➕ <b>Nueva búsqueda - Paso 2/3</b>\n\n{summary}\n💰 <b>¿Qué rango de precio te interesa?</b>"
QUICK_PRICE = "📂 <b>Búsqueda rápida</b>\n\n{summary}\n💰 <b>¿Qué rango de precio te interesa?</b>"
WIZARD_CATEGORY = "➕ <b>Nueva búsqueda - Paso 3/3</b>\n\n{summary}\n📂 <b>¿Quieres limitarla a una categoría?</b>"
CUSTOM_PRICE = (
    "✍️ <b>Precio personalizado</b>\n\n{summary}\n"
    "💰 <b>Escribe el rango en tu próximo mensaje:</b>\n\n"
    "• <code>100-500</code> → entre 100 € y 500 €\n"
    "• <code>200-</code> → desde 200 €\n"
    "• <code>-300</code> → hasta 300 €\n"
    "• <code>150</code> → máximo 150 €"
)
CATEGORIES = "📂 <b>Categorías populares</b>\n\nElige una categoría para una búsqueda rápida:"

PRICE_ERROR = "❌ <b>Formato no válido:</b> {error}\n\n💡 Vuelve a escribir el precio (ej. <code>100-500</code>):"
EMPTY_KEYWORDS = "❌ Escribe al menos una palabra para buscar"
SESSION_EXPIRED = "⌛ La sesión ha caducado. Empieza de nuevo desde el menú."
LIMIT_REACHED = "⚠️ Has llegado al límite de {limit} búsquedas. Borra alguna con /list antes de añadir otra."
NO_SEARCHES = "📋 <b>Mis búsquedas</b>\n\n❌ No tienes búsquedas\n\n💡 Usa «➕ Añadir búsqueda» para crear una"
ADD_USAGE = "ℹ️ Uso: <code>/add producto,min-max,categoría</code>\nEj.: <code>/add ps5,300-450</code>"
DEL_USAGE = "ℹ️ Uso: <code>/del ID</code> o <code>/del producto</code> (mira los ID con /list)"
DEL_NOT_FOUND = "❌ No encontré ninguna búsqueda con «{query}»"
DEL_OK = "🗑️ Búsqueda eliminada: {what}"
SEARCH_NOT_FOUND = "Esa búsqueda ya no existe"
GENERIC_ERROR = "❌ Error procesando la solicitud"

COMMANDS: list[tuple[str, str]] = [
    ("start", "Menú principal"),
    ("add", "Añadir búsqueda: producto,min-max,categoría"),
    ("list", "Ver mis búsquedas"),
    ("del", "Borrar búsqueda por ID o texto"),
    ("help", "Ayuda"),
]
