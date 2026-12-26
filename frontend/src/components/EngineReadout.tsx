import { AlertTriangle, Cpu, Users } from "lucide-react";
import type { EngineLine, PositionAnalysis } from "../types/chess";

function formatEval(line: EngineLine): string {
  if (line.mate_in !== null && line.mate_in !== undefined) {
    return line.mate_in > 0 ? `#${line.mate_in}` : `-#${Math.abs(line.mate_in)}`;
  }
  if (line.eval_cp === null || line.eval_cp === undefined) return "0.0";
  const val = line.eval_cp / 100;
  return val >= 0 ? `+${val.toFixed(1)}` : val.toFixed(1);
}

export interface EngineReadoutProps {
  analysis: PositionAnalysis | null;
  loading: boolean;
  showSfArrows: boolean;
  showMaiaArrows: boolean;
  onToggleSfArrows: () => void;
  onToggleMaiaArrows: () => void;
  onPickCandidateMove?: (moveUci: string) => void;
}

export function EngineReadout({
  analysis,
  loading,
  showSfArrows,
  showMaiaArrows,
  onToggleSfArrows,
  onToggleMaiaArrows,
  onPickCandidateMove,
}: EngineReadoutProps) {
  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          이중 엔진 분석 {loading && <span className="muted">(계산 중...)</span>}
        </h2>
        <div className="btn-row">
          <button
            type="button"
            onClick={onToggleSfArrows}
            style={{ borderColor: showSfArrows ? "var(--accent)" : undefined }}
          >
            SF 화살표 {showSfArrows ? "ON" : "OFF"}
          </button>
          <button
            type="button"
            onClick={onToggleMaiaArrows}
            style={{ borderColor: showMaiaArrows ? "var(--amber)" : undefined }}
          >
            Maia 화살표 {showMaiaArrows ? "ON" : "OFF"}
          </button>
        </div>
      </div>

      {analysis?.opening && (
        <div style={{ marginBottom: 10, fontSize: "0.86rem" }}>
          <strong>
            {analysis.opening.eco} · {analysis.opening.name_ko}
          </strong>{" "}
          <span className="muted">({analysis.opening.name_en})</span>
          <div className="muted">{analysis.opening.summary_ko}</div>
        </div>
      )}

      <div className="engine-grid">
        <div className="engine-box">
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6, fontWeight: 600 }}>
            <Cpu size={15} /> Stockfish (객관적 최선수)
          </div>
          {!analysis ? (
            <div className="muted">분석 대기 중...</div>
          ) : !analysis.stockfish.available ? (
            <div className="muted">{analysis.stockfish.error || "Stockfish 미설치"}</div>
          ) : analysis.stockfish.lines.length === 0 ? (
            <div className="muted">분석할 합법 수가 없습니다.</div>
          ) : (
            analysis.stockfish.lines.map((line) => (
              <div key={line.rank} className="engine-line">
                <span className="eval-badge">{formatEval(line)}</span>
                <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {line.pv_san.slice(0, 5).join(" ")}
                </span>
                {onPickCandidateMove && (
                  <button
                    type="button"
                    style={{ padding: "1px 6px", fontSize: "0.74rem" }}
                    onClick={() => onPickCandidateMove(line.move_uci)}
                  >
                    비교
                  </button>
                )}
              </div>
            ))
          )}
        </div>

        <div className="engine-box">
          <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6, fontWeight: 600 }}>
            <Users size={15} /> Maia-2 (인간 예측 · Elo {analysis?.maia.elo ?? 1450})
          </div>
          {!analysis ? (
            <div className="muted">예측 대기 중...</div>
          ) : !analysis.maia.available ? (
            <div className="muted">{analysis.maia.error || "Maia-2 미설치"}</div>
          ) : analysis.maia.predictions.length === 0 ? (
            <div className="muted">예측할 합법 수가 없습니다.</div>
          ) : (
            analysis.maia.predictions.map((pred) => (
              <div key={pred.move_uci} className="engine-line">
                <strong>{pred.move_san}</strong>
                <span className="prob-badge">{(pred.probability * 100).toFixed(1)}%</span>
                {onPickCandidateMove && (
                  <button
                    type="button"
                    style={{ padding: "1px 6px", fontSize: "0.74rem" }}
                    onClick={() => onPickCandidateMove(pred.move_uci)}
                  >
                    비교
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {analysis && analysis.tempting_blunders.length > 0 && (
        <div className="blunder-alert">
          <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700, marginBottom: 4 }}>
            <AlertTriangle size={16} /> 사람이 속기 쉬운 함정 수 감지!
          </div>
          {analysis.tempting_blunders.map((b) => (
            <div key={b.move_uci}>
              <strong>{b.move_san}</strong> (Maia 예측 {(b.maia_probability * 100).toFixed(0)}%) → 평가치{" "}
              <strong>-{(b.eval_drop_cp / 100).toFixed(1)}</strong> 하락 (최선: {b.best_move_san}
              {b.refutation_san.length > 0 ? `, 반격: ${b.refutation_san.join(" ")}` : ""})
            </div>
          ))}
        </div>
      )}

      {analysis && analysis.lichess_stats.length > 0 && (
        <div style={{ marginTop: 10, fontSize: "0.8rem" }} className="muted">
          <strong>실전 클럽 통계:</strong>{" "}
          {analysis.lichess_stats
            .slice(0, 4)
            .map((s) => `${s.move_san}(${s.games}판, 백${s.white_win_pct}%)`)
            .join(" · ")}
        </div>
      )}
    </section>
  );
}
