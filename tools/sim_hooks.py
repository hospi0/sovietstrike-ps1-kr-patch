# -*- coding: utf-8 -*-
"""훅 흉내 검산(2026-12-09) — 빌드된 이미지의 실제 실행 파일 바이트로 kload(메뉴·게임 배치)·kdraw·kfetch 를 unicorn 으로 돌림.
  원래 함수(0x80050EA8 설치·0x8001ECE0 읽기·0x80051BA8 올리기·풀기·0x80050DBC 그리기)는 기록용 가짜로.
  python tools/sim_hooks.py [이미지]"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import disc, idf
from unicorn import *; from unicorn.mips_const import *
import keystone

P = lambda a: a & 0x1FFFFFFF
END = 0x80001000


def run(img):
    exe = disc.read('/SLUS_000.61', img)[0x800:]
    cred = disc.read('/DATA/CREDITS.IDF', img)
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
    mu.mem_map(0, 0x200000); mu.mem_write(0x10000, exe)
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS32 + keystone.KS_MODE_LITTLE_ENDIAN)
    log = []
    FAKE = {0x80050EA8: 'install', 0x8001ECE0: 'load', 0x80051BA8: 'upload', 0x80060000: 'free', 0x80050DBC: 'draw'}
    RET = 0x80000800
    mu.mem_write(P(RET), b'\x08\x00\xe0\x03' + b'\0' * 4)     # jr ra; nop
    mu.mem_write(P(0x8007DF2C), struct.pack('<I', 0x80060000))   # 풀기 함수 포인터
    mu.mem_write(P(0x8007DF38), struct.pack('<I', 1))
    BUF = 0x80150000
    def hook(uc, a, s, _):
        a |= 0x80000000
        if a == END: uc.emu_stop(); return
        if a in FAKE:
            r = lambda n: uc.reg_read(n)
            sp = r(UC_MIPS_REG_SP)
            if FAKE[a] == 'load':
                name = bytes(uc.mem_read(P(r(UC_MIPS_REG_A0)), 16)).split(b'\0')[0]
                uc.mem_write(P(BUF), cred); uc.mem_write(P(r(UC_MIPS_REG_A2)), struct.pack('<I', BUF))
                log.append(('load', name, r(UC_MIPS_REG_A1), struct.unpack('<I', uc.mem_read(P(sp + 0x10), 4))[0]))
            elif FAKE[a] == 'upload':
                x, y, w, h = struct.unpack('<4h', uc.mem_read(P(r(UC_MIPS_REG_A0)), 8))
                log.append(('upload', x, y, w, h, r(UC_MIPS_REG_A1) - BUF))
            elif FAKE[a] == 'free':
                log.append(('free', r(UC_MIPS_REG_A0) - BUF))
            elif FAKE[a] == 'draw':
                v, w, h = struct.unpack('<3I', uc.mem_read(P(sp + 0x10), 12))
                slot = struct.unpack('<HH', uc.mem_read(P(r(UC_MIPS_REG_A2) + 0xC), 4))
                log.append(('draw', r(UC_MIPS_REG_A3), v, w, h, slot))
            else:
                log.append((FAKE[a],))
            uc.reg_write(UC_MIPS_REG_PC, RET)
    mu.hook_add(UC_HOOK_CODE, hook)

    def call(fn, sp=0x80180000, **regs):
        mu.reg_write(UC_MIPS_REG_SP, sp); mu.reg_write(UC_MIPS_REG_RA, END)
        for k, v in regs.items(): mu.reg_write(getattr(sys.modules[__name__], 'UC_MIPS_REG_' + k.upper()), v)
        mu.emu_start(fn, 0, timeout=20_000_000, count=200000)
    return mu, call, log


if __name__ == '__main__':
    import build
    img = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'work', 'build', 'ss_kr.bin')
    mu, call, log = run(img)
    exe = disc.read('/SLUS_000.61', img)
    sym = lambda off: None
    # 훅 주소 = 패치된 jal 대상에서
    def jal_target(b, o): return 0x80000000 | ((struct.unpack_from('<I', b, o)[0] & 0x3FFFFFF) << 2)
    kinst_game = jal_target(exe, 0x80037004 - 0x80010000 + 0x800)
    fe = disc.read('/DATA/FENDCD.OVL', img); kinst_fe = jal_target(fe, 0x8009B748 - 0x80097F44)
    w = struct.unpack_from('<II', exe, 0x80050E80 - 0x80010000 + 0x800)
    kdraw = ((w[0] & 0xFFFF) << 16) + ((w[1] & 0xFFFF) - (0x10000 if w[1] & 0x8000 else 0))
    ok = True
    S = {1: build.SET1, 2: build.SET2}
    for name, fn, sets in (('메뉴', kinst_fe, [(1, build.FE_SET1), (2, build.FE_SET2)]), ('게임', kinst_game, [(2, build.GAME_SET2)])):
        log.clear(); call(fn, a0=0x80170000)
        ups = [e for e in log if e[0] == 'upload']
        exp = []; offs_exp = []
        cred = disc.read('/DATA/CREDITS.IDF', img); ko0 = cred.index(b'KOFN') + 8
        n1 = None
        for setno, (X0, Y0, R) in sets:
            st = S[setno]; GH = st['GH']; bb = 128 * GH
            nb = sum(1 for _ in range(0))
        # 기대값: 세트별 띠 수는 올린 기록에서 높이로 나눔
        i = 0; good = log[0] == ('install',) and log[1][0] == 'load' and log[-1][0] == 'free'
        pos = None
        for setno, (X0, Y0, R) in sets:
            st = S[setno]; GH = st['GH']
            run_ = [u for u in ups[i:] if u[4] == GH]
            k = 0
            while i < len(ups) and ups[i][4] == GH and (k == 0 or ups[i][5] == ups[i - 1][5] + 128 * GH):
                b = k; e = (X0 + (b // R) * 64, Y0 + (b % R) * GH, 64, GH)
                good &= ups[i][1:5] == e; i += 1; k += 1
            print('  %s 세트%d 띠 %d개 첫 %r 끝 %r 파일 위치 %d' % (name, setno, k, ups[i - k][1:5], ups[i - 1][1:5], ups[i - k][5]))
        good &= i == len(ups)
        print(name, '설치→읽기→올리기 %d띠→풀기' % len(ups), 'OK' if good else '✗'); ok &= good
        for setno, (X0, Y0, R) in sets:
            st = S[setno]
            for k in (0, st['PER'] - 1, st['PER'], st['PER'] * R - 1, st['PER'] * R, 283 if setno == 1 else 639):
                log.clear()
                mu.mem_write(P(0x80100300), struct.pack('<HH', 0x41C0, 0x0010))
                mu.mem_write(P(0x80180010), struct.pack('<3I', 0x100 * setno, st['W'], st['GH']))
                call(kdraw, a2=0x80100300 - 0xC, a3=k)
                d = log[0]; b, c = divmod(k, st['PER'])
                ex = (c * st['W'], Y0 - 256 + (b % R) * st['GH'], st['W'], st['GH'], (0x4000 | (X0 + (b // R) * 64), 0x100))
                back = struct.unpack('<HH', mu.mem_read(P(0x80100300), 4))
                g = d[1:5] + (d[5],) == ex and back == (0x41C0, 0x10) and mu.reg_read(UC_MIPS_REG_SP) == 0x80180000
                ok &= g
                print('   세트%d k=%d → u %d v %d 칸 x %#x %s' % (setno, k, d[1], d[2], d[5][0], 'OK' if g else '✗ 기대 %r 실제 %r' % (ex, d)))
    log.clear(); mu.mem_write(P(0x80180010), struct.pack('<3I', 0x36, 10, 18)); call(kdraw, a2=0x80100300 - 0xC, a3=5)
    print('영문 그리기', 'OK' if log and log[0][1:3] == (5, 0x36) else '✗')
    print('전부 OK' if ok else '✗ 어긋남')
