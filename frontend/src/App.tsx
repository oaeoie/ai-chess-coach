import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, Plus, Swords, Trash2 } from "lucide-react";
import { apiClient } from "./api/client";
import type { AppSettings, HealthResponse, Repertoire, Side, SkillTier, UpdateStatusResponse } from "./types/chess";
import { ExploreView } from "./components/ExploreView";
import { DrillView } from "./components/DrillView";

const TIER_OPTIONS: Array<{ id: SkillTier; label: string; rating: number }> = [
  { id: "beginner", label: "초보", rating: 900 },
  { id: "intermediate", label: "중수", rating: 1200 },
  { id: "advanced", label: "고수", rating: 1700 },
];

export function App() {
  const [tab, setTab] = useState<"explore" | "drill">("explore");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [updateStatus, setUpdateStatus] = useState<UpdateStatusResponse | null>(null);
  const [settings, setSettings] = useState<AppSettings>({
    skill_tier: "intermediate",
    user_rating: 1200,
    maia_elo: 1450,
  });
  const [ratingDraft, setRatingDraft] = useState<string>("1200");
  const [maiaDraft, setMaiaDraft] = useState<number>(1450);
  const [bannerError, setBannerError] = useState<string | null>(null);

  const [repertoires, setRepertoires] = useState<Repertoire[]>([]);
  const [activeRepId, setActiveRepId] = useState<number | null>(null);
  const [drillChapterId, setDrillChapterId] = useState<number | null>(null);
  const [exploreSeed, setExploreSeed] = useState<{ movesUci: string[]; fen?: string } | null>(null);

  const [newRepName, setNewRepName] = useState("");
  const [newRepSide, setNewRepSide] = useState<Side>("white");
  const [repError, setRepError] = useState<string | null>(null);
  const newRepDialogRef = useRef<HTMLDialogElement | null>(null);

  const syncSettings = useCallback((next: AppSettings) => {
    setSettings(next);
    setRatingDraft(String(next.user_rating));
    setMaiaDraft(next.maia_elo);
  }, []);

  const loadRepertoires = useCallback(async () => {
    try {
      const list = await apiClient.listRepertoires();
      setRepertoires(list);
      setActiveRepId((prev) => {
        if (prev && list.some((r) => r.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch {
      // ignore initial load failure
    }
  }, []);

  useEffect(() => {
    apiClient.getHealth().then(setHealth).catch(() => {});
    apiClient.getUpdateStatus().then(setUpdateStatus).catch(() => {});
    apiClient.getSettings().then(syncSettings).catch(() => {});
    void loadRepertoires();
  }, [loadRepertoires, syncSettings]);

  async function handleSelectTier(tier: SkillTier) {
    setBannerError(null);
    const preset = TIER_OPTIONS.find((t) => t.id === tier);
    try {
      const updated = await apiClient.updateSettings({
        skill_tier: tier,
        user_rating: preset?.rating,
      });
      syncSettings(updated);
    } catch (err) {
      setBannerError((err as Error).message);
    }
  }

  async function commitRatingDraft() {
    const parsed = Number(ratingDraft.trim());
    if (!ratingDraft.trim() || Number.isNaN(parsed)) {
      setRatingDraft(String(settings.user_rating));
      return;
    }
    const clamped = Math.max(600, Math.min(2200, Math.round(parsed)));
    setRatingDraft(String(clamped));
    if (clamped === settings.user_rating) return;
    setBannerError(null);
    try {
      const updated = await apiClient.updateSettings({ user_rating: clamped });
      syncSettings(updated);
    } catch (err) {
      setBannerError((err as Error).message);
    }
  }

  async function commitMaiaElo(elo: number) {
    if (elo === settings.maia_elo) return;
    setBannerError(null);
    try {
      const updated = await apiClient.updateSettings({ maia_elo: elo });
      syncSettings(updated);
    } catch (err) {
      setBannerError((err as Error).message);
    }
  }

  function openNewRepModal() {
    setNewRepName("");
    setNewRepSide("white");
    setRepError(null);
    const el = newRepDialogRef.current;
    if (!el) return;
    if (typeof el.showModal === "function") el.showModal();
    else el.setAttribute("open", "");
  }

  function closeNewRepModal() {
    const el = newRepDialogRef.current;
    if (!el) return;
    if (typeof el.close === "function") el.close();
    else el.removeAttribute("open");
  }

  async function handleCreateRepertoire(e: React.FormEvent) {
    e.preventDefault();
    setRepError(null);
    try {
      const created = await apiClient.createRepertoire(newRepName, newRepSide);
      closeNewRepModal();
      await loadRepertoires();
      setActiveRepId(created.id);
    } catch (err) {
      setRepError((err as Error).message);
    }
  }

  async function handleDeleteActiveRepertoire() {
    if (!activeRepId) return;
    const target = repertoires.find((r) => r.id === activeRepId);
    const label = target ? `'${target.name}'` : "선택한";
    if (
      typeof window !== "undefined" &&
      !window.confirm(`${label} 레퍼토리를 삭제할까요? 저장된 모든 수순과 복습 기록이 영구 삭제됩니다.`)
    ) {
      return;
    }
    setBannerError(null);
    try {
      await apiClient.deleteRepertoire(activeRepId);
      await loadRepertoires();
    } catch (err) {
      setBannerError((err as Error).message);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand">
            <BookOpen size={18} color="var(--accent)" />
            AI 체스 코치
          </div>

          <div className="nav-tabs" role="tablist" aria-label="메인 모드">
            <button
              type="button"
              role="tab"
              aria-selected={tab === "explore"}
              className={tab === "explore" ? "active" : ""}
              onClick={() => setTab("explore")}
            >
              오프닝 연구
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "drill"}
              className={tab === "drill" ? "active" : ""}
              onClick={() => {
                setDrillChapterId(null);
                setTab("drill");
              }}
            >
              <Swords size={14} style={{ verticalAlign: "middle", marginRight: 4 }} />
              드릴 연습
            </button>
          </div>

          <div className="btn-row">
            <select
              className="select-input"
              aria-label="활성 레퍼토리"
              value={activeRepId ?? ""}
              onChange={(e) => {
                setActiveRepId(e.target.value ? Number(e.target.value) : null);
                setDrillChapterId(null);
                e.currentTarget.blur();
              }}
            >
              {repertoires.length === 0 ? (
                <option value="">연구(레퍼토리) 없음</option>
              ) : (
                repertoires.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.side === "white" ? "♔ 백" : "♚ 흑"} · {r.name} ({r.chapter_count ?? 0}챕터 · {r.node_count}수)
                  </option>
                ))
              )}
            </select>
            <button type="button" onClick={openNewRepModal} title="새 연구(레퍼토리) 만들기">
              <Plus size={14} /> 새 연구
            </button>
            {activeRepId && (
              <button
                type="button"
                className="danger"
                onClick={() => void handleDeleteActiveRepertoire()}
                title="선택한 연구 삭제"
              >
                <Trash2 size={14} />
              </button>
            )}
          </div>
        </div>

        <div className="topbar-right">
          <div className="level-control" title="AI 해설 난이도, Maia 예측 수준, 리체스 통계를 함께 조절합니다">
            <span className="muted">내 수준:</span>
            {TIER_OPTIONS.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`tier-btn ${settings.skill_tier === t.id ? "active" : ""}`}
                onClick={() => void handleSelectTier(t.id)}
              >
                {t.label}
              </button>
            ))}
            <label style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
              <span className="muted">점수</span>
              <input
                type="number"
                className="rating-input"
                min={600}
                max={2200}
                step={50}
                value={ratingDraft}
                onChange={(e) => setRatingDraft(e.target.value)}
                onBlur={() => void commitRatingDraft()}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    void commitRatingDraft();
                  }
                }}
              />
            </label>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 4 }} title="Maia-2 대상 Elo (1100~1900)">
              <span className="muted">Maia</span>
              <input
                type="range"
                min={1100}
                max={1900}
                step={50}
                value={maiaDraft}
                onChange={(e) => setMaiaDraft(Number(e.target.value))}
                onPointerUp={() => void commitMaiaElo(maiaDraft)}
                onKeyUp={() => void commitMaiaElo(maiaDraft)}
                onBlur={() => void commitMaiaElo(maiaDraft)}
                style={{ width: 72 }}
              />
              <span>{maiaDraft}</span>
            </label>
          </div>

          {health && (
            <div className="status-pills">
              <span
                className={`pill ${health.stockfish_available ? "ok" : "warn"}`}
                title={health.stockfish_available ? "Stockfish 연결됨" : health.stockfish_error || "bin/stockfish.exe를 배치하세요"}
              >
                SF {health.stockfish_available ? "ON" : "미설치"}
              </span>
              <span
                className={`pill ${health.maia_available ? "ok" : "warn"}`}
                title={health.maia_available ? "Maia-2 준비됨" : health.maia_error || "pip install maia2 로 설치하세요"}
              >
                Maia {health.maia_available ? "ON" : "미설치"}
              </span>
              <span
                className={`pill ${health.gemini_configured ? "ok" : "warn"}`}
                title={health.gemini_configured ? `모델: ${health.gemini_model}` : ".env에 GEMINI_API_KEY를 설정하세요"}
              >
                Gemini {health.gemini_configured ? "ON" : "키 필요"}
              </span>
              {updateStatus?.update_available && (
                <a
                  href={updateStatus.release_url}
                  target="_blank"
                  rel="noreferrer"
                  className="pill ok"
                  style={{ textDecoration: "none", fontWeight: 600 }}
                  title="앱을 종료한 뒤 start.bat을 다시 실행하거나 update.bat을 실행하면 자동으로 최신 버전이 적용됩니다."
                >
                  새 업데이트 ({updateStatus.latest_sha ?? "latest"}) · 재시작 시 자동 적용
                </a>
              )}
            </div>
          )}
        </div>
      </header>

      {bannerError && (
        <div className="blunder-alert" style={{ margin: "10px 18px 0" }}>
          {bannerError}
        </div>
      )}

      <main style={{ flex: 1 }}>
        {tab === "explore" ? (
          <ExploreView
            repertoires={repertoires}
            activeRepertoireId={activeRepId}
            userRating={settings.user_rating}
            skillTier={settings.skill_tier}
            maiaElo={settings.maia_elo}
            initialPosition={exploreSeed}
            onRepertoireChanged={() => void loadRepertoires()}
            onSelectRepertoire={(repId) => setActiveRepId(repId)}
            onDrillChapter={(repId, chapterId) => {
              setActiveRepId(repId);
              setDrillChapterId(chapterId);
              setTab("drill");
            }}
            onOpenNewStudy={openNewRepModal}
          />
        ) : (
          <DrillView
            repertoires={repertoires}
            activeRepertoireId={activeRepId}
            initialChapterId={drillChapterId}
            userRating={settings.user_rating}
            skillTier={settings.skill_tier}
            maiaElo={settings.maia_elo}
            onJumpToExplore={(movesUci) => {
              setExploreSeed({ movesUci });
              setTab("explore");
            }}
          />
        )}
      </main>

      <dialog ref={newRepDialogRef} aria-labelledby="new-rep-title">
        <h1 id="new-rep-title" style={{ margin: 0, fontSize: "1.05rem" }}>
          새 오프닝 레퍼토리 만들기
        </h1>
        <form onSubmit={handleCreateRepertoire} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <input
            type="text"
            required
            value={newRepName}
            onChange={(e) => setNewRepName(e.target.value)}
            placeholder="예: 이탈리안 게임 (백), 카로칸 (흑)"
            style={{ padding: "7px 10px", background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 7 }}
          />
          <div className="btn-row">
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <input
                type="radio"
                name="side"
                checked={newRepSide === "white"}
                onChange={() => setNewRepSide("white")}
              />
              ♔ 백 (White) 레퍼토리
            </label>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <input
                type="radio"
                name="side"
                checked={newRepSide === "black"}
                onChange={() => setNewRepSide("black")}
              />
              ♚ 흑 (Black) 레퍼토리
            </label>
          </div>
          {repError && <div className="blunder-alert">{repError}</div>}
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button type="button" onClick={closeNewRepModal}>
              취소
            </button>
            <button type="submit" className="primary">
              만들기
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
