#!/usr/bin/env python3
"""道のりの表（src/routeTable.js）を作る。

使い方：
  python3 tools/build_route_table.py 地図データ.osm.pbf [--cell 0.5]

  地図データ … オープンストリートマップ（OSM）の地図データ。大分県全域と、県外の搬送先
               （福岡・熊本の一部）を含むもの（例：Geofabrik の kyushu-latest.osm.pbf）。
  --cell     … マス目の一辺（km）。既定 0.5

やっていること：
  1. 地図データから車の通れる道を取り出し、道ごとの種類（高速・国道・県道・生活道路…）から
     普通車の目安の速さを決めて「道の網」を作る（一方通行も守る）
  2. 大分市の範囲をマス目に分け、マスの中心にいちばん近い道の点を出発点にする
     （近くに道がないマス＝海・山の中は表に入れない）
  3. 搬送先の病院（アプリで距離を出している病院）ごとに、全部のマスからの
     「いちばん早く着く道順」の道のり（km）と所要時間（分）を計算する
  4. 結果を小さく詰めて src/routeTable.js に書き出す

必要なもの：Python 3 と osmium（pip install osmium）。
"""
import argparse, base64, heapq, json, math, subprocess, sys, datetime, os

# 表の範囲：大分市（市の外周を少し広めに囲む四角）
BBOX = dict(lat_min=33.03, lat_max=33.34, lng_min=131.43, lng_max=131.93)
# 道を読み込む範囲：大分県全域＋県外の搬送先（北九州・久留米・熊本）まで
LOAD_BBOX = dict(lat_min=32.70, lat_max=33.95, lng_min=130.40, lng_max=132.10)
SNAP_MAX_KM = 0.3          # マスの中心からこれより遠くに道がなければ、そのマスは表に入れない
HOSP_SNAP_MAX_KM = 0.4     # 病院の位置からこれより遠くに道がなければエラー（座標の確認が必要）

# 道の種類ごとの普通車の目安の速さ（km/h）。信号・交差点での減速も込みのおおよその値
SPEED = {
    "motorway": 80, "motorway_link": 45, "trunk": 50, "trunk_link": 40,
    "primary": 40, "primary_link": 30, "secondary": 35, "secondary_link": 30,
    "tertiary": 30, "tertiary_link": 25, "unclassified": 25, "residential": 20,
    "living_street": 10, "service": 15, "road": 20,
}
NO_ACCESS = {"no", "private"}


def hav(la1, lo1, la2, lo2):
    r = math.radians
    a = math.sin(r(la2 - la1) / 2) ** 2 + math.cos(r(la1)) * math.cos(r(la2)) * math.sin(r(lo2 - lo1) / 2) ** 2
    return 12742 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def in_box(lat, lng, b):
    return b["lat_min"] <= lat <= b["lat_max"] and b["lng_min"] <= lng <= b["lng_max"]


def speed_of(tags):
    hw = tags.get("highway")
    v = SPEED.get(hw)
    if v is None:
        return None
    ms = tags.get("maxspeed", "")
    if ms.isdigit():
        # 制限速度がわかる道は、制限速度の8割を上限にする
        v = min(v, max(10, int(ms) * 0.8))
    return v


