// 医療機関データの自動チェック
// 実行：npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { HOSPITAL_DATA } from "../src/data.js";
import { CLINIC_POS, CLINIC_POS_CHECKED } from "../src/clinicPos.js";

const FIXTURE = JSON.parse(fs.readFileSync(new URL("./fixtures/original_lists.json", import.meta.url), "utf8"));
// 原本に載っているが閉院が確認された施設は除いて比較する
const CLOSED = new Set(Object.keys(FIXTURE.closed || {}));
// 改称・病院化などで名前が変わった施設は新しい名前に読み替える
const RENAMED = Object.fromEntries(Object.entries(FIXTURE.renamed || {}).map(([a, b]) => [a, b.to]));
const ORIGINAL = Object.fromEntries(Object.entries(FIXTURE.lists).map(([k, v]) => [k, v.filter((n) => !CLOSED.has(n)).map((n) => RENAMED[n] || n)]));
const nz = (s) => (s || "").normalize("NFKC").replace(/\s+/g, "");

test("掲載施設と並び順が原本（搬送先医療機関リスト）と一致する", () => {
  assert.deepEqual(
    Object.keys(HOSPITAL_DATA).filter((k) => k !== "psychiatric_beds").sort(),
    Object.keys(ORIGINAL).sort(),
    "リストの種類が原本と違う"
  );
  for (const [k, names] of Object.entries(ORIGINAL)) {
    const app = HOSPITAL_DATA[k].map((h) => nz(h.name));
    const org = names.map(nz);
    const missing = org.filter((n) => !app.includes(n));
    const extra = app.filter((n) => !org.includes(n));
    assert.deepEqual({ missing, extra }, { missing: [], extra: [] }, `${k}：原本との差`);
    assert.deepEqual(app, org, `${k}：並び順が原本と違う`);
  }
});

test("精神病床のある救急医療機関は原本P21の3施設", () => {
  assert.deepEqual(HOSPITAL_DATA.psychiatric_beds.map((h) => h.name).sort(),
    ["大分県立病院", "大分大学医学部附属病院", "別府医療センター"].sort());
});

test("値の形が正しい", () => {
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    for (const h of list) {
      const where = `${k} / ${h.name}`;
      assert.ok(h.name && h.city && h.area && h.type, `${where}：名前・市町村・医療圏・種別のどれかが空`);
      if (k.startsWith("light_")) {
        // null＝原本の欄が空欄（記載なし）。×（不可）は false
        for (const f of ["weekdayAvail", "holidayAvail"]) assert.ok([true, false, "partial", null].includes(h[f]), `${where}：${f}=${JSON.stringify(h[f])}`);
      } else {
        assert.ok([true, false, "partial"].includes(h.afterHours), `${where}：afterHours=${JSON.stringify(h.afterHours)}`);
        assert.ok([true, false].includes(h.admitCapable), `${where}：admitCapable=${JSON.stringify(h.admitCapable)}`);
      }
      assert.ok([null, undefined, "○", "△"].includes(h.cath), `${where}：cath=${JSON.stringify(h.cath)}`);
      for (const f of ["note", "extraNote", "weekdayNote", "holidayNote"]) {
        if (h[f] != null) assert.ok(!/^[○△×〇]+$/.test(h[f]), `${where}：${f} に記号だけが入っている（${h[f]}）`);
      }
    }
  }
});

test("病院（診療所以外）は座標があり、九州の範囲内", () => {
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    for (const h of list) {
      if (h.type === "一般診療所" || h.coordVerified === false) continue;
      assert.ok(typeof h.lat === "number" && typeof h.lng === "number", `${k} / ${h.name}：座標なし（確認できない場合は coordVerified:false にする）`);
      assert.ok(h.lat > 32.5 && h.lat < 34.0 && h.lng > 130.3 && h.lng < 132.2, `${k} / ${h.name}：座標が範囲外 ${h.lat},${h.lng}`);
    }
  }
});

test("同じ施設は、どのリストでも住所・座標・市町村が同じ", () => {
  const seen = new Map();
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    for (const h of list) {
      const sig = JSON.stringify([h.addr, h.lat, h.lng, h.city, h.coordVerified ?? null]);
      if (!seen.has(h.name)) seen.set(h.name, { sig, k });
      else assert.equal(sig, seen.get(h.name).sig, `${h.name}：${seen.get(h.name).k} と ${k} で住所/座標が違う`);
    }
  }
});

test("市町村と医療圏の対応が一貫している（全県・県外の区分を除く）", () => {
  const m = new Map();
  for (const list of Object.values(HOSPITAL_DATA)) {
    for (const h of list) {
      if (h.area === "全県") continue;
      if (!m.has(h.city)) m.set(h.city, h.area);
      else assert.equal(h.area, m.get(h.city), `${h.city}：医療圏が ${m.get(h.city)} と ${h.area} に分かれている（${h.name}）`);
    }
  }
});

