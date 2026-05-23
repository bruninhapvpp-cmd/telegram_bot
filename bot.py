"""
🎡 Festa Junina RPG Bot — Edição Premium
Telegram RPG bot imersivo para Festa Junina / São João.
python-telegram-bot v21+
"""

import json
import logging
import os
import random
import threading
from collections import Counter
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.error import Forbidden, BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

# ══════════════════════════════════════════════
# LOGGING
# ══════════════════════════════════════════════
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════
# STORAGE (in-memory + JSON persistence)
# ══════════════════════════════════════════════
DATA_PATH = os.path.join(os.path.dirname(__file__), "player_data.json")

tickets: dict[int, int] = {}
inventory: dict[int, list] = {}
pescaria_cooldowns: dict[int, datetime] = {}
jailed: dict[int, datetime] = {}           # user_id -> release_time (ephemeral)
marriages: dict[int, int] = {}             # user_id -> partner_id
user_registry: dict[str, int] = {}         # username_lower -> user_id
user_names: dict[int, str] = {}            # user_id -> first_name

# Ride queues
roda_queue: list[dict] = []
montanha_queue: list[dict] = []
carrossel_queue: list[dict] = []

# Pending kiss / marriage requests  { "beijo_{chat}_{req}_{tgt}": {...} }
beijo_requests: dict[str, dict] = {}
casamento_proposals: dict[str, dict] = {}

# Arrest tracking  arrested_id -> arrester_id
arrests: dict[int, int] = {}

# Mini-game cooldowns (ephemeral — reset on restart is intentional)
tiro_cooldowns: dict[int, datetime] = {}
argola_cooldowns: dict[int, datetime] = {}
roubo_cooldowns: dict[int, datetime] = {}
balao_cooldowns: dict[int, datetime] = {}

TIRO_COOLDOWN = 40
ARGOLA_COOLDOWN = 45
ROUBO_COOLDOWN = 60
BALAO_COOLDOWN = 35


def load_data() -> None:
    """Load persistent player data from JSON on startup."""
    global tickets, inventory, marriages, user_registry, user_names
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        tickets       = {int(k): v for k, v in data.get("tickets", {}).items()}
        inventory     = {int(k): v for k, v in data.get("inventory", {}).items()}
        marriages     = {int(k): int(v) for k, v in data.get("marriages", {}).items()}
        user_registry = data.get("user_registry", {})
        user_names    = {int(k): v for k, v in data.get("user_names", {}).items()}
        logger.info(f"✅ Dados de {len(tickets)} jogadores carregados.")
    except FileNotFoundError:
        logger.info("📂 Nenhum save encontrado — começando do zero.")
    except Exception as e:
        logger.warning(f"⚠️ Erro ao carregar dados: {e}")


def save_data() -> None:
    """Persist player data to JSON."""
    try:
        data = {
            "tickets":       {str(k): v for k, v in tickets.items()},
            "inventory":     {str(k): v for k, v in inventory.items()},
            "marriages":     {str(k): str(v) for k, v in marriages.items()},
            "user_registry": user_registry,
            "user_names":    {str(k): v for k, v in user_names.items()},
        }
        with open(DATA_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"⚠️ Erro ao salvar dados: {e}")

# ══════════════════════════════════════════════
# CONSTANTS
# ══════════════════════════════════════════════
RIDE_MIN = 2
RIDE_MAX = 5
RIDE_WAIT = 30          # seconds before auto-start

JAIL_MINUTES = 3
BAIL_SELF = 15          # tickets to free yourself
BAIL_OTHER = 25         # tickets to free someone else
ARREST_COST = 5         # tickets to arrest someone

RODA_REWARD = 5
MONTANHA_REWARD = 8
CARROSSEL_REWARD = 4

PESCARIA_COOLDOWN = 30  # seconds

STORE_ITEMS: dict[str, dict] = {
    "pipoca":              {"price": 2,  "emoji": "🍿"},
    "milho assado":        {"price": 3,  "emoji": "🌽"},
    "maçã do amor":        {"price": 4,  "emoji": "🍎"},
    "paçoca":              {"price": 3,  "emoji": "🥜"},
    "pé-de-moleque":       {"price": 4,  "emoji": "🫘"},
    "canjica":             {"price": 5,  "emoji": "🍮"},
    "bolo de milho":       {"price": 6,  "emoji": "🎂"},
    "quentão":             {"price": 5,  "emoji": "🫖"},
    "curau":               {"price": 4,  "emoji": "🍯"},
    "churros":             {"price": 5,  "emoji": "🥐"},
    "cocada":              {"price": 3,  "emoji": "🥥"},
    "brigadeiro caipira":  {"price": 4,  "emoji": "🍬"},
    "pelúcia":             {"price": 15, "emoji": "🧸"},
    "rosa":                {"price": 6,  "emoji": "🌹"},
}

_IMAGES_PATH = os.path.join(os.path.dirname(__file__), "images.json")


def load_item_images() -> dict[str, str]:
    """Read item image URLs from images.json (re-read on every purchase for live updates)."""
    try:
        with open(_IMAGES_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

ARREST_REASONS = [
    "foi flagrado roubando o chapéu do coronel 🤠",
    "dançou a quadrilha descalço no carvão quente 💃",
    "comeu o último pedaço de bolo de milho da vovó 🌽",
    "assustou os gansos da fazenda com o ronco 🪿",
    "tentou pagar canjica com nota de Cruzeiro 💸",
    "confundiu o padre com o mestre-sala 🙏",
    "fez fofoca pesada sobre a matriarca da festa 👵",
    "tentou montar no boi de pano achando que era real 🐂",
    "jogou quentão quente no chapéu alheio 🎩",
    "roubou uma espiga do milharal do coronel 🌾",
    "tentou beijar a estátua do Luiz Gonzaga 🪗",
    "provocou briga na fila da canjica 🍮",
]

PESCARIA_PRIZES = [
    (30, "tickets",  2,       "🎟️ Havia um envelope preso no anzol. Você sacou *2 tickets*!"),
    (25, "tickets",  1,       "🎟️ Um ticket enrolado num barbante molhado. Ainda vale!"),
    (12, "item",    "milho assado",  "🌽 Um *milho assado* flutuava mansinho. Resgatado!"),
    (10, "item",    "paçoca",        "🥜 Uma *paçoca* embrulhada no plástico. Seca e crocante!"),
    (8,  "tickets",  5,       "🎟️ *5 tickets!* Uma carteirinha colorida presa numa alga!"),
    (5,  "junk",    "botão enferrujado",  "🔩 Um *botão enferrujado*. Misterioso."),
    (4,  "junk",    "sandália velha",     "👡 Uma *sandália velha*. Alguém vai sentir falta."),
    (4,  "junk",    "espiga murcha",      "🌽 Uma *espiga murcha*. A festa tem seus revezes."),
    (1,  "rare",    "rosa",              "🌹 Uma *rosa* perfeita flutuando! Que raridade!"),
    (1,  "rare",    "pelúcia",           "🧸 Uma *pelúcia* embrulhada à prova d'água! Milagre!"),
]

# ══════════════════════════════════════════════
# KEYBOARDS
# ══════════════════════════════════════════════

def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        # ── Atrações
        [
            InlineKeyboardButton("🎡 Roda Gigante",     callback_data="cmd_rodagigante"),
            InlineKeyboardButton("🎢 Montanha Russa",   callback_data="cmd_montanha"),
            InlineKeyboardButton("🎠 Carrossel",        callback_data="cmd_carrossel"),
        ],
        # ── Mini-jogos
        [
            InlineKeyboardButton("🎣 Pescaria",          callback_data="cmd_pescaria"),
            InlineKeyboardButton("🎯 Tiro ao Alvo",      callback_data="cmd_tiro"),
            InlineKeyboardButton("💍 Argola",            callback_data="cmd_argola"),
        ],
        [
            InlineKeyboardButton("🎈 Balões",            callback_data="cmd_baloes"),
            InlineKeyboardButton("🎰 Roleta",            callback_data="cmd_roleta_info"),
            InlineKeyboardButton("🏷️ Apelido",          callback_data="cmd_apelido"),
        ],
        # ── Crime & Cadeia
        [
            InlineKeyboardButton("⛓️ Cadeia",           callback_data="cmd_cadeia"),
            InlineKeyboardButton("🥷 Roubar",            callback_data="cmd_roubar_info"),
        ],
        # ── Social
        [
            InlineKeyboardButton("💋 Barraca do Beijo",  callback_data="cmd_beijo_info"),
            InlineKeyboardButton("💒 Casar",             callback_data="cmd_casar_info"),
        ],
        [
            InlineKeyboardButton("💌 Correio Elegante",  callback_data="cmd_correio_info"),
        ],
        # ── Economia & Perfil
        [
            InlineKeyboardButton("🎟️ Tickets",          callback_data="cmd_tickets"),
            InlineKeyboardButton("🏆 Ranking",           callback_data="cmd_ranking"),
            InlineKeyboardButton("👤 Perfil",            callback_data="cmd_perfil"),
        ],
        [
            InlineKeyboardButton("🛒 Loja Junina",       callback_data="cmd_loja"),
            InlineKeyboardButton("🎒 Meus Presentes",    callback_data="cmd_presentes"),
        ],
        [
            InlineKeyboardButton("🎁 Presentear alguém", callback_data="cmd_presentear_info"),
        ],
    ])


