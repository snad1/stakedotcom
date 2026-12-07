# Stake AutoBot v1.16.0 + Telegram Bot v1.13.1

High-speed multi-game auto-betting engine for Stake.com (Limbo + Dice) with a live terminal dashboard **and a Telegram bot**. Includes Cloudflare bypass for server via FlareSolverr + curl_cffi Chrome TLS fingerprinting.

---

## Features

| Feature | Details |
|---|---|
| **Pure ANSI TUI** | Direct ANSI rendering (no Rich flicker), fits any terminal, refreshes 2x/sec |
| **Multi-game support** | Limbo + Dice via pluggable game registry — add new games in ~20 lines |
| **7 betting strategies** | Flat, Martingale, Anti-Martingale, D'Alembert, Paroli, Delay Martingale, Rule-Based |
| **Rule-based engine** | Build custom IF/THEN rules with interactive wizard — sequence, profit, and bet conditions |
| **Editable multipliers** | Customize loss/win multipliers per strategy (no more hardcoded 2x) |
| **Rule editor** | Edit any part of existing rules, delete, add, clear, or rebuild from scratch |
| **Named presets** | Save & load strategy configs by name with `--preset` |
| **Cloudflare bypass** | 6-pass chain: Direct, cached CF cookies, TLS profile rotation, FlareSolverr, Playwright, nodriver; re-run on a 403 mid-session |
| **CF cookie caching** | Persists solved cookies to `~/.stake_cf_cookies.json` with 30-min TTL |
| **Multi-domain fallback** | Tries stake.bet first (lighter CF), falls back to stake.com |
| **Balance API** | Fetches real balances via GraphQL `UserBalances` query |
| **Smart stop conditions** | Max profit, max loss, max bets, max wins, min balance floor |
| **Safety cap** | Never bets more than 20% of current balance in one go |
| **Session database** | SQLite log of every bet and session — survives restarts |
| **Auto data retention** | Old bet records auto-purged after 3 days; session stats preserved forever |
| **Config persistence** | Save/load config with `--resume`, smart wizard with defaults |
| **Monitor mode** | `--monitor` to attach a live TUI to a running daemon — pause/resume/stop remotely |
| **Daemon mode** | `--daemon` for background running, `--status` to check, `--stop` to halt |
| **Performance tracking** | BPS, BPM, peak/low speed ranges, peak/low balance, best win, worst loss, avg P/L |
| **Streak distribution** | Per-session bar charts showing win/loss streak frequency |
| **Uptime tracking** | Session history shows computed uptime for each session |
| **Test mode** | Set bet amount to `0` for free bets (no real money risked) |
| **Daily log rotation** | Logs at `~/.stake_logs/stake.log`, rotates at midnight, 30-day retention |
| **Interactive keyboard** | `P` pause, `R` resume, `H` history, `Q` quit — all from dashboard |

---

## Quick Start

### Mac / Local

```bash
# 1. Setup
cd stake
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt  # includes casino-shared from GitHub

# 2. Run (wizard guides you through config)
python3 stake.py

# 3. You'll need from your browser DevTools (F12 → Network tab → any stake.com request):
#    - x-access-token (from request headers)
#    - x-lockdown-token (from request headers; optional, Stake's site may not send it)

# 4. Resume with saved config
python3 stake.py --resume
```

### Remote Server

```bash
# 1. Upload files
scp stake.py requirements.txt install.sh user@your-server:~/
# shared/ library is auto-installed via pip from GitHub (requires SSH key)

# 2. Install (sets up venv, systemd, Docker, FlareSolverr)
ssh user@your-server
chmod +x install.sh && ./install.sh

# 3. Configure
stakectl setup

# 4. Start & monitor
stakectl start
stakectl monitor
```

---

## Cloudflare Bypass (server)

Stake.com uses Cloudflare which blocks datacenter IPs. The bot uses a 6-pass connection strategy:

