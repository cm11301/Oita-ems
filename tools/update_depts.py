#!/usr/bin/env python3
"""厚生局の一覧（parse_kouseikyoku.py の出力）から、アプリの施設の診療科を作り直す。

使い方: python3 tools/update_depts.py 大分.json [福岡.json 熊本.json ...]
- verification/depts.json の各施設の医療機関番号（code）で一覧の施設を探し、
  原文（raw＝行ごと、tokens＝語ごと）と分類（depts）を書き直す。src/depts.js の DEPT_OF_LIST も同じ内容にする
  （手で足した科 DEPT_MANUAL はそのまま残り、アプリでは DEPT_OF_LIST に重ねて使われる）
- 一覧に見つからない施設は書き換えずに名前を表示する
- 変わった施設と区分を表示するので、原文と見比べて確認すること
"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from classify_depts import classify, ORDER

ROOT = Path(__file__).resolve().parent.parent
VER = ROOT / "verification" / "depts.json"
JS = ROOT / "src" / "depts.js"


def key(code):
    return re.sub(r"[,・]", "", code)


def main(paths):
    by_code = {}
    for p in paths:
        for f in json.load(open(p, encoding="utf-8"))["facilities"]:
            by_code.setdefault(key(f["code"]), []).append(f)
    ver = json.load(open(VER, encoding="utf-8"))
    changed = []
    for name, v in ver["facilities"].items():
        c = key(v["code"])
        cands = by_code.get(c) or by_code.get(c[-7:]) or []  # 大分県分は頭に項番がついている
        if len(cands) != 1:
            print(f"見つからない／特定できない：{name}（{len(cands)}件）")
            continue
        f = cands[0]
        depts, toks = classify(f["depts"])
        if depts != v["depts"]:
            changed.append((name, [k for k in depts if k not in v["depts"]], [k for k in v["depts"] if k not in depts]))
        v["raw"] = f["depts_raw"]
        v["tokens"] = toks
        v["depts"] = depts
    VER.write_text(json.dumps(ver, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    dept_of = {n: v["depts"] for n, v in ver["facilities"].items()}
    js = re.sub(r"const DEPT_OF_LIST = \{.*\};", lambda m: "const DEPT_OF_LIST = " + json.dumps(dept_of, ensure_ascii=False) + ";", js)
    JS.write_text(js, encoding="utf-8")
    for name, add, rem in changed:
        print(f"{name}：追加 {add} 削除 {rem}")
    print(f"変わった施設 {len(changed)} / {len(ver['facilities'])}")


if __name__ == "__main__":
    main(sys.argv[1:])
