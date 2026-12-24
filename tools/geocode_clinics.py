#!/usr/bin/env python3
"""一般診療所の「おおよその位置」を作る道具。

src/data.js の一般診療所の住所を、Geolonia 住所データ（町・丁目の代表点、CC BY 4.0）に当てはめて
src/clinicPos.js と verification/clinic_geo.json を書き出す。番地までは見ないので、位置は「おおよそ」。
あわせて、正確な位置がわかっている病院で同じ当てはめをして、どのくらいずれるかを表示する。

使い方（リポジトリの一番上で）：
    python3 tools/geocode_clinics.py
"""
import json, math, os, re, subprocess, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://raw.githubusercontent.com/geolonia/japanese-addresses/master/api/ja/"
PREF = "大分県"
CITIES = ["大分市", "別府市", "中津市", "日田市", "佐伯市", "臼杵市", "津久見市", "竹田市", "豊後高田市", "杵築市",
          "宇佐市", "豊後大野市", "由布市", "国東市", "東国東郡姫島村", "速見郡日出町", "玖珠郡九重町", "玖珠郡玖珠町"]
KAN = "〇一二三四五六七八九"


def facilities():
    js = ("const {HOSPITAL_DATA:D}=await import(process.argv[1]);const u=new Map();"
          "for(const h of Object.values(D).flat()) if(!u.has(h.name)) u.set(h.name,h);"
          "console.log(JSON.stringify([...u.values()].filter(h=>h.area!=='県外')));")
    out = subprocess.run(["node", "--input-type=module", "-e", js, os.path.join(ROOT, "src", "data.js")],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def towns():
    t = {}
    for c in CITIES:
        url = BASE + urllib.parse.quote(PREF) + "/" + urllib.parse.quote(c) + ".json"
        with urllib.request.urlopen(url, timeout=60) as r:
            t[c] = json.load(r)
    return t


def kan(n):
    if n < 10: return KAN[n]
    return ("" if n < 20 else KAN[n // 10]) + "十" + (KAN[n % 10] if n % 10 else "")


def norm(s):
    return s.replace("ヶ", "ケ").replace("ヵ", "ケ").replace("之", "ノ").replace("の", "ノ").replace("竈", "竃")


def hav(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def geocode(addr, T):
    addr = addr.replace(PREF, "")
    city = next((c for c in sorted(T, key=len, reverse=True) if addr.startswith(c) or addr.startswith(c.split("郡")[-1])), None)
    if not city: return None
    short = city.split("郡")[-1]
    rest = norm(addr[len(city):] if addr.startswith(city) else addr[len(short):])
    cands = [rest]
    m = re.match(r"^(.*?)(\d+)[-‐－ー丁]", rest)
    if m and int(m.group(2)) < 40:
        cands.insert(0, m.group(1) + kan(int(m.group(2))) + "丁目")
    best = None
    for t in T[city]:
        if t["lat"] is None: continue
        tn = norm(t["town"])
        for alt in (tn, tn.replace("大字", "")):
            if alt and any(c.startswith(alt) for c in cands) and (best is None or len(alt) > best[0]):
                best = (len(alt), t)
    if not best: return None
    # もっと細かい町・丁目が住所に合うのに、その代表点がない → 粗すぎるので使わない
    for x in T[city]:
        xn = norm(x["town"])
        if x["lat"] is None and len(xn) > best[0] and any(c.startswith(xn) or c.startswith(xn.replace("大字", "")) for c in cands):
            return {"unsure": True, "town": best[1]["town"]}
    return {"lat": best[1]["lat"], "lng": best[1]["lng"], "town": city + best[1]["town"]}


def main():
    F, T = facilities(), towns()
    errs, pos, ver = [], {}, {}
    for h in F:
        g = geocode(h["addr"], T)
        if h["type"] == "一般診療所":
            if g and not g.get("unsure"):
                pos[h["name"]] = [round(g["lat"], 6), round(g["lng"], 6)]
                ver[h["name"]] = {"addr": h["addr"], "town": g["town"], "lat": g["lat"], "lng": g["lng"]}
            else:
                ver[h["name"]] = {"addr": h["addr"], "town": None,
                                  "reason": "番地のある丁目の代表地点がない" if g else "町丁目の代表地点が見つからない"}
        elif h.get("lat") is not None and g and not g.get("unsure"):
            errs.append(hav((h["lat"], h["lng"]), (g["lat"], g["lng"])))
    errs.sort()
    n = len(errs)
    print(f"病院{n}件で確かめたずれ：半分は{errs[n // 2]:.2f}km以内、9割は{errs[int(n * 0.9)]:.2f}km以内、最大{errs[-1]:.2f}km")
    print(f"診療所：位置あり{len(pos)}件 / なし{sum(1 for v in ver.values() if v['town'] is None)}件")
    head = open(os.path.join(ROOT, "src", "clinicPos.js"), encoding="utf8").read().split("export const CLINIC_POS = {")[0]
    body = "".join(f"  {json.dumps(k, ensure_ascii=False)}: [{v[0]}, {v[1]}],\n" for k, v in pos.items())
    open(os.path.join(ROOT, "src", "clinicPos.js"), "w", encoding="utf8").write(head + "export const CLINIC_POS = {\n" + body + "};\n")
    json.dump(ver, open(os.path.join(ROOT, "verification", "clinic_geo.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
