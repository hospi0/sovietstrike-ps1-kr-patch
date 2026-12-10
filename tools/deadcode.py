# -*- coding: utf-8 -*-
"""실행 파일에서 «아무도 안 부르는» 함수 덩이 찾기(코드 동굴 후보, 2026-12-09)
  덩이 = jr ra(+지연 슬롯) 다음부터 다음 jr ra 까지. 참조 = 실행 파일·모든 *.OVL·*.BIN 의 jal/j 대상, 32비트 포인터, lui+addiu 쌍, 실행 파일 안 분기 대상.
  python tools/deadcode.py [최소 바이트]"""
import os, sys, struct, glob
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = 0x80010000


def main(minb=512):
    exe = open(os.path.join(ROOT, 'work', 'disc0', 'SLUS_000.61'), 'rb').read()[0x800:]
    blobs = [exe] + [open(f, 'rb').read() for f in glob.glob(os.path.join(ROOT, 'work', 'disc0', 'DATA', '*.OVL')) + glob.glob(os.path.join(ROOT, 'work', 'disc0', 'DATA', '*.BIN'))]
    refs = set()
    for blob in blobs:
        Wb = [struct.unpack_from('<I', blob, i)[0] for i in range(0, len(blob) - 3, 4)]
        for i, w in enumerate(Wb):
            if w >> 26 in (2, 3): refs.add(0x80000000 | ((w & 0x3FFFFFF) << 2))
            if 0x80010000 <= w < 0x80080000: refs.add(w)
            if w >> 26 == 0xF:
                rt = (w >> 16) & 31
                for j in range(i + 1, min(i + 16, len(Wb))):
                    v = Wb[j]
                    if v >> 26 in (9, 0x23, 0x21, 0x25, 0x24, 0x2B, 0x29, 0x28, 0x0D) and (v >> 21) & 31 == rt:
                        lo = v & 0xFFFF
                        if v >> 26 != 0x0D and lo & 0x8000: lo -= 0x10000
                        refs.add((((w & 0xFFFF) << 16) + lo) & 0xFFFFFFFF); break
    W = [struct.unpack_from('<I', exe, i)[0] for i in range(0, len(exe), 4)]
    for i, w in enumerate(W):
        if w >> 26 in (1, 4, 5, 6, 7) or (w >> 26 in (0x14, 0x15, 0x16, 0x17)):
            off = w & 0xFFFF; off -= 0x10000 if off & 0x8000 else 0
            refs.add(B + 4 * i + 4 + off * 4)
    ends = [B]
    for i, w in enumerate(W):
        if w == 0x03E00008: ends.append(B + 4 * i + 8)
    out = []
    for s, e in zip(ends, ends[1:]):
        if e - s >= minb and not any(s <= r < e for r in refs if s <= r < e):
            out.append((e - s, s, e))
    return sorted(out, reverse=True)


if __name__ == '__main__':
    for n, s, e in main(int(sys.argv[1]) if len(sys.argv) > 1 else 512)[:30]:
        print('%08X~%08X %5d B' % (s, e, n))
