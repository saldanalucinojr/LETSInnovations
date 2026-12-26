// Makes QR codes in the browser, with no library (ISO/IEC 18004: byte mode, error correction M).
// shortcut: versions 1 to 9, so at most 180 bytes. Add rows to BLOCKS, and a 16-bit length from version 10, for longer text.

// Per version: error correction bytes per block, then the data bytes of each block.
const BLOCKS = [null, [10, [16]], [16, [28]], [26, [44]], [18, [32, 32]], [24, [43, 43]], [16, [27, 27, 27, 27]], [18, [31, 31, 31, 31]], [22, [38, 38, 39, 39]], [22, [36, 36, 36, 37, 37]]];
const ALIGN = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46]];
const MASKS = [(r, c) => (r + c) % 2, (r) => r % 2, (r, c) => c % 3, (r, c) => (r + c) % 3, (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2,
  (r, c) => ((r * c) % 2) + ((r * c) % 3), (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2, (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2];

/* ---------- Reed-Solomon error correction over GF(256) ---------- */
const EXP = [], LOG = [];
for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x > 255) x ^= 0x11d; }
const mul = (a, b) => (a && b ? EXP[(LOG[a] + LOG[b]) % 255] : 0);
function errorBytes(data, n) {
  let gen = [1];
  for (let i = 0; i < n; i++) gen = [...gen, 0].map((g, k) => g ^ (k ? mul(gen[k - 1], EXP[i]) : 0));
  const rest = [...data, ...Array(n).fill(0)];
  for (let i = 0; i < data.length; i++) { const lead = rest[i]; gen.forEach((g, k) => { rest[i + k] ^= mul(g, lead); }); }
  return rest.slice(data.length);
}
/** value followed by its check bits, for the format and version areas */
function withCheck(value, poly, bits) {
  let rest = value << bits;
  for (let i = 31 - Math.clz32(rest || 1); i >= bits; i--) if ((rest >> i) & 1) rest ^= poly << (i - bits);
  return (value << bits) | rest;
}

function codewords(text) {
  const bytes = [...new TextEncoder().encode(text)];
  const version = BLOCKS.findIndex((b) => b && b[1].reduce((n, x) => n + x, 0) >= bytes.length + 2);
  if (version < 0) throw new Error("Text is too long for a QR code");
  const [ecLength, sizes] = BLOCKS[version], total = sizes.reduce((n, x) => n + x, 0);
  // 4-bit mode (0100), 8-bit length, the bytes, a 4-bit end mark: every byte is shifted by half a byte
  const half = [4, bytes.length >> 4, bytes.length & 15, ...bytes.flatMap((b) => [b >> 4, b & 15]), 0];
  const data = [];
  for (let i = 0; i < half.length; i += 2) data.push((half[i] << 4) | half[i + 1]);
  for (let pad = 0xec; data.length < total; pad ^= 0xec ^ 0x11) data.push(pad);
  let at = 0;
  const blocks = sizes.map((n) => data.slice(at, (at += n))), checks = blocks.map((b) => errorBytes(b, ecLength));
  const weave = (list) => Array.from({ length: Math.max(...list.map((b) => b.length)) }, (_, i) => list.filter((b) => i < b.length).map((b) => b[i])).flat();
  return { version, all: [...weave(blocks), ...weave(checks)] };
}

/** How hard a grid is to scan: long runs, 2x2 blocks, finder look-alikes and uneven dark share all add points. */
function penalty(m) {
  const n = m.length;
  let points = 0, dark = 0;
  for (const get of [(a, b) => m[a][b], (a, b) => m[b][a]]) for (let a = 0; a < n; a++) {
    const line = Array.from({ length: n }, (_, b) => +get(a, b)).join("");
    for (const [run] of line.matchAll(/0{5,}|1{5,}/g)) points += run.length - 2;
    for (let i = 0; i + 11 <= n; i++) if (["10111010000", "00001011101"].includes(line.slice(i, i + 11))) points += 40;
  }
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    dark += +m[r][c];
    if (r && c && m[r][c] === m[r - 1][c] && m[r][c] === m[r][c - 1] && m[r][c] === m[r - 1][c - 1]) points += 3;
  }
  return points + Math.floor(Math.abs((dark * 100) / (n * n) - 50) / 5) * 10;
}

/** The QR code of a text, as rows of true (dark) and false (light), without the empty border. */
export function qrMatrix(text) {
  const { version, all } = codewords(text), n = 17 + 4 * version;
  const fixed = Array.from({ length: n }, () => Array(n).fill(null));
  const square = (row, col, reach, isDark) => {
    for (let r = -reach; r <= reach; r++) for (let c = -reach; c <= reach; c++) if (fixed[row + r]?.[col + c] !== undefined) fixed[row + r][col + c] = isDark(Math.max(Math.abs(r), Math.abs(c)));
  };
  for (const [r, c] of [[3, 3], [3, n - 4], [n - 4, 3]]) square(r, c, 4, (d) => d !== 2 && d !== 4);
  for (const r of ALIGN[version]) for (const c of ALIGN[version]) if (fixed[r][c] === null) square(r, c, 2, (d) => d !== 1);
  for (let i = 8; i < n - 8; i++) fixed[6][i] = fixed[i][6] = i % 2 === 0;
  if (version >= 7) {
    const bits = withCheck(version, 0x1f25, 12);
    for (let i = 0; i < 18; i++) fixed[Math.floor(i / 3)][(i % 3) + n - 11] = fixed[(i % 3) + n - 11][Math.floor(i / 3)] = !!((bits >> i) & 1);
  }
  const build = (mask) => {
    const m = fixed.map((row) => [...row]);
    const bits = withCheck(mask, 0x537, 10) ^ 0x5412; // level M is 00, so only the mask number is written
    for (let i = 0; i < 15; i++) {
      const on = !!((bits >> i) & 1);
      m[i < 6 ? i : i < 8 ? i + 1 : n - 15 + i][8] = on;
      m[8][i < 8 ? n - 1 - i : i < 9 ? 7 : 14 - i] = on;
    }
    m[n - 8][8] = true;
    let i = 0;
    for (let right = n - 1, up = true; right > 0; right -= 2, up = !up) {
      if (right === 6) right--; // the timing column
      for (let k = 0; k < n; k++) for (const c of [right, right - 1]) {
        const r = up ? n - 1 - k : k;
        if (m[r][c] !== null) continue;
        m[r][c] = !!(((all[i >> 3] ?? 0) >> (7 - (i & 7))) & 1) !== (MASKS[mask](r, c) === 0);
        i++;
      }
    }
    return m;
  };
  return MASKS.map((_, mask) => build(mask)).map((m) => [penalty(m), m]).reduce((a, b) => (b[0] < a[0] ? b : a))[1];
}

/** Draw the code with its 4-module empty border, black on white in every theme so that all scanners read it. */
export function qrCanvas(text, scale = 8) {
  const m = qrMatrix(text), canvas = document.createElement("canvas"), g = canvas.getContext("2d");
  canvas.width = canvas.height = (m.length + 8) * scale;
  g.fillStyle = "#fff";
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.fillStyle = "#000";
  m.forEach((row, r) => row.forEach((on, c) => { if (on) g.fillRect((c + 4) * scale, (r + 4) * scale, scale, scale); }));
  return canvas;
}