test("住所が市町村と食い違っていない", () => {
  for (const list of Object.values(HOSPITAL_DATA)) {
    for (const h of list) {
      if (!h.addr || h.area === "県外") continue;
      const city = h.city.replace(/（.*）/, "");
      assert.ok(h.addr.includes(city), `${h.name}：市町村=${h.city} なのに住所=${h.addr}`);
    }
  }
});

test("一般診療所は data.js に座標を持たない（おおよその位置は clinicPos.js に分けて持つ）", () => {
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    for (const h of list) if (h.type === "一般診療所") assert.ok(h.lat == null && h.lng == null, `${k} / ${h.name}：診療所に座標が入っている`);
  }
});

test("原本と実住所で市町村が違う施設は実住所（利用者確認済み）", () => {
  // 原本（搬送先医療機関リスト）は「大分市」と記載。厚生局の医療機関一覧（R8.9.1）では下記の住所のみ。
  const EXPECT = { "時枝内科医院": "宇佐市", "新こどもクリニック": "由布市" };
  for (const list of Object.values(HOSPITAL_DATA)) for (const h of list) if (EXPECT[h.name]) assert.equal(h.city, EXPECT[h.name], h.name);
});

test("閉院した施設は載っていない", () => {
  for (const list of Object.values(HOSPITAL_DATA)) for (const h of list) assert.ok(!CLOSED.has(h.name), `${h.name} は閉院`);
});

test("全施設に電話番号（代表）があり、形が正しい", () => {
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    for (const h of list) assert.match(h.tel || "", /^0\d{1,4}-\d{1,4}-\d{3,4}$/, `${k} / ${h.name}：電話番号 ${h.tel}`);
  }
});
test("同じ施設はどのリストでも電話番号が同じ", () => {
  const m = new Map();
  for (const list of Object.values(HOSPITAL_DATA)) for (const h of list) {
    if (!m.has(h.name)) m.set(h.name, h.tel); else assert.equal(h.tel, m.get(h.name), h.name);
  }
});

// ---- 診療科（参考情報・九州厚生局 大分県R8.9.1／県外R8.12.1）----
import { DEPTS, DEPT_OF, DEPT_MANUAL } from "../src/depts.js";
test("診療科データ：県外を含む全施設にあり、キーが正しい", () => {
  const keys = new Set(DEPTS.map(([k]) => k));
  for (const list of Object.values(HOSPITAL_DATA)) for (const h of list) {
    assert.ok(DEPT_OF[h.name] && DEPT_OF[h.name].length > 0, `${h.name}：診療科データなし`);
    for (const k of DEPT_OF[h.name]) assert.ok(keys.has(k), `${h.name}：不明な診療科キー ${k}`);
  }
  const names = new Set(Object.values(HOSPITAL_DATA).flat().map((h) => h.name));
  for (const n of Object.keys(DEPT_OF)) assert.ok(names.has(n), `診療科データに余分な施設：${n}`);
});
test("診療科データ：代表例（大学・県立は主要科すべて、永冨は神経内科・脳外科）", () => {
  for (const n of ["大分大学医学部附属病院", "大分県立病院"])
    for (const k of ["neuro_med", "neurosurg", "cardio", "cvs", "gi", "surg", "resp", "ortho", "peds", "obgyn", "psy"]) assert.ok(DEPT_OF[n].includes(k), `${n}：${k}`);
  assert.ok(DEPT_OF["永冨脳神経外科病院"].includes("neuro_med") && DEPT_OF["永冨脳神経外科病院"].includes("neurosurg"));
});
test("診療科データ：一覧の折り返し（8文字ごと、語の途中でも改行）を正しく読んでいる", () => {
  const has = (n, k) => DEPT_OF[n].includes(k);
  assert.ok(has("中津市立中津市民病院", "ent"), "中津市民病院：耳／い＝耳鼻咽喉科");
  assert.ok(has("井野辺病院", "ortho") && !has("井野辺病院", "surg"), "井野辺病院：整／外＝整形外科（外科ではない）");
  assert.ok(has("佐伯中央病院", "neurosurg") && has("佐伯中央病院", "neuro_med") && !has("佐伯中央病院", "surg"), "佐伯中央病院：脳／外・神／内");
  assert.ok(!has("日田中央病院", "peds"), "日田中央病院：小／外＝小児外科（小児科ではない）");
  assert.ok(!has("藤島病院", "gi"), "藤島病院：胃／外科＝胃外科（胃腸科ではない）");
  assert.ok(has("大分県済生会日田病院", "cardio"), "済生会日田病院：心臓血管内科＝循環器内科");
});
test("診療科データ：県外の代表例（熊本医療センターは18区分すべて、周産期センターは本体と同じ）", () => {
  assert.equal(DEPT_OF["熊本医療センター"].length, DEPTS.length);
  assert.deepEqual(DEPT_OF["久留米大学病院 総合周産期母子医療センター"], DEPT_OF["久留米大学病院"].filter((k) => k !== "cardio"));
  assert.ok(DEPT_OF["熊本赤十字病院"].includes("er") && DEPT_OF["熊本赤十字病院"].includes("neurosurg"));
});
test("診療科データ：手で足した科（DEPT_MANUAL）は出所つきで、実在の施設・正しいキー", () => {
  const keys = new Set(DEPTS.map(([k]) => k));
  for (const [n, m] of Object.entries(DEPT_MANUAL)) {
    assert.ok(DEPT_OF[n], `${n}：施設がない`);
    assert.ok(m.source && m.source.length > 0, `${n}：出所がない`);
    for (const k of m.add) { assert.ok(keys.has(k), `${n}：不明な診療科キー ${k}`); assert.ok(DEPT_OF[n].includes(k), `${n}：${k}が入っていない`); }
  }
  assert.ok(DEPT_OF["久留米大学病院"].includes("cardio"));
  assert.ok(!DEPT_OF["久留米大学病院 総合周産期母子医療センター"].includes("cardio"), "周産期センターには循環器内科を付けない（本体だけ）");
});

