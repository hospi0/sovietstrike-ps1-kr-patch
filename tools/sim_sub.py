# -*- coding: utf-8 -*-
"""음성 자막 훅 흉내 검산(2026-12-09, docs §9) — 빌드된 이미지의 실제 실행 파일 바이트로
  ① 재생 시작 자리(0x80056860 의 jal 대상 = sopen): 'AXA_nn.XA' 구조체 → LOG.BAK 색인·덩이 읽기·할당 → 원래 0x80056740 로
  ② 프레임 끝 0x80013778(j sframe): 재생 중·위치(GetlocP − 시작 LOC + 150) → 그 시각 쪽의 줄을 0x800506A8 로 그리고 글꼴 상태 되돌림
  ③ 재생 끝(플래그 ≠ 1) → 풀기.  게임 함수(파일 열기·옮기기·읽기·닫기·할당·풀기·멈춤·PosToInt·글꼴·그리기)는 기록용 가짜.
  python tools/sim_sub.py [이미지]"""
import os, sys, struct, random
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import disc
from unicorn import *; from unicorn.mips_const import *

P = lambda a: a & 0x1FFFFFFF
END = 0x80001000; RET = 0x80000800
GP = 0x8007DEE0
MALLOC, FREE = 0x80000900, 0x80000910
HEAP = 0x80150000


