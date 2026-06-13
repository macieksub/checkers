# -*- coding: utf-8 -*-
"""
Checkers Monorepo - server
"""

import os
import sys
import random
import string
from typing import Dict, Optional, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

# Dynamiczne wstrzyknięcie ścieżki biblioteki checkers-engine z poziomu monorepo
engine_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../../libs/engine/src'))
sys.path.insert(0, engine_path)

try:
    from checkers_engine import GameEngine, PieceColor
except ImportError as e:
    raise ImportError(
        f"Nie można zaimportować checkers_engine z lokalizacji: {engine_path}. "
        "Upewnij się, że katalog libs/engine/src istnieje."
    ) from e


app = FastAPI(
    title="Checkers Monorepo Server",
    description="Wieloosobowy serwer gry w warcaby klasyczne online.",
    version="1.0.0"
)


class GameSession:
    def __init__(self, room_id: str) -> None:
        # Tworzę nową sesję z kodem pokoju i odpalam dla niej silnik gry
        self.room_id: str = room_id
        self.engine: GameEngine = GameEngine()
        self.white_ws: Optional[WebSocket] = None
        self.black_ws: Optional[WebSocket] = None

    async def broadcast(self, message: dict) -> None:
        # Ślę wiadomość do obu graczy (białego i czarnego), o ile są podłączeni
        for ws in [self.white_ws, self.black_ws]:
            if ws:
                try:
                    await ws.send_json(message)
                except Exception:
                    pass

    async def broadcast_state(self) -> None:
        # Pobieram stan planszy z silnika i rozsyłam go na sieć do wszystkich w pokoju
        state = self.engine.get_board_state()
        state["type"] = "state_update"
        await self.broadcast(state)


# Słownik przechowujący aktywne sesje w pamięci serwera
active_sessions: Dict[str, GameSession] = {}