# ══════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════

def _register_user(update: Update) -> None:
    """Store username->id and id->name for DM and targeting."""
    user = update.effective_user
    if not user:
        return
    changed = False
    if user.username and user_registry.get(user.username.lower()) != user.id:
        user_registry[user.username.lower()] = user.id
        changed = True
    if user_names.get(user.id) != user.first_name:
        user_names[user.id] = user.first_name
        changed = True
    if changed:
        save_data()


def get_tickets(user_id: int) -> int:
    return tickets.get(user_id, 0)


def add_tickets(user_id: int, amount: int) -> int:
    tickets[user_id] = tickets.get(user_id, 0) + amount
    return tickets[user_id]


def spend_tickets(user_id: int, amount: int) -> bool:
    if tickets.get(user_id, 0) >= amount:
        tickets[user_id] -= amount
        return True
    return False


def add_to_inventory(user_id: int, item: str) -> None:
    inventory.setdefault(user_id, []).append(item)
    save_data()


def display(update: Update) -> str:
    return update.effective_user.first_name if update.effective_user else "Visitante"


def weighted_choice(options: list) -> tuple:
    total = sum(o[0] for o in options)
    r = random.uniform(0, total)
    cumulative = 0.0
    for option in options:
        cumulative += option[0]
        if r <= cumulative:
            return option
    return options[-1]


def is_jailed(user_id: int) -> bool:
    release = jailed.get(user_id)
    if release and datetime.now() < release:
        return True
    if release:
        del jailed[user_id]
    return False


def jail_remaining(user_id: int) -> int:
    """Returns remaining jail seconds, or 0."""
    release = jailed.get(user_id)
    if release:
        diff = (release - datetime.now()).total_seconds()
        return max(0, int(diff))
    return 0


async def jail_block(update: Update) -> bool:
    """Returns True and replies if user is jailed."""
    uid = update.effective_user.id
    if is_jailed(uid):
        rem = jail_remaining(uid)
        name = update.effective_user.first_name
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(f"💸 Pagar fiança ({BAIL_SELF} 🎟️)", callback_data=f"bail_self:{uid}")
        ]])
        await update.message.reply_text(
            f"⛓️ *{name} está na cadeia!*\n\n"
            f"_O delegado barra a passagem com o cassetete._\n"
            f"Você fica livre em *{rem}s*. Ou pague *{BAIL_SELF} tickets* de fiança agora.",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
        return True
    return False


def marriage_status(user_id: int) -> str:
    partner_id = marriages.get(user_id)
    if partner_id:
        partner_name = user_names.get(partner_id, f"#{partner_id}")
        return f"💒 Casado(a) com *{partner_name}*"
    return "💔 Solteiro(a)"


# ══════════════════════════════════════════════
# /start  — Menu principal
# ══════════════════════════════════════════════

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    name = display(update)
    await update.message.reply_text(
        f"🌟 *Bem-vindo à Festa Junina, {name}!*\n\n"
        "As bandeirinhas balançam no vento quente da noite. "
        "A sanfona ecoa do coreto e o cheiro de milho assado paira no ar. "
        "A festa está só começando — escolha sua diversão!\n\n"
        "━━━━━━━━━━━━━━━━━━",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


# Callback handler for menu buttons
async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _register_user(update)
    data = query.data

    # Map menu buttons to actions
    if data == "cmd_rodagigante":
        await _ride_join(update, context, "roda")
    elif data == "cmd_montanha":
        await _ride_join(update, context, "montanha")
    elif data == "cmd_carrossel":
        await _ride_join(update, context, "carrossel")
    elif data == "cmd_pescaria":
        await _pescaria_action(update, context, from_callback=True)
    elif data == "cmd_cadeia":
        await query.message.reply_text(
            "⛓️ *Cadeia Junina*\n\n"
            "Para prender alguém: `/cadeia @usuario`\n"
            "Para se entregar voluntariamente: `/cadeia`\n"
            "Para pagar sua fiança: `/soltarme`\n"
            "Para soltar alguém: `/soltar @usuario`",
            parse_mode="Markdown",
        )
    elif data == "cmd_beijo_info":
        await query.message.reply_text(
            "💋 *Barraca do Beijo*\n\n"
            "Use `/beijar @usuario` para pedir um beijo.\n"
            "_Se a pessoa recusar... parabéns, você vai preso!_ 😅",
            parse_mode="Markdown",
        )
    elif data == "cmd_correio_info":
        await query.message.reply_text(
            "💌 *Correio Elegante*\n\n"
            "Use `/correio @usuario sua mensagem`\n"
            "_A cartinha chega no privado da pessoa!_",
            parse_mode="Markdown",
        )
    elif data == "cmd_casar_info":
        await query.message.reply_text(
            "💒 *Casamento Junino*\n\n"
            "Use `/casar @usuario` para fazer uma proposta de casamento.\n"
            "Use `/divorcio` para dissolver o casamento.\n"
            "Veja seu status em `/perfil`.",
            parse_mode="Markdown",
        )
    elif data == "cmd_tickets":
        uid = update.effective_user.id
        name = update.effective_user.first_name
        total = get_tickets(uid)
        await query.message.reply_text(
            f"🎟️ *{name}*, você tem *{total} ticket(s)*.\n"
            "_Ganhe mais nas atrações!_",
            parse_mode="Markdown",
        )
    elif data == "cmd_ranking":
        await _show_ranking(query.message)
    elif data == "cmd_loja":
        await _show_loja(query.message)
    elif data == "cmd_presentes":
        uid = update.effective_user.id
        name = update.effective_user.first_name
        await _show_inventory(query.message, uid, name)
    elif data == "cmd_perfil":
        uid = update.effective_user.id
        name = update.effective_user.first_name
        await _show_perfil(query.message, uid, name)


# ══════════════════════════════════════════════
# 🎡 RODA GIGANTE
# ══════════════════════════════════════════════

async def _roda_run(context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = context.job.chat_id
    participants = list(roda_queue)
    roda_queue.clear()

    if len(participants) < RIDE_MIN:
        await context.bot.send_message(chat_id=chat_id,
            text="🎡 A roda gigante esperou, mas não havia passageiros suficientes. A fila se desfez.")
        return

    names = ", ".join(p["name"] for p in participants)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        f"🎡 *A Roda Gigante começa a girar!*\n\n"
        f"Passageiros: *{names}*.\n"
        "As gôndolas balançam suavemente. A música do forró sobe lá de baixo "
        "e o chão da festa vai ficando pequenino."
    ))

    import asyncio
    await asyncio.sleep(300)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        "🎡 *O ponto mais alto...*\n\n"
        "A roda para por um instante no topo do mundo. "
        "As bandeirinhas coloridas formam um tapete lá embaixo, "
        "as fogueiras pontilham a praça, o rio reflete a lua cheia. "
        "O vento é mais fresco aqui em cima."
    ))

    await asyncio.sleep(300)

    ticket_msg = "\n".join(f"  • {p['name']}: +{RODA_REWARD} 🎟️" for p in participants)
    for p in participants:
        add_tickets(p["user_id"], RODA_REWARD)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        "🎡 *A roda gigante volta ao chão devagar.*\n\n"
        "As luzes piscam três vezes antes de parar. "
        "A festa parece ainda mais viva depois de tê-la visto de cima.\n\n"
        f"🎟️ *Tickets distribuídos:*\n{ticket_msg}"
    ))


async def _montanha_run(context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = context.job.chat_id
    participants = list(montanha_queue)
    montanha_queue.clear()

    if len(participants) < RIDE_MIN:
        await context.bot.send_message(chat_id=chat_id,
            text="🎢 A montanha-russa aguardou, mas não havia corajosos suficientes. A fila foi encerrada.")
        return

    names = ", ".join(p["name"] for p in participants)

    import asyncio
    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        f"🎢 *A Montanha-Russa arranca!*\n\n"
        f"Passageiros: *{names}*.\n"
        "Os cintos trancam. O carro sobe lentamente pela rampa de madeira. "
        "O estalo de cada degrau ecoa pela noite. Lá em cima... silêncio."
    ))

    await asyncio.sleep(300)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        "🎢 *DESCIDA!*\n\n"
        "O carro despenca em queda livre. O vento corta o rosto. "
        "Gritos se misturam com o barulho do zabumba lá embaixo. "
        "A curva fecha, sobe de novo, e o coração quase sai pela boca."
    ))

    await asyncio.sleep(300)

    ticket_msg = "\n".join(f"  • {p['name']}: +{MONTANHA_REWARD} 🎟️" for p in participants)
    for p in participants:
        add_tickets(p["user_id"], MONTANHA_REWARD)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        "🎢 *O carro freia na estação com um rangido épico.*\n\n"
        "Joelhos bambos, cabelo desarrumado, sorriso enorme. "
        "A montanha-russa cobrou seu preço — e valeu cada segundo.\n\n"
        f"🎟️ *Tickets distribuídos:*\n{ticket_msg}"
    ))