def load_graph(path):
    import osmium
    ways = []
    used = set()
    for w in osmium.FileProcessor(path, osmium.osm.WAY):
        t = w.tags
        hw = t.get("highway")
        if hw not in SPEED:
            continue
        if t.get("access") in NO_ACCESS or t.get("motor_vehicle") in NO_ACCESS or t.get("motorcar") in NO_ACCESS:
            continue
        if t.get("area") == "yes":
            continue
        refs = [n.ref for n in w.nodes]
        ow = t.get("oneway")
        if hw in ("motorway", "motorway_link") and ow is None:
            ow = "yes"
        if t.get("junction") == "roundabout" and ow is None:
            ow = "yes"
        ways.append((refs, speed_of(t), ow))
        used.update(refs)
    coords = {}
    for n in osmium.FileProcessor(path, osmium.osm.NODE):
        if n.id in used and n.location.valid():
            lat, lng = n.location.lat, n.location.lon
            if in_box(lat, lng, LOAD_BBOX):
                coords[n.id] = (lat, lng)
    idx = {}
    lat_l, lng_l = [], []
    def nid(ref):
        i = idx.get(ref)
        if i is None:
            i = idx[ref] = len(lat_l)
            lat_l.append(coords[ref][0]); lng_l.append(coords[ref][1])
        return i
    # 逆向きの網（病院から出発して、各点から病院までを一度に求めるため）
    radj = []
    def add(u, v, km, mins):
        while len(radj) <= max(u, v):
            radj.append([])
        radj[v].append((u, km, mins))
    for refs, sp, ow in ways:
        for a, b in zip(refs, refs[1:]):
            if a not in coords or b not in coords:
                continue
            u, v = nid(a), nid(b)
            km = hav(*coords[a], *coords[b])
            mins = km / sp * 60
            if ow in ("yes", "true", "1"):
                add(u, v, km, mins)
            elif ow == "-1":
                add(v, u, km, mins)
            else:
                add(u, v, km, mins); add(v, u, km, mins)
    while len(radj) < len(lat_l):
        radj.append([])
    return lat_l, lng_l, radj


class Snapper:
    """いちばん近い道の点を探す（約1kmのます目で区切って探す）"""
    def __init__(self, lat_l, lng_l, ok):
        self.lat, self.lng = lat_l, lng_l
        self.g = {}
        for i in range(len(lat_l)):
            if ok[i]:
                self.g.setdefault((int(lat_l[i] / 0.01), int(lng_l[i] / 0.01)), []).append(i)

    def near(self, lat, lng, max_km):
        ky, kx = int(lat / 0.01), int(lng / 0.01)
        best, bd = None, max_km
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for i in self.g.get((ky + dy, kx + dx), ()):
                    d = hav(lat, lng, self.lat[i], self.lng[i])
                    if d < bd:
                        best, bd = i, d
        return best, bd


def largest_component(radj, n):
    """いちばん大きくつながった道の網だけを使う（離れ小島の道に吸い付かないように）"""
    und = [[] for _ in range(n)]
    for v in range(n):
        for u, _, _ in radj[v]:
            und[u].append(v); und[v].append(u)
    comp = [-1] * n
    sizes = []
    for s in range(n):
        if comp[s] != -1:
            continue
        c = len(sizes); comp[s] = c; st = [s]; k = 0
        while st:
            x = st.pop(); k += 1
            for y in und[x]:
                if comp[y] == -1:
                    comp[y] = c; st.append(y)
        sizes.append(k)
    big = max(range(len(sizes)), key=lambda c: sizes[c])
    return [c == big for c in comp]


def dijkstra(radj, src, ok):
    n = len(radj)
    t = [math.inf] * n
    d = [math.inf] * n
    t[src] = 0.0; d[src] = 0.0
    pq = [(0.0, src)]
    while pq:
        tv, v = heapq.heappop(pq)
        if tv > t[v]:
            continue
        dv = d[v]
        for u, km, mins in radj[v]:
            nt = tv + mins
            if nt < t[u]:
                t[u] = nt; d[u] = dv + km
                heapq.heappush(pq, (nt, u))
    return t, d


