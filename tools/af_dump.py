# -*- coding: utf-8 -*-
"""PS1 DATA/*.AF? (FAPG 맵별 소리 묶음) → work/voice/af/<이름>_<조각>.wav  (2026-12-09)
  머리: 'FAPG', u32 크기, u16 0, u16 n, u16 ?, u16 머리 길이?, u32 ?, 조각마다 6 B (u16 율?, u16 ?, u16 바이트 시작) — 자료 = SPU ADPCM(16 B 블록)
  python tools/af_dump.py [율]"""
import os, glob, struct, sys, wave
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = [(0, 0), (60, 0), (115, -52), (98, -55), (122, -60)]


def spu(b):
    out = []; s1 = s2 = 0
    for i in range(0, len(b) - 15, 16):
        sh, fl = b[i] & 15, b[i] >> 4; fl = min(fl, 4); f0, f1 = F[fl]
        for j in range(28):
            n = (b[i + 2 + j // 2] >> (4 * (j & 1))) & 15
            if n >= 8: n -= 16
            v = (n << 12) >> sh
            v += (s1 * f0 + s2 * f1 + 32) >> 6
            v = max(-32768, min(32767, v)); out.append(v); s2, s1 = s1, v
        if b[i + 1] & 1 and i > 0: pass
    return np.array(out, '<i2')


def main(rate=None):
    od = os.path.join(ROOT, 'work', 'voice', 'af'); os.makedirs(od, exist_ok=True)
    for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'disc0', 'DATA', '*.AF?'))):
        d = open(p, 'rb').read(); n = struct.unpack_from('<H', d, 10)[0]
        E = [struct.unpack_from('<HHH', d, 0x14 + 6 * k) for k in range(n)]
        hl = 0x14 + 6 * n; hl = (hl + 15) & ~15
        body = d[hl:]; st = [e[2] for e in E] + [len(body)]
        nm = os.path.basename(p).replace('.', '_')
        for k in range(n):
            pcm = spu(body[st[k]:st[k + 1]])
            r = rate or E[k][0] * 252
            w = wave.open(os.path.join(od, '%s_%d.wav' % (nm, k)), 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(r)
            w.writeframes(pcm.tobytes()); w.close()
            print(nm, k, E[k], hl, st[k + 1] - st[k], '%.2fs' % (len(pcm) / r))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