async def _carrossel_run(context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = context.job.chat_id
    participants = list(carrossel_queue)
    carrossel_queue.clear()

    if len(participants) < RIDE_MIN:
        await context.bot.send_message(chat_id=chat_id,
            text="🎠 O carrossel girou sozinho por um momento e parou. Não havia passageiros suficientes.")
        return

    names = ", ".join(p["name"] for p in participants)

    import asyncio
    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        f"🎠 *O Carrossel começa a girar suavemente...*\n\n"
        f"Passageiros: *{names}*.\n"
        "Os cavalinhos de madeira pintada sobem e descem num ritmo de valsa. "
        "A música de caixinha ecoa pela praça, doce e nostálgica."
    ))

    await asyncio.sleep(300)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        "🎠 *O carrossel está no auge...*\n\n"
        "As luzes coloridas giram ao redor. As crianças acenam da calçada. "
        "O vento suave traz cheiro de canjica e fumaça de fogueira. "
        "Por um instante, o tempo para."
    ))

    await asyncio.sleep(300)

    ticket_msg = "\n".join(f"  • {p['name']}: +{CARROSSEL_REWARD} 🎟️" for p in participants)
    for p in participants:
        add_tickets(p["user_id"], CARROSSEL_REWARD)

    await context.bot.send_message(chat_id=chat_id, parse_mode="Markdown", text=(
        "🎠 *O carrossel desacelera até parar.*\n\n"
        "Os cavalinhos pousam num suspiro. A música termina num tinido suave. "
        "Você desce com um sorriso de criança.\n\n"
        f"🎟️ *Tickets distribuídos:*\n{ticket_msg}"
    ))


# Generic queue join logic
async def _ride_join(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    ride: str,
) -> None:
    """Handles joining any ride queue."""
    if update.message:
        _register_user(update)
        user_id = update.effective_user.id
        name = display(update)
        chat_id = update.effective_chat.id
        reply = update.message.reply_text
    else:
        # called from callback
        query = update.callback_query
        user_id = query.from_user.id
        name = query.from_user.first_name
        chat_id = query.message.chat_id
        reply = query.message.reply_text

    if ride == "roda":
        queue = roda_queue
        emoji = "🎡"
        label = "Roda Gigante"
        job_name = f"roda_{chat_id}"
        job_fn = _roda_run
        reward = RODA_REWARD
    elif ride == "montanha":
        queue = montanha_queue
        emoji = "🎢"
        label = "Montanha-Russa"
        job_name = f"montanha_{chat_id}"
        job_fn = _montanha_run
        reward = MONTANHA_REWARD
    else:
        queue = carrossel_queue
        emoji = "🎠"
        label = "Carrossel"
        job_name = f"carrossel_{chat_id}"
        job_fn = _carrossel_run
        reward = CARROSSEL_REWARD

    if any(p["user_id"] == user_id for p in queue):
        await reply(f"{emoji} Você já está na fila do {label}! Aguarde a partida.")
        return

    if len(queue) >= RIDE_MAX:
        await reply(f"{emoji} O {label} está lotado! Tente na próxima rodada.")
        return

    queue.append({"user_id": user_id, "name": name})
    count = len(queue)

    if count == 1:
        context.job_queue.run_once(job_fn, when=RIDE_WAIT, chat_id=chat_id, name=job_name)
        await reply(
            f"{emoji} *{name}* entrou na fila do *{label}*! ({count}/{RIDE_MAX})\n"
            f"_Aguardando mais jogadores... parte em {RIDE_WAIT}s ou quando lotar._\n"
            f"_Recompensa: {reward} 🎟️ por participante_",
            parse_mode="Markdown",
        )
    elif count < RIDE_MAX:
        await reply(
            f"{emoji} *{name}* entrou na fila! ({count}/{RIDE_MAX})\n"
            f"_Quase pronto para partir..._",
            parse_mode="Markdown",
        )
    else:
        for job in context.job_queue.get_jobs_by_name(job_name):
            job.schedule_removal()
        context.job_queue.run_once(job_fn, when=3, chat_id=chat_id, name=f"{job_name}_imm")
        await reply(
            f"{emoji} *{name}* entrou e *a fila está cheia!* ({count}/{RIDE_MAX}) 🚀\n"
            f"_Partindo agora!_",
            parse_mode="Markdown",
        )


