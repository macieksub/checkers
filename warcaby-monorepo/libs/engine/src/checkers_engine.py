from dataclasses import dataclass
from enum import Enum, auto
from typing import Dict, List, Tuple, Set, Any, Optional


class PieceColor(Enum):
    WHITE = auto()
    BLACK = auto()


class PieceType(Enum):
    PAWN = auto()
    KING = auto()


@dataclass
class Piece:
    color: PieceColor
    type: PieceType = PieceType.PAWN


class Board:
    def __init__(self, empty: bool = False) -> None:
        # Tworzy pustą siatkę planszy
        self.grid: Dict[Tuple[int, int], Piece] = {}
        if not empty:
            self.initialize_default_board()

    def initialize_default_board(self) -> None:
        # Rozstawia pionki na czarnych polach - czarne na górze, białe na dole
        self.grid.clear()
        for r in range(8):
            for c in range(8):
                if (r + c) % 2 == 1:
                    if r < 3:
                        self.grid[(r, c)] = Piece(color=PieceColor.BLACK)
                    elif r > 4:
                        self.grid[(r, c)] = Piece(color=PieceColor.WHITE)

    def get_piece(self, row: int, col: int) -> Optional[Piece]:
        # Pobiera pionek z danego pola (zwróci None jeśli puste)
        return self.grid.get((row, col))

    def set_piece(self, row: int, col: int, piece: Piece) -> None:
        # Kładzie pionek na konkretnym polu
        self.grid[(row, col)] = piece

    def remove_piece(self, row: int, col: int) -> Optional[Piece]:
        # Zabieram pionek z pola
        return self.grid.pop((row, col), None)

    def is_on_board(self, row: int, col: int) -> bool:
        # Sprawdzam, czy koordynaty nie wylatują poza planszę
        return 0 <= row < 8 and 0 <= col < 8


