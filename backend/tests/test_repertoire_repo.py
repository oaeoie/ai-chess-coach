import pytest
from app.db.database import init_db
from app.db.repertoire_repo import RepertoireRepository


def _find_node(nodes, target_id):
    for node in nodes:
        if node.id == target_id:
            return node
        found = _find_node(node.children, target_id)
        if found is not None:
            return found
    return None


def test_save_line_merges_prefix_and_allows_multiple_user_moves(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("이탈리안", "white")
    n1 = repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3"],
        comment_title="d4 준비",
        comment_body="중앙 장악",
    )
    n2 = repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "d2d3"],
        comment_title="안정적 전개",
    )
    assert n1.priority == 0
    assert n2.priority == 1
    assert n1.parent_id == n2.parent_id

    # Reorder alternative to main line
    reordered = repo.reorder_node(n2.id, 0)
    assert reordered[0].id == n2.id and reordered[0].priority == 0
    assert reordered[1].id == n1.id and reordered[1].priority == 1


def test_save_line_rejects_custom_fen(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("이탈리안", "white")
    with pytest.raises(ValueError, match="1수"):
        repo.save_line(rep.id, ["e2e4"], start_fen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")


def test_transposition_badge_populated_without_merging_nodes(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("트랜스포지션 테스트", "white")
    a = repo.save_line(rep.id, ["d2d4", "d7d5", "c2c4", "e7e6", "b1c3"])
    b = repo.save_line(rep.id, ["c2c4", "e7e6", "b1c3", "d7d5", "d2d4"])
    assert a.id != b.id
    tree = repo.get_tree(rep.id)
    node_a = _find_node(tree, a.id)
    node_b = _find_node(tree, b.id)
    assert node_a is not None and node_b is not None
    assert b.id in node_a.transposition_node_ids
    assert a.id in node_b.transposition_node_ids


def test_pgn_import_strips_clock_tags_and_rejects_custom_fen_pgn(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("카로칸", "black")
    pgn = '1. e4 {[%clk 0:09:59]} c6 {카로칸 시작} 2. d4 d5 (2... g6) *'
    added = repo.import_pgn(rep.id, pgn)
    assert added >= 4
    exported = repo.export_pgn(rep.id)
    assert "카로칸 시작" in exported
    assert "[%clk" not in exported
    assert "g6" in exported

    with pytest.raises(ValueError, match="초기 포지션"):
        repo.import_pgn(rep.id, '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n\n1. e4 *')


def test_special_moves_castling_en_passant_and_promotion_roundtrip(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("특수 수 테스트", "white")
    # Italian with O-O
    castle_leaf = repo.save_line(rep.id, ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "e1g1"])
    assert castle_leaf.move_san == "O-O"
    assert castle_leaf.move_uci == "e1g1"

    # Quick line with en passant: 1.e4 a6 2.e5 d5 3.exd6
    ep_leaf = repo.save_line(rep.id, ["e2e4", "a7a6", "e4e5", "d7d5", "e5d6"])
    assert ep_leaf.move_san == "exd6"

    # Quick line with promotion: 1.f4 e5 2.g4 Qh4#? No, build fast promotion: 1.a4 b5 2.axb5 a6 3.bxa6 Nc6 4.a7 Rb8 5.axb8=Q
    promo_leaf = repo.save_line(
        rep.id,
        ["a2a4", "b7b5", "a4b5", "a7a6", "b5a6", "b8c6", "a6a7", "a8b8", "a7b8q"],
    )
    assert promo_leaf.move_san == "axb8=Q"
    assert promo_leaf.move_uci == "a7b8q"

    exported = repo.export_pgn(rep.id)
    assert "O-O" in exported
    assert "axb8=Q" in exported


def test_delete_node_compacts_sibling_priorities(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("우선순위 테스트", "white")
    n1 = repo.save_line(rep.id, ["e2e4", "e7e5", "g1f3"])
    n2 = repo.save_line(rep.id, ["e2e4", "e7e5", "b1c3"])
    assert n1.priority == 0 and n2.priority == 1

    assert repo.delete_node(n1.id) is True
    n3 = repo.save_line(rep.id, ["e2e4", "e7e5", "f2f4"])
    tree = repo.get_tree(rep.id)
    siblings = tree[0].children[0].children
    assert [(s.move_uci, s.priority) for s in siblings] == [("b1c3", 0), ("f2f4", 1)]
    assert n3.priority == 1


def test_import_pgn_is_atomic_on_later_invalid_game(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("원자성 테스트", "white")
    mixed_pgn = (
        '1. e4 e5 2. Nf3 *\n\n'
        '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n\n1. e4 *'
    )
    with pytest.raises(ValueError, match="초기 포지션"):
        repo.import_pgn(rep.id, mixed_pgn)
    assert repo.get_tree(rep.id) == []
