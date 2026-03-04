# DOctl Telegram Bot

Bot Telegram untuk manajemen Droplet DigitalOcean lewat `doctl`:
- pilih API key existing atau input API key baru saat `/start`
- list droplet
- reboot / power off / delete droplet
- create droplet interaktif (nama -> region -> size -> image/OS)
- cek billing/saldo akun

## Fitur Keamanan

- Bot hanya menerima request dari chat ID: `1534371609`
- API key disimpan lokal di `data/apikeys.json` (plaintext)

> Rekomendasi: jalankan di environment private + batasi akses server.

## Stack

- Python `3.12`
- `python-telegram-bot==22.0`
- `doctl` CLI

## Struktur File

- `bot.py` -> logic bot utama
- `requirements.txt` -> dependency Python
- `Procfile` -> process type untuk Heroku
- `start.sh` -> startup script (auto download `doctl` jika belum ada)
- `runtime.txt` -> versi Python (Heroku)

## Setup Lokal (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:TELEGRAM_BOT_TOKEN="ISI_TOKEN_BOT_ANDA"
python bot.py
```

## Setup Lokal (Linux/macOS)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="ISI_TOKEN_BOT_ANDA"
python bot.py
```

## Alur Pemakaian Bot

1. Kirim `/start`
2. Pilih API key existing atau input API key baru
3. Pilih menu:
   - `List Droplet`
   - `Billing`
   - `Reboot / Power Off / Delete`
   - `Create Droplet`
4. Untuk create droplet:
   - kirim nama droplet
   - pilih region
   - pilih size
   - pilih image/OS

## Environment Variables

Wajib:
- `TELEGRAM_BOT_TOKEN` -> token bot dari BotFather

Opsional:
- `DOCTL_VERSION` -> versi doctl saat auto install via `start.sh` (default `1.146.0`)

## Deploy: Heroku

Repo ini sudah siap untuk Heroku (worker mode).

1. Login & buat app
```bash
heroku login
heroku create <nama-app>
```

2. Set config var
```bash
heroku config:set TELEGRAM_BOT_TOKEN="ISI_TOKEN_BOT_ANDA" -a <nama-app>
```

3. Deploy
```bash
git push heroku main
```

4. Scale worker
```bash
heroku ps:scale worker=1 -a <nama-app>
```

5. Cek log
```bash
heroku logs --tail -a <nama-app>
```

## Deploy: Railway

1. Push project ke GitHub
2. Di Railway: `New Project` -> `Deploy from GitHub Repo`
3. Add Variable:
   - `TELEGRAM_BOT_TOKEN`
   - opsional `DOCTL_VERSION`
4. Set Start Command:
```bash
bash start.sh
```
5. Deploy, lalu cek logs Railway

Catatan:
- Bot ini polling, jadi tidak butuh expose HTTP port.
- Pastikan service tetap running (bukan one-off job).

## Deploy: Replit

1. Import repo ke Replit
2. Buat Secret:
   - key: `TELEGRAM_BOT_TOKEN`
   - value: token bot
3. Set Run command:
```bash
bash start.sh
```
4. Klik Run

Tips:
- Gunakan Replit Deployments atau Always On agar bot tetap aktif.
- Jika repl sleep, polling bot ikut berhenti.

## Deploy: VPS (Ubuntu)

1. Install dependency sistem
```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl tar
```

2. Clone project
```bash
git clone <repo-url> doctl-bot
cd doctl-bot
```

3. Setup Python env
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

4. Jalankan bot manual (tes awal)
```bash
export TELEGRAM_BOT_TOKEN="ISI_TOKEN_BOT_ANDA"
bash start.sh
```

5. (Recommended) Jalankan sebagai systemd service

Buat file `/etc/systemd/system/doctl-telegram-bot.service`:

```ini
[Unit]
Description=DOctl Telegram Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/doctl-bot
Environment=TELEGRAM_BOT_TOKEN=ISI_TOKEN_BOT_ANDA
ExecStart=/bin/bash /home/ubuntu/doctl-bot/start.sh
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Aktifkan service:

```bash
sudo systemctl daemon-reload
sudo systemctl enable doctl-telegram-bot
sudo systemctl start doctl-telegram-bot
sudo systemctl status doctl-telegram-bot
```

Lihat log:

```bash
journalctl -u doctl-telegram-bot -f
```

## Troubleshooting

- `Command doctl tidak ditemukan`
  - jalankan bot via `bash start.sh` (bukan langsung `python bot.py`) pada platform Linux
- `Unauthorized chat.`
  - hanya chat ID `1534371609` yang diizinkan
- `Gagal ambil billing`
  - cek API token DigitalOcean masih valid dan punya permission

## Catatan Penting

- File `data/apikeys.json` menyimpan token dalam plaintext.
- Jangan commit file `data/apikeys.json` ke repository publik.
"# debot" 
