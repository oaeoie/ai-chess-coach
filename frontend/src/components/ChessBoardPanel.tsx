import type { CSSProperties } from "react";
import { Chessboard } from "react-chessboard";
import type { Arrow, Square } from "react-chessboard/dist/chessboard/types";
import { ChevronLeft, ChevronRight, RotateCcw, RefreshCw, SkipBack, SkipForward } from "lucide-react";
import type { BoardArrow, Side } from "../types/chess";

const ARROW_COLOR_MAP: Record<BoardArrow["color"], string> = {
  green: "rgba(74, 168, 118, 0.85)",
  blue: "rgba(92, 157, 245, 0.85)",
  amber: "rgba(226, 164, 59, 0.85)",
  red: "rgba(226, 92, 92, 0.88)",
};

export interface ChessBoardPanelProps {
  fen: string;
  orientation: Side;
  arrows?: BoardArrow[];
  highlights?: string[];
  onPieceDrop: (sourceSquare: string, targetSquare: string, piece: string) => boolean;
  onFlip?: () => void;
  onFirst?: () => void;
  onPrev?: () => void;
  onNext?: () => void;
  onLast?: () => void;
  onReset?: () => void;
  canPrev?: boolean;
  canNext?: boolean;
  extraControls?: React.ReactNode;
}

export function ChessBoardPanel({
  fen,
  orientation,
  arrows = [],
  highlights = [],
  onPieceDrop,
  onFlip,
  onFirst,
  onPrev,
  onNext,
  onLast,
  onReset,
  canPrev = false,
  canNext = false,
  extraControls,
}: ChessBoardPanelProps) {
  const customArrows: Arrow[] = arrows.map((a) => [
    a.from_sq as Square,
    a.to_sq as Square,
    ARROW_COLOR_MAP[a.color] ?? ARROW_COLOR_MAP.green,
  ]);

  const customSquareStyles: Record<string, CSSProperties> = {};
  for (const sq of highlights) {
    customSquareStyles[sq] = {
      backgroundColor: "rgba(226, 164, 59, 0.36)",
      boxShadow: "inset 0 0 0 2px rgba(226, 164, 59, 0.85)",
    };
  }

  return (
    <div>
      <div className="board-wrap">
        <Chessboard
          position={fen}
          boardOrientation={orientation}
          onPieceDrop={(src, dst, piece) => onPieceDrop(src, dst, piece)}
          customArrows={customArrows}
          customSquareStyles={customSquareStyles}
          customDarkSquareStyle={{ backgroundColor: "#5d7360" }}
          customLightSquareStyle={{ backgroundColor: "#e8e3d3" }}
          animationDuration={150}
        />
      </div>
      <div className="board-controls">
        <div className="btn-row">
          {onFirst && (
            <button type="button" onClick={onFirst} disabled={!canPrev} aria-label="처음으로" title="처음으로 (↑)">
              <SkipBack size={15} />
            </button>
          )}
          {onPrev && (
            <button type="button" onClick={onPrev} disabled={!canPrev} aria-label="이전 수" title="이전 수 (←)">
              <ChevronLeft size={16} />
            </button>
          )}
          {onNext && (
            <button type="button" onClick={onNext} disabled={!canNext} aria-label="다음 수" title="다음 수 (→)">
              <ChevronRight size={16} />
            </button>
          )}
          {onLast && (
            <button type="button" onClick={onLast} disabled={!canNext} aria-label="끝으로" title="끝으로 (↓)">
              <SkipForward size={15} />
            </button>
          )}
          {onReset && (
            <button type="button" onClick={onReset} title="초기 보드로 비우기">
              <RotateCcw size={15} /> 초기화
            </button>
          )}
          {onFlip && (
            <button type="button" onClick={onFlip} title="보드 뒤집기">
              <RefreshCw size={15} /> 뒤집기
            </button>
          )}
        </div>
        {extraControls && <div className="btn-row">{extraControls}</div>}
      </div>
    </div>
  );
}