def bcd(v): return (v // 10) << 4 | v % 10


def loc(lba):
    m, r = divmod(lba + 150, 75 * 60); s, f = divmod(r, 75)
    return bytes([bcd(m), bcd(s), bcd(f)])


def unbcd(b): return (b >> 4) * 10 + (b & 15)


TR=[]; DBG=[]
def main():
    img = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'work', 'build', 'ss_kr.bin')
    exe = disc.read('/SLUS_000.61', img)
    logb = disc.read('/DATA/LOG.BAK', img)
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
    mu.mem_map(0, 0x200000); mu.mem_write(0x10000, exe[0x800:])
    mu.mem_write(P(RET), b'\x08\x00\xe0\x03' + b'\0' * 4)
    mu.mem_write(P(GP + 0x50), struct.pack('<I', MALLOC)); mu.mem_write(P(GP + 0x4c), struct.pack('<I', FREE))
    st = dict(pos=0, log=[], heap=HEAP, live=set())
    r = lambda n: mu.reg_read(n)
    A = lambda i: r(UC_MIPS_REG_A0 + i)
    FN = {0x8001DB4C: 'open', 0x8001DD78: 'seek', 0x8001E070: 'read', 0x8001D828: 'close', MALLOC: 'malloc', FREE: 'free',
          0x8005634C: 'stop', 0x80056740: 'play', 0x8006F440: 'pos', 0x80050E54: 'font', 0x80050B78: 'color', 0x800506A8: 'text',
          0x80013780: 'flush'}

    def hook(uc, a, s, _):
        a |= 0x80000000
        TR.append(a)
        if a == END: uc.emu_stop(); return
        f = FN.get(a)
        if not f: return
        v0 = 0
        if f == 'open':
            v0 = 7; st['log'].append(('open', bytes(uc.mem_read(P(A(0)), 12)).split(b'\0')[0]))
        elif f == 'seek': st['pos'] = A(1); v0 = A(1)
        elif f == 'read':
            n = A(2); uc.mem_write(P(A(1)), logb[st['pos']:st['pos'] + n]); st['pos'] += n; v0 = n
        elif f == 'malloc':
            v0 = st['heap']; st['heap'] += (A(0) + 15) & ~15; st['live'].add(v0); st['log'].append(('malloc', A(0)))
        elif f == 'free':
            st['live'].discard(A(0)); st['log'].append(('free', A(0)))
        elif f == 'pos':
            b = uc.mem_read(P(A(0)), 3); v0 = (unbcd(b[0]) * 60 + unbcd(b[1])) * 75 + unbcd(b[2]) - 150
        elif f == 'text':
            sb = bytes(uc.mem_read(P(A(0)), 200)).split(b'\0')[0]; st['log'].append(('text', sb, A(1), A(2)))
        elif f == 'font':
            st['log'].append(('font', A(0)))
            uc.mem_write(P(0x80088D28), bytes(204))         # 글꼴 상태를 일부러 망가뜨림 → 되돌림 검사
        elif f in ('play', 'flush', 'stop', 'close', 'color'):
            st['log'].append((f,))
            if f in ('play', 'flush'): uc.emu_stop(); return
        uc.reg_write(UC_MIPS_REG_V0, v0 & 0xFFFFFFFF)
        uc.reg_write(UC_MIPS_REG_PC, RET)
    mu.hook_add(UC_HOOK_CODE, hook)

    def call(fn, **regs):
        mu.reg_write(UC_MIPS_REG_SP, 0x80180000); mu.reg_write(UC_MIPS_REG_RA, END); mu.reg_write(UC_MIPS_REG_GP, GP)
        for k, v in regs.items(): mu.reg_write(getattr(sys.modules[__name__], 'UC_MIPS_REG_' + k.upper()), v)
        mu.emu_start(fn, 0, timeout=20_000_000, count=200000)
        return mu.reg_read(UC_MIPS_REG_SP)

    X = lambda a: a - 0x80010000 + 0x800
    sopen = 0x80000000 | ((struct.unpack_from('<I', exe, X(0x80056860))[0] & 0x3FFFFFF) << 2)
    SFEND = 0x80000000 | ((struct.unpack_from('<I', exe, X(0x800132E8))[0] & 0x3FFFFFF) << 2)
    assert SFEND != 0x80013778
    assert sopen == 0x80000000 | ((struct.unpack_from('<I', exe, X(0x800568A4))[0] & 0x3FFFFFF) << 2)
    import build
    codec_dec = {}
    sys.stdout.reconfigure(encoding='utf-8')
    # 디코딩용 글자표(빌더와 같은 코덱)
    ko = build.load_ko(); codec = build.make_codec(ko)          # 12-10: 무전 글자 포함(빌더와 같은 코덱)
    def dec(b):
        o = ''; i = 0
        while i < len(b):
            if b[i] >= 0xB0: k = (b[i] - 0xB0) * 127 + b[i + 1] - 0x80; o += codec.chars[k]; i += 2
            else: o += chr(b[i]); i += 1
        return o

    SUBBUF = 0x800606E0 + 156
    mu.mem_write(P(0x800606E0 + 160), struct.pack('<I', build.FONT7_GAME))   # kinst_game 이 넣는 값
    ok = True; FLAG = 0x80170000; START = 200000
    mu.mem_write(P(FLAG), struct.pack('<I', 1))
    random.seed(1)
    mp = build.xa_map(); rows = build.load_xa()
    keys = sorted(mp)
    picks = [keys[0], keys[1], keys[-1]] + random.sample(keys, 6)
    sentinel = bytes(range(204))
    for ax, ch in picks:
        st['log'].clear()
        mu.mem_write(P(0x80170100), b'AXA_%02d.XA\0' % ax + b'\0' * 20)
        mu.mem_write(P(0x80170100 + 0x1c), struct.pack('<I', ch + 1))
        mu.mem_write(P(GP + 0x5e4), struct.pack('<I', 0))
        sp = call(sopen, a0=0x80170100, a1=FLAG)
        buf = struct.unpack('<I', mu.mem_read(P(SUBBUF), 4))[0]
        a0 = r(UC_MIPS_REG_A0); a1 = r(UC_MIPS_REG_A1)
        good = st['log'][-1] == ('play',) and a0 == 0x80170100 and a1 == FLAG and sp == 0x80180000 and buf in st['live']
        off, size = struct.unpack_from('<II', logb, 8 * (ax * 32 + ch))
        good &= bytes(mu.mem_read(P(buf), size)) == logb[off:off + size]
        # 재생 중 프레임: 쪽마다 가운데 시각
        mu.mem_write(P(GP + 0x5e4), struct.pack('<I', 100)); mu.mem_write(P(GP + 0x618), struct.pack('<I', FLAG))
        mu.mem_write(P(GP + 0x60c), struct.pack('<I', 0)); mu.mem_write(P(GP + 0x818), struct.pack('<I', 1))
        mu.mem_write(P(0x8007E4E4), loc(START) + b'\0')
        blk = logb[off:off + size]; i = 0; pages = []
        while struct.unpack_from('<H', blk, i)[0] != 0xFFFF:
            s0, e0, to = struct.unpack_from('<HHH', blk, i); i += 6
            n = blk[to]; ls = blk[to + 1:].split(b'\0')[:n]; pages.append((s0, e0, ls))
        shown = 0
        for s0, e0, ls in pages[:4]:
            t = (s0 + e0) // 2
            mu.mem_write(P(GP + 0x5fe), loc(START + t - 150))     # 상대 MSF = 절대 − 150
            mu.mem_write(P(0x80088D28), sentinel)
            st['log'].clear(); TR.clear(); sp = call(0x80013778)
            tx = [e for e in st['log'] if e[0] == 'text']
            exp_y = [build.SUB_YB - build.SUB_LH * (len(ls) - 1) + build.SUB_LH * j for j in range(len(ls))]
            g = [e[1] for e in tx] == ls and [e[3] for e in tx] == exp_y and all(e[2] == 160 for e in tx)
            g &= bytes(mu.mem_read(P(0x80088D28), 204)) == sentinel and st['log'][-1] == ('flush',)
            g &= sp == 0x80180000 - 0x30 and r(UC_MIPS_REG_V0) == 1
            # 지도 화면(gp+0xB4 = 1): 자막 32 px 위
            mu.mem_write(P(GP + 0xB4), struct.pack('<I', 1)); mu.mem_write(P(GP + 0x818), struct.pack('<I', 1))
            st['log'].clear(); call(0x80013778); mu.mem_write(P(GP + 0xB4), struct.pack('<I', 0))
            g &= [e[3] for e in st['log'] if e[0] == 'text'] == [y - (1 << build.SUB_MAPUP_SH) for y in exp_y]
            # 게임 루프 프레임 끝(0x800132E8 → sframe_end): 쌓인 수 0 이어도 그림 · 입구(수 0)는 안 그림
            mu.mem_write(P(GP + 0x818), struct.pack('<I', 0)); mu.mem_write(P(0x80088D28), sentinel)
            st['log'].clear(); sp = call(SFEND)
            tx = [e for e in st['log'] if e[0] == 'text']
            g &= [e[1] for e in tx] == ls and [e[3] for e in tx] == exp_y and st['log'][-1] == ('flush',)
            g &= bytes(mu.mem_read(P(0x80088D28), 204)) == sentinel and sp == 0x80180000 - 0x30 and r(UC_MIPS_REG_V0) == 0
            st['log'].clear(); call(0x80013778); g &= st['log'] == [('flush',)]
            mu.mem_write(P(GP + 0x818), struct.pack('<I', 1))
            good &= g; shown += 1
            if not g: print('  ✗', st['log'])
        # 빈틈 시각(첫 쪽 앞) → 안 그림
        mu.mem_write(P(GP + 0x5fe), loc(START + max(0, pages[0][0] - 2) - 150)); st['log'].clear(); call(0x80013778)
        if pages[0][0] >= 2: good &= not [e for e in st['log'] if e[0] == 'text']
        # 재생 끝 → 풀기
        mu.mem_write(P(FLAG), struct.pack('<I', 0)); st['log'].clear(); call(0x80013778)
        good &= ('free', buf) in st['log'] and struct.unpack('<I', mu.mem_read(P(SUBBUF), 4))[0] == 0
        mu.mem_write(P(FLAG), struct.pack('<I', 1))
        print('AXA_%02d ch%2d 쪽 %3d 그림 %d %s | %s' % (ax, ch, len(pages), shown, 'OK' if good else '✗', dec(pages[0][2][0])[:40]))
        ok &= good
    # 바쁨(되들어옴)·0x818 ≤ 0 이면 그냥 원래로
    mu.mem_write(P(GP + 0x818), struct.pack('<I', 0)); st['log'].clear(); call(0x80013778)
    ok &= st['log'] == [('flush',)]
    print('전부 OK' if ok else '✗ 어긋남')


if __name__ == '__main__':
    main()
