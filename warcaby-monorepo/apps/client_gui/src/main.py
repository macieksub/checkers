# -*- coding: utf-8 -*-
"""
Checkers Monorepo - client_gui
"""

import os
import sys
import copy
import queue
import threading
import json
import asyncio
import tkinter as tk
from tkinter import messagebox, simpledialog
from typing import Tuple, List, Optional, Dict, Any

# Wyciszenie domyślnego baneru powitalnego Pygame
os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = "hide"
import pygame

# Dynamiczne wstrzyknięcie ścieżek bibliotek monorepo libs/engine i libs/ai
base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..'))
sys.path.insert(0, os.path.join(base_dir, 'libs/engine/src'))
sys.path.insert(0, os.path.join(base_dir, 'libs/ai/src'))

try:
    from checkers_engine import GameEngine, Board, Piece, PieceColor, PieceType
    from ai_player import CheckersAI
except ImportError as e:
    raise ImportError(
        "Nie można zaimportować silnika gry lub AI. Upewnij się, "
        "że foldery libs/engine/src oraz libs/ai/src zawierają poprawne pliki."
    ) from e


# ==================== STAŁE I SPECYFIKACJA WIZUALNA ====================
WIDTH, HEIGHT = 640, 720  # Dodatkowe 80px na dolny pasek statusu
BOARD_SIZE = 640
SQUARE_SIZE = 80

# Paleta kolorystyczna premium HSL/Hex
COLOR_LIGHT_SQ = (240, 234, 225)       # Ciepły kremowy (#f0eae1)
COLOR_DARK_SQ = (76, 94, 82)           # Głęboka zieleń leśna (#4c5e52)
COLOR_HIGHLIGHT = (255, 208, 77)       # Złocisty żółty (#ffd04d)
COLOR_VALID_DOT = (90, 200, 250, 150)  # Transparentny jasnoniebieski
COLOR_WHITE_PIECE = (250, 246, 240)    # Kość słoniowa
COLOR_BLACK_PIECE = (32, 35, 42)       # Ciemny grafit
COLOR_GOLD = (255, 215, 0)             # Złoty (dla korony Damki)
COLOR_SHADOW = (20, 20, 20, 100)       # Cień pionków
COLOR_BG_MENU = (15, 23, 42)           # Ciemne tło Slate-900
COLOR_STATUS_BG = (30, 41, 59)         # Tło paska statusu Slate-800

# Tryby gry
MODE_MENU = "menu"
MODE_LOCAL_PVP = "local_pvp"
MODE_LOCAL_AI = "local_ai"
MODE_ONLINE = "online"


# ==================== KLIENT WEBSOCKET (WĄTEK TŁA) ====================
class OnlineClient(threading.Thread):
    def __init__(self, room_code: Optional[str], create_room: bool, event_queue: queue.Queue):
        # Inicjalizuję wątek dla połączenia WebSocket z serwerem gry
        super().__init__()
        self.room_code = room_code
        self.create_room = create_room
        self.event_queue = event_queue
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.websocket: Optional[Any] = None
        self.daemon = True
        self.running = True

    def run(self):
        # Tworzę pętlę zdarzeń asyncio dla tego wątku w tle i odpalam klienta
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.async_run())
        except Exception as e:
            self.event_queue.put({"type": "ws_error", "message": str(e)})

    async def async_run(self):
        # Asynchroniczna pętla nasłuchująca wiadomości od serwera i wpychająca je do kolejki
        import websockets
        uri = "ws://localhost:8000/ws"
        try:
            async with websockets.connect(uri) as ws:
                self.websocket = ws
                
                # Pierwsze żądanie po połączeniu
                if self.create_room:
                    await ws.send(json.dumps({"action": "create"}))
                else:
                    await ws.send(json.dumps({"action": "join", "room": self.room_code}))
                
                while self.running:
                    try:
                        message = await ws.recv()
                        data = json.loads(message)
                        self.event_queue.put({"type": "ws_message", "data": data})
                    except websockets.ConnectionClosed:
                        break
        except Exception as e:
            self.event_queue.put({"type": "ws_error", "message": str(e)})
        finally:
            self.event_queue.put({"type": "ws_closed"})

    def send_move(self, start: Tuple[int, int], end: Tuple[int, int]):
        # Wpycham coroutine wysyłającą ruch do pętli zdarzeń wątku WebSocket (bezpieczne wątkowo!)
        if self.websocket and self.loop and self.running:
            asyncio.run_coroutine_threadsafe(
                self.websocket.send(json.dumps({
                    "action": "move",
                    "start": list(start),
                    "end": list(end)
                })),
                self.loop
            )

    def stop(self):
        # Zatrzymuję pętlę asyncio i zamykam połączenie
        self.running = False
        if self.loop:
            self.loop.call_soon_threadsafe(self.loop.stop)


