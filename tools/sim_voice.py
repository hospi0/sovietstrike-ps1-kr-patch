# -*- coding: utf-8 -*-
"""게임 중 짧은 무전(WLD 묶음 0·AF 묶음 1) 자막 흉내 검산 (2026-12-10, docs §15) — 실제 실행 파일 바이트(unicorn)
  ① 0x8002A97C 의 jal 대상 = vplay: 맵 이름(gp+0x19C) 꼬리표 → 0x801FC000 에 그 작전 묶음 없으면 LOG.BAK 에서 읽기 → 모듈 vstart(열쇠 찾기·VSync 기록)
     → 원래 0x80024DCC 로(a0~a3·sp·s 레지스터·호출자 스택 인자 그대로)
  ② AF 적재 jal(0x8002A990·0x80028B24) 대상 = vaf: AF 번호 기록 → 0x80028524
  ③ 프레임 끝 0x800132E8 의 jal 대상 = sframe_end: XA 자막 없으면 모듈 vframe → 그 시각 쪽 줄을 0x800506A8 로, 글꼴 상태 되돌림 → 0x80013778 원래 길
  게임 함수(파일·글꼴·그리기·소리 명령·AF 적재·비우기)는 기록용 가짜.  0x801FC000 은 처음에 쓰레기(실기 RAM)로 채움.
  python tools/sim_voice.py            (이미지 없이 build.prepare() 결과로)"""
import os, sys, struct, random
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from unicorn import *; from unicorn.mips_const import *

P = lambda a: a & 0x1FFFFFFF
END = 0x80001000; RET = 0x80000800; GP = 0x8007DEE0
NAMEP = 0x80170200
DBG = os.environ.get('SIMDBG')
R = {k: getattr(sys.modules['unicorn.mips_const'], 'UC_MIPS_REG_' + k.upper()) for k in
     'v0 a0 a1 a2 a3 t0 s0 s1 s2 s3 s4 s5 s6 s7 sp ra gp fp pc'.split()}


