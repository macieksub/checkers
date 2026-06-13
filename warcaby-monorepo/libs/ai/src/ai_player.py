# -*- coding: utf-8 -*-
"""
Checkers Monorepo - checkers-ai
"""

import os
import sys
import copy
from typing import Tuple, List, Optional, Dict, Any

# Dynamiczne wstrzyknięcie ścieżki biblioteki checkers-engine z poziomu monorepo
engine_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../engine/src'))
sys.path.insert(0, engine_path)

try:
    from checkers_engine import GameEngine, Board, Piece, PieceColor, PieceType
except ImportError as e:
    raise ImportError(
        f"Nie można zaimportować checkers_engine z lokalizacji: {engine_path}. "
        "Upewnij się, że katalog libs/engine/src istnieje."
    ) from e


class CheckersAI:
    def __init__(self, max_depth: int = 4) -> None:
        # Maksymalna głębokość rekursji w drzewie gry
        self.max_depth: int = max_depth

    def get_best_move(self, engine: GameEngine, ai_color: PieceColor) -> Optional[Tuple[Tuple[int, int], Tuple[int, int]]]:
        # Odpalam algorytm Alpha-Beta na głębokiej kopii silnika, żeby nie popsuć właściwej rozgrywki
        engine_copy = copy.deepcopy(engine)
        
        _, best_move = self._alphabeta(
            engine=engine_copy,
            depth=self.max_depth,
            alpha=float('-inf'),
            beta=float('inf'),
            ai_color=ai_color
        )
        return best_move

    def evaluate_board(self, board: Board, color: PieceColor) -> float:
        # Liczę ocenę planszy - dodaję punkty za moje pionki, odejmuję za wroga.
        # Wymagania: zwykły +10, damka +30, krawędź +2, środek +1.
        score = 0.0
        opponent_color = PieceColor.BLACK if color == PieceColor.WHITE else PieceColor.WHITE

        for (r, c), piece in board.grid.items():
            value = 0.0
            
            # 1. Ile wart jest sam pionek/damka
            if piece.type == PieceType.PAWN:
                value += 10.0
            else:
                value += 30.0

            # 2. Czy stoi bezpiecznie na flance (kolumna 0 lub 7)
            if c == 0 or c == 7:
                value += 2.0

            # 3. Czy kontroluje strategiczny środek planszy
            if 3 <= r <= 4 and 2 <= c <= 5:
                value += 1.0

            # Bilansuję wynik z punktu widzenia mojego koloru
            if piece.color == color:
                score += value
            else:
                score -= value

        return score

    def _alphabeta(
        self,
        engine: GameEngine,
        depth: int,
        alpha: float,
        beta: float,
        ai_color: PieceColor
    ) -> Tuple[float, Optional[Tuple[Tuple[int, int], Tuple[int, int]]]]:
        # Algorytm przeszukiwania Minimax z cięciami Alpha-Beta.
        # Spłaszczam ruchy, sortuję (bicia najpierw!) i rekurencyjnie schodzę w dół.
        current_player = engine.current_player
        valid_moves = engine.get_valid_moves(current_player)

        # Brak ruchów to kaplica - przegrana gracza, którego kolej przypada
        if not valid_moves:
            if current_player == ai_color:
                return -100000.0, None  # Przegrywamy
            else:
                return 100000.0, None   # Wygrywamy (wróg zablokowany)

        # Ostatni krok - odpalam heurystykę i wracam
        if depth == 0:
            return self.evaluate_board(engine.board, ai_color), None

        # Przepisuję słownik ruchów na płaską listę krotek (start, end)
        flat_moves = []
        for start, ends in valid_moves.items():
            for end in ends:
                flat_moves.append((start, end))

        # Sortowanie: bicia o najdłuższym dystansie (np. damki) sprawdzam na początku dla szybszych cięć
        flat_moves.sort(key=lambda m: abs(m[1][0] - m[0][0]), reverse=True)

        best_move = None

        if current_player == ai_color:
            # Maximizer (szukamy ruchu o najwyższej punktacji dla AI)
            max_eval = float('-inf')
            for move in flat_moves:
                sim_engine = copy.deepcopy(engine)
                sim_engine.make_move(move[0], move[1])
                
                evaluation, _ = self._alphabeta(sim_engine, depth - 1, alpha, beta, ai_color)
                
                if evaluation > max_eval:
                    max_eval = evaluation
                    best_move = move
                
                alpha = max(alpha, evaluation)
                if beta <= alpha:
                    break  # Cięcie Beta (wróg nam na to nie pozwoli)
            return max_eval, best_move

        else:
            # Minimizer (wróg szuka ruchu o najgorszej punktacji dla nas)
            min_eval = float('inf')
            for move in flat_moves:
                sim_engine = copy.deepcopy(engine)
                sim_engine.make_move(move[0], move[1])
                
                evaluation, _ = self._alphabeta(sim_engine, depth - 1, alpha, beta, ai_color)
                
                if evaluation < min_eval:
                    min_eval = evaluation
                    best_move = move
                
                beta = min(beta, evaluation)
                if beta <= alpha:
                    break  # Cięcie Alpha (nie ma sensu sprawdzać dalej)
            return min_eval, best_move

