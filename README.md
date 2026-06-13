# 🏁 Warcaby Monorepo

> **Nowoczesna architektura monorepo dla gry w warcaby w języku Python.**

Ten projekt implementuje system modularnej gry w warcaby, podzielony na niezależne biblioteki współdzielone oraz gotowe do uruchomienia aplikacje klienckie i serwerowe.

---

## 🏗️ Architektura Monorepo

Projekt jest ustrukturyzowany jako monorepo, dzieląc odpowiedzialności na dwa główne katalogi:
- `libs/` – Pakiety biblioteczne wielokrotnego użytku, dystrybuowane niezależnie.
- `apps/` – Uruchamialne aplikacje końcowe korzystające ze współdzielonych bibliotek.

### Diagram Zależności i Komponentów

```mermaid
graph TD
    %% Aplikacje
    subgraph Aplikacje [apps/]
        GUI[client_gui<br/>GUI oparty o Pygame]
        SRV[server<br/>Serwer FastAPI & WebSockets]
    end

    %% Biblioteki
    subgraph Biblioteki [libs/]
        AI[checkers-ai<br/>Sztuczna Inteligencja]
        ENG[checkers-engine<br/>Silnik Gry]
    end

    %% Zależności
    GUI -->|WebSockets| SRV
    SRV --> ENG
    SRV --> AI
    AI -.->|Opcjonalnie| ENG
    GUI --> ENG
```

---

## 📂 Struktura Katalogów

```text
warcaby-monorepo/
├── .gitignore
├── README.md
├── DOCUMENTATION.md
├── apps/                        # Aplikacje końcowe
│   ├── client_gui/              # Klient graficzny Pygame
│   │   ├── requirements.txt     # Zależności: pygame-ce, websockets
│   │   └── src/
│   │       └── main.py          # Kod źródłowy GUI
│   └── server/                  # Serwer rozgrywki wieloosobowej
│       ├── requirements.txt     # Zależności: fastapi, uvicorn, websockets
│       └── src/
│           ├── server.py        # Serwer FastAPI
│           └── test_client.py   # Testowy klient konsolowy ASCII
└── libs/                        # Biblioteki współdzielone (moduły lokalne)
    ├── ai/                      # Pakiet sztucznej inteligencji
    │   ├── src/
    │   │   └── ai_player.py     # Logika sztucznej inteligencji
    │   └── tests/
    │       └── test_ai.py       # Testy jednostkowe AI
    └── engine/                  # Pakiet zasad gry (silnik)
        ├── src/
        │   └── checkers_engine.py # Logika zasad gry
        └── tests/
            └── test_engine.py   # Testy jednostkowe silnika
```

---

## ⚙️ Specyfikacja Modułów

### 1. `checkers-engine` (`libs/engine`)
- **Rola**: Odpowiada za czystą logikę gry bez zewnętrznych zależności.
- **Wersja**: `1.0.0`

### 2. `checkers-ai` (`libs/ai`)
- **Rola**: Moduł decyzyjny (AI) optymalizujący ruchy gracza komputerowego.
- **Wersja**: `1.0.0`

### 3. `server` (`apps/server`)
- **Rola**: Asynchroniczny serwer sieciowy do parowania graczy i wymiany ruchów w czasie rzeczywistym.
- **Główne pakiety**: FastAPI, Uvicorn, WebSockets.

### 4. `client_gui` (`apps/client_gui`)
- **Rola**: Klient okienkowy renderujący planszę gry w czasie rzeczywistym.
- **Główne pakiety**: Pygame Community Edition, WebSockets.

---

## 🚀 Instrukcja Instalacji i Uruchomienia

Aby rozpocząć pracę z projektem i uruchomić go lokalnie, postępuj zgodnie z poniższymi krokami:

### 1. Tworzenie środowiska wirtualnego
```bash
python -m venv .venv
# System Windows:
.\.venv\Scripts\Activate.ps1
# System Linux/macOS:
source .venv/bin/activate
```

### 2. Instalacja zależności aplikacji i testów
Zainstaluj pakiety zewnętrzne wymagane przez serwer, klienta graficznego oraz pytest:
```bash
pip install -r apps/server/requirements.txt
pip install -r apps/client_gui/requirements.txt
pip install pytest
```

*Uwaga: Biblioteki współdzielone (`checkers_engine` oraz `ai_player`) nie wymagają instalacji pakietowej za pomocą pip. Aplikacje automatycznie wstrzykują ścieżki do folderów za pomocą `sys.path`, co pozwala na natychmiastowe uruchomienie projektu.*