@app.get("/", response_class=HTMLResponse)
async def get_status_page():
    # Zwracam prostą, ładną stronę statusową w przeglądarce pod localhost:8000
    active_rooms_list = "".join(
        f"<li>Pokój <strong>{rid}</strong> — Gracze: "
        f"{'Białe' if session.white_ws else 'Brak'} | "
        f"{'Czarne' if session.black_ws else 'Brak'}</li>"
        for rid, session in active_sessions.items()
    ) or "<li>Brak aktywnych pokoi</li>"

    html_content = f"""
    <!DOCTYPE html>
    <html lang="pl">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Checkers Monorepo - Status Serwera</title>
        <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;800&display=swap" rel="stylesheet">
        <style>
            body {{
                font-family: 'Outfit', sans-serif;
                background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 100%);
                color: #f8fafc;
                min-height: 100vh;
                margin: 0;
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
            }}
            .card {{
                background: rgba(30, 41, 59, 0.7);
                backdrop-filter: blur(16px);
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 24px;
                padding: 40px;
                max-width: 600px;
                width: 90%;
                box-shadow: 0 20px 40px rgba(0,0,0,0.4);
                text-align: center;
            }}
            h1 {{
                font-size: 2.5rem;
                font-weight: 800;
                margin: 0 0 10px 0;
                background: linear-gradient(to right, #38bdf8, #818cf8);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
            }}
            .status-badge {{
                display: inline-block;
                background: #22c55e;
                color: #ffffff;
                font-weight: 600;
                padding: 6px 16px;
                border-radius: 100px;
                font-size: 0.875rem;
                margin-bottom: 20px;
                box-shadow: 0 0 15px rgba(34, 197, 94, 0.4);
            }}
            p {{
                color: #94a3b8;
                font-size: 1.1rem;
                line-height: 1.6;
            }}
            h2 {{
                font-size: 1.5rem;
                font-weight: 600;
                margin-top: 30px;
                text-align: left;
                border-bottom: 1px solid rgba(255,255,255,0.1);
                padding-bottom: 8px;
            }}
            ul {{
                list-style-type: none;
                padding: 0;
                text-align: left;
            }}
            li {{
                background: rgba(255,255,255,0.05);
                margin: 8px 0;
                padding: 12px 16px;
                border-radius: 12px;
                border: 1px solid rgba(255,255,255,0.05);
                display: flex;
                justify-content: space-between;
            }}
            .footer {{
                margin-top: 30px;
                font-size: 0.85rem;
                color: #64748b;
            }}
        </style>
    </head>
    <body>
        <div class="card">
            <h1>Checkers Monorepo</h1>
            <div class="status-badge">SERWER ONLINE</div>
            <p>Asynchroniczny serwer gry wieloosobowej w warcaby klasyczne 8x8 oparty o standard WebSockets.</p>
            
            <h2>Aktywne Pokoje ({len(active_sessions)})</h2>
            <ul>
                {active_rooms_list}
            </ul>

            <div class="footer">
                FastAPI v0.100+ &bull; Użycie połączeń pod adresem: <code>ws://localhost:8000/ws</code>
            </div>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content, status_code=200)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    # Obsługuję socket połączonego gracza. Parsuję JSONy i decyduję co z nimi zrobić.
    await websocket.accept()
    room_id: Optional[str] = None
    player_color: Optional[PieceColor] = None

    try:
        while True:
            # Odebranie wiadomości w formacie JSON od klienta
            data = await websocket.receive_json()
            action = data.get("action")

            # A. Stworzenie nowego pokoju
            if action == "create":
                if room_id is not None:
                    await websocket.send_json({"type": "error", "message": "Jesteś już połączony z pokojem."})
                    continue

                # Generowanie unikalnego, prostego 6-cyfrowego kodu pokoju
                room_id = "".join(random.choices(string.digits, k=6))
                while room_id in active_sessions:
                    room_id = "".join(random.choices(string.digits, k=6))

                session = GameSession(room_id)
                session.white_ws = websocket
                active_sessions[room_id] = session
                player_color = PieceColor.WHITE

                await websocket.send_json({
                    "type": "room_created",
                    "room": room_id,
                    "color": "WHITE"
                })
                # Wysłanie początkowego stanu planszy
                await session.broadcast_state()

            # B. Dołączenie do istniejącego pokoju
            elif action == "join":
                if room_id is not None:
                    await websocket.send_json({"type": "error", "message": "Jesteś już połączony z pokojem."})
                    continue

                target_room = data.get("room")
                if not target_room or target_room not in active_sessions:
                    await websocket.send_json({"type": "error", "message": "Pokój o podanym kodzie nie istnieje."})
                    continue

                session = active_sessions[target_room]
                if session.black_ws is not None:
                    await websocket.send_json({"type": "error", "message": "Ten pokój jest już pełny."})
                    continue

                session.black_ws = websocket
                room_id = target_room
                player_color = PieceColor.BLACK

                await websocket.send_json({
                    "type": "joined",
                    "room": room_id,
                    "color": "BLACK"
                })
                # Powiadomienie pierwszego gracza, że przeciwnik dołączył
                await session.broadcast({
                    "type": "opponent_joined",
                    "message": "Przeciwnik dołączył do gry."
                })
                # Synchronizacja stanu gry u obu graczy
                await session.broadcast_state()

            # C. Wykonanie ruchu
            elif action == "move":
                if room_id is None or player_color is None:
                    await websocket.send_json({"type": "error", "message": "Nie jesteś połączony z żadnym pokojem."})
                    continue

                session = active_sessions[room_id]

                # Weryfikacja czy to ruch właściwego gracza
                if session.engine.current_player != player_color:
                    await websocket.send_json({"type": "error", "message": "To nie jest Twoja tura."})
                    continue

                start = data.get("start")
                end = data.get("end")
                if not isinstance(start, list) or not isinstance(end, list) or len(start) != 2 or len(end) != 2:
                    await websocket.send_json({"type": "error", "message": "Nieprawidłowy format współrzędnych ruchu."})
                    continue

                start_pos = (start[0], start[1])
                end_pos = (end[0], end[1])

                # Wykonanie ruchu z walidacją po stronie silnika
                success = session.engine.make_move(start_pos, end_pos)
                if success:
                    # Rozesłanie zaktualizowanego stanu planszy do obu graczy
                    await session.broadcast_state()
                else:
                    await websocket.send_json({"type": "error", "message": "Ruch jest niedozwolony."})

            else:
                await websocket.send_json({"type": "error", "message": f"Nieznana akcja: {action}"})

    except WebSocketDisconnect:
        # Obsługa rozłączenia gracza
        if room_id in active_sessions:
            session = active_sessions[room_id]
            if player_color == PieceColor.WHITE:
                session.white_ws = None
                await session.broadcast({"type": "opponent_disconnected", "message": "Gracz biały rozłączył się."})
            elif player_color == PieceColor.BLACK:
                session.black_ws = None
                await session.broadcast({"type": "opponent_disconnected", "message": "Gracz czarny rozłączył się."})

            # Usuwanie pokoju, gdy obaj gracze opuszczą sesję
            if session.white_ws is None and session.black_ws is None:
                del active_sessions[room_id]