# Command handlers for rides
async def rodagigante(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return
    await _ride_join(update, context, "roda")


async def montanha(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return
    await _ride_join(update, context, "montanha")


async def carrossel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return
    await _ride_join(update, context, "carrossel")


# ══════════════════════════════════════════════
# 🎣 PESCARIA
# ══════════════════════════════════════════════

async def _pescaria_action(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    from_callback: bool = False,
) -> None:
    if from_callback:
        query = update.callback_query
        user_id = query.from_user.id
        name = query.from_user.first_name
        reply = query.message.reply_text
    else:
        user_id = update.effective_user.id
        name = display(update)
        reply = update.message.reply_text

    now = datetime.now()
    last = pescaria_cooldowns.get(user_id)
    if last:
        diff = (now - last).total_seconds()
        if diff < PESCARIA_COOLDOWN:
            remaining = int(PESCARIA_COOLDOWN - diff)
            await reply(
                f"🎣 O anzol ainda está descansando, *{name}*. Tente em *{remaining}s*.",
                parse_mode="Markdown",
            )
            return

    pescaria_cooldowns[user_id] = now
    prize = weighted_choice(PESCARIA_PRIZES)
    _, reward_type, value, message = prize

    if reward_type == "tickets":
        add_tickets(user_id, value)
        footer = f"\n_Seu saldo: {get_tickets(user_id)} 🎟️_"
    elif reward_type in ("item", "rare"):
        add_to_inventory(user_id, value)
        footer = "\n_Item adicionado ao inventário._"
    else:
        footer = "\n_Às vezes a pescaria dá, às vezes tira._"

    await reply(
        f"🎣 *{name}* lança o anzol na tina d'água...\n\n{message}{footer}",
        parse_mode="Markdown",
    )


async def pescaria(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return
    await _pescaria_action(update, context)


# ══════════════════════════════════════════════
# ⛓️ CADEIA JUNINA  (com sistema de prisão real)
# ══════════════════════════════════════════════

async def cadeia(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    arrester_id = update.effective_user.id
    arrester_name = display(update)

    # If a @user was mentioned — arrest them
    if context.args:
        target_username = context.args[0].lstrip("@").lower()
        target_id = user_registry.get(target_username)

        if not target_id:
            await update.message.reply_text(
                f"⛓️ Não encontrei *@{target_username}* nos registros da festa. "
                "Essa pessoa precisa mandar uma mensagem primeiro!",
                parse_mode="Markdown",
            )
            return

        if target_id == arrester_id:
            # Self-arrest
            pass
        else:
            if not spend_tickets(arrester_id, ARREST_COST):
                await update.message.reply_text(
                    f"⛓️ Prender alguém custa *{ARREST_COST} tickets* de propina para o delegado.\n"
                    f"Você tem apenas *{get_tickets(arrester_id)}* 🎟️.",
                    parse_mode="Markdown",
                )
                return

            if is_jailed(target_id):
                await update.message.reply_text(
                    f"⛓️ *@{target_username}* já está na cadeia! Não se pode prender duas vezes.",
                    parse_mode="Markdown",
                )
                return

        target_name = user_names.get(target_id, f"@{target_username}")
        reason = random.choice(ARREST_REASONS)
        release_time = datetime.now() + timedelta(minutes=JAIL_MINUTES)
        jailed[target_id] = release_time
        arrests[target_id] = arrester_id   # track who arrested whom

        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(f"💸 Pagar fiança ({BAIL_OTHER} 🎟️)", callback_data=f"bail_other:{arrester_id}:{target_id}")
        ]])

        await update.message.reply_text(
            f"⛓️ *PRESO!*\n\n"
            f"O delegado aponta o dedo: *{arrester_name}* denuncia que *{target_name}* "
            f"_{reason}_!\n\n"
            f"🔒 Fica trancado por *{JAIL_MINUTES} minutos*.\n"
            f"_Alguém pode pagar {BAIL_OTHER} tickets de fiança para soltá-lo(a)._",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
        return

    # Self-arrest (no args)
    if is_jailed(arrester_id):
        await update.message.reply_text(
            "⛓️ Você já está na cadeia! Não tem como se prender duas vezes.",
        )
        return

    reason = random.choice(ARREST_REASONS)
    release_time = datetime.now() + timedelta(minutes=JAIL_MINUTES)
    jailed[arrester_id] = release_time

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(f"💸 Pagar fiança ({BAIL_SELF} 🎟️)", callback_data=f"bail_self:{arrester_id}")
    ]])

    await update.message.reply_text(
        f"⛓️ *{arrester_name} se entrega ao delegado!*\n\n"
        f"_O motivo? {reason}._\n\n"
        f"🔒 Fica trancado por *{JAIL_MINUTES} minutos*.\n"
        f"_Pague {BAIL_SELF} tickets para se soltar antes do tempo._",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def soltarme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    user_id = update.effective_user.id
    name = display(update)

    if not is_jailed(user_id):
        await update.message.reply_text("🔓 Você está livre! Não precisa de fiança.")
        return

    if not spend_tickets(user_id, BAIL_SELF):
        await update.message.reply_text(
            f"💸 Você precisa de *{BAIL_SELF} tickets* para pagar a fiança.\n"
            f"Você tem apenas *{get_tickets(user_id)}* 🎟️.",
            parse_mode="Markdown",
        )
        return

    del jailed[user_id]
    await update.message.reply_text(
        f"🔓 *{name}* pagou a fiança e saiu pela porta dos fundos da cadeia!\n\n"
        "_O delegado dobra os tickets e enfia no bolso sem dizer uma palavra._",
        parse_mode="Markdown",
    )


async def soltar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    rescuer_id = update.effective_user.id
    rescuer_name = display(update)

    if not context.args:
        await update.message.reply_text(
            "🔓 Uso: `/soltar @usuario`\n_Custa 25 tickets para soltar alguém._",
            parse_mode="Markdown",
        )
        return

    target_username = context.args[0].lstrip("@").lower()
    target_id = user_registry.get(target_username)

    if not target_id:
        await update.message.reply_text(
            f"⛓️ Não encontrei *@{target_username}* nos registros da festa.",
            parse_mode="Markdown",
        )
        return

    if not is_jailed(target_id):
        target_name = user_names.get(target_id, f"@{target_username}")
        await update.message.reply_text(
            f"🔓 *{target_name}* está livre! Não precisa ser solto.",
            parse_mode="Markdown",
        )
        return

    if not spend_tickets(rescuer_id, BAIL_OTHER):
        await update.message.reply_text(
            f"💸 Soltar alguém custa *{BAIL_OTHER} tickets*.\n"
            f"Você tem apenas *{get_tickets(rescuer_id)}* 🎟️.",
            parse_mode="Markdown",
        )
        return

    target_name = user_names.get(target_id, f"@{target_username}")
    del jailed[target_id]
    await update.message.reply_text(
        f"🔓 *{rescuer_name}* pagou a fiança de *{target_name}*!\n\n"
        "_A porta da cadeia range ao abrir. O delegado conta os tickets devagar, um por um._\n"
        f"*{target_name}* está livre!",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 🥷 ROUBO DE TICKETS
# ══════════════════════════════════════════════

_APELIDO_PREFIXOS = [
    "Zé", "Juca", "Mané", "Bila", "Neca", "Seu", "Dona", "Caboclo",
    "Coronel", "Compadre", "Zezinho", "Toinho", "Deca", "Biu",
]
_APELIDO_ADJETIVOS = [
    "Fogueteiro", "Cangaceiro", "Matador", "Caipira", "Brabo", "Danado",
    "Safado", "Miúdo", "Gordinho", "Lascado", "Zuado", "Animado",
    "Xenhenhém", "Rebocado", "Avoado", "Enxutado", "Encabulado",
]
_APELIDO_SUFIXOS = [
    "do Milho", "da Sanfona", "do Forró", "da Fogueira", "do Boi",
    "da Canjica", "do Chapéu", "da Bodega", "do Rojão", "da Ciranda",
    "do Xote", "da Barraca", "do Zabumba", "da Quentão", "do Sertão",
]


async def roubar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    robber_id = update.effective_user.id
    robber_name = display(update)

    if not context.args:
        await update.message.reply_text(
            "🥷 *Sistema de Roubo*\n\n"
            "Uso: `/roubar @usuario`\n"
            "_Só funciona enquanto a vítima está presa na cadeia._\n"
            "_Se der errado, você vai preso também!_ 😬",
            parse_mode="Markdown",
        )
        return

    # Cooldown
    now = datetime.now()
    last = roubo_cooldowns.get(robber_id)
    if last and (now - last).total_seconds() < ROUBO_COOLDOWN:
        rem = int(ROUBO_COOLDOWN - (now - last).total_seconds())
        await update.message.reply_text(
            f"🥷 Espere *{rem}s* antes de tentar roubar de novo.",
            parse_mode="Markdown",
        )
        return

    target_username = context.args[0].lstrip("@").lower()
    target_id = user_registry.get(target_username)

    if not target_id:
        await update.message.reply_text(
            f"🥷 Não encontrei *@{target_username}* nos registros da festa.",
            parse_mode="Markdown",
        )
        return

    if target_id == robber_id:
        await update.message.reply_text("🥷 Você não consegue roubar de si mesmo! 😅")
        return

    if not is_jailed(target_id):
        await update.message.reply_text(
            f"🥷 *@{target_username}* não está preso! Só dá pra roubar quem está na cadeia.",
            parse_mode="Markdown",
        )
        return

    target_name = user_names.get(target_id, f"@{target_username}")
    target_tickets = get_tickets(target_id)

    if target_tickets == 0:
        await update.message.reply_text(
            f"🥷 *{target_name}* está na cadeia e sem um ticket sequer. Roubou o quê? 😂",
            parse_mode="Markdown",
        )
        return

    roubo_cooldowns[robber_id] = now

    # 55% chance of success
    if random.random() < 0.55:
        stolen = max(1, int(target_tickets * random.uniform(0.25, 0.50)))
        tickets[target_id] = max(0, target_tickets - stolen)
        add_tickets(robber_id, stolen)
        await update.message.reply_text(
            f"🥷 *GOLPE PERFEITO!*\n\n"
            f"*{robber_name}* escorregou pela janela da cela de *{target_name}* "
            f"e saiu com *{stolen} tickets* escondidos no chapéu!\n\n"
            f"_O delegado dormia na cadeira. Ninguém viu nada._\n"
            f"🎟️ Seu saldo: *{get_tickets(robber_id)} tickets*",
            parse_mode="Markdown",
        )
    else:
        # Caught — robber goes to jail
        release_time = datetime.now() + timedelta(minutes=JAIL_MINUTES)
        jailed[robber_id] = release_time
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(f"💸 Pagar fiança ({BAIL_SELF} 🎟️)", callback_data=f"bail_self:{robber_id}")
        ]])
        await update.message.reply_text(
            f"🚨 *PEGO EM FLAGRANTE!*\n\n"
            f"*{robber_name}* tentou roubar *{target_name}* mas escorregou na lama "
            f"e caiu bem na frente do delegado!\n\n"
            f"⛓️ Preso por *{JAIL_MINUTES} minutos*. Que vexame.",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )


# ══════════════════════════════════════════════
# 🎰 ROLETA JUNINA
# ══════════════════════════════════════════════

