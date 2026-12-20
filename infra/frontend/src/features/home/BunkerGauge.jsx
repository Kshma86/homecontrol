import React, { useId } from "react";

// Decorative companion to the existing, accessible numeric readout. CSS shows
// these instruments only in Bunker; other skins keep their original layout.
export default function BunkerGauge({ value, min = 0, max = 100, unit = "%", label }) {
  const instrumentId = useId().replace(/:/g, "");
  const valid = typeof value === "number" && Number.isFinite(value);
  const fraction = valid ? Math.max(0, Math.min(1, (value - min) / (max - min))) : null;
  const intervals = unit === "C" ? 7 : 5;
  const subdivisions = intervals * 5;
  const point = (fraction, radius) => {
    const angle = Math.PI * (1 - fraction);
    return [110 + Math.cos(angle) * radius, 105 - Math.sin(angle) * radius];
  };
  return (
    <div className={`bunker-instrument ${valid ? "" : "unavailable"}`} aria-hidden="true">
      <svg viewBox="0 0 220 132" focusable="false" style={{ "--bunker-dial-metal": `url(#${instrumentId}-metal)`, "--bunker-dial-paper": `url(#${instrumentId}-paper)`, "--bunker-dial-glass": `url(#${instrumentId}-glass)` }}>
        <defs>
          <linearGradient id={`${instrumentId}-metal`} x1="0" y1="0" x2="0.7" y2="1">
            <stop stopColor="#f3d9a0" /><stop offset=".14" stopColor="#8c713e" /><stop offset=".26" stopColor="#d9b36b" /><stop offset=".48" stopColor="#69532c" /><stop offset=".72" stopColor="#c8a05a" /><stop offset="1" stopColor="#4b391e" />
          </linearGradient>
          <radialGradient id={`${instrumentId}-paper`} cx=".48" cy=".6" r=".65">
            <stop stopColor="#f5e6b8" /><stop offset=".7" stopColor="#dfc68b" /><stop offset="1" stopColor="#9b763d" />
          </radialGradient>
          <linearGradient id={`${instrumentId}-glass`} x2=".3" y2="1">
            <stop stopColor="#fff9da" stopOpacity=".23" /><stop offset=".48" stopColor="#fff9da" stopOpacity="0" /><stop offset=".51" stopColor="#fff9da" stopOpacity=".08" /><stop offset="1" stopColor="#07110c" stopOpacity=".12" />
          </linearGradient>
        </defs>
        <path className="bunker-dial-seat" d="M 4 113 A 106 106 0 0 1 216 113 L 216 125 L 4 125 Z" />
        <path className="bunker-dial-rim" d="M 8 111 A 102 102 0 0 1 212 111 L 212 121 L 8 121 Z" />
        <path className="bunker-dial-face" d="M 15 110 A 95 95 0 0 1 205 110 L 205 114 L 15 114 Z" />
        {Array.from({ length: subdivisions + 1 }, (_, index) => {
          const [x1, y1] = point(index / subdivisions, index % 5 === 0 ? 77 : 86);
          const [x2, y2] = point(index / subdivisions, 90);
          return <line className="bunker-dial-tick" key={index} x1={x1} y1={y1} x2={x2} y2={y2} strokeWidth={index % 5 === 0 ? 1.8 : .8} />;
        })}
        {Array.from({ length: intervals + 1 }, (_, index) => {
          const [x, y] = point(index / intervals, 65);
          return <text className="bunker-dial-number" key={index} x={x} y={y + 4}>{Math.round(min + (max - min) * index / intervals)}</text>;
        })}
        <text className="bunker-dial-unit" x="110" y="81">{unit === "C" ? "°C" : unit}</text>
        {valid && <g className="bunker-dial-needle" transform={`rotate(${fraction * 180 - 90} 110 105)`}>
          <path d="M 107 109 L 110 26 L 113 109 L 110 116 Z" />
        </g>}
        <circle className="bunker-dial-hub" cx="110" cy="105" r="6" />
        <path className="bunker-dial-glass" d="M 15 110 A 95 95 0 0 1 205 110 L 205 114 L 15 114 Z" />
        <path d="M 19 98 A 92 92 0 0 1 194 64" fill="none" stroke="#fff0c4" strokeWidth="1" opacity=".4" />
        <text className="bunker-dial-caption" x="110" y="129">{valid ? label : "NO DATA"}</text>
      </svg>
    </div>
  );
}
