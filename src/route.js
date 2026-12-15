// 道のりの目安（前もって作った表を引く。外部への問い合わせはしない）
// 表：src/routeTable.js（tools/build_route_table.py で作る）。地図データ © OpenStreetMap contributors
import { ROUTE_TABLE } from "./routeTable.js";

function b64bytes(s) {
  if (typeof atob === "function") {
    const bin = atob(s);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  return new Uint8Array(Buffer.from(s, "base64"));
}

// 差分＋可変長で詰めた数の並びを元に戻す
function unpack(s, n) {
  const b = b64bytes(s);
  const out = new Uint32Array(n);
  let p = 0, prev = 0;
  for (let i = 0; i < n; i++) {
    let z = 0, shift = 0, x;
    do { x = b[p++]; z += (x & 0x7f) * 2 ** shift; shift += 7; } while (x & 0x80);
    prev += z % 2 ? -(z + 1) / 2 : z / 2;
    out[i] = prev;
  }
  return out;
}

let _t;
function table() {
  if (_t === undefined) _t = decode(ROUTE_TABLE);
  return _t;
}
export function decode(T) {
  if (!T) return null;
  const mask = b64bytes(T.mask);
  const cellIndex = new Int32Array(T.rows * T.cols).fill(-1);
  let n = 0;
  for (let k = 0; k < T.rows * T.cols; k++) if (mask[k >> 3] & (1 << (k & 7))) cellIndex[k] = n++;
  const hosp = new Map();
  T.hospitals.forEach((key, i) => hosp.set(key, i));
  const cache = new Map();
  const col = (i) => {
    if (!cache.has(i)) cache.set(i, { dist: unpack(T.dist[i], n), time: unpack(T.time[i], n) });
    return cache.get(i);
  };
  return { T, cellIndex, cells: n, hosp, col };
}

// 現在地が表の範囲（道のあるマス）にあるか。あればマスの番号、なければ -1
export function cellOf(pos, t = table()) {
  if (!t || !pos) return -1;
  const { T } = t;
  const r = Math.floor((pos.lat - T.lat0) / T.dlat);
  const c = Math.floor((pos.lng - T.lng0) / T.dlng);
  if (r < 0 || c < 0 || r >= T.rows || c >= T.cols) return -1;
  return t.cellIndex[r * T.cols + c];
}

// 現在地 pos から病院 h までの道のり。{ km, min } か、表の外なら null
export function roadRoute(pos, h, t = table()) {
  if (!t || !pos || h.lat == null || h.lng == null) return null;
  const ci = cellOf(pos, t);
  if (ci < 0) return null;
  const hi = t.hosp.get(`${h.lat},${h.lng}`);
  if (hi === undefined) return null;
  const { dist, time } = t.col(hi);
  return { km: dist[ci] / 10, min: time[ci] / 10 };
}

// 並べ方：道のりの目安（road）があれば所要時間の短い順、なければ直線距離（dist）の近い順。距離を出さない施設は後ろ
export function byDistance(a, b) {
  if (a.road && b.road) return a.road.min - b.road.min || a.road.km - b.road.km;
  if (a.dist != null && b.dist != null) return a.dist - b.dist;
  if (a.dist != null) return -1;
  if (b.dist != null) return 1;
  return 0;
}

export const ROUTE_INFO = ROUTE_TABLE ? { made: ROUTE_TABLE.made } : null;
export { table as routeTable };
