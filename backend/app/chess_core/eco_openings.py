from __future__ import annotations

from functools import lru_cache
import chess
from pydantic import BaseModel


class OpeningPreset(BaseModel):
    eco: str
    name_en: str
    name_ko: str
    moves_san: list[str]
    moves_uci: list[str]
    fen: str
    summary_ko: str


_RAW_OPENINGS: list[tuple[str, str, str, list[str], str]] = [
    ("C50", "Italian Game", "이탈리안 게임", ["e4", "e5", "Nf3", "Nc6", "Bc4"], "f7 약점을 노리며 빠른 전개와 중앙 장악(c3-d4)을 준비합니다."),
    ("C53", "Italian Game: Giuoco Piano", "이탈리안 게임: 주오코 피아노", ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3"], "c3로 d4 중앙 돌파를 준비하고 비숍의 b3 후퇴 칸을 확보합니다."),
    ("C54", "Italian Game: Giuoco Pianissimo", "이탈리안 게임: 주오코 피아니시모", ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"], "느리지만 탄탄하게 d3-Nbd2-Bb3-Nf1-Ng3로 전략적 기동전을 펼칩니다."),
    ("C55", "Italian Game: Two Knights Defense", "이탈리안 게임: 투 나이츠 디펜스", ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"], "흑이 e4를 즉시 압박하며 날카로운 전술전(4.Ng5 등)을 유도합니다."),
    ("C57", "Italian Game: Fried Liver Attack", "이탈리안 게임: 프라이드 리버 어택", ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "Ng5", "d5", "exd5", "Nxd5", "Nxf7"], "f7 희생으로 흑 킹을 중앙으로 끌어내는 대표적인 1200대 전술 라인입니다."),
    ("C60", "Ruy Lopez", "루이 로페즈 (스페인 오프닝)", ["e4", "e5", "Nf3", "Nc6", "Bb5"], "c6 나이트를 간접 압박하며 장기적인 중앙 주도권과 공간 우위를 노립니다."),
    ("C65", "Ruy Lopez: Berlin Defense", "루이 로페즈: 베를린 디펜스", ["e4", "e5", "Nf3", "Nc6", "Bb5", "Nf6"], "흑이 e4 폰에 반격하며 견고한 구조를 만드는 실전 방어입니다."),
    ("C78", "Ruy Lopez: Morphy Defense", "루이 로페즈: 모피 디펜스", ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O"], "a6로 비숍을 밀어낸 뒤 b5 확장과 중앙 균형을 겨룹니다."),
    ("C45", "Scotch Game", "스카치 게임", ["e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Nxd4"], "초반부터 중앙을 열어 활발한 기물 전개와 직관적인 공격을 노립니다."),
    ("C25", "Vienna Game", "비엔나 게임", ["e4", "e5", "Nc3"], "f4 폰 브레이크를 준비하면서 나이트로 e4를 지켜 유연하게 공격합니다."),
    ("C29", "Vienna Gambit", "비엔나 갬빗", ["e4", "e5", "Nc3", "Nf6", "f4"], "f4로 중앙을 흔들며 흑이 exf4를 받으면 e5로 나이트를 쫓아 주도권을 잡습니다."),
    ("C42", "Petrov's Defense", "페트로프 디펜스", ["e4", "e5", "Nf3", "Nf6"], "대칭적으로 e4를 맞공격해 백의 공격적인 오프닝을 피해 견고하게 둡니다."),
    ("B20", "Sicilian Defense", "시실리안 디펜스", ["e4", "c5"], "비대칭 폰 구조로 d4 중앙을 측면에서 견제하며 흑도 역공을 노립니다."),
    ("B22", "Sicilian Defense: Alapin Variation", "시실리안: 알라핀 변형", ["e4", "c5", "c3"], "복잡한 오픈 시실리안 이론을 피하고 c3-d4로 깔끔하게 중앙을 잡습니다."),
    ("B23", "Sicilian Defense: Closed", "시실리안: 클로즈드", ["e4", "c5", "Nc3"], "d4를 미루고 킹사이드 공격(f4-Nf3-g3-Bg2)을 준비합니다."),
    ("B32", "Sicilian Defense: Open", "시실리안: 오픈 시실리안", ["e4", "c5", "Nf3", "Nc6", "d4", "cxd4", "Nxd4"], "백은 빠른 전개와 킹사이드 공격, 흑은 반오픈 c파일과 중앙 폰 다수를 활용합니다."),
    ("B50", "Sicilian Defense: Najdorf Setup", "시실리안: 나이도프 기본형", ["e4", "c5", "Nf3", "d6", "d4", "cxd4", "Nxd4", "Nf6", "Nc3", "a6"], "a6로 b5 칸을 통제하고 e5나 b5 확장을 준비하는 역동적 라인입니다."),
    ("B10", "Caro-Kann Defense", "카로칸 디펜스", ["e4", "c6"], "c6로 d5 중앙 돌파를 탄탄히 준비하며 백색 비숍의 전개 길을 열어둡니다."),
    ("B12", "Caro-Kann: Advance Variation", "카로칸: 어드밴스 변형", ["e4", "c6", "d4", "d5", "e5", "Bf5"], "흑이 f5로 비숍을 먼저 빼낸 뒤 e6-c5로 백의 중앙 폰 체인을 공략합니다."),
    ("B13", "Caro-Kann: Exchange Variation", "카로칸: 익스체인지 변형", ["e4", "c6", "d4", "d5", "exd5", "cxd5"], "폰 구조가 깔끔해지며 양측 모두 마이너리티 어택과 중앙 아웃포스트 싸움을 합니다."),
    ("B18", "Caro-Kann: Classical Variation", "카로칸: 클래식 변형", ["e4", "c6", "d4", "d5", "Nc3", "dxe4", "Nxe4", "Bf5"], "흑이 Bf5로 나이트를 쫓아내며 견고한 킹사이드와 안정적 엔드게임을 지향합니다."),
    ("C00", "French Defense", "프렌치 디펜스", ["e4", "e6", "d4", "d5"], "견고한 폰 체인으로 중앙을 막고 c5 브레이크로 백의 d4 기저를 공략합니다."),
    ("C02", "French Defense: Advance Variation", "프렌치: 어드밴스 변형", ["e4", "e6", "d4", "d5", "e5", "c5"], "백은 공간 우위와 킹사이드 공격, 흑은 c5-Nc6-Qb6로 d4 폰 집중 공략을 노립니다."),
    ("B01", "Scandinavian Defense", "스칸디나비안 디펜스", ["e4", "d5", "exd5", "Qxd5", "Nc3", "Qa5"], "초반부터 중앙 e4 폰을 제거하고 Qa5-c6-Bf5로 단순명쾌한 전개를 합니다."),
    ("D00", "London System", "런던 시스템", ["d4", "d5", "Bf4"], "흑의 응수와 무관하게 d4-Bf4-e3-Nf3-c3 삼각 피라미드로 안정적 플랜을 짭니다."),
    ("D06", "Queen's Gambit", "퀸즈 갬빗", ["d4", "d5", "c4"], "c4로 흑의 d5 중앙 폰을 측면에서 흔들어 중앙 지배력을 확보합니다."),
    ("D30", "Queen's Gambit Declined", "퀸즈 갬빗 거절 (QGD)", ["d4", "d5", "c4", "e6"], "흑이 d5 중앙을 단단히 유지하며 캐슬링 후 c5 또는 e5 해방 수를 노립니다."),
    ("D20", "Queen's Gambit Accepted", "퀸즈 갬빗 수락 (QGA)", ["d4", "d5", "c4", "dxc4"], "흑이 중앙을 내주는 대신 빠른 기물 전개와 c5 반격으로 균형을 찾습니다."),
    ("D10", "Slav Defense", "슬라브 디펜스", ["d4", "d5", "c4", "c6"], "c6로 d5를 지키면서 c8 비숍이 갇히지 않게 유지하는 단단한 방어입니다."),
    ("E60", "King's Indian Defense", "킹즈 인디언 디펜스 (KID)", ["d4", "Nf6", "c4", "g6", "Nc3", "Bg7", "e4", "d6"], "백에게 넓은 중앙을 허용한 뒤 e5 또는 c5 브레이크와 킹사이드 돌격으로 반격합니다."),
    ("B07", "Pirc Defense", "피르츠 디펜스", ["e4", "d6", "d4", "Nf6", "Nc3", "g6"], "중앙을 하이퍼모던하게 비워두고 피앙케토 비숍으로 백 중앙을 역공합니다."),
    ("A10", "English Opening", "잉글리시 오프닝", ["c4"], "측면에서 d5 칸을 통제하며 퀸사이드 공간과 전략적 기동전을 유도합니다."),
]


@lru_cache(maxsize=1)
def _load_presets() -> tuple[OpeningPreset, ...]:
    presets: list[OpeningPreset] = []
    for eco, name_en, name_ko, moves_san, summary_ko in _RAW_OPENINGS:
        board = chess.Board()
        moves_uci: list[str] = []
        canonical_san: list[str] = []
        for san in moves_san:
            move = board.parse_san(san)
            canonical_san.append(board.san(move))
            moves_uci.append(move.uci())
            board.push(move)
        presets.append(
            OpeningPreset(
                eco=eco,
                name_en=name_en,
                name_ko=name_ko,
                moves_san=canonical_san,
                moves_uci=moves_uci,
                fen=board.fen(),
                summary_ko=summary_ko,
            )
        )
    return tuple(presets)


def search_openings(query: str = "", limit: int = 20) -> list[OpeningPreset]:
    presets = _load_presets()
    q = query.strip().lower()
    if not q:
        return list(presets[:limit])

    hits: list[OpeningPreset] = []
    for preset in presets:
        san_str = " ".join(preset.moves_san).lower()
        if (
            q in preset.name_ko.lower()
            or q in preset.name_en.lower()
            or q in preset.eco.lower()
            or q in san_str
            or q in preset.summary_ko.lower()
        ):
            hits.append(preset)
            if len(hits) >= limit:
                break
    return hits


def match_opening(moves_uci: list[str]) -> OpeningPreset | None:
    if not moves_uci:
        return None
    best: OpeningPreset | None = None
    best_len = 0
    for preset in _load_presets():
        n = len(preset.moves_uci)
        if n <= len(moves_uci) and moves_uci[:n] == preset.moves_uci and n > best_len:
            best = preset
            best_len = n
    return best
