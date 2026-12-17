#!/usr/bin/env python3
"""九州厚生局の一覧の診療科欄（略称まじり・行の途中で折り返し）を、アプリの18区分に分ける。

parse_kouseikyoku.py の出力の depts（語のリスト）を classify(toks) に渡すと、
(区分キーの並び, 語のリスト) を返す。
- 一覧の診療科欄は8文字ごとに語の途中でも折り返される（「整／外」「脳／外」「耳／い」）。
  語のつなぎ方は parse_kouseikyoku.py の dept_tokens() が空白の位置で正確に決める。
  ここで推測でつなぐと「整」「外」を別の語と読み、整形外科を落として外科を誤って付けてしまう（v1.7.9まで）
- 内科：「内」「内科」のほか、「循環器内科」「消化器内科」など〜内科があれば内科に入れる（心療内科は除く）
- 略称（神内・脳外・耳い・ひ 等）は ABBR、正式名（脳神経内科 等）は FULL で判定
- 救命＝救命救急科（福岡県の一覧の略称）は救急科に入れる
- 結果は必ず原文（verification/depts.json の raw）と見比べて確認すること
"""
import re
ABBR = {
 "neuro_med": {"神内","脳内"},
 "neurosurg": {"脳外"},
 "cardio": {"循","循内"},
 "cvs": {"心外"},
 "gi": {"消","胃","消内"},
 "surg": {"外"},
 "resp": {"呼","呼内"},
 "ortho": {"整外"},
 "peds": {"小"},
 "obgyn": {"産","婦","産婦"},
 "uro": {"ひ"},
 "psy": {"精"},
 "plastic": {"形外"},
 "derm": {"皮"},
 "eye": {"眼"},
 "ent": {"耳い"},
 "er": {"救命"},  # 救命＝救命救急科（福岡の一覧で使われる略称）
 "im": {"内"},
}
FULL = {
 "neuro_med": r"(?<!精)(?<!小児)神経内科",
 "neurosurg": r"脳神経外科|脳外科",
 "cardio": r"循環器内科|循環器科|心臓血管内科|心臓内科",
 "cvs": r"心臓血管外科|心臓外科",
 "gi": r"消化器[^|、]*内科|胃腸[^|、]*内科|胃腸科|消化器科|大腸[^|、]*内科|肝臓[^|、]*内科|内視鏡内科",
 "surg": r"(?:^|[|、])外科|消化器外科|一般外科|腹部外科",
 "resp": r"呼吸器[^|、]*内科|呼吸器科",
 "ortho": r"整形外科",
 "peds": r"(?:^|[|、])小児科",
 "obgyn": r"産婦人科|(?:^|[|、])産科|(?:^|[|、])婦人科",
 "uro": r"泌尿器",
 "psy": r"(?:^|[|、])精神科",
 "plastic": r"形成外科",
 "derm": r"(?:^|[|、])皮膚科",
 "eye": r"眼科",
 "ent": r"耳鼻咽喉科|耳鼻いんこう科",
 "er": r"救急科",
 "im": r"(?<!心療)内科",
}
ORDER = ["neuro_med","neurosurg","cardio","cvs","gi","surg","resp","ortho","peds","obgyn","uro","psy","plastic","derm","eye","ent","er","im"]

def classify(toks):
    """toks＝診療科欄の語のリスト（parse_kouseikyoku.py の depts。行の折り返しはつないだもの）"""
    s = "|".join(toks)
    out = set()
    for k in ORDER:
        if any(t in ABBR[k] for t in toks) or re.search(FULL[k], s):
            out.add(k)
    return [k for k in ORDER if k in out], toks
