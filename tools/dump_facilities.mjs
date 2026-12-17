// アプリに載っている医療機関を施設ごとに1件ずつ書き出す（照合ツール用）
// 使い方: node tools/dump_facilities.mjs > tools/out/app_facilities.json
import { HOSPITAL_DATA } from "../src/data.js";
const m = new Map();
for (const arr of Object.values(HOSPITAL_DATA)) for (const h of arr) if (!m.has(h.name)) m.set(h.name, { name: h.name, area: h.area, city: h.city, type: h.type, addr: h.addr, tel: h.tel });
console.log(JSON.stringify([...m.values()], null, 1));
