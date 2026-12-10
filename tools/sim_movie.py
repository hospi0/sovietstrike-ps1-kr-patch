# -*- coding: utf-8 -*-
"""동영상 자막 흉내 검산 (2026-12-10, docs §16) — 실제 실행 파일 바이트(unicorn) + LOG.BAK
  ① 영상 열기 jal(0x80054110·0x800543F8) 대상 = mvopen: LOG.BAK 영상 모듈 → VR, mstart(이름 해시) → 그 영상 덩이 → 원래 열기 0x8001DB4C(a0·a1·sp·s 그대로)
  ② 표시 jal(0x80053D60) 대상 = mvpres: 보일 프레임 쪽을 가짜 VRAM 에 StoreImage→어둡게+글자→LoadImage → 원래 표시 0x800524F4(ra·sp·s 그대로)
  디코더 1(24비트)·디코더 2(사각형 표)·16비트, 자막 없는 프레임·모르는 영상·열기 실패·vframe 자리(jr ra) 확인. 그림 → work/check/영상자막_흉내_*.png
  python tools/sim_movie.py"""
import os, sys, struct, random
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
from unicorn import *; from unicorn.mips_const import *

P = lambda a: a & 0x1FFFFFFF
END = 0x80001000; RET = 0x80000800; GP = 0x8007DEE0
NAMEP, CHUNK, CTX = 0x80170200, 0x80170400, 0x80170800
R = {k: getattr(sys.modules['unicorn.mips_const'], 'UC_MIPS_REG_' + k.upper()) for k in
     'v0 a0 a1 a2 a3 t0 s0 s1 s2 s3 s4 s5 s6 s7 sp ra gp fp pc'.split()}