test("診療所のおおよその位置（clinicPos.js）は、一般診療所の名前と一致し、大分県の範囲内", () => {
  const clinics = new Set(Object.values(HOSPITAL_DATA).flat().filter((h) => h.type === "一般診療所").map((h) => h.name));
  for (const [name, [lat, lng]] of Object.entries(CLINIC_POS)) {
    assert.ok(clinics.has(name), `${name}：一般診療所の一覧にない名前`);
    assert.ok(lat > 32.7 && lat < 33.8 && lng > 130.8 && lng < 132.1, `${name}：位置が大分県の外 ${lat},${lng}`);
  }
});

test("位置がない診療所は、理由が verification/clinic_geo.json に残っている", () => {
  const ver = JSON.parse(fs.readFileSync(new URL("../verification/clinic_geo.json", import.meta.url), "utf8"));
  const clinics = new Set(Object.values(HOSPITAL_DATA).flat().filter((h) => h.type === "一般診療所").map((h) => h.name));
  for (const name of clinics) {
    assert.ok(ver[name], `${name}：clinic_geo.json に記録がない`);
    if (!CLINIC_POS[name]) assert.ok(ver[name].town === null && ver[name].reason, `${name}：位置がないのに理由がない`);
  }
});

test("重症系の一覧の診療所は、入院加療可（admitCapable）が true か false のどちらかになっている（初期対応のみの枠に分けるのに使う）", () => {
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    if (k.startsWith("light_")) continue;
    for (const h of list) if (h.type === "一般診療所") assert.ok(typeof h.admitCapable === "boolean", `${k} / ${h.name}：admitCapable が true/false でない`);
  }
});

test("軽症：外傷・熱傷・中毒の診療所は、すべて診療科のデータがある（中毒のとき内科などのない所を別枠に回すのに使う）", () => {
  for (const h of HOSPITAL_DATA.light_trauma) if (h.type === "一般診療所") assert.ok(Array.isArray(DEPT_OF[h.name]) && DEPT_OF[h.name].length > 0, `${h.name}：診療科のデータがない`);
});

test("軽症の一覧の平日・休日（時間外）の可否は ○(true)・△(partial)・×(false)・記載なし(null) のどれか（時間外に△を別枠にするのに使う）", () => {
  for (const [k, list] of Object.entries(HOSPITAL_DATA)) {
    if (!k.startsWith("light_")) continue;
    for (const h of list) for (const f of ["weekdayAvail", "holidayAvail"]) {
      assert.ok([true, false, "partial", null].includes(h[f]), `${k} / ${h.name}：${f} が想定外の値（${h[f]}）`);
    }
  }
});

test("中毒のとき別枠に回る診療所（内科・救急科の届出がない所）は、整形外科・外科・脳神経外科などの診療所だけで、10件", () => {
  const out = HOSPITAL_DATA.light_trauma.filter((h) => h.type === "一般診療所" && !(DEPT_OF[h.name] || []).some((d) => ["im", "er"].includes(d)));
  assert.equal(out.length, 10, out.map((h) => h.name).join("、"));
});

test("番地まで確かめた診療所の位置（CLINIC_POS_CHECKED）は、一般診療所の名前と一致し、出典があり、大分県の範囲内", () => {
  const clinics = new Set(Object.values(HOSPITAL_DATA).flat().filter((h) => h.type === "一般診療所").map((h) => h.name));
  for (const [name, { pos: [lat, lng], source }] of Object.entries(CLINIC_POS_CHECKED)) {
    assert.ok(clinics.has(name), `${name}：一般診療所の一覧にない名前`);
    assert.ok(source && source.length > 5, `${name}：出典がない`);
    assert.ok(lat > 32.7 && lat < 33.8 && lng > 130.8 && lng < 132.1, `${name}：位置が大分県の外 ${lat},${lng}`);
  }
});
