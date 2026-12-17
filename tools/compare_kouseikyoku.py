#!/usr/bin/env python3
"""アプリの医療機関（県内）を、九州厚生局の新しい一覧と照らし合わせる。

使い方:
  python3 tools/parse_kouseikyoku.py 新しい一覧.pdf tools/out/kk_new.json
  node tools/dump_facilities.mjs > tools/out/app_facilities.json
  python3 tools/compare_kouseikyoku.py tools/out/kk_new.json tools/out/app_facilities.json [tools/out/kk_old.json]
結果は tools/out/kouseikyoku_report.md に書く（電話・住所・名称・現存/休止の違い、一覧から消えた施設）。
- 施設の対応づけは verification/official.json の医療機関番号。番号で見つからなければ名称で探す
- 住所はアプリ側を手で整えた表記にしているので、旧一覧（第3引数）があれば「一覧どうしの差」で判定する
"""
import json, os, re, sys, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
n = lambda s: unicodedata.normalize("NFKC", s or "").replace(" ", "").replace("\u3000", "")
dg = lambda s: re.sub(r"\D", "", s or "")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main(new_p, app_p, old_p=None):
    new = load(new_p); app = load(app_p)
    old = load(old_p) if old_p else None
    off = load(os.path.join(ROOT, "verification", "official.json"))
    by_code = {f["code"]: f for f in new["facilities"]}
    by_name = {}
    for f in new["facilities"]:
        by_name.setdefault(n(f["name"]), []).append(f)
    old_by_code = {f["code"]: f for f in old["facilities"]} if old else {}
    rows, gone, same = [], [], 0
    for h in app:
        if h.get("area") == "県外":
            continue
        o = off.get(h["name"])
        if not o or not o.get("code"):  # アプリ側で名前を変えた施設（例：クリニック→病院）は正式名称で探す
            o = next((v for v in off.values() if v and v.get("code") and n(v.get("off_name")) == n(h["name"])), o)
        if not o or not o.get("code"):
            gone.append((h, None, "照合用の医療機関番号がない")); continue
        code = o["code"][-9:]
        f = by_code.get(code)
        how = "番号"
        if not f:
            cand = by_name.get(n(o["off_name"]), [])
            if len(cand) == 1:
                f, how = cand[0], "名称（番号が変わった）"
        if not f:
            gone.append((h, o, "新しい一覧に番号も名称も見つからない")); continue
        diffs = []
        if dg(f["tel"]) != dg(h.get("tel")):
            diffs.append(("電話", h.get("tel"), f["tel"]))
        base_addr = old_by_code[code]["addr"] if code in old_by_code else o.get("off_addr")
        if n(f["addr"]) != n(base_addr):
            diffs.append(("住所", h.get("addr"), f["addr"]))
        base_name = old_by_code[code]["name"] if code in old_by_code else o.get("off_name")
        if n(f["name"]) != n(base_name):
            diffs.append(("正式名称", base_name, f["name"]))
        if "現存" not in f["kind"]:
            diffs.append(("状態", "現存", f["kind"]))
        if how != "番号":
            diffs.append(("医療機関番号", code, f["code"]))
        if diffs:
            rows.append((h, f, diffs))
        else:
            same += 1
    out = os.path.join(ROOT, "tools", "out"); os.makedirs(out, exist_ok=True)
    L = [f"# 厚生局一覧との照合（{new['title'][:60]}）", "",
         f"- 照合した県内施設：{same + len(rows) + len(gone)}（違いなし {same}、違いあり {len(rows)}、見つからない {len(gone)}）", ""]
    if rows:
        L += ["## 違いあり", "", "| 施設（アプリの名前） | 項目 | アプリ／旧 | 新しい一覧 |", "|---|---|---|---|"]
        for h, f, ds in rows:
            for k, a, b in ds:
                L.append(f"| {h['name']} | {k} | {a} | {b} |")
        L.append("")
    if gone:
        L += ["## 新しい一覧で見つからない（閉院・休止・番号変更の可能性）", ""]
        for h, o, why in gone:
            L.append(f"- {h['name']}：{why}")
        L.append("")
    with open(os.path.join(out, "kouseikyoku_report.md"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main(*sys.argv[1:4])