1. **Direct**: try without any CF cookies (works on residential IPs)
2. **Cached cookies**: load solved CF cookies from `~/.stake_cf_cookies.json` (one file per proxy, 30-min TTL)
3. **TLS profiles**: rotate the curl_cffi fingerprint (chrome120, chrome116, chrome110, firefox, edge)
4. **FlareSolverr**: solve a fresh challenge via headless Chrome, extract cookies + user-agent, cache to disk
5. **Playwright** (patchright when installed): Turnstile and managed challenges
6. **nodriver**: patched Chrome over CDP (skipped when the lane's proxy needs a password)

Passes 2 to 6 run under a cross-lane lock, so lanes on one IP share one solve and the others reuse its cookies.

**During a session** a bet that gets a Cloudflare 403 runs the same check again and retries the bet at once; a lane tries this at most once every 5 minutes and otherwise backs off. A 403 from Kasada (`Blocked by Kasada: change the IP or proxy`) or from the Worker (`The Worker refused the proxy key (STAKE_PROXY_KEY)`) runs no solver, because none can fix it. A 429 waits what its `Retry-After` asks (at most 60 s).

**Refused login**: when Stake refuses the lane's token at start, the lane prints `Stake refused the login for <key>` and exits 78; the units list 78 in `RestartPreventExitStatus`, so systemd leaves the lane down until you rotate the key (`stakectl key rotate <key> --kind account`) and start it. `stakectl update` adds the line to installed units.

**Worker proxy** (`cloudflare-worker/proxy.js`): set the Worker secret `PROXY_KEY` and the same value as `STAKE_PROXY_KEY` on the bot's host. The Worker forwards only `/_api/graphql`, `/_api/casino/limbo/bet` and `/_api/casino/dice/roll`; anything else gets 404. Its tests run with `node --test cloudflare-worker/proxy.test.mjs`.

The solved cookies are paired with `curl_cffi` (Chrome TLS fingerprint) and the matching user-agent from FlareSolverr to avoid TLS fingerprint mismatches.

### FlareSolverr Setup

```bash
# Install Docker (if not already installed)
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
# Log out and back in for group change

# Start FlareSolverr
docker run -d --name flaresolverr \
  -p 8191:8191 \
  --restart unless-stopped \
  ghcr.io/flaresolverr/flaresolverr:latest

# Verify it's running
curl -s http://localhost:8191/v1 | head -c 100
```

The bot auto-detects FlareSolverr at `http://localhost:8191/v1` and uses it when direct connections fail. The `install.sh` script handles Docker + FlareSolverr setup automatically.

---

## Games

| Game | Endpoint | Parameters |
|---|---|---|
| **Limbo** | `POST /_api/casino/limbo/bet` | `multiplierTarget`, `amount`, `currency`, `identifier` |
| **Dice** | `POST /_api/casino/dice/roll` | `target`, `condition` (above/below), `amount`, `currency`, `identifier` |

### Dice target math

- **Above**: `target = 100 - 99/multiplier` (e.g. 2x → 50.5)
- **Below**: `target = 99/multiplier` (e.g. 2x → 49.5)

### Adding new games

Games are registered via `_register_game(name, label, endpoint, response_key, build_payload, parse_result)`. Define a payload builder and result parser, then register — ~20 lines of code.

---

## Dashboard

Pure ANSI rendering — pinned rows + adaptive recent bets. Fits any terminal.

```text
─── Stake v1.2  Limbo  #3  00:12:34  ● LIVE ──────────────────────
 BAL  0.00845321 USDT  PnL +0.00012500  WAG 0.00832100  WR 51.2%
 Bets 2042  W 1046  L 996  Str W+4  Best W+11/L-8
 Bet 0.00010000  Hi 0.00640000  Martingale  2.0x  BPS 5.2  BPM 312
 Peak 0.00860000  Low 0.00800000  BestW +0.00009800  WorstL -0.00640000  Avg +0.00000006
 P/L ▃▅▇▆▄▅▇█▆▅▃▄▆▇
──────────────────────────────────────────────────────────────────
     #  Time      Amount          Result  W/L   P/L              Balance
  2042  14:22:01  0.00010000     2.31x    W   +0.00009800     0.00845321
  2041  14:22:00  0.00010000     1.02x    L   -0.00010000     0.00835521
──────────────────────────────────────────────────────────────────
 W WIN | Result: 2.31x | P/L: +0.00009800      [P]ause [R]esume [Q]uit [H]istory
```

### Web dashboard events

The bot can stream its bets, live state and lifecycle to Redis for the casino web dashboard, on the streams `stake:bets`, `stake:state` and `stake:lifecycle` (one entry per bet, a state snapshot every 2 s, and start, stop, pause, resume, reload, cycle, session open and close). Off by default:

```bash
stakectl config-set events_url=redis://publisher:<password>@<host>:6379/0   # or STAKE_EVENTS_URL
stakectl config-set events_enabled=on
python3 stake.py --events-check        # pings Redis with a 1 s timeout; never prints the password
```

Both keys apply on a running bot without a restart and are the same for every lane. The bet path only appends to an in-memory queue after the DB write; a slow or down Redis drops events and never slows betting. `--status` shows an Events row (sent, dropped, connected). Stake's bet reply carries no balance, so `balance_after` in each bet event is the bot's tracked balance. The payload is described by `casino-dashboard/contracts/schemas/stake-events-v1.json`.

---

## Strategies

| # | Name | How it works | Risk |
|---|---|---|---|
| 1 | **Flat Bet** | Same amount every time | Very Low |
| 2 | **Martingale** | Multiply on loss, reset on win (configurable multiplier) | High |
| 3 | **Anti-Martingale** | Multiply on win, reset on loss (configurable multiplier) | Medium |
| 4 | **D'Alembert** | +1 unit on loss, -1 on win | Low-Medium |
| 5 | **Paroli (3-step)** | Multiply on win up to 3x then reset (configurable multiplier) | Medium |
| 6 | **Delay Martingale** | Flat for N consecutive losses, then start multiplying | High |
| 7 | **Rule-Based** | Build custom IF/THEN conditions & actions (see below) | Variable |

> Strategies 2, 3, 5, 6 let you customize the loss/win multiplier in the wizard (e.g. 2.01x, 1.5x, 3x).
>
> The built-in 20% balance safety cap limits runaway bets, but always set a **Max Loss** stop condition.

---

## Rule-Based Strategy (Strategy 7)

Build custom rules interactively using the wizard. Each rule is an **IF condition → THEN action** pair.

### Conditions

| Type | Options | Description |
|---|---|---|
| **Sequence** | Every N / Every streak of N / Streak above N / Streak below N | Trigger on win/loss/bet counts or streaks |
| **Profit** | On profit / loss / balance | Compare with `>=`, `>`, `<=`, `<` against a value |
| **Bet** | On bet amount / number / win chance / payout | Compare with `>=`, `>`, `<=`, `<` against a value |

### Actions

| Action | Description |
|---|---|
| Reset bet amount | Reset to base bet |
| Increase amount by % | Multiply current bet (e.g. value=101 → ×2.01) |
| Decrease amount by % | Reduce current bet by percentage |
| Add to amount | Add a fixed value to bet |
| Deduct from amount | Subtract a fixed value from bet |
| Set amount | Set bet to an exact value |
| Switch over/under | Toggle bet direction (Dice only) |
| Stop betting | Stop the bot |
| Reset win chance | Reset to initial win chance |
| Set win chance | Set exact win chance (recalculates multiplier) |
| Increase/Decrease win chance by % | Adjust win chance relatively |
| Add/Deduct win chance | Add or subtract fixed amount to/from win chance |
| Reset payout | Reset to initial payout multiplier |
| Set payout | Set exact payout multiplier |
| Increase/Decrease payout by % | Adjust payout relatively |
| Add/Deduct payout | Add or subtract fixed amount to/from payout |
| Reset game | Full reset (bet + streak counters) |

### Example

A Martingale variant:
- Every 1 win → Reset bet amount
- Every 1 loss → Increase amount by 101%
- Every 500 wins → Stop betting

---

## Named Presets

```bash
# During wizard: last step asks to save as preset.

# List saved presets
python3 stake.py --list-presets

# Run with a saved preset (skips wizard)
python3 stake.py --preset my_strategy
```

Presets are stored in the config's `presets` block. A lane runs from one with `laneK.preset=NAME` (`default` = Base), and `preset.NAME.KEY=VALUE` edits it. An old `~/.stake_presets.json` is imported once and renamed `.imported`.

---

## Stop Conditions

Configure during setup wizard:

- **Max profit** — stop when session profit reaches X
- **Max loss** — stop when session loss exceeds X
- **Max bets** — stop after N bets
- **Max wins** — stop after N wins
- **Min balance** — stop if balance drops below X

---

## CLI Options

```bash
python3 stake.py                   # Interactive wizard + TUI dashboard
python3 stake.py --resume          # Skip wizard, reuse saved config
python3 stake.py --preset X        # Load preset X and start
python3 stake.py --daemon          # Run in background (no TUI, implies --resume)
python3 stake.py --monitor         # Attach live TUI to running daemon
python3 stake.py --status          # Check running session status (one-shot)
python3 stake.py --stop            # Stop a running daemon
python3 stake.py --setup-only      # Run wizard, save config, don't start
python3 stake.py --list-presets    # Show saved presets
python3 stake.py --stats           # Show all session history + totals + uptime
python3 stake.py --stats --since 2026-08-01 --until 2026-08-15  # Date-windowed stats
python3 stake.py --last-bets N     # Show last N bets across sessions
python3 stake.py --session-bets N  # Full stats + streak distribution for session N
python3 stake.py --version              # Print the version
python3 stake.py --analytics            # Aggregates: by game, strategy, lane, top 5 best / worst (--since / --until / --lane K)
python3 stake.py --config-show          # Print the saved config (secrets masked)
python3 stake.py --config-show --json   # The same as one JSON document; the login only by vault id and label
python3 stake.py --status --json        # This lane's state file, with block_reason and cf_expires_at
python3 stake.py --config-schema        # Every key --config-set accepts, as JSON
python3 stake.py --dry-run --json --config-set maxloss=5   # Validate and show the change, save nothing
python3 stake.py --config-set maxloss=5 delay=0  # Edit saved config; a running daemon reloads live keys (SIGHUP)
python3 stake.py --config-set piscope=run pi=0.0001 pt=0.001  # Run-wide profit increment (piscope=session keeps it per session)
python3 stake.py --benchmark 20         # Time N read-only probe requests (no bets)
python3 stake.py --benchmark 20 --lanes 4  # Also probe 1..M concurrent clients and recommend a lane count
python3 stake.py --diagnose             # Bottleneck analysis of the running daemon
python3 stake.py --cleanup [DAYS]       # Purge bet rows of sessions ended > DAYS ago (default purge_days)
python3 stake.py --config-set lanes=2 lane_split=budget  # Parallel lanes: count + money split (none / budget / bet / both)
python3 stake.py --daemon --lane 2      # Run lane 2 (--status / --monitor / --stop / --stats --lane K act on lane K)
python3 stake.py --lanes-status         # One row per lane + total bps
python3 stake.py --run-reset [--lane K]  # New run total for the run-wide profit increment
python3 stake.py --export ~/s12.csv --export-session-id 12  # Export a session (.json = JSON, else CSV; default latest)
python3 stake.py --backtest --simulate 10000 --seed 42  # Offline backtest: no API calls, no real balance
python3 stake.py --backtest --replay-session 12  # Replay a stored session's outcomes offline
python3 stake.py --proxy socks5://host:1080  # Proxy for this run (http / https / socks5)
python3 stake.py --api-base https://my-bot.example.workers.dev  # Send requests through a Cloudflare Worker proxy
python3 stake.py --verbose              # Debug logging (dev mode)
```

---

## stakectl (server Management)

After running `install.sh`, the `stakectl` command is available:

```bash
stakectl setup          # Run wizard to configure
stakectl start          # Start bot as background daemon
stakectl stop           # Stop the bot
stakectl restart        # Restart the bot
stakectl monitor        # Attach live TUI to running daemon
stakectl status         # Quick status snapshot
stakectl logs           # Stream live logs
stakectl logs-full      # Show last 200 log lines
stakectl interactive    # Start daemon + attach monitor
stakectl tmux           # Monitor in detachable tmux session
stakectl stats          # View all-time statistics (--since/--until DATE to filter)
stakectl session ID     # Full stats + streak distribution
stakectl presets        # List saved presets
stakectl update         # Update bot from current directory; each lane restarts on the new code at its session end
stakectl lanes [N] [--split none|budget|bet|both] [--max N]  # Show or set parallel lanes; only the difference starts or stops
stakectl lanes --json                                        # Every lane's state as one JSON document (Telegram reads it)
stakectl stats --json [--lane K] [--before ID]               # Recent sessions as JSON, older than #ID when given
stakectl lane add NAME [--from K] | remove K | rename K NAME  # Change one lane; the others keep betting
stakectl start|stop|restart K  # One lane alone (lane 1 is the stake service)
stakectl restart K --at-boundary  # Restart lane K when its session ends (--cancel-boundary drops it); lane remove K --after-session removes it then
stakectl restart --rolling        # Restart every running lane at its own session end; starting or restarting lane 1 also starts the enabled lanes that are not running
stakectl update --critical     # Update and restart every lane now (plain update rolls each lane at its session end)
stakectl key add friend-a      # A friend's login (access token, lockdown token, cookie) at hidden prompts, kept in the host vault
stakectl key list | rotate ID | delete ID   # Vault logins, proxies (--kind proxy) and the Telegram token (--kind telegram)
python3 stake.py --key-list --json   # The vault keys as one JSON document for the dashboard (no secrets)
stakectl config-set lane3.key_ref=friend-a lane3.currency=trx lane3.proxy=socks5://10.0.0.9:1080  # Lane 3 on a friend's account and IP; only lane 3 restarts
stakectl diagnose           # Bottleneck analysis of the running session
stakectl benchmark [N] [--lanes M]  # Time N probe requests
stakectl doctor [--fix] [--yes]  # Health check; --fix applies safe fixes
stakectl start-all          # Start CLI Bot + Telegram Bot
stakectl stop-all           # Stop  CLI Bot + Telegram Bot
stakectl status-all         # Show status of all three services
stakectl config-set KEY=VALUE ...  # Change saved keys; a running daemon reloads
stakectl analytics [--since DATE] [--until DATE] [--lane K]  # Aggregates: by game, strategy, lane, top 5
stakectl last-bets [N]      # Last N bets across all sessions (default 20)
stakectl export PATH [SID]  # Export a session (CSV, or JSON by .json extension)
stakectl backtest [args]    # Backtest / replay offline (no API calls, no Cloudflare, no real balance)
stakectl cleanup [DAYS]     # Purge bet rows of old sessions (default: purge_days)
stakectl reset [--yes]      # Archive the stats DB and start fresh (never deletes)
stakectl archives           # List archived stats DBs
stakectl run-reset [--yes]  # New run total for the run-wide profit increment
stakectl refresh            # Reinstall stakectl from the repo copy in this folder
stakectl version            # Bot and stakectl versions
```

---

## Keyboard Controls

| Key | Action |
|---|---|
| `P` | Pause betting |
| `R` | Resume betting |
| `H` | Show session history screen |
| `Q` | Stop bot and save session |
| `S` | Stop (in monitor mode) |
| `Ctrl+C` | Emergency stop (also saves) |
| `Ctrl+\` | Emergency stop (also saves) |

---

## Files & Data

| Path | Purpose |
|---|---|
| `stake.py` | Main bot (single file) |
| `~/.stake_autobot.db` | SQLite database (sessions + bets) |
| `~/.stake_autobot.json` | Saved config for `--resume` |
| `~/.stake_presets.json.imported` | Old presets file, kept after its presets moved into the config's `presets` block |
| `~/.stake_logs/stake.log` | Daily rotating log (30 days) |
| `~/.stake_autobot_live.json` | Live state for `--status` / `--monitor` |
| `~/.stake_autobot.pid` | PID file for `--stop` |
| `~/.stake_cf_cookies.json` | Cached Cloudflare cookies (30-min TTL) |

```bash
# Query session history
sqlite3 ~/.stake_autobot.db "SELECT * FROM sessions ORDER BY id DESC LIMIT 5;"

# Bet stats
sqlite3 ~/.stake_autobot.db "SELECT state, COUNT(*), SUM(profit) FROM bets GROUP BY state;"
```

---

## API

| Endpoint | Purpose |
|---|---|
| `POST /_api/casino/limbo/bet` | Place Limbo bet |
| `POST /_api/casino/dice/roll` | Place Dice bet |
| `POST /_api/graphql` | Fetch user balances (GraphQL `UserBalances` query) |

Base URLs: `https://stake.bet/_api/casino` (primary), `https://stake.com/_api/casino` (fallback)

Auth headers: `x-access-token`, and `x-lockdown-token` only when the login has one (from browser DevTools)

---

## Telegram Bot

The Telegram bot (`stake/tg/`) provides the same engine via Telegram commands. Multi-tenant: each user gets their own config, database, and session.

### Setup (Server via stakectl)

```bash
# 1. Create a bot via @BotFather on Telegram, get the token

# 2. Configure and start
stakectl tg setup       # Enter your bot token
stakectl tg start       # Start as systemd service
stakectl tg status      # Check it's running
stakectl tg logs        # Stream logs
```

### Setup (Local / Mac)

```bash
# 1. Set environment variable
export STAKE_TG_TOKEN='your_telegram_bot_token'

# 2. Run from the stake/ directory
cd stake && PYTHONPATH=. python3 -m tg.bot
```

### Commands

| Command | Description |
|---|---|
| `/settoken <access> <lockdown> [cookie]` | Set Stake auth tokens (message auto-deleted) |
| `/balance` | Check all balances |
| `/config` | View current configuration |
| `/set <param> <value>` | Set a parameter (see `/help` for full list) |
| `/set game limbo\|dice` | Switch game |
| `/set multiplier 2.0` | Set target multiplier |
| `/strategies` | List all strategies |
| `/bet` | Start betting session (up to 5 concurrent) |
| `/stop [slot\|all]` | Stop session — `/stop 2` or `/stop all` |
| `/pause [slot\|all]` / `/resume [slot\|all]` | Pause/resume betting |
| `/status [slot]` | Live status — summary when multiple sessions |
| `/monitor [slot] [interval]` | Auto-updating status (3-60s) |
| `/stats` | Session history (last 10) |
| `/session <id>` | Full session report with config snapshot + streaks |
| `/lastbets [n]` | Recent bets |
| `/rules` / `/addrule` / `/delrule` / `/editrule` / `/clearrules` | Manage rules |
| `/presets` / `/savepreset` / `/loadpreset` | Manage presets |
| `/cleanup [days]` | Purge old bet records (default 3 days), keep session stats |
| `/delsession <id>` | Delete a specific session and its bets |
| `/start` | Welcome and quick start guide |
| `/update` | Pull the latest code and restart the bot (owner only) |
| `/runreset` | Start a new run total for `piscope run` (asks to confirm; stop sessions first) |
| `/tweak <param> <value>` | Change a setting of a running session (e.g. `/tweak delay 0.1`) |
| `/diagnose` | Bottleneck analysis of a running session |
| `/analytics [since] [until]` | Lifetime or date-windowed analytics (e.g. `/analytics 2026-08-14`) |
| `/web` | Dashboard sign-in link (one use, 5 minutes); needs `STAKE_DASHBOARD_URL` and `STAKE_TG_DASHBOARD_SECRET` |
| `/benchmark` | Test API response speed |

### Architecture

```
stake/
  core/
    strategy.py    — Shared strategies, rule engine, rule parser
    database.py    — Shared DB schema (sessions + bets tables)
    engine.py      — Pure strategy computation (no state)
  tg/
    __init__.py    — Version
    config.py      — Env vars, constants, CONFIG_KEYS
    database.py    — Per-user file paths, config/preset persistence
    engine.py      — BettingEngine (per-user, own thread, batched DB)
    formatter.py   — Telegram message formatting
    handlers.py    — All command handlers and callback queries
    bot.py         — Application entry point
```

### Key Design Decisions

- **Cross-thread SQLite safety**: Session creation uses a temporary DB connection (main thread), betting loop uses a lazy persistent connection (betting thread)
- **Batched DB writes**: Bets queued in memory, flushed every 50 via `executemany()` — session stats saved on each flush
- **Periodic save without ended_at**: `_db_save_session(final=False)` updates stats without marking session as ended
- **Cloudflare bypass chain**: curl_cffi (Chrome TLS), cached CF cookies, TLS rotation, FlareSolverr, Playwright, nodriver
- **None-safety**: All config reads use `or` pattern to handle `None` values from presets
- **Full timestamps**: ISO format with microsecond precision everywhere

### Data Files

| Path | Purpose |
|---|---|
| `~/.stakebot_tg/<user_id>/stake.db` | Per-user SQLite database |
| `~/.stakebot_tg/<user_id>/config.json` | Per-user config |
| `~/.stakebot_tg/<user_id>/presets.json` | Per-user presets |
| `~/.stakebot_tg/<user_id>/cf_cookies.json` | Per-user CF cookie cache |

---

## Disclaimer

This software is provided as-is for educational purposes. Gambling involves real financial risk. Never bet more than you can afford to lose. Use the stop conditions. Be responsible.
