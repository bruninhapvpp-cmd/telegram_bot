# Festa Junina RPG Bot — Edição Premium

Um bot Telegram RPG imersivo, festivo e social para Festa Junina / São João. Construído com python-telegram-bot v21 e armazenamento em memória.

## Run & Operate

- Workflow **"Festa Junina Bot"** roda o bot automaticamente
- Entry point: `bot/bot.py`
- Env obrigatória: `TELEGRAM_BOT_TOKEN`

## Stack

- Python 3.11
- python-telegram-bot v21.6 (com job-queue / APScheduler)
- InlineKeyboardMarkup para menus e interações
- Dicionários em memória (sem banco de dados)

## Where things live

- `bot/bot.py` — arquivo único com toda a lógica
- `bot/requirements.txt` — dependências Python

## Architecture decisions

- Single-file design: leve e fácil de hospedar no Replit Free / Railway Free
- In-memory storage: tickets, inventário e casamentos resetam no restart (intencional para bot de festa)
- CallbackQueryHandler para botões inline (beijo, casamento, fiança)
- JobQueue (APScheduler) para timers de atrações
- Health-check HTTP server em thread separada para keep-alive 24h

## Comandos disponíveis

### Atrações
- `/rodagigante` — Roda Gigante (fila 2–5, 3 fases, +5 tickets)
- `/montanha` — Montanha-Russa (fila 2–5, 3 fases, +8 tickets)
- `/carrossel` — Carrossel (fila 2–5, 3 fases, +4 tickets)
- `/pescaria` — Pescaria com recompensas aleatórias (cooldown 30s)

### Mini-jogos
- `/tiroaoalvo` — Tiro ao Alvo (3 níveis de acerto, cooldown 40s)
- `/argola` — Jogo da Argola (3 arremessos, cooldown 45s)
- `/roleta [valor]` — Roleta Junina (aposte tickets, 47% de ganho)
- `/apelido` — Gerador de apelido junino aleatório

### Cadeia & Crime
- `/cadeia @usuario` — Prende alguém por 3 minutos (custa 5 tickets)
- `/cadeia` — Se entrega voluntariamente por roleplay
- `/soltarme` — Paga fiança de 15 tickets para se libertar
- `/soltar @usuario` — Paga 25 tickets para libertar outro jogador
- `/roubar @usuario` — Rouba tickets de quem está preso (55% sucesso, cooldown 60s)

### Social
- `/correio @usuario mensagem` — Envia cartinha elegante no privado
- `/beijar @usuario` — Pede beijo na barraca; recusa = preso!
- `/casar @usuario` — Proposta de casamento com botões
- `/divorcio` — Dissolve o casamento

### Economia
- `/tickets` — Saldo de tickets
- `/ranking` — Top 10 jogadores por tickets
- `/loja` — 14 itens típicos juninos
- `/comprar item` — Compra com tickets
- `/presentes` — Inventário
- `/presentear @usuario item` — Presenteia outro jogador

### Perfil
- `/perfil` — Tickets, ranking, inventário, estado civil, status de prisão
- `/start` — Menu principal com botões inline

## Loja (14 itens)
pipoca, milho assado, maçã do amor, paçoca, pé-de-moleque, canjica, bolo de milho, quentão, curau, churros, cocada, brigadeiro caipira, pelúcia, rosa

## User preferences

_Populate as you build — explicit user instructions worth remembering across sessions._

## Gotchas

- State reseta no restart (in-memory)
- Roda Gigante / Montanha / Carrossel usam job_queue
- Correio tenta DM primeiro; se o usuário não iniciou o bot, cai para group post
- Para prender @usuario, a pessoa precisa ter interagido com o bot antes (user_registry)
- python-telegram-bot v21 usa asyncio; não misturar com chamadas bloqueantes

## Pointers

- See the `pnpm-workspace` skill for workspace structure
