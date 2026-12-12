"""전국 행정구역(읍·면·동·리) 로컬 인덱스 빌더 — 픽런 v4.5.52

검색용 정적 인덱스(static/addr_index.json)를 다시 만드는 스크립트입니다.
법정동은 분기 1회(행정구역 개편 때)만 바뀌므로 그때 한 번 돌리면 됩니다.

1) 법정동코드 전체자료(행안부 행정표준코드, 무료 공개)
   curl -o kcode.zip -X POST "https://www.code.go.kr/etc/codeFullDown.do" \
        --data "codeseId=%EB%B2%95%EC%A0%95%EB%8F%99%EC%BD%94%EB%93%9C"
   unzip kcode.zip   # '법정동코드 전체자료.txt' (cp949, 탭구분)
2) 행정동 코드 목록(kr-juso/administrationCode, MIT)
   curl -o admincode.tsv \
        https://raw.githubusercontent.com/kr-juso/administrationCode/main/administrationCode.tsv

입력 경로는 아래 LAW/ADM 두 줄을 환경에 맞게 고쳐 주세요.
출력: static/addr_index.json  (~0.9MB · gzip 약 0.17MB)

구조
  {"v":"2026-11-25","p":[부모경로...],"r":[[이름,부모idx,코드,종류],...]}
  종류: h=행정동, d=법정동, e=읍, m=면, r=리
"""
import json, os, collections

HERE = os.path.dirname(os.path.abspath(__file__))
LAW = os.path.join(HERE, "kc", "법정동코드 전체자료.txt")
ADM = os.path.join(HERE, "admincode.tsv")
OUT = os.path.join(HERE, "..", "repo4549", "static", "addr_index.json")

# 검색에서 잡음이 되는 상위 노드(시도·시군구)는 부모 목록으로만 쓰고 결과에는 넣지 않습니다.
parents = []
pindex = {}


def pid(path):
    if path in pindex:
        return pindex[path]
    pindex[path] = len(parents)
    parents.append(path)
    return pindex[path]


rows = []
seen = set()
counts = collections.Counter()

with open(LAW, encoding="cp949") as f:
    header = f.readline()
    for line in f:
        parts = line.rstrip("\r\n").split("\t")
        if len(parts) < 3:
            continue
        code, full, flag = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if flag != "존재":
            continue
        if len(code) != 10 or not code.isdigit():
            continue
        toks = full.split()
        if len(toks) < 3:
            continue                     # 시도 / 시군구
        name = toks[-1]
        tail = code[-2:]
        if tail == "00":
            # 읍·면·동 (법정)
            kind = "e" if name.endswith("읍") else ("m" if name.endswith("면") else "d")
            parent = " ".join(toks[:-1])
        else:
            kind = "r" if name.endswith("리") else "d"
            parent = " ".join(toks[:-1])
        key = (kind, full)
        if key in seen:
            continue
        seen.add(key)
        rows.append([name, pid(parent), code, kind])
        counts[kind] += 1

# 행정동 — 법정동과 이름이 같아도 행정동은 따로 둡니다(숭인제1동 같은 이름이 여기에만 있음).
adm_n = 0
if os.path.exists(ADM):
    with open(ADM, encoding="utf-8") as f:
        f.readline()
        for line in f:
            p = line.rstrip("\r\n").split("\t")
            if len(p) < 6:
                continue
            code, sido, sigungu, dong, _, closed = p[:6]
            if closed.strip():
                continue
            if not dong.strip() or not sigungu.strip():
                continue
            parent = f"{sido} {sigungu}".strip()
            full = f"{parent} {dong}".strip()
            key = ("h", full)
            if key in seen:
                continue
            seen.add(key)
            rows.append([dong.strip(), pid(parent), code.strip(), "h"])
            adm_n += 1
            counts["h"] += 1

data = {"v": "2026-11-25", "p": parents, "r": rows}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

size = os.path.getsize(OUT)
print("rows", len(rows), dict(counts), "parents", len(parents))
print("bytes", size, "→", OUT)