def run(new=None):
    import build
    if new is None:
        new, _, _ = build.prepare()
    sys.stdout.reconfigure(encoding='utf-8')
    exe = new['/SLUS_000.61']; logb = new['/DATA/LOG.BAK']
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
    mu.mem_map(0, 0x200000); mu.mem_write(0x10000, exe[0x800:])
    mu.mem_write(P(RET), b'\x08\x00\xe0\x03' + b'\0' * 4)
    random.seed(7); mu.mem_write(P(build.VR), bytes(random.getrandbits(8) for _ in range(build.VR_END - build.VR)))
    st = dict(pos=0, log=[], reads=0)
    rr = lambda n: mu.reg_read(R[n])
    A = lambda i: mu.reg_read(UC_MIPS_REG_A0 + i)
    FN = {0x8001DB4C: 'open', 0x8001DD78: 'seek', 0x8001E070: 'read', 0x8001D828: 'close',
          0x80050E54: 'font', 0x80050B78: 'color', 0x800506A8: 'text', 0x80013780: 'flush', 0x80024DCC: 'snd', 0x80028524: 'afload'}

    def hook(uc, a, s, _):
        a |= 0x80000000
        if a == END: uc.emu_stop(); return
        f = FN.get(a)
        if not f: return
        v0 = 0
        if f == 'open':
            v0 = 5; st['log'].append(('open', bytes(uc.mem_read(P(A(0)), 12)).split(b'\0')[0]))
        elif f == 'seek': st['pos'] = A(1); v0 = A(1)
        elif f == 'read':
            n = A(2); uc.mem_write(P(A(1)), logb[st['pos']:st['pos'] + n]); st['pos'] += n; v0 = n; st['reads'] += 1
            st['log'].append(('read', A(1), n))
        elif f == 'text':
            sb = bytes(uc.mem_read(P(A(0)), 200)).split(b'\0')[0]; st['log'].append(('text', sb, A(1), A(2)))
        elif f == 'font':
            st['log'].append(('font', A(0))); uc.mem_write(P(0x80088D28), bytes(204))
        elif f in ('flush', 'snd', 'afload'):
            st['log'].append((f, A(0), A(1), A(2), A(3), rr('sp'))); uc.emu_stop(); return
        else: st['log'].append((f,))
        uc.reg_write(UC_MIPS_REG_V0, v0 & 0xFFFFFFFF); uc.reg_write(UC_MIPS_REG_PC, RET)
    mu.hook_add(UC_HOOK_CODE, hook)
    SREG = {'s%d' % i: 0x11110000 + i for i in range(8)}

    def call(fn, **regs):
        mu.reg_write(R['sp'], 0x80180000); mu.reg_write(R['ra'], END); mu.reg_write(R['gp'], GP); mu.reg_write(R['fp'], 0x80180000)
        for k, v in dict(SREG, **regs).items(): mu.reg_write(R[k], v)
        mu.emu_start(fn, 0, timeout=20_000_000, count=400000)

    def sregs_ok(**keep):
        return all(rr(k) == v for k, v in dict(SREG, **keep).items())

    X = lambda a: a - 0x80010000 + 0x800
    tgt = lambda at: 0x80000000 | ((struct.unpack_from('<I', exe, X(at))[0] & 0x3FFFFFF) << 2)
    VPLAY, VAF1, VAF2, SFEND = tgt(0x8002A97C), tgt(0x8002A990), tgt(0x80028B24), tgt(0x800132E8)
    assert VAF1 == VAF2 and VPLAY != 0x80024DCC
    SUBBUF = 0x800606E0 + 156; BUSY = 0x800606E0 + 152
    mu.mem_write(P(0x800606E0 + 160), struct.pack('<I', build.FONT7_GAME))   # kinst_game 이 넣는 값
    vtab = exe[X(build.VCAVES['vdata'][0]) + 4:]
    TAB = {}
    for i in range(0, 64, 8):
        off, tag, size = struct.unpack_from('<IHH', vtab, i)
        if not off: break
        TAB[tag] = (off, size)
    assert len(TAB) == 5, TAB
    ko = build.load_ko(); codec = build.make_codec(ko)

    def dec(b):
        o = ''; i = 0
        while i < len(b):
            if b[i] >= 0xB0: k = (b[i] - 0xB0) * 127 + b[i + 1] - 0x80; o += codec.chars[k]; i += 2
            else: o += chr(b[i]); i += 1
        return o

    def pages_of(blob, key):
        # 열쇠표 시작 = 모듈 길이(vkeys 라벨) — 모듈은 블롭 앞에 그대로
        mlen = len(build.vmodule(dict(VMAGIC=build.VMAGIC, VAF=build.VCAVES['vdata'][0], BUSY=BUSY, SDRAW=build.SUBCAVES['sdraw'][0])))
        i = mlen
        while True:
            k, o = struct.unpack_from('<Ii', blob, i); i += 8
            if k == 0xFFFFFFFF: return None
            if k == key: break
        pg = []; j = o
        while struct.unpack_from('<H', blob, j)[0] != 0xFFFF:
            s0, e0, to = struct.unpack_from('<HHH', blob, j); j += 6
            n = blob[o + to]; ls = blob[o + to + 1:].split(b'\0')[:n]; pg.append((s0, e0, ls))
        return pg

    def setmap(name):
        mu.mem_write(P(NAMEP), name.encode() + b'\0' * 8); mu.mem_write(P(GP + 0x19C), struct.pack('<I', NAMEP))

    def vsync(v): mu.mem_write(P(build.VCOUNT), struct.pack('<I', v & 0xFFFFFFFF))
    FAKE_ARGS = bytes(range(0x40, 0x60))

    def play(bundle, fid, piece, at=1000):
        vsync(at); st['log'].clear(); st['reads'] = 0
        mu.mem_write(P(0x80180000 + 0x10), FAKE_ARGS)                     # 호출자 스택 인자(꼬리표 목록)
        call(VPLAY, a0=0xC, a1=2, a2=bundle, a3=3, s2=fid, s4=piece)
        last = st['log'][-1]
        g = last[0] == 'snd' and last[1:5] == (0xC, 2, bundle, 3) and last[5] == 0x80180000
        g &= bytes(mu.mem_read(P(0x80180000 + 0x10), 32)) == FAKE_ARGS and sregs_ok(s2=fid, s4=piece)
        if DBG and not g: print('  play', last, sregs_ok(s2=fid, s4=piece), bytes(mu.mem_read(P(0x80180000 + 0x10), 32)) == FAKE_ARGS)
        return g, st['reads']

    def frame(t):
        vsync(t); mu.mem_write(P(0x80088D28), bytes(range(204)))
        st['log'].clear(); call(SFEND)
        tx = [e for e in st['log'] if e[0] == 'text']
        g = st['log'][-1][0] == 'flush' and st['log'][-1][5] == 0x80180000 - 0x30 and sregs_ok()
        g &= bytes(mu.mem_read(P(0x80088D28), 204)) == bytes(range(204)) and mu.mem_read(P(BUSY), 4) == bytes(4)
        if DBG and not g: print('  frame', st['log'][-1], sregs_ok(), [hex(rr(k)) for k in SREG], bytes(mu.mem_read(P(0x80088D28), 8)), bytes(mu.mem_read(P(BUSY), 4)))
        return g, tx

    ok = True
    # 0) 처음: 0x801FC000 쓰레기 → 프레임 끝은 그냥 원래 길
    g, tx = frame(10); ok &= g and not tx; print('쓰레기 RAM 프레임 끝: 그림 없음', 'OK' if g and not tx else '✗')
    vo = build.load_voice()
    random.seed(3)
    cases = []
    for m in build.VMAPS:
        ks = sorted(vo[m]); w = [k for k in ks if k < (1 << 24)]; af = [k for k in ks if k >= (1 << 24)]
        lw = max(w, key=lambda k: len(vo[m][k]))                      # 가장 긴 줄(여러 쪽)
        cases.append((m, [w[0], random.choice(w), w[-1], lw] + ([af[0], random.choice(af)] if af else [])))
    prev = None
    for m, keys in cases:
        setmap(m.lower()); tag = ord(m[0].lower()) << 8 | ord(m[1].lower())
        off, size = TAB[tag]; blob = logb[off:off + size]
        for n, key in enumerate(keys):
            if key >= (1 << 24):
                afn, piece, bundle, fid = key >> 24, key & 0xFF, 1, 1
                st['log'].clear(); call(VAF1, a0=afn - 1)
                ok &= st['log'][-1][0] == 'afload' and st['log'][-1][1] == afn - 1
            else:
                fid, piece, bundle = key >> 8, key & 0xFF, 0
            g, reads = play(bundle, fid, piece)
            exp_reads = 1 if n == 0 else 0
            got = bytes(mu.mem_read(P(build.VR), size))
            g &= reads == exp_reads and got[:0x18] == blob[:0x18] and got[0x20:] == blob[0x20:]   # +0x18·0x1C = 모듈 변수
            if DBG and not g: print('  load', reads, exp_reads, got[:0x18] == blob[:0x18], got[0x20:] == blob[0x20:])
            pg = pages_of(blob, key); shown = 0
            for s0, e0, ls in pg:
                g2, tx = frame(1000 + (s0 + e0) // 2)
                exp_y = [build.SUB_YB - build.SUB_LH * (len(ls) - 1) + build.SUB_LH * j for j in range(len(ls))]
                g &= g2 and [e[1] for e in tx] == ls and [e[3] for e in tx] == exp_y and all(e[2] == 160 for e in tx)
                if DBG and not g: print('  page', s0, e0, ls, tx, exp_y)
                shown += 1
            # 끝난 뒤 → 그림 없음 + 비움
            g2, tx = frame(1000 + pg[-1][1] + 5); g &= g2 and not tx
            g2, tx = frame(1000 + 10); g &= g2 and not tx                  # 한 번 지나가면 다시 안 그림(덩이 비움)
            print('%-8s %s 파일 %02X 조각 %d 읽기 %d 쪽 %d %s | %s' % (m, 'AF%d' % (key >> 24) if bundle else 'WLD', fid, piece, reads, shown, 'OK' if g else '✗', dec(pg[0][2][0])[:36]))
            ok &= g
        prev = m
    # 번역 없는 소리: 지금 자막 그대로(지우지 않음), 읽기 0
    m, keys = cases[-1]; key = keys[0]
    g, reads = play(0, key >> 8, key & 0xFF, at=5000)
    g0, tx0 = frame(5000 + 3)
    g, reads2 = play(0, 0xFF, 0x3F, at=5010)
    g1, tx1 = frame(5000 + 6)
    g = bool(g and g0 and g1 and reads2 == 0 and tx0 and [e[1] for e in tx1] == [e[1] for e in tx0])
    print('번역 없는 소리: 앞 자막 유지·읽기 0', 'OK' if g else '✗'); ok &= g
    # XA 자막(SUBBUF) 있으면 무전 자막 안 그림(XA 길)
    mu.mem_write(P(SUBBUF), struct.pack('<I', 0x80150000)); mu.mem_write(P(0x80150000), struct.pack('<H', 0xFFFF))
    mu.mem_write(P(GP + 0x4C), struct.pack('<I', RET)); mu.mem_write(P(GP + 0x618), bytes(4))   # XA 재생 끝 → 풀기(가짜)
    vsync(5000 + 3); st['log'].clear(); call(SFEND)
    g = not [e for e in st['log'] if e[0] == 'text'] and st['log'][-1][0] == 'flush'
    mu.mem_write(P(SUBBUF), bytes(4)); mu.mem_write(P(BUSY), bytes(4))
    print('XA 자막 중: 무전 자막 안 그림', 'OK' if g else '✗'); ok &= g
    # 맵 이름 포인터 0(메뉴 등) → 읽기 없이 원래 소리 명령
    mu.mem_write(P(GP + 0x19C), bytes(4)); g, reads = play(0, 0x12, 0)
    g &= reads == 0; print('맵 이름 없음: 그냥 통과', 'OK' if g else '✗'); ok &= g
    # 읽기 실패(열기 실패) → 마법 무효·자막 없음, 소리 명령은 그대로
    setmap('blacksea'); mu.mem_write(P(build.VR), bytes(4))
    FN_open = FN.pop(0x8001DB4C)
    def bad_open(uc, a, s, _):
        if (a | 0x80000000) == 0x8001DB4C:
            uc.reg_write(UC_MIPS_REG_V0, 0xFFFFFFFF); uc.reg_write(UC_MIPS_REG_PC, RET)
    h = mu.hook_add(UC_HOOK_CODE, bad_open)
    g, reads = play(0, 0x12, 0)
    mu.hook_del(h); FN[0x8001DB4C] = FN_open
    g &= reads == 0 and struct.unpack('<I', mu.mem_read(P(build.VR), 4))[0] != build.VMAGIC
    g2, tx = frame(1003); g &= g2 and not tx
    print('LOG.BAK 열기 실패: 통과·그림 없음', 'OK' if g else '✗'); ok &= g
    print('전부 OK' if ok else '✗ 어긋남')
    return ok


if __name__ == '__main__':
    run()