async def roleta(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    user_id = update.effective_user.id
    name = display(update)

    if not context.args:
        await update.message.reply_text(
            "🎰 *Roleta Junina*\n\n"
            "Aposte seus tickets: `/roleta [valor]`\n"
            "_Ex: /roleta 10_\n\n"
            "Vermelho ou preto — chance quase igual. A casa leva a vantagem! 😈",
            parse_mode="Markdown",
        )
        return

    try:
        aposta = int(context.args[0])
    except ValueError:
        await update.message.reply_text("🎰 Digite um número inteiro de tickets para apostar.")
        return

    if aposta <= 0:
        await update.message.reply_text("🎰 A aposta precisa ser de pelo menos 1 ticket.")
        return

    if not spend_tickets(user_id, aposta):
        await update.message.reply_text(
            f"🎰 Você não tem *{aposta} tickets* para apostar.\n"
            f"Saldo atual: *{get_tickets(user_id)}* 🎟️",
            parse_mode="Markdown",
        )
        return

    cor = random.choice(["🔴 Vermelho", "⚫ Preto"])
    escolha = random.choice(["🔴 Vermelho", "⚫ Preto"])

    # 47% win chance (slight house edge)
    ganhou = random.random() < 0.47

    if ganhou:
        ganho = aposta * 2
        add_tickets(user_id, ganho)
        await update.message.reply_text(
            f"🎰 *A roleta gira... e para em:* {cor}!\n\n"
            f"*{name}* apostou em {escolha} e *GANHOU!* 🎉\n"
            f"*+{aposta} tickets* de lucro!\n\n"
            f"🎟️ Saldo: *{get_tickets(user_id)} tickets*",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            f"🎰 *A roleta gira... e para em:* {cor}!\n\n"
            f"*{name}* apostou em {escolha} e *perdeu!* 😬\n"
            f"_-{aposta} tickets saíram voando..._\n\n"
            f"🎟️ Saldo: *{get_tickets(user_id)} tickets*",
            parse_mode="Markdown",
        )


# ══════════════════════════════════════════════
# 🎯 TIRO AO ALVO
# ══════════════════════════════════════════════

async def tiroaoalvo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    user_id = update.effective_user.id
    name = display(update)

    now = datetime.now()
    last = tiro_cooldowns.get(user_id)
    if last and (now - last).total_seconds() < TIRO_COOLDOWN:
        rem = int(TIRO_COOLDOWN - (now - last).total_seconds())
        await update.message.reply_text(
            f"🎯 Recarregando a espingarda... tente em *{rem}s*.",
            parse_mode="Markdown",
        )
        return

    tiro_cooldowns[user_id] = now
    pontos = random.randint(1, 10)

    if pontos <= 3:
        premio = 0
        resultado = f"💨 Errou tudo! Pontuação: *{pontos}/10*\n_A galinha de pano riu de você._"
    elif pontos <= 6:
        premio = 2
        resultado = f"🎯 No alvo! Pontuação: *{pontos}/10* — *+{premio} tickets*"
    elif pontos <= 8:
        premio = 4
        resultado = f"🎯 Bom tiro! Pontuação: *{pontos}/10* — *+{premio} tickets*"
    else:
        premio = 7
        resultado = f"🏆 *BULLS-EYE!* Pontuação: *{pontos}/10* — *+{premio} tickets*\n_A multidão aplaude de pé!_"

    if premio:
        add_tickets(user_id, premio)

    await update.message.reply_text(
        f"🎯 *{name}* ergue a espingarda de rolha...\n\n"
        f"{resultado}\n\n"
        f"🎟️ Saldo: *{get_tickets(user_id)} tickets*",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 💍 ARGOLA
# ══════════════════════════════════════════════

async def argola(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    user_id = update.effective_user.id
    name = display(update)

    now = datetime.now()
    last = argola_cooldowns.get(user_id)
    if last and (now - last).total_seconds() < ARGOLA_COOLDOWN:
        rem = int(ARGOLA_COOLDOWN - (now - last).total_seconds())
        await update.message.reply_text(
            f"💍 Aguarde *{rem}s* para jogar de novo.",
            parse_mode="Markdown",
        )
        return

    argola_cooldowns[user_id] = now

    # 3 throws
    acertos = sum(1 for _ in range(3) if random.random() < 0.40)
    emojis = ["🎯" if random.random() < 0.40 else "❌" for _ in range(3)]

    if acertos == 0:
        premio = 0
        msg = "_Nenhuma argola entrou. O vendedor finge não ter visto._"
    elif acertos == 1:
        premio = 1
        msg = f"_Uma argola entrou! +{premio} ticket!_"
    elif acertos == 2:
        premio = 3
        msg = f"_Duas argolas! Boa pontaria! +{premio} tickets!_"
    else:
        premio = 6
        msg = f"*TRÊS ARGOLAS!* Que mira incrível! *+{premio} tickets!* 🎉"

    if premio:
        add_tickets(user_id, premio)

    lances = " · ".join(["🎯 Entrou" if random.random() < (acertos / 3 + 0.1) else "❌ Errou" for _ in range(3)])

    await update.message.reply_text(
        f"💍 *{name}* pega três argolas e mira no pino...\n\n"
        f"{lances}\n\n"
        f"{msg}\n"
        f"🎟️ Saldo: *{get_tickets(user_id)} tickets*",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 🎈 JOGO DOS BALÕES
# ══════════════════════════════════════════════

async def baloes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    user_id = update.effective_user.id
    name = display(update)

    now = datetime.now()
    last = balao_cooldowns.get(user_id)
    if last and (now - last).total_seconds() < BALAO_COOLDOWN:
        rem = int(BALAO_COOLDOWN - (now - last).total_seconds())
        await update.message.reply_text(
            f"🎈 O vendedor ainda está enchendo os balões... aguarde *{rem}s*.",
            parse_mode="Markdown",
        )
        return

    balao_cooldowns[user_id] = now

    # 5 darts, each hits with 45% chance
    resultados = [random.random() < 0.45 for _ in range(5)]
    acertos = sum(resultados)
    lancamentos = " ".join("💥" if r else "💨" for r in resultados)

    if acertos == 0:
        premio = 0
        msg = "_Nenhum balão estourou! O vendedor ri baixinho._"
    elif acertos == 1:
        premio = 1
        msg = f"_Um balãozinho estoura. Tem coisa aí dentro! +{premio} ticket._"
    elif acertos == 2:
        premio = 3
        msg = f"_Dois balões! Boa pontaria! +{premio} tickets!_"
    elif acertos == 3:
        premio = 5
        msg = f"_Três balões! Você tem talento! +{premio} tickets!_"
    elif acertos == 4:
        premio = 8
        msg = f"*Quatro balões!* Que mira formidável! *+{premio} tickets!* 🎉"
    else:
        premio = 15
        msg = (
            f"*🏆 TODOS OS CINCO BALÕES!*\n"
            f"A barraca toda aplaude! Lenda viva da festa! *+{premio} tickets!* 🎊🎊🎊"
        )

    if premio:
        add_tickets(user_id, premio)
        save_data()

    await update.message.reply_text(
        f"🎈 *{name}* pega 5 dardos e mira nos balões...\n\n"
        f"{lancamentos}\n\n"
        f"*Acertos: {acertos}/5*\n"
        f"{msg}\n\n"
        f"🎟️ Saldo: *{get_tickets(user_id)} tickets*",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 🏷️ APELIDO JUNINO
# ══════════════════════════════════════════════

async def apelido(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    nome = display(update)

    prefixo = random.choice(_APELIDO_PREFIXOS)
    adjetivo = random.choice(_APELIDO_ADJETIVOS)
    sufixo = random.choice(_APELIDO_SUFIXOS)

    apelido_gerado = f"{prefixo} {adjetivo} {sufixo}"

    frases = [
        f"O oráculo da festa consultou as estrelas e decretou:",
        f"O coronel da festa bateu o chapéu e proclamou:",
        f"A vovó da quadrilha soprou no ouvido do padre e disse:",
        f"O zabumba parou, a sanfona calou, e o mestre-sala anunciou:",
        f"Depois de longa deliberação do júri da canjica:",
    ]

    await update.message.reply_text(
        f"🏷️ *{random.choice(frases)}*\n\n"
        f"*{nome}* agora se chama:\n\n"
        f"✨ *{apelido_gerado}* ✨\n\n"
        "_Este título é eterno e irrevogável perante a Festa Junina._",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 💋 BARRACA DO BEIJO
# ══════════════════════════════════════════════

async def beijar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    requester_id = update.effective_user.id
    requester_name = display(update)
    chat_id = update.effective_chat.id

    if not context.args:
        await update.message.reply_text(
            "💋 *Barraca do Beijo*\n\nUso: `/beijar @usuario`\n"
            "_Cuidado: se a pessoa recusar, você vai preso!_ 😅",
            parse_mode="Markdown",
        )
        return

    target_username = context.args[0].lstrip("@").lower()
    target_id = user_registry.get(target_username)

    if not target_id:
        await update.message.reply_text(
            f"💋 Não encontrei *@{target_username}* por aqui.\n"
            "Essa pessoa precisa ter enviado uma mensagem primeiro.",
            parse_mode="Markdown",
        )
        return

    if target_id == requester_id:
        await update.message.reply_text("💋 Você não pode pedir um beijo para si mesmo! 😄")
        return

    target_name = user_names.get(target_id, f"@{target_username}")
    cb_key = f"beijo:{chat_id}:{requester_id}:{target_id}"

    beijo_requests[cb_key] = {
        "requester_id": requester_id,
        "requester_name": requester_name,
        "target_id": target_id,
        "target_name": target_name,
        "chat_id": chat_id,
    }

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("💋 Aceitar", callback_data=f"beijo_accept:{cb_key}"),
        InlineKeyboardButton("❌ Recusar", callback_data=f"beijo_refuse:{cb_key}"),
    ]])

    await update.message.reply_text(
        f"💋 *Barraca do Beijo!*\n\n"
        f"*{requester_name}* se aproxima da barraca e pede um beijo para *{target_name}*! 😳\n\n"
        f"_As bandeirinhas balançam. A sanfona para por um segundo..._\n\n"
        f"O que vai ser, *{target_name}*?",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


# ══════════════════════════════════════════════
# 💒 CASAMENTO JUNINO
# ══════════════════════════════════════════════

async def casar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    proposer_id = update.effective_user.id
    proposer_name = display(update)
    chat_id = update.effective_chat.id

    if not context.args:
        await update.message.reply_text(
            "💒 *Casamento Junino*\n\nUso: `/casar @usuario`",
            parse_mode="Markdown",
        )
        return

    if marriages.get(proposer_id):
        partner_name = user_names.get(marriages[proposer_id], "alguém")
        await update.message.reply_text(
            f"💒 Você já é casado(a) com *{partner_name}*!\n"
            "_Use /divorcio primeiro._",
            parse_mode="Markdown",
        )
        return

    target_username = context.args[0].lstrip("@").lower()
    target_id = user_registry.get(target_username)

    if not target_id:
        await update.message.reply_text(
            f"💒 Não encontrei *@{target_username}* nos registros da festa.",
            parse_mode="Markdown",
        )
        return

    if target_id == proposer_id:
        await update.message.reply_text("💒 Você não pode se casar consigo mesmo! 😄")
        return

    if marriages.get(target_id):
        target_name = user_names.get(target_id, f"@{target_username}")
        await update.message.reply_text(
            f"💒 *{target_name}* já está casado(a)! Respeite o sacramento.",
            parse_mode="Markdown",
        )
        return

    target_name = user_names.get(target_id, f"@{target_username}")
    cb_key = f"casar:{chat_id}:{proposer_id}:{target_id}"

    casamento_proposals[cb_key] = {
        "proposer_id": proposer_id,
        "proposer_name": proposer_name,
        "target_id": target_id,
        "target_name": target_name,
    }

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("💒 Aceitar", callback_data=f"casar_accept:{cb_key}"),
        InlineKeyboardButton("💔 Recusar", callback_data=f"casar_refuse:{cb_key}"),
    ]])

    await update.message.reply_text(
        f"💍 *Pedido de Casamento Junino!*\n\n"
        f"*{proposer_name}* ajoelha no meio da praça, pega uma *rosa* e propõe casamento a *{target_name}*! 🌹\n\n"
        "A multidão forma um círculo. A sanfona toca suave...\n\n"
        f"O que você diz, *{target_name}*?",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def divorcio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    user_id = update.effective_user.id
    name = display(update)

    partner_id = marriages.get(user_id)
    if not partner_id:
        await update.message.reply_text("💔 Você não está casado(a). Nada para dissolver.")
        return

    partner_name = user_names.get(partner_id, "seu par")
    marriages.pop(user_id, None)
    marriages.pop(partner_id, None)
    save_data()

    await update.message.reply_text(
        f"💔 *{name}* e *{partner_name}* se divorciaram...\n\n"
        "_A festa continua, mas a bandeirinha deles caiu da varal._",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 💌 CORREIO ELEGANTE (DM)
# ══════════════════════════════════════════════

async def correio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    sender_name = display(update)

    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "💌 *Correio Elegante*\n\nUso: `/correio @usuario sua mensagem aqui`",
            parse_mode="Markdown",
        )
        return

    target_username = context.args[0].lstrip("@").lower()
    message_body = " ".join(context.args[1:])
    target_id = user_registry.get(target_username)

    letter_text = (
        f"💌 *Uma cartinha chegou para você!*\n\n"
        f"_Com letra caprichada e perfume de jasmim, *{sender_name}* escreve:_\n\n"
        f"❝ {message_body} ❞\n\n"
        "✉️ _Selada com um laço de fita colorida, entregue pelo pombo mais elegante da festa._"
    )

    sent_dm = False
    if target_id:
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=letter_text,
                parse_mode="Markdown",
            )
            sent_dm = True
        except (Forbidden, BadRequest):
            pass

    if sent_dm:
        await update.message.reply_text(
            f"💌 Cartinha enviada no privado de *@{target_username}*! "
            "_O pombo-correio bateu asas e sumiu na noite._",
            parse_mode="Markdown",
        )
    else:
        # Fallback: post in group
        await update.message.reply_text(
            f"💌 *Para @{target_username}:*\n\n{letter_text}\n\n"
            "_⚠️ (Inicie o bot no privado para receber cartinhas no DM)_",
            parse_mode="Markdown",
        )


# ══════════════════════════════════════════════
# 🎟️ TICKETS
# ══════════════════════════════════════════════

async def ver_tickets(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    user_id = update.effective_user.id
    name = display(update)
    total = get_tickets(user_id)
    await update.message.reply_text(
        f"🎟️ *{name}*, você tem *{total} ticket(s)*.\n\n"
        "_Ganhe mais nas atrações e pescaria!_",
        parse_mode="Markdown",
    )


# ══════════════════════════════════════════════
# 🏆 RANKING
# ══════════════════════════════════════════════

async def _show_ranking(msg_obj) -> None:
    if not tickets:
        await msg_obj.reply_text("🏆 Nenhum jogador no ranking ainda. Jogue para aparecer!")
        return

    sorted_players = sorted(tickets.items(), key=lambda x: x[1], reverse=True)[:10]
    medals = ["🥇", "🥈", "🥉"] + ["🎟️"] * 7

    lines = ["🏆 *Ranking da Festa Junina*\n"]
    for i, (uid, t) in enumerate(sorted_players):
        pname = user_names.get(uid, f"Jogador #{uid}")
        lines.append(f"{medals[i]} *{pname}* — {t} tickets")

    await msg_obj.reply_text("\n".join(lines), parse_mode="Markdown")


async def ranking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    await _show_ranking(update.message)


# ══════════════════════════════════════════════
# 🛒 LOJA JUNINA
# ══════════════════════════════════════════════

async def _show_loja(msg_obj) -> None:
    lines = ["🌽 *Loja Junina — Bem-vindo!*\n"]
    for item, info in STORE_ITEMS.items():
        lines.append(f"{info['emoji']} *{item.capitalize()}* — {info['price']} 🎟️")
    lines.append("\n_Use `/comprar nome_do_item` para comprar._")
    await msg_obj.reply_text("\n".join(lines), parse_mode="Markdown")


async def loja(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    await _show_loja(update.message)


async def comprar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    if await jail_block(update):
        return

    user_id = update.effective_user.id
    name = display(update)

    if not context.args:
        await update.message.reply_text(
            "🛒 Qual item você quer? Veja `/loja` para as opções.",
            parse_mode="Markdown",
        )
        return

    item_name = " ".join(context.args).lower().strip()
    matched = next((k for k in STORE_ITEMS if item_name in k or k in item_name), None)

    if not matched:
        await update.message.reply_text(
            f"🛒 *'{item_name}'* não está na loja. Use `/loja` para ver o cardápio.",
            parse_mode="Markdown",
        )
        return

    price = STORE_ITEMS[matched]["price"]
    emoji = STORE_ITEMS[matched]["emoji"]

    if not spend_tickets(user_id, price):
        await update.message.reply_text(
            f"🎟️ Você precisa de *{price} tickets* para *{matched}*.\n"
            f"Seu saldo: *{get_tickets(user_id)}* 🎟️.",
            parse_mode="Markdown",
        )
        return

    add_to_inventory(user_id, matched)
    save_data()
    image_url = load_item_images().get(matched) or None
    caption = (
        f"{emoji} *{name}* comprou *{matched.capitalize()}*!\n\n"
        f"_{random.choice(['O sorriso do vendedor ilumina a barraca.', 'Embrulhado com carinho e fita colorida.', 'A festa junina tem gosto de conquista.'])}_\n\n"
        f"🎟️ Saldo restante: *{get_tickets(user_id)} tickets*"
    )

    if image_url:
        try:
            await update.message.reply_photo(photo=image_url, caption=caption, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(caption, parse_mode="Markdown")
    else:
        await update.message.reply_text(caption, parse_mode="Markdown")


# ══════════════════════════════════════════════
# 🎁 PRESENTES / INVENTÁRIO
# ══════════════════════════════════════════════

async def _show_inventory(msg_obj, user_id: int, name: str) -> None:
    items = inventory.get(user_id, [])
    if not items:
        await msg_obj.reply_text(
            f"🎁 *{name}*, sua cesta está vazia.\n"
            "_Compre na loja ou ganhe na pescaria!_\n\n"
            "_Use `/dar @usuario item` para comprar e presentear direto da loja!_",
            parse_mode="Markdown",
        )
        return

    counts = Counter(items)
    lines = [f"🎁 *Inventário de {name}:*\n"]
    buttons = []
    for item, qty in counts.items():
        emoji = STORE_ITEMS.get(item, {}).get("emoji", "🎀")
        lines.append(f"{emoji} *{item.capitalize()}* × {qty}")
        buttons.append([
            InlineKeyboardButton(
                f"🎁 Presentear {emoji}{item.capitalize()}",
                callback_data=f"gift_prompt:{user_id}:{item}",
            )
        ])
    buttons.append([
        InlineKeyboardButton("🛒 Ir para a Loja", callback_data="cmd_loja")
    ])
    await msg_obj.reply_text(
        "\n".join(lines) + "\n\n_Toque em um item para presentear alguém!_",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def presentes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    uid = update.effective_user.id
    name = display(update)
    await _show_inventory(update.message, uid, name)


async def presentear(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    user_id = update.effective_user.id
    name = display(update)

    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "🎁 *Como presentear alguém:*\n\n"
            "Do seu inventário: `/presentear @usuario item`\n"
            "Direto da loja: `/dar @usuario item`\n\n"
            "_Ex: /presentear @Maria pipoca_\n"
            "_Ex: /dar @João quentão_",
            parse_mode="Markdown",
        )
        return

    recipient_raw = context.args[0].lstrip("@")
    recipient_username = recipient_raw.lower()
    item_name = " ".join(context.args[1:]).lower().strip()
    user_items = inventory.get(user_id, [])
    matched = next((o for o in user_items if item_name in o or o in item_name), None)

    if not matched:
        await update.message.reply_text(
            f"🎁 Você não tem *{item_name}* no inventário.\n"
            "_Use `/presentes` para ver seus itens ou `/dar @usuario item` para comprar e presentear direto da loja._",
            parse_mode="Markdown",
        )
        return

    # remove from sender
    user_items.remove(matched)
    inventory[user_id] = user_items
    save_data()

    # add to recipient if they are registered
    recipient_id = user_registry.get(recipient_username)
    if recipient_id:
        add_to_inventory(recipient_id, matched)

    emoji = STORE_ITEMS.get(matched, {}).get("emoji", "🎀")
    image_url = load_item_images().get(matched) or None
    caption = (
        f"🎁 *{name}* presenteia *@{recipient_raw}* com {emoji} *{matched.capitalize()}*!\n\n"
        f"_{random.choice(['Embrulhado com fita colorida e cheirinho de canjica.', 'O coração quentinho como a fogueira de São João.', 'A bandeirinha balança com carinho no vento da festa.'])}_"
    )

    if image_url:
        try:
            await update.message.reply_photo(photo=image_url, caption=caption, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(caption, parse_mode="Markdown")
    else:
        await update.message.reply_text(caption, parse_mode="Markdown")


async def dar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Buy an item from the store and gift it directly to someone."""
    _register_user(update)
    if await jail_block(update):
        return

    user_id = update.effective_user.id
    name = display(update)

    if not context.args or len(context.args) < 2:
        await update.message.reply_text(
            "🎁 *Dar um presente direto da loja:*\n\n"
            "Uso: `/dar @usuario item`\n"
            "_Ex: /dar @Maria pipoca_\n\n"
            "_Compra com seus tickets e entrega na hora!_",
            parse_mode="Markdown",
        )
        return

    recipient_raw = context.args[0].lstrip("@")
    recipient_username = recipient_raw.lower()
    item_name = " ".join(context.args[1:]).lower().strip()

    matched = next((k for k in STORE_ITEMS if item_name in k or k in item_name), None)

    if not matched:
        await update.message.reply_text(
            f"🛒 *'{item_name}'* não está na loja. Use `/loja` para ver o cardápio.",
            parse_mode="Markdown",
        )
        return

    price = STORE_ITEMS[matched]["price"]
    emoji = STORE_ITEMS[matched]["emoji"]

    if not spend_tickets(user_id, price):
        await update.message.reply_text(
            f"🎟️ Você precisa de *{price} tickets* para presentear com *{matched}*.\n"
            f"Seu saldo: *{get_tickets(user_id)}* 🎟️.",
            parse_mode="Markdown",
        )
        return

    recipient_id = user_registry.get(recipient_username)
    if recipient_id:
        add_to_inventory(recipient_id, matched)

    image_url = load_item_images().get(matched) or None
    caption = (
        f"🎁 *{name}* comprou {emoji} *{matched.capitalize()}* e presenteou *@{recipient_raw}*!\n\n"
        f"_{random.choice(['Que presente chegou na hora certa!', 'O vendedor embrulhou com carinho e fita de São João.', 'A festa fica mais gostosa com quem dá e com quem recebe!'])}_\n\n"
        f"🎟️ Saldo restante: *{get_tickets(user_id)} tickets*"
    )

    if image_url:
        try:
            await update.message.reply_photo(photo=image_url, caption=caption, parse_mode="Markdown")
        except Exception:
            await update.message.reply_text(caption, parse_mode="Markdown")
    else:
        await update.message.reply_text(caption, parse_mode="Markdown")


# ══════════════════════════════════════════════
# 👤 PERFIL
# ══════════════════════════════════════════════

async def _show_perfil(msg_obj, user_id: int, name: str) -> None:
    total_tickets = get_tickets(user_id)
    items = inventory.get(user_id, [])
    item_count = len(items)
    married = marriage_status(user_id)
    jail_status = f"⛓️ Preso — livre em *{jail_remaining(user_id)}s*" if is_jailed(user_id) else "✅ Livre"

    # ranking position
    sorted_ids = sorted(tickets.keys(), key=lambda x: tickets[x], reverse=True)
    pos = sorted_ids.index(user_id) + 1 if user_id in sorted_ids else "—"

    await msg_obj.reply_text(
        f"👤 *Perfil de {name}*\n"
        f"━━━━━━━━━━━━━━\n"
        f"🎟️ Tickets: *{total_tickets}*\n"
        f"🏆 Ranking: *#{pos}*\n"
        f"🎁 Itens no inventário: *{item_count}*\n"
        f"{married}\n"
        f"{jail_status}",
        parse_mode="Markdown",
    )


async def perfil(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    _register_user(update)
    uid = update.effective_user.id
    name = display(update)
    await _show_perfil(update.message, uid, name)


# ══════════════════════════════════════════════
# CALLBACK QUERY HANDLER (buttons)
# ══════════════════════════════════════════════

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _register_user(update)
    data = query.data
    clicker_id = query.from_user.id
    clicker_name = query.from_user.first_name

    # ── Bail self
    if data.startswith("bail_self:"):
        jailed_id = int(data.split(":")[1])
        if clicker_id != jailed_id:
            await query.answer("Só o preso pode pagar a própria fiança!", show_alert=True)
            return
        if not is_jailed(jailed_id):
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text("🔓 Você já está livre!")
            return
        if not spend_tickets(jailed_id, BAIL_SELF):
            await query.answer(f"Você precisa de {BAIL_SELF} tickets!", show_alert=True)
            return
        del jailed[jailed_id]
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"🔓 *{clicker_name}* pagou a fiança e sumiu pela porta dos fundos!\n"
            "_O delegado enfia os tickets no bolso sem dar recibo._",
            parse_mode="Markdown",
        )

    # ── Bail other
    elif data.startswith("bail_other:"):
        parts = data.split(":")
        arrester_id = int(parts[1])
        target_id = int(parts[2])
        target_name = user_names.get(target_id, f"#{target_id}")

        if not is_jailed(target_id):
            await query.edit_message_reply_markup(reply_markup=None)
            await query.message.reply_text(f"🔓 *{target_name}* já está livre!", parse_mode="Markdown")
            return
        if not spend_tickets(clicker_id, BAIL_OTHER):
            await query.answer(f"Você precisa de {BAIL_OTHER} tickets!", show_alert=True)
            return
        del jailed[target_id]
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"🔓 *{clicker_name}* pagou a fiança de *{target_name}*!\n"
            "_A porta da cadeia range ao abrir. Liberdade!_",
            parse_mode="Markdown",
        )

    # ── Beijo accept
    elif data.startswith("beijo_accept:"):
        cb_key = data[len("beijo_accept:"):]
        req = beijo_requests.pop(cb_key, None)
        if not req:
            await query.edit_message_reply_markup(reply_markup=None)
            return
        if clicker_id != req["target_id"]:
            await query.answer("Esse pedido não é para você!", show_alert=True)
            return
        add_tickets(req["requester_id"], 3)
        add_tickets(req["target_id"], 3)
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"💋 *{req['target_name']}* aceita o beijo de *{req['requester_name']}*!\n\n"
            "A sanfona estala numa ciranda alegre. A multidão aplaude. "
            "As bandeirinhas balançam em ritmo de forró.\n\n"
            f"_Ambos ganham *+3 tickets* de lembrança!_ 🎟️",
            parse_mode="Markdown",
        )

    # ── Beijo refuse
    elif data.startswith("beijo_refuse:"):
        cb_key = data[len("beijo_refuse:"):]
        req = beijo_requests.pop(cb_key, None)
        if not req:
            await query.edit_message_reply_markup(reply_markup=None)
            return
        if clicker_id != req["target_id"]:
            await query.answer("Esse pedido não é para você!", show_alert=True)
            return

        # Requester goes to jail
        release_time = datetime.now() + timedelta(minutes=JAIL_MINUTES)
        jailed[req["requester_id"]] = release_time

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"😬 *{req['target_name']}* recusou o beijo de *{req['requester_name']}*!\n\n"
            "A multidão faz um silêncio constrangedor. "
            f"O delegado aparece do nada e arrasta *{req['requester_name']}* pela gola:\n"
            f"_«Quem leva fora na Festa Junina, vai pra cadeia!»_\n\n"
            f"⛓️ *{req['requester_name']}* ficou preso por *{JAIL_MINUTES} minutos*.",
            parse_mode="Markdown",
        )

    # ── Casamento accept
    elif data.startswith("casar_accept:"):
        cb_key = data[len("casar_accept:"):]
        prop = casamento_proposals.pop(cb_key, None)
        if not prop:
            await query.edit_message_reply_markup(reply_markup=None)
            return
        if clicker_id != prop["target_id"]:
            await query.answer("Essa proposta não é para você!", show_alert=True)
            return

        marriages[prop["proposer_id"]] = prop["target_id"]
        marriages[prop["target_id"]] = prop["proposer_id"]
        save_data()

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"💒 *{prop['target_name']}* disse SIM!\n\n"
            f"*{prop['proposer_name']}* e *{prop['target_name']}* estão casados na Festa Junina! 🎊\n\n"
            "A sanfona toca a marcha nupcial. Foguetes estouram no céu. "
            "O padre improvisa a bênção entre um gole de quentão e outro.\n\n"
            "_O casamento está registrado no perfil de ambos._ 💍",
            parse_mode="Markdown",
        )

    # ── Casamento refuse
    elif data.startswith("casar_refuse:"):
        cb_key = data[len("casar_refuse:"):]
        prop = casamento_proposals.pop(cb_key, None)
        if not prop:
            await query.edit_message_reply_markup(reply_markup=None)
            return
        if clicker_id != prop["target_id"]:
            await query.answer("Essa proposta não é para você!", show_alert=True)
            return

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            f"💔 *{prop['target_name']}* recusou a proposta de *{prop['proposer_name']}*...\n\n"
            "_A rosa cai no chão. A multidão suspira. "
            "A sanfona toca uma toada triste enquanto o noivo rejeitado some entre as barracas._",
            parse_mode="Markdown",
        )

    # ── Gift prompt (from inventory buttons)
    elif data.startswith("gift_prompt:"):
        parts = data.split(":", 2)
        owner_id = int(parts[1])
        item = parts[2]
        if clicker_id != owner_id:
            await query.answer("Esse inventário não é seu!", show_alert=True)
            return
        emoji = STORE_ITEMS.get(item, {}).get("emoji", "🎀")
        await query.answer()
        await query.message.reply_text(
            f"🎁 Para presentear sua {emoji} *{item.capitalize()}*, envie:\n\n"
            f"`/presentear @usuario {item}`\n\n"
            "_Substitua @usuario pelo @ da pessoa desejada!_",
            parse_mode="Markdown",
        )

    # ── Menu button callbacks
    elif data.startswith("cmd_"):
        await menu_callback(update, context)


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    _register_user(update)
    data = query.data

    if data == "cmd_rodagigante":
        await _ride_join(update, context, "roda")
    elif data == "cmd_montanha":
        await _ride_join(update, context, "montanha")
    elif data == "cmd_carrossel":
        await _ride_join(update, context, "carrossel")
    elif data == "cmd_pescaria":
        await _pescaria_action(update, context, from_callback=True)
    elif data == "cmd_tiro":
        # Simulate as if it came from a message command
        class _FakeUpdate:
            effective_user = query.from_user
            effective_chat = query.message.chat
            message = query.message
        await tiroaoalvo(_FakeUpdate(), context)  # type: ignore
    elif data == "cmd_argola":
        class _FakeUpdate2:
            effective_user = query.from_user
            effective_chat = query.message.chat
            message = query.message
        await argola(_FakeUpdate2(), context)  # type: ignore
    elif data == "cmd_baloes":
        class _FakeUpdateB:
            effective_user = query.from_user
            effective_chat = query.message.chat
            message = query.message
        await baloes(_FakeUpdateB(), context)  # type: ignore
    elif data == "cmd_roleta_info":
        await query.message.reply_text(
            "🎰 *Roleta Junina*\n\n"
            "Aposte seus tickets: `/roleta [valor]`\n"
            "_Ex: /roleta 10_\n\n"
            "Vermelho ou preto — chance quase igual. A casa leva a vantagem! 😈",
            parse_mode="Markdown",
        )
    elif data == "cmd_apelido":
        class _FakeUpdate3:
            effective_user = query.from_user
            effective_chat = query.message.chat
            message = query.message
        await apelido(_FakeUpdate3(), context)  # type: ignore
    elif data == "cmd_cadeia":
        await query.message.reply_text(
            "⛓️ *Cadeia Junina*\n\n"
            "Para prender alguém: `/cadeia @usuario` _(custa 5 tickets)_\n"
            "Para se entregar voluntariamente: `/cadeia`\n"
            "Para pagar sua fiança: `/soltarme` _(15 tickets)_\n"
            "Para soltar alguém: `/soltar @usuario` _(25 tickets)_",
            parse_mode="Markdown",
        )
    elif data == "cmd_roubar_info":
        await query.message.reply_text(
            "🥷 *Sistema de Roubo*\n\n"
            "Uso: `/roubar @usuario`\n"
            "_A vítima precisa estar presa na cadeia._\n"
            "_55% de chance de sucesso — se falhar, você vai preso!_ 😬\n"
            f"_Cooldown: {ROUBO_COOLDOWN}s entre tentativas._",
            parse_mode="Markdown",
        )
    elif data == "cmd_beijo_info":
        await query.message.reply_text(
            "💋 *Barraca do Beijo*\n\n"
            "Use `/beijar @usuario` para pedir um beijo.\n"
            "_Se a pessoa recusar, você vai preso!_ 😅",
            parse_mode="Markdown",
        )
    elif data == "cmd_correio_info":
        await query.message.reply_text(
            "💌 *Correio Elegante*\n\n"
            "Use `/correio @usuario sua mensagem`\n"
            "_A cartinha chega no privado da pessoa!_",
            parse_mode="Markdown",
        )
    elif data == "cmd_casar_info":
        await query.message.reply_text(
            "💒 *Casamento Junino*\n\n"
            "Use `/casar @usuario` para fazer uma proposta.\n"
            "Use `/divorcio` para dissolver o casamento.\n"
            "Veja o status em `/perfil`.",
            parse_mode="Markdown",
        )
    elif data == "cmd_tickets":
        uid = query.from_user.id
        name = query.from_user.first_name
        total = get_tickets(uid)
        await query.message.reply_text(
            f"🎟️ *{name}*, você tem *{total} ticket(s)*.\n_Ganhe mais nas atrações!_",
            parse_mode="Markdown",
        )
    elif data == "cmd_ranking":
        await _show_ranking(query.message)
    elif data == "cmd_loja":
        await _show_loja(query.message)
    elif data == "cmd_presentes":
        uid = query.from_user.id
        name = query.from_user.first_name
        await _show_inventory(query.message, uid, name)
    elif data == "cmd_perfil":
        uid = query.from_user.id
        name = query.from_user.first_name
        await _show_perfil(query.message, uid, name)
    elif data == "cmd_presentear_info":
        await query.message.reply_text(
            "🎁 *Sistema de Presentes*\n\n"
            "🛒 *Comprar e presentear direto da loja:*\n"
            "`/dar @usuario item`\n"
            "_Ex: /dar @Maria pipoca_\n\n"
            "🎒 *Dar algo do seu inventário:*\n"
            "`/presentear @usuario item`\n"
            "_Ex: /presentear @João quentão_\n\n"
            "_Use /presentes para ver o que você tem!_",
            parse_mode="Markdown",
        )


# ══════════════════════════════════════════════
# HEALTH CHECK (keep-alive)
# ══════════════════════════════════════════════

class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK - Festa Junina Bot ativo!")

    def log_message(self, format, *args):
        pass


def _start_health_server() -> None:
    port = int(os.environ.get("PORT", 8080))
    try:
        server = HTTPServer(("0.0.0.0", port), _HealthHandler)
        logger.info(f"Health-check na porta {port}")
        server.serve_forever()
    except OSError:
        logger.warning(f"Porta {port} em uso — health-check desativado (normal em dev).")


# ══════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════

def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN não configurado.")

    load_data()   # ← restore player state before anything else

    threading.Thread(target=_start_health_server, daemon=True).start()

    app = Application.builder().token(token).build()

    # Rides
    app.add_handler(CommandHandler("rodagigante",  rodagigante))
    app.add_handler(CommandHandler("montanha",     montanha))
    app.add_handler(CommandHandler("carrossel",    carrossel))

    # Mini-games
    app.add_handler(CommandHandler("pescaria",     pescaria))
    app.add_handler(CommandHandler("tiroaoalvo",   tiroaoalvo))
    app.add_handler(CommandHandler("argola",       argola))
    app.add_handler(CommandHandler("baloes",       baloes))
    app.add_handler(CommandHandler("roleta",       roleta))
    app.add_handler(CommandHandler("apelido",      apelido))

    # Cadeia & Roubo
    app.add_handler(CommandHandler("cadeia",       cadeia))
    app.add_handler(CommandHandler("soltarme",     soltarme))
    app.add_handler(CommandHandler("soltar",       soltar))
    app.add_handler(CommandHandler("roubar",       roubar))

    # Social
    app.add_handler(CommandHandler("correio",      correio))
    app.add_handler(CommandHandler("beijar",       beijar))
    app.add_handler(CommandHandler("casar",        casar))
    app.add_handler(CommandHandler("divorcio",     divorcio))

    # Economy
    app.add_handler(CommandHandler("tickets",      ver_tickets))
    app.add_handler(CommandHandler("ranking",      ranking))
    app.add_handler(CommandHandler("loja",         loja))
    app.add_handler(CommandHandler("comprar",      comprar))
    app.add_handler(CommandHandler("presentes",    presentes))
    app.add_handler(CommandHandler("presentear",   presentear))
    app.add_handler(CommandHandler("dar",          dar))

    # Profile & start
    app.add_handler(CommandHandler("perfil",       perfil))
    app.add_handler(CommandHandler("start",        start))

    # Callback buttons
    app.add_handler(CallbackQueryHandler(callback_handler))

    # Register command menu in Telegram's "/" bar
    async def _set_commands(app_instance):
        await app_instance.bot.set_my_commands([
            ("start",       "🎪 Menu principal da festa"),
            ("rodagigante",  "🎡 Entrar na fila da Roda Gigante"),
            ("montanha",     "🎢 Entrar na fila da Montanha-Russa"),
            ("carrossel",    "🎠 Entrar na fila do Carrossel"),
            ("pescaria",     "🎣 Pescar na barraca (cooldown 30s)"),
            ("tiroaoalvo",   "🎯 Tiro ao Alvo (cooldown 40s)"),
            ("argola",       "💍 Jogo da Argola (cooldown 45s)"),
            ("baloes",       "🎈 Jogo dos Balões — 5 dardos (cooldown 35s)"),
            ("roleta",       "🎰 Roleta — /roleta [valor]"),
            ("apelido",      "🏷️ Gerar apelido junino aleatório"),
            ("cadeia",       "⛓️ Prender alguém ou se entregar"),
            ("soltarme",     "🔓 Pagar fiança e se libertar"),
            ("soltar",       "🔓 Pagar fiança de outra pessoa"),
            ("roubar",       "🥷 Roubar tickets de quem está preso"),
            ("beijar",       "💋 Pedir beijo na barraca"),
            ("correio",      "💌 Enviar cartinha no privado"),
            ("casar",        "💒 Proposta de casamento junino"),
            ("divorcio",     "💔 Dissolver o casamento"),
            ("tickets",      "🎟️ Ver seu saldo de tickets"),
            ("ranking",      "🏆 Top 10 jogadores"),
            ("loja",         "🛒 Ver itens da loja junina"),
            ("comprar",      "🛍️ Comprar item — /comprar [item]"),
            ("dar",          "🎁 Comprar e presentear — /dar @usuario [item]"),
            ("presentear",   "🎁 Dar item do inventário — /presentear @usuario [item]"),
            ("presentes",    "🎒 Ver seu inventário"),
            ("perfil",       "👤 Ver seu perfil completo"),
        ])
        logger.info("✅ Comandos registrados no menu do Telegram.")

    app.post_init = _set_commands

    # Auto-save every 60 seconds
    async def _auto_save(ctx):
        save_data()
    app.job_queue.run_repeating(_auto_save, interval=60, first=60)

    logger.info("🎡 Festa Junina Bot Premium iniciado!")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
