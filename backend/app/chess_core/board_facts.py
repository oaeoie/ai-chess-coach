from __future__ import annotations

import chess
from pydantic import BaseModel


CENTER_SQUARES = (chess.D4, chess.E4, chess.D5, chess.E5)
PIECE_LABELS = {
    chess.PAWN: "P",
    chess.KNIGHT: "N",
    chess.BISHOP: "B",
    chess.ROOK: "R",
    chess.QUEEN: "Q",
    chess.KING: "K",
}


class BoardFacts(BaseModel):
    fen: str
    normalized_fen: str
    turn: str
    in_check: bool
    castling_rights: dict[str, list[str]]
    pinned_pieces: list[str]
    hanging_pieces: list[str]
    open_files: list[str]
    half_open_files: dict[str, list[str]]
    pawn_structure: dict[str, list[str]]
    center_control: dict[str, int]
    legal_moves_san: list[str]


def normalize_fen(fen: str) -> str:
    parts = fen.strip().split()
    if len(parts) < 4:
        raise ValueError(f"Invalid FEN string: {fen!r}")
    return " ".join(parts[:4])


def _piece_tag(piece: chess.Piece, sq: chess.Square) -> str:
    side = "White" if piece.color == chess.WHITE else "Black"
    return f"{side} {PIECE_LABELS[piece.piece_type]}{chess.square_name(sq)}"


def extract_board_facts(fen: str) -> BoardFacts:
    board = chess.Board(fen)

    castling_rights = {"white": [], "black": []}
    if board.has_kingside_castling_rights(chess.WHITE):
        castling_rights["white"].append("O-O")
    if board.has_queenside_castling_rights(chess.WHITE):
        castling_rights["white"].append("O-O-O")
    if board.has_kingside_castling_rights(chess.BLACK):
        castling_rights["black"].append("O-O")
    if board.has_queenside_castling_rights(chess.BLACK):
        castling_rights["black"].append("O-O-O")

    pinned_pieces: list[str] = []
    hanging_pieces: list[str] = []
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece is None or piece.piece_type == chess.KING:
            continue
        if board.is_pinned(piece.color, sq):
            pinned_pieces.append(_piece_tag(piece, sq))
        enemy = not piece.color
        attackers = board.attackers(enemy, sq)
        defenders = board.attackers(piece.color, sq)
        if len(attackers) > 0 and len(defenders) == 0:
            hanging_pieces.append(_piece_tag(piece, sq))

    white_pawn_files: dict[int, list[chess.Square]] = {f: [] for f in range(8)}
    black_pawn_files: dict[int, list[chess.Square]] = {f: [] for f in range(8)}
    for sq in board.pieces(chess.PAWN, chess.WHITE):
        white_pawn_files[chess.square_file(sq)].append(sq)
    for sq in board.pieces(chess.PAWN, chess.BLACK):
        black_pawn_files[chess.square_file(sq)].append(sq)

    open_files: list[str] = []
    half_open_white: list[str] = []
    half_open_black: list[str] = []
    for f_idx in range(8):
        file_name = chess.FILE_NAMES[f_idx]
        has_w = bool(white_pawn_files[f_idx])
        has_b = bool(black_pawn_files[f_idx])
        if not has_w and not has_b:
            open_files.append(file_name)
        elif not has_w and has_b:
            half_open_white.append(file_name)
        elif has_w and not has_b:
            half_open_black.append(file_name)

    def _pawn_traits(own: dict[int, list[chess.Square]], opp: dict[int, list[chess.Square]], is_white: bool):
        doubled: list[str] = []
        isolated: list[str] = []
        passed: list[str] = []
        for f_idx, squares in own.items():
            if len(squares) >= 2:
                doubled.append(f"{chess.FILE_NAMES[f_idx]}-file ({','.join(chess.square_name(s) for s in squares)})")
            has_neighbor = (f_idx > 0 and bool(own[f_idx - 1])) or (f_idx < 7 and bool(own[f_idx + 1]))
            for sq in squares:
                sq_name = chess.square_name(sq)
                if not has_neighbor:
                    isolated.append(sq_name)
                rank = chess.square_rank(sq)
                blocked = False
                for adj_f in range(max(0, f_idx - 1), min(7, f_idx + 1) + 1):
                    for opp_sq in opp[adj_f]:
                        opp_rank = chess.square_rank(opp_sq)
                        if (is_white and opp_rank > rank) or (not is_white and opp_rank < rank):
                            blocked = True
                            break
                    if blocked:
                        break
                if not blocked:
                    passed.append(sq_name)
        return doubled, isolated, passed

    w_dbl, w_iso, w_pass = _pawn_traits(white_pawn_files, black_pawn_files, True)
    b_dbl, b_iso, b_pass = _pawn_traits(black_pawn_files, white_pawn_files, False)

    center_white = sum(len(board.attackers(chess.WHITE, sq)) for sq in CENTER_SQUARES)
    center_black = sum(len(board.attackers(chess.BLACK, sq)) for sq in CENTER_SQUARES)

    legal_moves_san = [board.san(move) for move in board.legal_moves]

    return BoardFacts(
        fen=board.fen(),
        normalized_fen=normalize_fen(board.fen()),
        turn="white" if board.turn == chess.WHITE else "black",
        in_check=board.is_check(),
        castling_rights=castling_rights,
        pinned_pieces=pinned_pieces,
        hanging_pieces=hanging_pieces,
        open_files=open_files,
        half_open_files={"white": half_open_white, "black": half_open_black},
        pawn_structure={
            "white_doubled": w_dbl,
            "white_isolated": w_iso,
            "white_passed": w_pass,
            "black_doubled": b_dbl,
            "black_isolated": b_iso,
            "black_passed": b_pass,
        },
        center_control={"white": center_white, "black": center_black},
        legal_moves_san=legal_moves_san,
    )
