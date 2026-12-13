# Networks Chat App — CSEN 503 Real-Time Messaging System
 
This project is a small-scale simulation of how a client-server texting app works: multiple users connect to one server and send messages through it, using two different protocols, **WebSocket** and **SSE** (Server-Sent Events + HTTP POST).
 
One laptop runs the server; every phone on the same Wi-Fi/hotspot opens the chat as a web page by scanning a QR code.
 
## Features
 
- Two application-layer protocols, switchable on the phone: **WebSocket** (Protocol A) and **SSE + HTTP POST** (Protocol B)
- Registration and login with hashed passwords; full message history saved in SQLite (survives a server restart, appears on a second device)
- One-to-one chats and **group chats**
- No message loss or duplication: server-assigned sequence numbers, ACKs, catch-up after reconnecting from offline
- Online dots, typing indicator, ✓ / ✓✓ ticks
- Live **stats page** (connections per protocol, messages/s, bytes/s) with the join QR code
 
## Requirements
 
- Python 3.12+ (tested on 3.14)
- A laptop and phones on the **same** Wi-Fi network or hotspot
 
## Install
 
```bash
git clone https://github.com/HabibaWaleed/Networks-Chat-App.git
cd Networks-Chat-App
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
 
## Run
 
From the project folder:
 
```bash
python -m server.main
```
 
- A **QR code** prints in the terminal and the **stats page** opens in the laptop's browser (`http://localhost:8000/stats`).
- On each phone, **scan the QR code** (or type the address shown under it, e.g. `http://192.168.1.23:8000/`).
- Register, log in, pick a chat. Switch protocol with the **Protocol** menu in the chat screen.
 
> If phones cannot open the page: check they are on the same network as the laptop, and that the hotspot does not isolate devices from each other ("client isolation").
 
## Performance benchmarks
 
With the server running, in a second terminal:
 
```bash
python bench/bench.py
```
 
Measures latency, WebSocket vs SSE, 2–100 clients, and group fan-out; writes `bench/results.md` and `bench/results.csv`.
 
## Project structure
 
```
server/
  main.py          starts the server, combines all routes (M1)
  core.py          routing: delivery, ACKs, duplicates, catch-up, presence — same for both protocols (M1)
  ws_adapter.py    Protocol A: WebSocket (M1)
  sse_adapter.py   Protocol B: SSE stream + HTTP POST + heartbeat (M4)
  db.py            SQLite: users, messages, groups, history (M2)
  auth.py          HTTP API: register, login, users, groups (M2)
  stats.py         live metrics + stats page (M4)
  stats.html       the stats page (M4)
client/            the phone web page: index.html, app.js, style.css (M3)
bench/             performance measurements (M4)
docs/              the report (report.pdf)
qr.py              finds the laptop's address and makes the join QR code (M4)
requirements.txt   Python libraries
```
 
## Report
 
The design report (protocols, features, performance) is in [`docs/report.pdf`](docs/report.pdf).
 
## Team
 
| Member | Part |
|---|---|
|M1- Abubakr Khaled | Chat server core, Protocol A (WebSocket) |
|M2- Shahd Mohamed| Database, registration/login, history, groups |
|M3- Abdullah Walid| Phone web page (frontend) |
|M4- Habiba Waleed| Protocol B (SSE), stats, QR code, benchmarks, report |
 
