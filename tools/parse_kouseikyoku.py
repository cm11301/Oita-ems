#!/usr/bin/env python3
"""九州厚生局「コード内容別医療機関一覧表（医科）」PDF を読み取り、施設ごとの JSON にする。

使い方: python3 tools/parse_kouseikyoku.py 一覧.pdf 出力.json
出力: {"title": 見出し, "facilities": [{code, name, addr, zip, tel, kind, beds, depts_raw}, ...]}
- code は医療機関番号（例 "01,1021,9"）。項番は含めない
- addr は所在地の原文（全角数字は半角に）。照合用に normalize_addr() も用意
- depts_raw は診療科欄の行ごとの語（病床種別・病床数は除く）
列の位置は令和8年の様式（A4横）で確認したもの。様式が変わったら COLS を見直す。
"""
import json, re, sys, unicodedata
import pdfplumber

COLS = {  # x0 の範囲（ポイント）
    "code": (0, 145), "name": (145, 250), "addr": (250, 368), "tel": (368, 455),
    "kaisetsu": (455, 535), "kanri": (535, 615), "shitei": (615, 686),
    "dept": (686, 776), "biko": (776, 900),
}
# 医療機関番号：大分・熊本は 01,1021,9 型（熊本は「・」区切り）、福岡は 021,003,9 型。
# 頭に項番がくっつくので、末尾から取る。
CODE_RE = re.compile(r"(\d{2}[,・]\d{4}[,・]\d|\d{3},\d{3},\d)$")
TEL_RE = re.compile(r"^0[\d\-()]{8,13}$")  # 097-569-1021 / 0978(72)3001 / 0570-034577 など
BED_TYPES = {"一般", "療養", "精神", "結核", "感染"}
# 病床の行（「一般　　 82」「一般（感染）」「　　　 4」など、病床の種類と数だけの行）
BED_LINE_RE = re.compile(r"^(?:\s|一般|療養|精神|結核|感染|（感染）|\d)+$")


def col_of(x):
    for k, (a, b) in COLS.items():
        if a <= x < b:
            return k
    return None


def lines_of(chars):
    """文字を行（top がほぼ同じ）ごとにまとめ、行ごとに語（空白で区切る）の配列を返す"""
    rows = []
    for c in sorted(chars, key=lambda c: (round(c["top"]), c["x0"])):
        if rows and abs(rows[-1][0] - c["top"]) < 3:
            rows[-1][1].append(c)
        else:
            rows.append([c["top"], [c]])
    out = []
    for _, cs in rows:
        cs.sort(key=lambda c: c["x0"])
        words, cur, last = [], "", None
        for c in cs:
            t = c["text"]
            if t.isspace():
                if cur:
                    words.append(cur); cur = ""
                last = None
                continue
            if last is not None and c["x0"] - last > 4 and cur:
                words.append(cur); cur = ""
            cur += t
            last = c["x1"]
        if cur:
            words.append(cur)
        out.append(words)
    return out


def z2h(s):
    return unicodedata.normalize("NFKC", s)


def parse(path):
    facs, title = [], None
    with pdfplumber.open(path) as pdf:
        for p in pdf.pages:
            chars = p.chars
            if title is None:
                head = "".join(c["text"] for c in sorted([c for c in chars if c["top"] < 75], key=lambda c: (round(c["top"]), c["x0"])))
                title = re.sub(r"\s+", " ", head).strip()
            body = [c for c in chars if c["top"] > 122]
            # 施設の始まり＝医療機関番号の行
            codecol = lines_with_top([c for c in body if col_of(c["x0"]) == "code"])
            starts = []
            for top, text in codecol:
                m = CODE_RE.search(text.replace(" ", ""))
                if m:
                    starts.append((top, m.group(1)))
            for i, (top, code) in enumerate(starts):
                end = starts[i + 1][0] - 2 if i + 1 < len(starts) else 10_000
                blk = [c for c in body if top - 2 <= c["top"] < end]
                cols = {}
                for c in blk:
                    k = col_of(c["x0"])
                    if k:
                        cols.setdefault(k, []).append(c)
                L = {k: lines_of(v) for k, v in cols.items()}
                name = "".join("".join(w) for w in L.get("name", []))
                addr_lines = ["".join(w) for w in L.get("addr", [])]
                zip_ = addr_lines[0] if addr_lines and addr_lines[0].startswith("〒") else ""
                addr = "".join(addr_lines[1:] if zip_ else addr_lines)
                tel = ""
                for w in L.get("tel", []):
                    s = "".join(w)
                    if TEL_RE.match(s):
                        tel = re.sub(r"[()]", "-", s).rstrip("-"); break
                depts, beds = [], []
                for w in L.get("dept", []):
                    keep = []
                    j = 0
                    while j < len(w):
                        t = w[j]
                        if t in BED_TYPES:
                            beds.append(t)
                            if j + 1 < len(w) and w[j + 1].isdigit():
                                beds[-1] += " " + w[j + 1]; j += 1
                        elif t.isdigit():
                            beds.append(t)
                        else:
                            keep.append(t)
                        j += 1
                    depts.append(keep)
                tokens = dept_tokens(cols.get("dept", []))
                kind = "".join("".join(w) for w in L.get("biko", []))
                facs.append({"code": code, "name": name, "zip": z2h(zip_), "addr": z2h(addr),
                             "tel": tel, "kind": kind, "beds": beds, "depts_raw": depts,
                             "depts": tokens})
    return {"title": title, "facilities": facs}


def dept_tokens(chars):
    """診療科欄を語のリストにする（行の折り返しをまたいだ語も正しくつなぐ）。

    この欄は全角8文字ごとに機械的に折り返されていて、語の途中でも改行される（例「循環／器内科」「整／外」）。
    語の区切りの全角空白は行頭・行末にもそのまま残るので、
    行を空白も含めてそのままつなぎ、空白で区切れば元の語に戻る。
    病床の行（「一般　　 82」など）は区切りとして扱う。
    """
    rows = []
    for c in sorted(chars, key=lambda c: (round(c["top"]), c["x0"])):
        if rows and abs(rows[-1][0] - c["top"]) < 3:
            rows[-1][1].append(c)
        else:
            rows.append([c["top"], [c]])
    text = ""
    for _, cs in rows:
        cs.sort(key=lambda c: c["x0"])
        line = "".join(c["text"] for c in cs)
        if BED_LINE_RE.match(line):
            text += "\n"
            continue
        text += line
    return [t for t in re.split(r"\s+", text) if t]


def lines_with_top(chars):
    rows = []
    for c in sorted(chars, key=lambda c: (round(c["top"]), c["x0"])):
        if rows and abs(rows[-1][0] - c["top"]) < 3:
            rows[-1][1] += c["text"]
        else:
            rows.append([c["top"], c["text"]])
    return rows


def normalize_addr(s):
    """住所の表記ゆれをそろえる（丁目・番地・号 → ハイフン、全角→半角、空白除去）"""
    s = z2h(s).replace(" ", "")
    s = re.sub(r"(\d+)丁目", r"\1-", s)
    s = re.sub(r"(\d+)番地の?", r"\1-", s)
    s = re.sub(r"(\d+)番", r"\1-", s)
    s = re.sub(r"(\d+)号", r"\1", s)
    s = re.sub(r"-+$", "", s)
    s = re.sub(r"-+", "-", s)
    return s


if __name__ == "__main__":
    res = parse(sys.argv[1])
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(res["title"], len(res["facilities"]), "施設")
