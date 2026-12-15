// 道のり（前もって作った表）の自動チェック
// 実行：npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { HOSPITAL_DATA } from "../src/data.js";
import { ROUTE_TABLE } from "../src/routeTable.js";
import { decode, roadRoute, cellOf, byDistance } from "../src/route.js";

// tools/build_route_table.py と同じ詰め方（確認用）
function pack(vals) {
  const out = []; let prev = 0;
  for (const v of vals) {
    let z = v - prev; prev = v;
    z = z >= 0 ? z * 2 : -z * 2 - 1;
    while (z >= 0x80) { out.push((z & 0x7f) | 0x80); z = Math.floor(z / 128); }
    out.push(z);
  }
  return Buffer.from(out).toString("base64");
}
function hav(a, b) {
  const r = (d) => (d * Math.PI) / 180;
  const x = Math.sin(r(b.lat - a.lat) / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(r(b.lng - a.lng) / 2) ** 2;
  return 12742 * Math.atan2(Math.sqrt(x), Math.sqrt(1 - x));
}

test("表の読み出し：小さな表で、マスと病院から正しい値が出る", () => {
  // 2行×3列のマス。道のあるマスは (0,0) (0,2) (1,1) の3つ
  const mask = Buffer.from([0b00010101]).toString("base64");
  const T = { v: 1, made: "test", lat0: 33, lng0: 131, dlat: 0.01, dlng: 0.01, rows: 2, cols: 3, mask,
    hospitals: ["33.5,131.5"], dist: [pack([123, 45, 3000])], time: [pack([200, 61, 4500])] };
  const t = decode(T);
  const h = { lat: 33.5, lng: 131.5 };
  assert.equal(t.cells, 3);
  assert.deepEqual(roadRoute({ lat: 33.005, lng: 131.005 }, h, t), { km: 12.3, min: 20 });
  assert.deepEqual(roadRoute({ lat: 33.005, lng: 131.025 }, h, t), { km: 4.5, min: 6.1 });
  assert.deepEqual(roadRoute({ lat: 33.015, lng: 131.015 }, h, t), { km: 300, min: 450 });
  assert.equal(roadRoute({ lat: 33.005, lng: 131.015 }, h, t), null, "道のないマス");
  assert.equal(roadRoute({ lat: 32.9, lng: 131.005 }, h, t), null, "表の外");
  assert.equal(roadRoute({ lat: 33.005, lng: 131.005 }, { lat: 33.1, lng: 131.1 }, t), null, "表にない病院");
});

test("並べ方：道のりがあれば所要時間順、なければ直線距離順、距離なしは後ろ", () => {
  const a = { name: "A", dist: 2, road: { km: 9, min: 15 } }; // 近いが川向こう
  const b = { name: "B", dist: 4, road: { km: 5, min: 9 } };
  const c = { name: "C", dist: null, road: null };
  assert.deepEqual([c, a, b].sort(byDistance).map((h) => h.name), ["B", "A", "C"]);
  const d = { name: "D", dist: 3, road: null }, e = { name: "E", dist: 1, road: null };
  assert.deepEqual([d, c, e].sort(byDistance).map((h) => h.name), ["E", "D", "C"]);
});

// 距離を出している病院（一般診療所・座標未確定を除く）
const ELIGIBLE = new Map();
for (const l of Object.values(HOSPITAL_DATA)) for (const h of l)
  if (h.lat != null && h.lng != null && h.type !== "一般診療所" && h.coordVerified !== false) ELIGIBLE.set(`${h.lat},${h.lng}`, h);

test("道のりの表：距離を出している病院がすべて入っていて、値が道理に合う", { skip: !ROUTE_TABLE && "表がまだない" }, () => {
  const t = decode(ROUTE_TABLE);
  const missing = [...ELIGIBLE.keys()].filter((k) => !t.hosp.has(k)).map((k) => ELIGIBLE.get(k).name);
  assert.deepEqual(missing, [], "表に入っていない病院（座標を直したら表を作り直す）");
  const T = ROUTE_TABLE;
  let checked = 0;
  for (let r = 0; r < T.rows; r += 7) for (let c = 0; c < T.cols; c += 7) {
    const pos = { lat: T.lat0 + (r + 0.5) * T.dlat, lng: T.lng0 + (c + 0.5) * T.dlng };
    if (cellOf(pos, t) < 0) continue;
    for (const h of ELIGIBLE.values()) {
      const rr = roadRoute(pos, h, t);
      const s = hav(pos, h);
      assert.ok(rr && rr.km > 0 && rr.min > 0, `${h.name}：値がない`);
      // 道のりは直線より短くならない（マスの大きさ・道までの寄り道の分だけ余裕を見る）
      assert.ok(rr.km >= s - 0.8, `${h.name}：道のり${rr.km}km < 直線${s.toFixed(1)}km`);
      // 平均時速が極端でない（2〜90km/h）
      const v = rr.km / (rr.min / 60);
      assert.ok(v > 2 && v < 90, `${h.name}：平均時速${v.toFixed(0)}km/h`);
      checked++;
    }
  }
  assert.ok(checked > 1000, `確かめた組み合わせが少ない（${checked}）`);
});