def hospitals():
    """アプリで距離を出している病院（一般診療所・座標未確認を除く）を、座標ごとに1つにまとめる"""
    out = subprocess.run(["node", "-e", """
import('./src/data.js').then(({HOSPITAL_DATA}) => {
  const m = new Map();
  for (const l of Object.values(HOSPITAL_DATA)) for (const h of l)
    if (h.lat != null && h.lng != null && h.type !== '一般診療所' && h.coordVerified !== false)
      m.set(h.lat + ',' + h.lng, [h.lat, h.lng, h.name]);
  console.log(JSON.stringify([...m.values()]));
});"""], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def varints(vals):
    """前の値との差を、小さな数ほど短くなる形で詰める"""
    out = bytearray(); prev = 0
    for v in vals:
        z = v - prev; prev = v
        z = (z << 1) if z >= 0 else ((-z << 1) - 1)
        while z >= 0x80:
            out.append((z & 0x7F) | 0x80); z >>= 7
        out.append(z)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("osm")
    ap.add_argument("--cell", type=float, default=0.5)
    ap.add_argument("--out", default="src/routeTable.js")
    ap.add_argument("--hospitals", help="（確認用）病院の一覧 JSON [[緯度,経度,名前],...]。省略時は src/data.js から")
    ap.add_argument("--bbox", help="（確認用）表の範囲 緯度下,緯度上,経度左,経度右")
    a = ap.parse_args()
    if a.bbox:
        v = [float(x) for x in a.bbox.split(",")]
        BBOX.update(lat_min=v[0], lat_max=v[1], lng_min=v[2], lng_max=v[3])

    lat_l, lng_l, radj = load_graph(a.osm)
    n = len(lat_l)
    ok = largest_component(radj, n)
    print(f"道の点 {n:,}（つながった網 {sum(ok):,}）", file=sys.stderr)
    snap = Snapper(lat_l, lng_l, ok)

    lat0, lng0 = BBOX["lat_min"], BBOX["lng_min"]
    dlat = a.cell / 111.0
    dlng = a.cell / (111.0 * math.cos(math.radians((BBOX["lat_min"] + BBOX["lat_max"]) / 2)))
    rows = math.ceil((BBOX["lat_max"] - lat0) / dlat)
    cols = math.ceil((BBOX["lng_max"] - lng0) / dlng)
    cells = []      # (マス番号, 道の点, 中心から道までのkm)
    for r in range(rows):
        for c in range(cols):
            i, dk = snap.near(lat0 + (r + 0.5) * dlat, lng0 + (c + 0.5) * dlng, SNAP_MAX_KM)
            if i is not None:
                cells.append((r * cols + c, i, dk))
    print(f"マス {rows}×{cols}、うち道のあるマス {len(cells):,}", file=sys.stderr)

    hs = json.load(open(a.hospitals, encoding="utf-8")) if a.hospitals else hospitals()
    keys, dist_cols, time_cols = [], [], []
    for lat, lng, name in hs:
        i, dk = snap.near(lat, lng, HOSP_SNAP_MAX_KM)
        if i is None:
            sys.exit(f"病院の近くに道が見つからない：{name}（{lat},{lng}）")
        t, d = dijkstra(radj, i, ok)
        dc, tc = [], []
        for _, ci, ck in cells:
            if math.isinf(t[ci]):
                sys.exit(f"道がつながっていない：{name}")
            km = d[ci] + ck + dk                      # 出発点・病院から道までの分も足す
            mins = t[ci] + (ck + dk) / 20 * 60        # 道までの分は時速20kmとみなす
            dc.append(round(km * 10))                  # 0.1km単位
            tc.append(round(mins * 10))                # 0.1分単位
        keys.append(f"{lat},{lng}")
        dist_cols.append(dc); time_cols.append(tc)
        print(f"  {name}", file=sys.stderr)

    mask = bytearray((rows * cols + 7) // 8)
    for k, _, _ in cells:
        mask[k >> 3] |= 1 << (k & 7)
    b64 = lambda b: base64.b64encode(bytes(b)).decode()
    table = {
        "v": 1,
        "made": datetime.date.today().isoformat(),
        "source": os.path.basename(a.osm),
        "lat0": lat0, "lng0": lng0, "dlat": dlat, "dlng": dlng, "rows": rows, "cols": cols,
        "mask": b64(mask),
        "hospitals": keys,
        "dist": [b64(varints(c)) for c in dist_cols],
        "time": [b64(varints(c)) for c in time_cols],
    }
    with open(a.out, "w", encoding="utf-8") as f:
        f.write("// 自動生成：python3 tools/build_route_table.py（手で書き換えない）\n")
        f.write("// 道のりの表。地図データ © OpenStreetMap contributors（ODbL）\n")
        f.write("export const ROUTE_TABLE = " + json.dumps(table, ensure_ascii=False) + ";\n")
    print(f"{a.out} {os.path.getsize(a.out)/1024/1024:.2f} MB", file=sys.stderr)


if __name__ == "__main__":
    main()
