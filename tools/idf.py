# -*- coding: utf-8 -*-
"""PS1 IDF 묶음(2026-12-09 확인, 리틀 엔디언) — 덩이 줄: 꼬리표 4 B('taDI' = 자료, 'TLDI' = 목록) + u32 길이(머리 포함) + 내용.
  글 묶음(*TEXT.IDF): taDI = 문자열(NUL 끝) 이어짐, TLDI = u32 개수 + (u32 위치, u32 0)×개수.
  python tools/idf.py 파일… → 덩이 목록·항목 수"""
import struct, sys


def chunks(d):
    i = 0; out = []
    while i + 8 <= len(d):
        tag = d[i:i + 4]; n = struct.unpack_from('<I', d, i + 4)[0]
        out.append((tag, d[i + 8:i + n])); i += n          # 길이 = 머리 8 B 포함
    return out


def strings(d):
    """글 묶음 → [bytes(NUL 뺀)]"""
    ch = dict(chunks(d))
    dat = ch[b'taDI']; lst = ch[b'TLDI']
    n = struct.unpack_from('<I', lst, 0)[0]
    offs = [struct.unpack_from('<I', lst, 4 + 8 * k)[0] for k in range(n)]
    return [dat[o:dat.index(b'\0', o)] for o in offs]


if __name__ == '__main__':
    for p in sys.argv[1:]:
        d = open(p, 'rb').read()
        print(p, [(t, len(c)) for t, c in chunks(d)][:8])
