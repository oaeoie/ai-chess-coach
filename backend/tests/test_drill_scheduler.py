from datetime import datetime, timezone
from app.db.database import init_db
from app.db.repertoire_repo import RepertoireRepository
from app.chess_core.drill_scheduler import DrillScheduler


def test_black_repertoire_starts_with_auto_white_move(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("카로칸", "black")
    repo.save_line(rep.id, ["e2e4", "c7c6", "d2d4", "d7d5"], comment_title="중앙 반격")

    scheduler = DrillScheduler(tmp_db_path)
    line = scheduler.select_next_line(rep.id)
    assert line is not None
    assert line.side == "black"
    assert len(line.steps) == 2
    assert len(line.steps[0].opponent_auto_moves) == 1
    assert line.steps[0].opponent_auto_moves[0]["move_uci"] == "e2e4"
    assert line.steps[0].expected_move_uci == "c7c6"
    assert line.steps[1].opponent_auto_moves[0]["move_uci"] == "d2d4"
    assert line.steps[1].expected_move_uci == "d7d5"


def test_alternative_saved_move_does_not_penalize_sm2(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("이탈리안", "white")
    main = repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "c2c3"],
        comment_title="d4 준비",
    )
    repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "d2d3"],
        comment_title="안정",
    )

    scheduler = DrillScheduler(tmp_db_path)
    res = scheduler.grade_attempt(main.id, "d2d3", now=datetime(2026, 12, 26, tzinfo=timezone.utc))
    assert res.outcome == "alternative_saved"
    assert res.sm2_updated is False
    assert "대안" in res.message_ko
    assert res.expected_move_san is None


def test_wrong_move_returns_saved_idea_hint_and_resets_interval(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("이탈리안", "white")
    node = repo.save_line(
        rep.id,
        ["e2e4", "e7e5", "g1f3"],
        comment_title="e5 폰 압박",
        comment_body="나이트 전개와 동시에 e5 폰을 공격합니다.",
    )
    scheduler = DrillScheduler(tmp_db_path)
    now = datetime(2026, 12, 26, tzinfo=timezone.utc)
    res = scheduler.grade_attempt(node.id, "a2a3", now=now)
    assert res.outcome == "wrong"
    assert res.sm2_updated is True
    assert res.hint_title == "e5 폰 압박"
    assert "나이트 전개" in res.hint_body
    assert res.expected_move_san == "Nf3"


def test_promotion_and_castling_move_matching_in_drill(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("특수 드릴", "white")
    promo = repo.save_line(
        rep.id,
        ["a2a4", "b7b5", "a4b5", "a7a6", "b5a6", "b8c6", "a6a7", "a8b8", "a7b8q"],
        comment_title="프로모션",
    )
    scheduler = DrillScheduler(tmp_db_path)
    res = scheduler.grade_attempt(promo.id, "A7B8Q", now=datetime(2026, 12, 26, tzinfo=timezone.utc))
    assert res.outcome == "correct"
    assert res.sm2_updated is True


def test_assisted_retry_advances_without_erasing_sm2_lapse(tmp_db_path):
    init_db(tmp_db_path)
    repo = RepertoireRepository(tmp_db_path)
    rep = repo.create_repertoire("복습 유지 테스트", "white")
    node = repo.save_line(rep.id, ["e2e4", "e7e5", "g1f3"])
    scheduler = DrillScheduler(tmp_db_path)
    now = datetime(2026, 12, 26, tzinfo=timezone.utc)

    wrong = scheduler.grade_attempt(node.id, "a2a3", now=now)
    assert wrong.outcome == "wrong" and wrong.next_due_at == now.isoformat()

    retry = scheduler.grade_attempt(node.id, "g1f3", now=now, assisted=True)
    assert retry.outcome == "correct"
    assert retry.sm2_updated is False
    assert retry.next_due_at == now.isoformat()
