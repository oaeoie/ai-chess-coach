import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, Plus, Swords, Trash2 } from "lucide-react";
import { apiClient } from "./api/client";
import type { AppSettings, HealthResponse, Repertoire, Side, SkillTier } from "./types/chess";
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
  const [settings, setSettings] = useState<AppSettings>({
    skill_tier: "intermediate",
    user_rating: 1200,
    maia_elo: 1450,
  });
  const [repertoires, setRepertoires] = useState<Repertoire[]>([]);
  const [activeRepId, setActiveRepId] = useState<number | null>(null);
  const [exploreSeed, setExploreSeed] = useState<{ movesUci: string[]; fen?: string } | null>(null);

  const [newRepName, setNewRepName] = useState("");
  const [newRepSide, setNewRepSide] = useState<Side>("white");
  const [repError, setRepError] = useState<string | null>(null);
  const newRepDialogRef = useRef<HTMLDialogElement | null>(null);

  const loadRepertoires = useCallback(async () => {
    try {
      const list = await apiClient.listRepertoires();
      setRepertoires(list);
      setActiveRepId((prev) => {
        if (prev && list.some((r) => r.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch {
      // ignore initial error
    }
  }, []);

  useEffect(() => {
    apiClient.getHealth().then(setHealth).catch(() => {});
    apiClient.getSettings().then(setSettings).catch(() => {});
    void loadRepertoires();
  }, [loadRepertoires]);

  async function handleSelectTier(tier: SkillTier) {
    const preset = TIER_OPTIONS.find((t) => t.id === tier);
    const updated = await apiClient.updateSettings({
      skill_tier: tier,
      user_rating: preset?.rating,
    });
    setSettings(updated);
  }

  async function handleRatingChange(raw: number) {
    if (Number.isNaN(raw)) return;
    const clamped = Math.max(600, Math.min(2200, raw));
    const updated = await apiClient.updateSettings({ user_rating: clamped });
    setSettings(updated);
  }

  async function handleMaiaEloChange(elo: number) {
    const updated = await apiClient.updateSettings({ maia_elo: elo });
    setSettings(updated);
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
    await apiClient.deleteRepertoire(activeRepId);
    await loadRepertoires();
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
              탐구 보드
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "drill"}
              className={tab === "drill" ? "active" : ""}
              onClick={() => setTab("drill")}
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
              onChange={(e) => setActiveRepId(e.target.value ? Number(e.target.value) : null)}
            >
              {repertoires.length === 0 ? (
                <option value="">레퍼토리 없음</option>
              ) : (
                repertoires.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.side === "white" ? "♔ 백" : "♚ 흑"} · {r.name} ({r.node_count}수)
                  </option>
                ))
              )}
            </select>
            <button type="button" onClick={openNewRepModal} title="새 레퍼토리 만들기">
              <Plus size={14} /> 새 레퍼토리
            </button>
            {activeRepId && (
              <button
                type="button"
                className="danger"
                onClick={() => void handleDeleteActiveRepertoire()}
                title="선택한 레퍼토리 삭제"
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
                value={settings.user_rating}
                onChange={(e) => void handleRatingChange(Number(e.target.value))}
              />
            </label>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 4 }} title="Maia-2 대상 Elo (1100~1900)">
              <span className="muted">Maia</span>
              <input
                type="range"
                min={1100}
                max={1900}
                step={50}
                value={settings.maia_elo}
                onChange={(e) => void handleMaiaEloChange(Number(e.target.value))}
                style={{ width: 72 }}
              />
              <span>{settings.maia_elo}</span>
            </label>
          </div>

          {health && (
            <div className="status-pills">
              <span
                className={`pill ${health.stockfish_available ? "ok" : "warn"}`}
                title={health.stockfish_error || "Stockfish 연결됨"}
              >
                SF {health.stockfish_available ? "ON" : "미설치"}
              </span>
              <span
                className={`pill ${health.maia_available ? "ok" : "warn"}`}
                title={health.maia_error || "Maia-2 준비됨"}
              >
                Maia {health.maia_available ? "ON" : "미설치"}
              </span>
              <span
                className={`pill ${health.gemini_configured ? "ok" : "warn"}`}
                title={health.gemini_configured ? `모델: ${health.gemini_model}` : ".env에 GEMINI_API_KEY를 설정하세요"}
              >
                Gemini {health.gemini_configured ? "ON" : "키 필요"}
              </span>
            </div>
          )}
        </div>
      </header>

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
          />
        ) : (
          <DrillView
            repertoires={repertoires}
            activeRepertoireId={activeRepId}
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
