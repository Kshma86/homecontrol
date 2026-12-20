import { useEffect, useRef } from "react";

const FACES = ".bunker-masthead, .home-status-card, .home-panel, .home-sensor-card, .home-side-card, .mobile-status-card, .tablet-status-card, .tablet-clock-card";

// Non-overlapping source regions of the photographed transparent damage atlas.
// Each scar is used once across the entire page, rather than once per module.
const SCARS = [
  [15, 10, 585, 530, .10, .018, 225],
  [630, 35, 360, 200, .83, .11, 170],
  [675, 265, 340, 285, .68, .25, 150],
  [0, 545, 495, 165, .06, .36, 210],
  [65, 710, 240, 300, .88, .47, 105],
  [335, 580, 685, 635, .38, .56, 265],
  [0, 1020, 340, 325, .05, .73, 160],
  [390, 1220, 240, 125, .79, .84, 125],
  [510, 1350, 490, 170, .37, .95, 220],
  [65, 1380, 140, 155, .93, .66, 75],
];

// Four photographed brush passes, each used once and underneath existing scars.
const BRUSHES = [
  [10, 270, 740, 250, .14, .085, 640, .24],
  [830, 10, 300, 700, .75, .31, 175, .20],
  [20, 720, 600, 450, .32, .61, 550, .20],
  [600, 800, 640, 330, .72, .88, 610, .24],
];

// Eight different maintenance marks; the last two are old, differently colored
// paint runs. Positions are page coordinates, never a repeated per-card motif.
const EXTRA_MARKS = [
  [0, 0, .52, .035, 230, .85],
  [1, 0, .16, .19, 210, .85],
  [0, 1, .84, .385, 205, .80],
  [1, 1, .10, .50, 260, .52],
  [0, 2, .65, .68, 210, .90],
  [1, 2, .12, .91, 190, .85],
  [0, 3, .92, .16, 185, .72],
  [1, 3, .48, .79, 190, .72],
];

const RUST_MARKS = [
  [0, 0, .90, .025, 245, .95],
  [1, 0, .28, .13, 220, .90],
  [0, 1, .52, .285, 230, .95],
  [1, 1, .05, .43, 220, .85],
  [0, 2, .84, .57, 275, .95],
  [1, 2, .30, .71, 235, .90],
  [0, 3, .70, .91, 220, .90],
  [1, 3, .06, .975, 260, .95],
];