def main():
    import build
    sys.stdout.reconfigure(encoding='utf-8')
    new, _, _ = build.prepare()
    exe = new['/SLUS_000.61']; logb = new['/DATA/LOG.BAK']
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 + UC_MODE_LITTLE_ENDIAN)
    mu.mem_map(0, 0x200000); mu.mem_write(0x10000, exe[0x800:])
    mu.mem_write(P(RET), b'\x08\x00\xe0\x03' + b'\0' * 4)
    random.seed(3); mu.mem_write(P(build.VR), bytes(random.getrandbits(8) for _ in range(build.VR_END - build.VR)))
    vram = bytearray(1024 * 512 * 2)
    st = dict(pos=0, log=[], fail=False, stores=0)
    A = lambda i: mu.reg_read(UC_MIPS_REG_A0 + i); rr = lambda n: mu.reg_read(R[n])
    FN = {0x8001DB4C: 'open', 0x8001DD78: 'seek', 0x8001E070: 'read', 0x8001D828: 'close', 0x8005D878: 'store',
          0x8005D814: 'load', 0x8005D5EC: 'sync', 0x800524F4: 'present'}

    def rect():
        x, y, w, h = struct.unpack('<hhhh', bytes(mu.mem_read(P(A(0)), 8))); return x, y, w, h

    def hook(uc, a, s, _):
        a |= 0x80000000
        if a == END: uc.emu_stop(); return
        f = FN.get(a)
        if not f: return
        v0 = 0
        if f == 'open':
            nm = bytes(uc.mem_read(P(A(0)), 16)).split(b'\0')[0]
            if nm != b'LOG.BAK':
                st['log'].append(('movieopen', nm, A(1), rr('sp'), rr('ra'))); uc.emu_stop(); return
            v0 = -1 if st['fail'] else 5; st['log'].append(('open', nm))
        elif f == 'seek': st['pos'] = A(1); v0 = A(1); assert A(1) % 2048 == 0
        elif f == 'read':
            n = A(2); assert n % 2048 == 0 and P(A(1)) + n <= P(build.VR_END), (hex(A(1)), n)
            uc.mem_write(P(A(1)), logb[st['pos']:st['pos'] + n].ljust(n, b'\0')); st['pos'] += n; v0 = n; st['log'].append(('read', A(1), n))
        elif f in ('store', 'load'):
            x, y, w, h = rect(); assert w > 0 and h == 1 and 0 <= x and x + w <= 1024, (x, y, w, h)
            o = (y * 1024 + x) * 2; n = w * 2
            if f == 'store': uc.mem_write(P(A(1)), bytes(vram[o:o + n])); st['stores'] += 1
            else: vram[o:o + n] = bytes(uc.mem_read(P(A(1)), n))
            assert P(A(1)) + n + 4 <= P(rr('sp')) + build.MV_FR
        elif f == 'present':
            st['log'].append(('present', rr('sp'), rr('ra'))); uc.emu_stop(); return
        uc.reg_write(UC_MIPS_REG_V0, v0 & 0xFFFFFFFF); uc.reg_write(UC_MIPS_REG_PC, RET)
    mu.hook_add(UC_HOOK_CODE, hook)
    SREG = {'s%d' % i: 0x11110000 + i for i in range(8)}
    SP = 0x80180000

    def call(fn, **regs):
        mu.reg_write(R['sp'], SP); mu.reg_write(R['ra'], END); mu.reg_write(R['gp'], GP); mu.reg_write(R['fp'], 0x22220000)
        for k, v in dict(SREG, **regs).items(): mu.reg_write(R[k], v)
        st['log'] = []
        mu.emu_start(fn, 0, timeout=60_000_000, count=3_000_000)
    sok = lambda **keep: all(rr(k) == v for k, v in dict(SREG, **keep).items()) and rr('fp') == 0x22220000
    X = lambda a: a - 0x80010000 + 0x800
    tgt = lambda at: 0x80000000 | ((struct.unpack_from('<I', exe, X(at))[0] & 0x3FFFFFF) << 2)
    MVOPEN, MVOPEN2, MVPRES = tgt(0x80054110), tgt(0x800543F8), tgt(0x80053D60)
    assert MVOPEN == MVOPEN2 and MVPRES != 0x800524F4
    ok_all = True

    def check(name, cond):
        nonlocal ok_all; ok_all &= bool(cond); print(name, 'OK' if cond else '✗')

    def open_movie(nm):
        mu.mem_write(P(NAMEP), nm + b'\0'); call(MVOPEN, a0=NAMEP, a1=1)
        last = st['log'][-1] if st['log'] else None
        return last
    VR = build.VR
    mcur = lambda: struct.unpack('<I', bytes(mu.mem_read(P(VR + 0x20), 4)))[0]

    # 쪽 표 읽기(검산용)
    def pages():
        b = mcur(); n = struct.unpack('<H', bytes(mu.mem_read(P(b), 2)))[0]
        return [struct.unpack('<HHHH', bytes(mu.mem_read(P(b + 8 + 8 * i), 8)))[:2] for i in range(n)]

    # ① 열기
    last = open_movie(b'CB01.FSV;1')
    check('열기: 원래 열기로 (a0·a1·sp·ra 그대로)', last and last[0] == 'movieopen' and last[1] == b'CB01.FSV;1' and last[2] == 1 and last[3] == SP and last[4] == END and sok())
    head = struct.unpack('<II', bytes(mu.mem_read(P(VR), 8)))
    check('열기: VR = 영상 모듈(VMAGIC, 꼬리표 −1)', head == (build.VMAGIC, 0xFFFFFFFF) and mcur() != 0)
    pg = pages(); print('  CB01 쪽', len(pg), pg[:3])

    def frame(fn, dec=1, f=3, idx=0, W=320, H=224, xp=360, yp=12):
        mu.mem_write(P(CHUNK), b'MDEC' + struct.pack('>IHHI', 0x3000, W, H, fn))
        ctx = bytearray(0x130)
        struct.pack_into('<I', ctx, 0x11c, 1); struct.pack_into('<I', ctx, 0x128, 1 if dec == 2 else 0); struct.pack_into('<I', ctx, 0x114, idx)
        Xv = 540 + 0; wv = W * f // 2
        struct.pack_into('<hhhh', ctx, 0, Xv, yp, wv, H); struct.pack_into('<hhhh', ctx, 8, Xv, yp + 256, wv, H)
        mu.mem_write(P(CTX), bytes(ctx)); mu.mem_write(P(GP + 0x2c4), struct.pack('<I', CTX)); mu.mem_write(P(GP + 0x2cc), struct.pack('<I', f))
        mu.mem_write(P(SP + 0x28), struct.pack('<I', xp)); mu.mem_write(P(SP + 0x68), struct.pack('<I', yp))
        st['stores'] = 0
        call(MVPRES, s1=CHUNK)
        last = st['log'][-1] if st['log'] else None
        return last and last[0] == 'present' and last[1] == SP and last[2] == END and sok(s1=CHUNK)

    def bg():
        for y in range(512):
            row = bytes((x * 7 + y * 3) & 0xFF for x in range(2048)); vram[y * 2048:(y + 1) * 2048] = row
    def shot(fn_png, x0, y0, wpx, h, f):
        from PIL import Image
        im = Image.new('RGB', (wpx, h))
        for y in range(h):
            o = ((y0 + y) * 1024 + x0) * 2
            for x in range(wpx):
                if f == 3: im.putpixel((x, y), tuple(vram[o + 3 * x:o + 3 * x + 3]))
                else:
                    p = vram[o + 2 * x] | vram[o + 2 * x + 1] << 8
                    im.putpixel((x, y), ((p & 31) << 3, (p >> 5 & 31) << 3, (p >> 10 & 31) << 3))
        os.makedirs(os.path.join(ROOT, 'work', 'check'), exist_ok=True)
        im.resize((wpx * 2, h * 2), Image.NEAREST).save(os.path.join(ROOT, 'work', 'check', fn_png))

    # ② 디코더 1, 24비트, 첫 쪽 가운데 프레임
    s0, e0 = pg[0]; fn = (s0 + e0) // 2 + 1
    bg(); before = bytes(vram)
    ok = frame(fn, dec=1, f=3, idx=1)
    ch = [i for i in range(len(vram)) if vram[i] != before[i]]
    ys = sorted({i // 2048 for i in ch})
    check('표시(디코더 1·24비트·버퍼 1): 원래 표시로·레지스터 그대로', ok)
    check('  그린 자리 = y 256+12 버퍼 안 아래쪽, x 540~1019', ch and min(ys) >= 268 and max(ys) < 268 + 224 and min(i % 2048 for i in ch) >= 1080 and max(i % 2048 for i in ch) < 2040)
    print('  바뀐 행', min(ys), '~', max(ys), '· StoreImage', st['stores'])
    shot('영상자막_흉내_FSV.png', 540, 256 + 12, 320, 224, 3)
    # 자막 없는 프레임(첫 쪽 전) — 그대로
    bg(); before = bytes(vram)
    ok = frame(0 if s0 > 0 else 0, dec=1)
    check('자막 없는 프레임(번호 0 → 보일 프레임 −1): 안 그림·원래 표시로', ok and bytes(vram) == before and st['stores'] == 0)
    # ③ 디코더 2 + WVE(224×160) 16비트
    last = open_movie(b'\\DATA\\WVB0101.WVE;1'); pg2 = pages(); s0, e0 = pg2[0]
    bg(); before = bytes(vram)
    ok = frame((s0 + e0) // 2 + 1, dec=1, f=2, idx=0, W=224, H=160, xp=0, yp=40)
    ch = [i for i in range(len(vram)) if vram[i] != before[i]]; ys = sorted({i // 2048 for i in ch})
    check('WVE 16비트(경로 붙은 이름): 그림·원래 표시로', ok and ch and min(ys) >= 40 and max(ys) < 200)
    print('  16비트 바뀐 행', ys[:1], ys[-1:], '열', min(i % 2048 for i in ch), max(i % 2048 for i in ch))
    shot('영상자막_흉내_WVE16.png', 0, 40, 224, 160, 2)
    bg(); before = bytes(vram)
    ok = frame((s0 + e0) // 2 + 1, dec=2, f=3, idx=1, W=224, H=160, yp=40)
    ch = [i for i in range(len(vram)) if vram[i] != before[i]]; ys = sorted({i // 2048 for i in ch})
    check('디코더 2(사각형 표 + 8×표시 번호): 버퍼 1 (y 296~) 에 그림', ok and ch and min(ys) >= 296 and max(ys) < 456 and min(i % 2048 for i in ch) >= 1080)
    shot('영상자막_흉내_WVE24.png', 540, 296, 224, 160, 3)
    # ④ 모르는 영상 → mcur 0 → 안 그림
    open_movie(b'EA_LOGO.FSV'); bg(); before = bytes(vram)
    check('자막 없는 영상(EA_LOGO): mcur 0 · 안 그림', mcur() == 0 and frame(5) and bytes(vram) == before)
    # ⑤ LOG.BAK 열기 실패 → VR 마법 지움 → 표시 그냥 통과
    st['fail'] = True; last = open_movie(b'CB01.FSV'); st['fail'] = False
    m = struct.unpack('<I', bytes(mu.mem_read(P(VR), 4)))[0]
    bg(); before = bytes(vram)
    check('LOG.BAK 열기 실패: 원래 열기로·VR 마법 0·표시 통과', last[0] == 'movieopen' and m == 0 and frame(fn) and bytes(vram) == before)
    # ⑥ 영상 모듈의 vframe 자리(sframe_end 가 부름) = 바로 돌아옴
    open_movie(b'CB01.FSV'); n = [0]
    hc = mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: n.__setitem__(0, n[0] + 1))
    call(VR + 0x10); mu.hook_del(hc)
    check('VR+0x10(무전 vframe 자리) 바로 돌아옴', n[0] <= 3 and not st['log'] and sok())
    # ⑦ 모든 영상 열기 → 덩이 읽기 1번·쪽 표 정상
    import build as B
    names = [l.split('\t')[1].upper() for l in open(os.path.join(ROOT, 'work', 'tr_vid', 'vid_names.tsv'), encoding='utf-8').read().splitlines()[1:]]
    bad = []
    for nm in names:
        if nm == 'EA01.FSV': continue
        open_movie(nm.encode() + b';1')
        if not mcur(): bad.append(nm); continue
        p = pages()
        if not p or any(a >= b for a, b in p): bad.append(nm)
    check('영상 175개 이름 → 덩이 찾음·쪽 시각 정상', not bad)
    if bad: print('  ', bad[:10])
    print('전부 OK' if ok_all else '✗ 있음')
    return ok_all


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
