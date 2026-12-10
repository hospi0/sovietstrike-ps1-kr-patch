# -*- coding: utf-8 -*-
"""SIDF 묶음 읽기·쓰기 — 'SIDF' + u32 자료 시작 + u32 개수 + (u32 위치, u32 길이)×n (BE), 자료 = 시작 + 위치
  문자열 묶음(*TEXT.IDF): 항목 = ASCII + NUL (길이에 NUL 포함), 빈틈 없이 이어짐, 파일 끝 4바이트 정렬. 0x85 = 말줄임표.
  python tools/sidf.py 파일… → 왕복 검사"""
import struct

ZERO = bytes(1)


def read(d):
    assert d[:4] == b'SIDF'
    base, n = struct.unpack_from('>II', d, 4)
    return [d[base + o:base + o + L] for o, L in (struct.unpack_from('>II', d, 12 + 8 * i) for i in range(n))]


def write(items, align=1):
    n = len(items); base = 12 + 8 * n
    head = bytearray(b'SIDF' + struct.pack('>II', base, n)); body = bytearray(); o = 0
    for it in items:
        if align > 1 and (base + o) % align:                 # 그림 묶음: 항목 시작 정렬
            pad = -(base + o) % align; body += ZERO * pad; o += pad
        head += struct.pack('>II', o, len(it)); body += it; o += len(it)
    out = head + body
    out += ZERO * (4 - len(out) % 4)                         # 끝 정렬: 언제나 1~4 바이트 0 (이미 4배수면 4개, 원본대로)
    return bytes(out)


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    for p in sys.argv[1:]:
        d = open(p, 'rb').read(); it = read(d)
        print(p, len(it), '왕복', write(it) == d)