export default function useBunkerSurface() {
  const ref = useRef(null);
  useEffect(() => {
    const board = ref.current?.closest(".home-v2, .home-shell, .mobile-dashboard, .tablet-dashboard");
    if (!board) return;
    const image = new Image();
    const brush = new Image();
    const extra = new Image();
    const rust = new Image();
    let disposed = false;
    let frame = 0;
    let signature = "";
    let textureUrl = "";
    let revision = 0;
    let observer;
    const observed = new Set();

    function clear() {
      revision += 1;
      board.style.removeProperty("--bunker-page-wear");
      board.style.removeProperty("--bunker-page-size");
      delete board.dataset.bunkerWearPatches;
      delete board.dataset.bunkerBrushPasses;
      delete board.dataset.bunkerPaintRuns;
      signature = "";
      if (textureUrl) URL.revokeObjectURL(textureUrl);
      textureUrl = "";
      for (const node of observed) node.style.removeProperty("--bunker-wear-position");
    }

    function paint() {
      frame = 0;
      if (disposed) return;
      if (document.documentElement.dataset.skin !== "bunker") { clear(); return; }
      if (!image.src) {
        image.src = "/skins/bunker-damage-v11.webp";
        brush.src = "/skins/bunker-brush-v12.webp";
        extra.src = "/skins/bunker-extra-wear-v13.webp";
        rust.src = "/skins/bunker-rust-v14.webp";
        return;
      }
      if (![image, brush, extra, rust].every(asset => asset.complete && asset.naturalWidth)) return;
      const bounds = board.getBoundingClientRect();
      const width = Math.ceil(bounds.width), height = Math.ceil(bounds.height);
      if (!width || !height) return;
      const key = `${width}:${height}`;
      if (key !== signature) {
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const context = canvas.getContext("2d");
        if (!context) return;
        const scale = Math.max(.58, Math.min(1.15, width / 1150));
        for (const [sx, sy, sw, sh, px, py, size, opacity] of BRUSHES) {
          const dw = size * scale, dh = dw * sh / sw;
          const x = Math.round((width - dw) * px);
          const y = Math.round((height - dh) * py);
          context.globalAlpha = opacity;
          context.drawImage(brush, sx, sy, sw, sh, x, y, dw, dh);
        }
        context.globalAlpha = 1;
        for (const [sx, sy, sw, sh, px, py, size] of SCARS) {
          const dw = size * scale, dh = dw * sh / sw;
          const x = Math.round((width - dw) * px);
          const y = Math.round((height - dh) * py);
          context.drawImage(image, sx, sy, sw, sh, x, y, dw, dh);
        }
        const ew = extra.naturalWidth / 2, eh = extra.naturalHeight / 4;
        for (const [col, row, px, py, size, opacity] of EXTRA_MARKS) {
          const dw = size * scale, dh = dw * eh / ew;
          const x = Math.round((width - dw) * px);
          const y = Math.round((height - dh) * py);
          context.globalAlpha = opacity;
          context.drawImage(extra, col * ew, row * eh, ew, eh, x, y, dw, dh);
        }
        context.globalAlpha = 1;
        const rw = rust.naturalWidth / 2, rh = rust.naturalHeight / 4;
        for (const [col, row, px, py, size, opacity] of RUST_MARKS) {
          const dw = size * scale, dh = dw * rh / rw;
          const x = Math.round((width - dw) * px);
          const y = Math.round((height - dh) * py);
          context.globalAlpha = opacity;
          context.drawImage(rust, col * rw, row * rh, rw, rh, x, y, dw, dh);
        }
        context.globalAlpha = 1;
        signature = key;
        const currentRevision = ++revision;
        // A short blob URL avoids CSS custom-property size limits on large
        // displays; the actual full-page PNG is kept outside the stylesheet.
        canvas.toBlob(blob => {
          if (disposed || currentRevision !== revision || !blob) return;
          const previousUrl = textureUrl;
          textureUrl = URL.createObjectURL(blob);
          board.style.setProperty("--bunker-page-wear", `url("${textureUrl}")`);
          board.style.setProperty("--bunker-page-size", `${width}px ${height}px`);
          board.dataset.bunkerWearPatches = String(SCARS.length + EXTRA_MARKS.length + RUST_MARKS.length);
          board.dataset.bunkerBrushPasses = String(BRUSHES.length);
          board.dataset.bunkerPaintRuns = "2";
          if (previousUrl) URL.revokeObjectURL(previousUrl);
        }, "image/png");
      }
      for (const node of board.querySelectorAll(FACES)) {
        if (!observed.has(node)) { observer.observe(node); observed.add(node); }
        const rect = node.getBoundingClientRect();
        const value = `${(bounds.left - rect.left).toFixed(2)}px ${(bounds.top - rect.top).toFixed(2)}px`;
        if (node.style.getPropertyValue("--bunker-wear-position") !== value) node.style.setProperty("--bunker-wear-position", value);
      }
      for (const node of observed) if (!node.isConnected) { observer.unobserve(node); observed.delete(node); }
    }

    function schedule() { if (!disposed && !frame) frame = requestAnimationFrame(paint); }
    observer = new ResizeObserver(schedule);
    observer.observe(board);
    const contents = new MutationObserver(schedule);
    contents.observe(board, { childList: true, subtree: true });
    const skin = new MutationObserver(schedule);
    skin.observe(document.documentElement, { attributes: true, attributeFilter: ["data-skin"] });
    image.onload = schedule;
    brush.onload = schedule;
    extra.onload = schedule;
    rust.onload = schedule;
    schedule();
    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      observer.disconnect(); contents.disconnect(); skin.disconnect();
      image.onload = null;
      brush.onload = null;
      extra.onload = null;
      rust.onload = null;
      clear();
    };
  }, []);
  return ref;
}