class GameEngine:
    def __init__(self, board: Optional[Board] = None) -> None:
        # Inicjalizuje silnik - białe zaczynają
        self.board: Board = board if board is not None else Board()
        self.current_player: PieceColor = PieceColor.WHITE
        
        # Zapamiętuję współrzędne pionka, który zaczął bicie wielokrotne
        self.active_capture_piece: Optional[Tuple[int, int]] = None
        
        # Zbite pionki usuwamy z planszy dopiero na koniec tury
        self.captured_in_turn: Set[Tuple[int, int]] = set()

    def get_valid_moves(self, player_color: PieceColor) -> Dict[Tuple[int, int], List[Tuple[int, int]]]:
        # Wyznacza wszystkie dozwolone ruchy dla gracza, bicie jest wymuszone!
        if player_color != self.current_player:
            return {}

        valid_moves: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}

        # Jeśli jesteśmy w trakcie bicia wielokrotnego, to tylko ten jeden pionek może się ruszyć
        if self.active_capture_piece is not None:
            r, c = self.active_capture_piece
            captures = self._get_piece_captures(r, c)
            if captures:
                valid_moves[(r, c)] = captures
            return valid_moves

        # Sprawdzam czy ktokolwiek ma bicie, bo jeśli tak, to blokuje zwykłe ruchy
        has_any_captures = False
        for (r, c), piece in self.board.grid.items():
            if piece.color == player_color:
                captures = self._get_piece_captures(r, c)
                if captures:
                    has_any_captures = True
                    valid_moves[(r, c)] = captures

        if has_any_captures:
            return valid_moves

        # Jak nikt nie ma bicia, to dopiero wtedy pozwalam na normalne chodzenie
        for (r, c), piece in self.board.grid.items():
            if piece.color == player_color:
                regular = self._get_piece_regular_moves(r, c)
                if regular:
                    valid_moves[(r, c)] = regular

        return valid_moves

    def make_move(self, start_pos: Tuple[int, int], end_pos: Tuple[int, int]) -> bool:
        # Przesuwa pionek z walidacją zasad.
        valid_moves = self.get_valid_moves(self.current_player)
        if start_pos not in valid_moves or end_pos not in valid_moves[start_pos]:
            return False

        sr, sc = start_pos
        er, ec = end_pos
        piece = self.board.get_piece(sr, sc)
        if not piece:
            return False

        # Zdejmuje ze starego i stawia na nowe
        self.board.remove_piece(sr, sc)
        self.board.set_piece(er, ec, piece)

        # Sprawdzam, czy po drodze nie było bicia
        captured_pos = self._find_captured_piece(start_pos, end_pos)

        if captured_pos is not None:
            # Zapamietuje pionek na tę turę
            self.captured_in_turn.add(captured_pos)

            # Czy ten sam pionek ma z nowej pozycji kolejne bicia?
            further_captures = self._get_piece_captures(er, ec)
            if further_captures:
                # Wymuszam kolejny skok tym samym pionkiem
                self.active_capture_piece = (er, ec)
            else:
                # Koniec łańcuszka bicia, czyścimy stół i zmieniamy turę
                self._end_turn(er, ec)
        else:
            # Zwykły ruch, od razu koniec tury
            self._end_turn(er, ec)

        return True

    def get_board_state(self) -> Dict[str, Any]:
        # Tworzę prosty słownik ze stanem planszy, żeby łatwo poszło przez JSON-a na sieć
        board_rep = []
        for r in range(8):
            row_list = []
            for c in range(8):
                piece = self.board.get_piece(r, c)
                if piece:
                    row_list.append({
                        "color": piece.color.name,
                        "type": piece.type.name
                    })
                else:
                    row_list.append(None)
            board_rep.append(row_list)

        return {
            "board": board_rep,
            "current_player": self.current_player.name,
            "active_capture_piece": list(self.active_capture_piece) if self.active_capture_piece else None,
            "captured_in_turn": [list(pos) for pos in self.captured_in_turn]
        }

    # ==================== PRYWATNE METODY POMOCNICZE ====================

    def _end_turn(self, final_row: int, final_col: int) -> None:
        # Sprzątam zbite pionki z planszy, robię ewentualną damkę i zmieniam gracza
        for r, c in self.captured_in_turn:
            self.board.remove_piece(r, c)
        self.captured_in_turn.clear()

        # Sprawdzam promocję na damkę (wejście na skrajny wiersz)
        piece = self.board.get_piece(final_row, final_col)
        if piece and piece.type == PieceType.PAWN:
            if (piece.color == PieceColor.WHITE and final_row == 0) or \
               (piece.color == PieceColor.BLACK and final_row == 7):
                piece.type = PieceType.KING

        self.active_capture_piece = None
        self.current_player = PieceColor.BLACK if self.current_player == PieceColor.WHITE else PieceColor.WHITE

    def _find_captured_piece(self, start: Tuple[int, int], end: Tuple[int, int]) -> Optional[Tuple[int, int]]:
        # Szukam koordynatów pionka stojącego między startem a końcem ruchu (bicie)
        sr, sc = start
        er, ec = end
        if abs(er - sr) < 2:
            return None

        dr = 1 if er > sr else -1
        dc = 1 if ec > sc else -1
        
        step = 1
        while True:
            tr = sr + step * dr
            tc = sc + step * dc
            if (tr, tc) == end:
                break
            piece = self.board.get_piece(tr, tc)
            if piece is not None:
                return (tr, tc)
            step += 1
        return None

    def _get_piece_captures(self, r: int, c: int) -> List[Tuple[int, int]]:
        # Kieruję zapytanie o bicie do odpowiedniej metody w zależności od typu figury
        piece = self.board.get_piece(r, c)
        if not piece:
            return []
        if piece.type == PieceType.PAWN:
            return self._get_pawn_captures(r, c, piece.color)
        else:
            return self._get_king_captures(r, c, piece.color)

    def _get_piece_regular_moves(self, r: int, c: int) -> List[Tuple[int, int]]:
        # Kieruję zapytanie o zwykły ruch do odpowiedniej metody w zależności od typu figury
        piece = self.board.get_piece(r, c)
        if not piece:
            return []
        if piece.type == PieceType.PAWN:
            return self._get_pawn_regular_moves(r, c, piece.color)
        else:
            return self._get_king_regular_moves(r, c)

    def _get_pawn_captures(self, r: int, c: int, color: PieceColor) -> List[Tuple[int, int]]:
        # Wyznaczam skoki o dwa pola dla zwykłego pionka (we wszystkich 4 kierunkach)
        captures = []
        directions = [(-1, -1), (-1, 1), (1, -1), (1, 1)]
        for dr, dc in directions:
            mr, mc = r + dr, c + dc
            lr, lc = r + 2 * dr, c + 2 * dc
            if self.board.is_on_board(lr, lc):
                mid_piece = self.board.get_piece(mr, mc)
                land_piece = self.board.get_piece(lr, lc)
                
                # Możemy przeskoczyć wroga, o ile nie został już trafiony w tej samej turze
                if mid_piece and mid_piece.color != color and (mr, mc) not in self.captured_in_turn:
                    if land_piece is None:
                        captures.append((lr, lc))
        return captures

    def _get_pawn_regular_moves(self, r: int, c: int, color: PieceColor) -> List[Tuple[int, int]]:
        # Zwykłe pionki mogą iść tylko o jedno pole do przodu po skosie
        moves = []
        dr = -1 if color == PieceColor.WHITE else 1
        for dc in [-1, 1]:
            tr, tc = r + dr, c + dc
            if self.board.is_on_board(tr, tc):
                if self.board.get_piece(tr, tc) is None:
                    moves.append((tr, tc))
        return moves

    def _get_king_regular_moves(self, r: int, c: int) -> List[Tuple[int, int]]:
        # Damka "lata" o dowolną ilość wolnych pól na przekątnych
        moves = []
        directions = [(-1, -1), (-1, 1), (1, -1), (1, 1)]
        for dr, dc in directions:
            step = 1
            while True:
                tr, tc = r + step * dr, c + step * dc
                if self.board.is_on_board(tr, tc):
                    if self.board.get_piece(tr, tc) is None:
                        moves.append((tr, tc))
                    else:
                        break # Trafiliśmy na figurę - nie można przez nią przeskoczyć przy zwykłym ruchu
                else:
                    break
                step += 1
        return moves

    def _get_king_captures(self, r: int, c: int, color: PieceColor) -> List[Tuple[int, int]]:
        # Wyznaczam bicia dla damki (dowolna odległość po diagonalach nad jednym wrogiem i lądowanie)
        captures = []
        directions = [(-1, -1), (-1, 1), (1, -1), (1, 1)]
        for dr, dc in directions:
            step = 1
            opponent_found = None
            while True:
                tr, tc = r + step * dr, c + step * dc
                if not self.board.is_on_board(tr, tc):
                    break
                
                piece = self.board.get_piece(tr, tc)
                if piece is not None:
                    if opponent_found is not None:
                        break # Druga przeszkoda - blokada diagonalnej
                    if piece.color == color:
                        break # Nasz własny pionek blokuje linię
                    if (tr, tc) in self.captured_in_turn:
                        break # Ten wróg już w tej turze dostał bicie (tureckie zasady)
                    
                    opponent_found = (tr, tc)
                else:
                    # Jeśli minęliśmy wroga, możemy wylądować na dowolnym pustym polu za nim
                    if opponent_found is not None:
                        captures.append((tr, tc))
                
                step += 1
        return captures