# ==================== GŁÓWNA APLIKACJA PYGAME ====================
class CheckersApp:
    def __init__(self) -> None:
        # Odpalam Pygame, tworzę okno o stałej rozdzielczości i ładuję zasoby
        pygame.init()
        pygame.display.set_caption("Warcaby Monorepo - Pygame Client")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.running = True
        
        # Inicjalizacja czcionek
        pygame.font.init()
        self.font_title = self._get_font("Outfit", 64, bold=True)
        self.font_button = self._get_font("Outfit", 24, bold=True)
        self.font_status = self._get_font("Outfit", 20, bold=False)

        # Kolejka zdarzeń z wątków tła (AI i WebSockets)
        self.event_queue = queue.Queue()

        # Stan maszyny stanów gry
        self.mode = MODE_MENU
        self.selected_square: Optional[Tuple[int, int]] = None

        # Lokalne obiekty rozgrywki (dla PVP i AI)
        self.engine: Optional[GameEngine] = None
        self.ai_color: Optional[PieceColor] = None
        self.ai_thinking = False

        # Obiekty trybu online
        self.online_client: Optional[OnlineClient] = None
        self.online_player_color: Optional[PieceColor] = None
        self.online_room_code: Optional[str] = None
        self.online_notification: Optional[str] = None

    def _get_font(self, name: str, size: int, bold: bool = False) -> pygame.font.Font:
        # Pobieram czcionkę systemową, w razie awarii wrzucam domyślną systemową Pygame
        try:
            return pygame.font.SysFont(name, size, bold=bold)
        except Exception:
            return pygame.font.Font(None, size)

    def run(self) -> None:
        # Główna pętla gry (około 60 klatek na sekundę)
        while self.running:
            # 1. Obsługa asynchronicznej kolejki zdarzeń
            self._process_thread_events()

            # 2. Obsługa zdarzeń systemowych Pygame (klawiatura, mysz)
            self._handle_input_events()

            # 3. Aktualizacja logiki gry (np. uruchomienie AI)
            self._update_logic()

            # 4. Rysowanie ekranu
            self._draw_screen()

            self.clock.tick(60)

        # Zamknięcie wątków sieciowych przy wyjściu
        if self.online_client:
            self.online_client.stop()
        pygame.quit()

    # ==================== OBSŁUGA WĄTKÓW I KOMUNIKACJI ====================

    def _process_thread_events(self) -> None:
        # Wyciągam z kolejki komunikaty przysłane przez AI lub WebSocket i aktualizuję stan GUI
        try:
            while not self.event_queue.empty():
                event = self.event_queue.get_nowait()
                
                # A. Ruch wykonany przez sztuczną inteligencję (AI)
                if event["type"] == "ai_move":
                    best_move = event["move"]
                    if best_move and self.engine:
                        self.engine.make_move(best_move[0], best_move[1])
                    self.ai_thinking = False
                    self.selected_square = None

                # B. Błąd krytyczny w wątku AI
                elif event["type"] == "ai_error":
                    self.ai_thinking = False
                    self._show_tkinter_error("Błąd AI", f"Wystąpił krytyczny błąd w wątku AI:\n{event.get('message')}")
                    self._return_to_menu()

                # C. Komunikat sieciowy od serwera
                elif event["type"] == "ws_message":
                    msg = event["data"]
                    msg_type = msg.get("type")

                    if msg_type == "room_created":
                        self.online_room_code = msg.get("room")
                        self.online_player_color = PieceColor.WHITE
                        self.online_notification = "Oczekiwanie na gracza czarnego..."

                    elif msg_type == "joined":
                        self.online_room_code = msg.get("room")
                        self.online_player_color = PieceColor.BLACK
                        self.online_notification = "Dołączono! Rozpoczyna biały."

                    elif msg_type == "opponent_joined":
                        self.online_notification = "Przeciwnik dołączył! Rozpoczyna biały."

                    elif msg_type == "opponent_disconnected":
                        self.online_notification = "Przeciwnik rozłączył się!"
                        self._show_tkinter_error("Rozłączenie", "Przeciwnik opuścił pokój gry.")
                        self._return_to_menu()

                    elif msg_type == "state_update":
                        # Rekonstrukcja silnika gry lokalnie z JSON przysłanego przez serwer
                        self._rebuild_engine_from_json(msg)

                    elif msg_type == "error":
                        self._show_tkinter_error("Błąd Serwera", msg.get("message"))

                # D. Błędy sieciowe lub zamknięcie połączenia
                elif event["type"] == "ws_error":
                    self._show_tkinter_error("Błąd Połączenia", f"Nie udało się połączyć z serwerem: {event.get('message')}")
                    self._return_to_menu()

                elif event["type"] == "ws_closed":
                    self._return_to_menu()

        except queue.Empty:
            pass

    def _rebuild_engine_from_json(self, data: dict) -> None:
        # Odtwarzam stan planszy z JSONa przysłanego przez serwer, żeby narysować go lokalnie
        board_data = data.get("board")
        current_player_str = data.get("current_player")
        active_capture_piece_list = data.get("active_capture_piece")

        board = Board(empty=True)
        for r in range(8):
            for c in range(8):
                cell = board_data[r][c]
                if cell:
                    color = PieceColor.WHITE if cell["color"] == "WHITE" else PieceColor.BLACK
                    type_ = PieceType.PAWN if cell["type"] == "PAWN" else PieceType.KING
                    board.set_piece(r, c, Piece(color=color, type=type_))

        self.engine = GameEngine(board)
        self.engine.current_player = PieceColor.WHITE if current_player_str == "WHITE" else PieceColor.BLACK
        if active_capture_piece_list:
            self.engine.active_capture_piece = (active_capture_piece_list[0], active_capture_piece_list[1])

    # ==================== OBSŁUGA WEJŚCIA I KLIKNIĘĆ ====================

    def _handle_input_events(self) -> None:
        # Obsługuję zdarzenia myszki i przyciski Pygame
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                mx, my = event.pos
                
                # Zdarzenie w Menu Głównym
                if self.mode == MODE_MENU:
                    self._handle_menu_clicks(mx, my)
                else:
                    # Kliknięcie w obszarze planszy
                    if my < BOARD_SIZE:
                        self._handle_board_clicks(mx, my)
                    # Kliknięcie w przycisk MENU na dolnym pasku statusu
                    elif my >= BOARD_SIZE and mx >= WIDTH - 150:
                        self._return_to_menu()

    def _handle_menu_clicks(self, mx: int, my: int) -> None:
        # Obsługa przycisków w menu głównym (PVP, AI, Online)
        if 120 <= mx <= 520 and 300 <= my <= 360:
            self.mode = MODE_LOCAL_PVP
            self.engine = GameEngine()
            self.selected_square = None

        elif 120 <= mx <= 520 and 390 <= my <= 450:
            self.mode = MODE_LOCAL_AI
            self.engine = GameEngine()
            self.ai_color = PieceColor.BLACK
            self.ai_thinking = False
            self.selected_square = None

        elif 120 <= mx <= 520 and 480 <= my <= 540:
            self._setup_online_mode()

    def _setup_online_mode(self) -> None:
        # Odpalam okienka Tkintera, żeby zapytać gracza o kod pokoju sieciowego
        root = tk.Tk()
        root.withdraw()  # Ukrycie głównego okna Tkinter
        
        # Pytanie użytkownika o stworzenie lub dołączenie do pokoju
        choice = messagebox.askyesnocancel(
            "Warcaby Online",
            "Czy chcesz stworzyć NOWY pokój gry?\n"
            "(Wybór 'Nie' pozwoli dołączyć do istniejącego pokoju)",
            icon='question'
        )

        if choice is True:
            # Tworzenie nowego pokoju
            self.mode = MODE_ONLINE
            self.online_client = OnlineClient(room_code=None, create_room=True, event_queue=self.event_queue)
            self.online_client.start()
        elif choice is False:
            # Dołączanie do pokoju
            code = simpledialog.askstring("Dołącz do pokoju", "Wpisz 6-cyfrowy kod pokoju:")
            if code:
                # Oczyszczenie z spacji
                code = code.strip()
                self.mode = MODE_ONLINE
                self.online_client = OnlineClient(room_code=code, create_room=False, event_queue=self.event_queue)
                self.online_client.start()

    def _handle_board_clicks(self, mx: int, my: int) -> None:
        # Obsługa logiki kliknięć na planszy (wybór pionka, a potem ruch na pole docelowe)
        if not self.engine:
            return

        # Jeśli AI myśli lub nie ma połączenia w trybie Online, blokujemy ruchy
        if self.mode == MODE_LOCAL_AI and self.engine.current_player == self.ai_color:
            return
        if self.mode == MODE_ONLINE and self.engine.current_player != self.online_player_color:
            return

        row = my // SQUARE_SIZE
        col = mx // SQUARE_SIZE

        # Ustalenie aktywnego koloru gracza
        active_color = self.online_player_color if self.mode == MODE_ONLINE else self.engine.current_player
        
        if self.selected_square is None:
            # 1. Kliknięcie - Zaznaczenie pionka
            piece = self.engine.board.get_piece(row, col)
            if piece and piece.color == active_color:
                self.selected_square = (row, col)
        else:
            # 2. Kliknięcie - Wykonanie ruchu na wybrane pole
            sr, sc = self.selected_square
            valid_destinations = self.engine.get_valid_moves(active_color).get(self.selected_square, [])

            if (row, col) in valid_destinations:
                if self.mode == MODE_ONLINE:
                    # W trybie online wysyłamy ruch do walidacji na serwerze
                    if self.online_client:
                        self.online_client.send_move(self.selected_square, (row, col))
                else:
                    # W trybie lokalnym wykonujemy ruch bezpośrednio w lokalnym silniku
                    self.engine.make_move(self.selected_square, (row, col))
                self.selected_square = None
            else:
                # Kliknięcie w innego swojego pionka zmienia zaznaczenie
                new_piece = self.engine.board.get_piece(row, col)
                if new_piece and new_piece.color == active_color:
                    self.selected_square = (row, col)
                else:
                    self.selected_square = None

    def _return_to_menu(self) -> None:
        # Kończę obecną partię i wracam do menu głównego, sprzątając wątki
        if self.online_client:
            self.online_client.stop()
            self.online_client = None
        self.mode = MODE_MENU
        self.engine = None
        self.selected_square = None
        self.ai_thinking = False
        self.online_room_code = None
        self.online_notification = None

    def _show_tkinter_error(self, title: str, message: str) -> None:
        # Odpalam szybkie okienko z informacją o błędzie (Tkinter)
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)

    # ==================== AKTUALIZACJA I URUCHAMIANIE AI ====================

    def _update_logic(self) -> None:
        # Sprawdzam, czy przypada kolej AI - jak tak, to odpalam obliczenia w tle w nowym wątku
        if self.mode == MODE_LOCAL_AI and self.engine and not self.ai_thinking:
            # Sprawdzamy najpierw czy gra się nie skończyła, aby nie zapętlać wątków na brak ruchów
            active_color = self.engine.current_player
            if not self.engine.get_valid_moves(active_color):
                return

            if self.engine.current_player == self.ai_color:
                # Rozpocznij asynchroniczne liczenie ruchu w nowym wątku (nie blokuje okna Pygame!)
                self.ai_thinking = True
                
                # Obliczanie w tle z obsługą wyjątków
                def run_ai(engine_snap, color, eq):
                    try:
                        ai = CheckersAI(max_depth=3)  # depth 3 zapewnia świetną rozgrywkę w czasie poniżej 1 sekundy
                        move = ai.get_best_move(engine_snap, color)
                        eq.put({"type": "ai_move", "move": move})
                    except Exception as e:
                        import traceback
                        tb = traceback.format_exc()
                        eq.put({"type": "ai_error", "message": f"{e}\n{tb}"})

                threading.Thread(
                    target=run_ai,
                    args=(copy.deepcopy(self.engine), self.ai_color, self.event_queue),
                    daemon=True
                ).start()

    # ==================== RENDEROWANIE I GRAFIKA (VIEW) ====================

    def _draw_screen(self) -> None:
        # Rysuję ekran w zależności od aktywnego stanu (Menu vs Gra) i odświeżam ekran
        if self.mode == MODE_MENU:
            self._draw_menu()
        else:
            self._draw_game_board()
            self._draw_status_bar()
        pygame.display.flip()

    def _draw_menu(self) -> None:
        # Rysuję menu z przyciskami deweloperskimi i mikro-animacją najechania myszką
        self.screen.fill(COLOR_BG_MENU)

        # Rysowanie dekoracyjnych elementów w tle
        pygame.draw.circle(self.screen, (30, 41, 59), (0, 0), 300)
        pygame.draw.circle(self.screen, (17, 24, 39), (800, 800), 250)

        # Tytuł gry
        title_surf = self.font_title.render("WARCABY", True, (255, 255, 255))
        title_rect = title_surf.get_rect(center=(WIDTH // 2, 160))
        self.screen.blit(title_surf, title_rect)

        # Pobranie pozycji myszy do animacji hover
        mx, my = pygame.mouse.get_pos()

        # Specyfikacja przycisków: (tekst, y_pos)
        buttons = [
            ("Graj lokalnie (vs Gracz)", 300),
            ("Graj lokalnie (vs AI)", 390),
            ("Graj Online (Serwer)", 480),
        ]

        for text, y in buttons:
            btn_rect = pygame.Rect(120, y, 400, 60)
            
            # Detekcja najechania myszką
            is_hovered = btn_rect.collidepoint(mx, my)
            bg_color = (51, 65, 85) if is_hovered else (30, 41, 59)
            border_color = COLOR_HIGHLIGHT if is_hovered else (71, 85, 105)
            
            # Efekt uniesienia przycisku (delikatne cieniowanie i obramowanie)
            pygame.draw.rect(self.screen, bg_color, btn_rect, border_radius=12)
            pygame.draw.rect(self.screen, border_color, btn_rect, width=2, border_radius=12)

            text_surf = self.font_button.render(text, True, (255, 255, 255))
            text_rect = text_surf.get_rect(center=btn_rect.center)
            self.screen.blit(text_surf, text_rect)

    def _draw_game_board(self) -> None:
        # Rysuję planszę, podświetlenia wybranych pól i wszystkie pionki
        for r in range(8):
            for c in range(8):
                rect = pygame.Rect(c * SQUARE_SIZE, r * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE)
                color = COLOR_LIGHT_SQ if (r + c) % 2 == 0 else COLOR_DARK_SQ
                pygame.draw.rect(self.screen, color, rect)

        if not self.engine:
            return

        # 2. Podświetlenie zaznaczonego pola
        if self.selected_square is not None:
            sr, sc = self.selected_square
            highlight_rect = pygame.Rect(sc * SQUARE_SIZE, sr * SQUARE_SIZE, SQUARE_SIZE, SQUARE_SIZE)
            # Rysujemy półprzezroczysty żółty kwadrat
            highlight_surface = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE))
            highlight_surface.set_alpha(150)
            highlight_surface.fill(COLOR_HIGHLIGHT)
            self.screen.blit(highlight_surface, (sc * SQUARE_SIZE, sr * SQUARE_SIZE))

            # 3. Podświetlenie możliwych celów ruchu dla zaznaczonego pionka
            active_color = self.online_player_color if self.mode == MODE_ONLINE else self.engine.current_player
            valid_destinations = self.engine.get_valid_moves(active_color).get(self.selected_square, [])
            
            for dr, dc in valid_destinations:
                # Rysowanie subtelnej kropki na dozwolonych polach
                center_x = dc * SQUARE_SIZE + SQUARE_SIZE // 2
                center_y = dr * SQUARE_SIZE + SQUARE_SIZE // 2
                dot_surf = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
                pygame.draw.circle(dot_surf, COLOR_VALID_DOT, (SQUARE_SIZE // 2, SQUARE_SIZE // 2), 12)
                self.screen.blit(dot_surf, (dc * SQUARE_SIZE, dr * SQUARE_SIZE))

        # 4. Rysowanie pionków
        for (r, c), piece in self.engine.board.grid.items():
            cx = c * SQUARE_SIZE + SQUARE_SIZE // 2
            cy = r * SQUARE_SIZE + SQUARE_SIZE // 2
            
            # Wybór koloru
            base_color = COLOR_WHITE_PIECE if piece.color == PieceColor.WHITE else COLOR_BLACK_PIECE
            ring_color = COLOR_BLACK_PIECE if piece.color == PieceColor.WHITE else COLOR_WHITE_PIECE

            # A. Rysowanie cienia pod pionkiem
            shadow_surf = pygame.Surface((SQUARE_SIZE, SQUARE_SIZE), pygame.SRCALPHA)
            pygame.draw.circle(shadow_surf, COLOR_SHADOW, (SQUARE_SIZE // 2 + 2, SQUARE_SIZE // 2 + 3), 30)
            self.screen.blit(shadow_surf, (c * SQUARE_SIZE, r * SQUARE_SIZE))

            # B. Rysowanie głównego koła
            pygame.draw.circle(self.screen, base_color, (cx, cy), 30)

            # C. Rysowanie luksusowego pierścienia wewnętrznego
            pygame.draw.circle(self.screen, ring_color, (cx, cy), 30, width=2)
            pygame.draw.circle(self.screen, ring_color, (cx, cy), 22, width=1)

            # D. Rysowanie korony dla Damki (King)
            if piece.type == PieceType.KING:
                # Złoty ring
                pygame.draw.circle(self.screen, COLOR_GOLD, (cx, cy), 25, width=2)
                # Ikona korony na środku
                self._draw_crown(cx, cy, 11, COLOR_GOLD)

        # 5. Ekran Końca Gry (Modal szklany)
        active_color = self.online_player_color if self.mode == MODE_ONLINE else self.engine.current_player
        if not self.engine.get_valid_moves(active_color):
            winner = "CZARNE" if active_color == PieceColor.WHITE else "BIAŁE"
            self._draw_game_over_overlay(winner)

    def _draw_crown(self, x: int, y: int, size: int, color: Tuple[int, int, int]) -> None:
        # Rysuję trójzębną koronę na pionku damki na podstawie wielokąta
        points = [
            (x - size, y + size * 0.5),      # lewy dół
            (x - size, y - size * 0.4),      # lewy ząb szczyt
            (x - size * 0.5, y + size * 0.1),# lewa dolina
            (x, y - size * 0.6),             # środkowy ząb szczyt
            (x + size * 0.5, y + size * 0.1),# prawa dolina
            (x + size, y - size * 0.4),      # prawy ząb szczyt
            (x + size, y + size * 0.5),      # prawy dół
        ]
        pygame.draw.polygon(self.screen, color, points)
        pygame.draw.polygon(self.screen, COLOR_BLACK_PIECE, points, width=1)
        # Linia podstawy korony
        pygame.draw.line(self.screen, color, (x - size * 0.8, y + size * 0.6), (x + size * 0.8, y + size * 0.6), 2)

    def _draw_game_over_overlay(self, winner: str) -> None:
        # Rysuję czarny półprzezroczysty panel na koniec gry z ogłoszeniem zwycięzcy
        overlay = pygame.Surface((WIDTH, BOARD_SIZE), pygame.SRCALPHA)
        overlay.fill((15, 23, 42, 200))  # Ciemnoniebieski z przezroczystością
        self.screen.blit(overlay, (0, 0))

        text_title = self.font_title.render("KONIEC GRY", True, COLOR_GOLD)
        text_win = self.font_button.render(f"ZWYCIĘSTWO GRACZA: {winner}", True, (255, 255, 255))
        
        rect_title = text_title.get_rect(center=(WIDTH // 2, BOARD_SIZE // 2 - 40))
        rect_win = text_win.get_rect(center=(WIDTH // 2, BOARD_SIZE // 2 + 30))
        
        self.screen.blit(text_title, rect_title)
        self.screen.blit(text_win, rect_win)

    def _draw_status_bar(self) -> None:
        # Rysuję dolną sekcję okna z informacjami o turze, trybie i kodzie pokoju
        bar_rect = pygame.Rect(0, BOARD_SIZE, WIDTH, HEIGHT - BOARD_SIZE)
        pygame.draw.rect(self.screen, COLOR_STATUS_BG, bar_rect)
        pygame.draw.line(self.screen, (71, 85, 105), (0, BOARD_SIZE), (WIDTH, BOARD_SIZE), 2)

        # 1. Tekst statusu po lewej stronie
        status_text = ""
        if self.mode == MODE_LOCAL_PVP:
            turn_str = "BIAŁE" if self.engine.current_player == PieceColor.WHITE else "CZARNE"
            status_text = f"Tryb: Lokalny PVP | Tura: {turn_str}"
            
        elif self.mode == MODE_LOCAL_AI:
            if self.engine.current_player == self.ai_color:
                status_text = "Tryb: vs AI | AI analizuje grę..."
            else:
                status_text = "Tryb: vs AI | Twoja tura (Białe)"
                
        elif self.mode == MODE_ONLINE:
            role_str = "BIAŁE" if self.online_player_color == PieceColor.WHITE else "CZARNE"
            code_str = self.online_room_code if self.online_room_code else "Łączenie..."
            
            if self.engine:
                turn_str = "Twoja tura!" if self.engine.current_player == self.online_player_color else "Tura przeciwnika"
                status_text = f"Online | Pokój: {code_str} | Grasz jako: {role_str} | {turn_str}"
            else:
                status_text = f"Online | {self.online_notification or 'Inicjalizacja pokoju...'}"

        # Dodanie ostrzeżenia o trwającym biciu wielokrotnym
        if self.engine and self.engine.active_capture_piece:
            status_text += " [Wielokrotne bicie!]"

        status_surf = self.font_status.render(status_text, True, (241, 245, 249))
        self.screen.blit(status_surf, (20, BOARD_SIZE + 28))

        # 2. Przycisk MENU po prawej stronie
        mx, my = pygame.mouse.get_pos()
        menu_btn = pygame.Rect(WIDTH - 150, BOARD_SIZE + 15, 130, 50)
        
        is_hovered = menu_btn.collidepoint(mx, my)
        btn_bg = (239, 68, 68) if is_hovered else (185, 28, 28) # Czerwony / ciemnoczerwony
        
        pygame.draw.rect(self.screen, btn_bg, menu_btn, border_radius=8)
        menu_text = self.font_button.render("MENU", True, (255, 255, 255))
        menu_rect = menu_text.get_rect(center=menu_btn.center)
        self.screen.blit(menu_text, menu_rect)



if __name__ == "__main__":
    app = CheckersApp()
    app.run()
