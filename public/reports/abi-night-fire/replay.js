"use strict";

const byId = (id) => document.getElementById(id);
const sections = [...document.querySelectorAll(".scan")];
const official = new Set([10, 11, 30, 31]);
const stops = [
  [0, 0, 4],
  [45, 10, 89],
  [103, 24, 110],
  [162, 44, 96],
  [214, 73, 64],
  [250, 143, 8],
  [247, 209, 61],
  [252, 255, 164],
];
let grid,
  frames,
  active = [],
  chosen;

function color(value, key) {
  if (value === null) return "#8596a5";
  const [lo, hi] = key === "difference_k" ? [-5, 45] : [250, 355];
  const u =
    Math.max(0, Math.min(1, (value - lo) / (hi - lo))) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(u));
  const rgb = stops[i].map((c, j) =>
    Math.round(c + (stops[i + 1][j] - c) * (u - i)),
  );
  return "rgb(" + rgb.join(",") + ")";
}

function position(coord, width, height) {
  const [west, south, east, north] = grid.bounds;
  return [
    ((coord[0] - west) / (east - west)) * width,
    ((north - coord[1]) / (north - south)) * height,
  ];
}

function draw(canvas, frame) {
  const box = canvas.getBoundingClientRect();
  const width = Math.round(box.width),
    height = Math.round(box.height);
  if (!width || !height) return;
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.fillStyle = "#263436";
  ctx.fillRect(0, 0, width, height);
  if (!frame || frame.status !== "observed") return;
  const corners = grid.corners.map((p) => position(p, width, height));
  const key = byId("band").value;
  const stride = grid.cols + 1;
  for (let n = 0; n < grid.inside.length; n++) {
    if (!grid.inside[n]) continue;
    const c = Math.floor(n / grid.cols) * stride + (n % grid.cols);
    const vertices = [c, c + 1, c + 1 + stride, c + stride];
    ctx.beginPath();
    ctx.moveTo(...corners[c]);
    for (const v of vertices.slice(1)) ctx.lineTo(...corners[v]);
    ctx.closePath();
    ctx.fillStyle = color(frame[key][n], key);
    ctx.fill();
    ctx.strokeStyle = ctx.fillStyle;
    ctx.lineWidth = 0.5;
    ctx.stroke();
  }
  if (byId("overlay").checked) {
    for (let n = 0; n < frame.fdc_mask.length; n++) {
      if (!official.has(frame.fdc_mask[n])) continue;
      const [x, y] = position(grid.centres[n], width, height);
      ctx.beginPath();
      ctx.arc(x, y, Math.max(2, (width / grid.cols) * 0.32), 0, Math.PI * 2);
      ctx.strokeStyle = "#0c2021";
      ctx.lineWidth = 2.8;
      ctx.stroke();
      ctx.strokeStyle = "#49e4d2";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }
  if (chosen !== undefined) {
    const [x, y] = position(grid.centres[chosen], width, height);
    const r = Math.max(6, (width / grid.cols) * 0.65);
    ctx.strokeStyle = "white";
    ctx.lineWidth = 2;
    ctx.strokeRect(x - r, y - r, r * 2, r * 2);
    ctx.strokeStyle = "#101718";
    ctx.lineWidth = 0.8;
    ctx.strokeRect(x - r - 1, y - r - 1, r * 2 + 2, r * 2 + 2);
  }
}

function formatK(value) {
  return value === null ? "无有效读数" : value.toFixed(2) + " K";
}

function update() {
  if (!grid) return;
  active = frames.filter((f) => f.hour_utc === Number(byId("hour").value));
  byId("peak").disabled = active[1]?.peak_pixel == null;
  const delta = byId("band").value === "difference_k";
  byId("low").textContent = delta ? "≤ −5 K" : "≤ 250 K";
  byId("high").textContent = delta ? "≥ 45 K" : "≥ 355 K";
  sections.forEach((s, i) => {
    const f = active[i];
    draw(s.querySelector("canvas"), f);
    if (!f || f.status !== "observed") {
      s.querySelector(".time").textContent = "登记扫描缺失";
      s.querySelector(".stats").textContent = "";
      return;
    }
    s.querySelector(".time").textContent =
      f.local_start.slice(0, 19).replace("T", " ") + " PST";
    const n = f.counts;
    s.querySelector(".stats").textContent =
      "温差 ≥15 K 有 " +
      n.at_least_15k +
      " 个像元 · 两通道有效 " +
      n.paired_valid +
      "/" +
      n.inside +
      " · NOAA 圈标 " +
      n.fdc_processed_or_saturated +
      " 个";
  });
  const cell = byId("cell");
  if (chosen === undefined) {
    cell.textContent = "点选图中的像元，可读取温度、通道质量码和业务产品标记。";
    return;
  }
  const [lon, lat] = grid.centres[chosen];
  const row = grid.first_row + Math.floor(chosen / grid.cols),
    col = grid.first_col + (chosen % grid.cols);
  const lines = [
    lat.toFixed(3) +
      "°N，" +
      (-lon).toFixed(3) +
      "°W · ABI 行 " +
      row +
      "，列 " +
      col +
      "（从零计）",
  ];
  active.forEach((f, i) => {
    if (f.status !== "observed") return;
    lines.push(
      (i ? "事发当夜" : "前夜") +
        "　3.9 µm " +
        formatK(f.c07_k[chosen]) +
        "，11.2 µm " +
        formatK(f.c14_k[chosen]) +
        "，温差 " +
        formatK(f.difference_k[chosen]) +
        "；DQF " +
        f.c07_dqf[chosen] +
        "/" +
        f.c14_dqf[chosen] +
        "，FDC " +
        (f.fdc_mask[chosen] ?? "缺测"),
    );
  });
  cell.replaceChildren(
    ...lines.map((line) => {
      const span = document.createElement("span");
      span.style.display = "block";
      span.textContent = line;
      return span;
    }),
  );
}

function cornerIds(i) {
  const k = i + Math.floor(i / grid.cols),
    s = grid.cols + 1;
  return [k, k + 1, k + 1 + s, k + s];
}

function insideCell(x, y, vertices) {
  let positive = false,
    negative = false;
  for (let j = 0; j < 4; j++) {
    const [ax, ay] = vertices[j],
      [bx, by] = vertices[(j + 1) % 4];
    const d = (bx - ax) * (y - ay) - (by - ay) * (x - ax);
    positive ||= d > 1e-10;
    negative ||= d < -1e-10;
  }
  return !(positive && negative);
}

for (const section of sections) {
  const canvas = section.querySelector("canvas");
  new ResizeObserver(update).observe(canvas);
  canvas.addEventListener("click", (e) => {
    if (!grid) return;
    const box = canvas.getBoundingClientRect(),
      [w, s, t, n] = grid.bounds;
    const x = w + ((e.clientX - box.left) / box.width) * (t - w),
      y = n - ((e.clientY - box.top) / box.height) * (n - s);
    const k = grid.inside.findIndex(
      (ok, i) =>
        ok &&
        insideCell(
          x,
          y,
          cornerIds(i).map((j) => grid.corners[j]),
        ),
    );
    chosen = k >= 0 ? k : undefined;
    update();
  });
  canvas.addEventListener("keydown", (e) => {
    if (!grid) return;
    const step = {
      ArrowLeft: -1,
      ArrowRight: 1,
      ArrowUp: -grid.cols,
      ArrowDown: grid.cols,
    }[e.key];
    if (!step) return;
    e.preventDefault();
    if (chosen === undefined) {
      chosen = grid.inside.findIndex(Boolean);
      update();
      return;
    }
    const next = chosen + step;
    if (
      grid.inside[next] &&
      (Math.abs(step) !== 1 ||
        Math.floor(next / grid.cols) === Math.floor(chosen / grid.cols))
    )
      chosen = next;
    update();
  });
}
["hour", "band", "overlay"].forEach((id) =>
  byId(id).addEventListener("change", update),
);
byId("peak").addEventListener("click", () => {
  chosen = active[1]?.peak_pixel ?? undefined;
  update();
});
fetch("scans.json")
  .then((r) => {
    if (!r.ok) throw Error(r.status);
    return r.json();
  })
  .then((data) => {
    grid = data.grid;
    frames = data.frames;
    update();
  })
  .catch(() => {
    byId("error").textContent =
      "扫描数据读取失败。可以打开六帧科学图查看全部时刻。";
  });
