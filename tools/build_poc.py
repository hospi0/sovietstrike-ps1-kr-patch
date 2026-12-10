# -*- coding: utf-8 -*-
r"""소비에트 스트라이크 PS1 — 메뉴 한글 시험판(PoC) 빌더 (2026-12-09, docs §6)
  원본 트랙 1(읽기만) → work/build/ss_kr_poc.bin
  · STRKTEXT.IDF : 번역(work/tr/ko_STRKTEXT.tsv + ko_add_STRKTEXT.tsv) 넣기 — 한글 1자 = 2바이트(앞 0xB0+k//127, 뒤 0x80+k%127)
  · OCRB10.PFN / OCRB7.PFN : 한글 기록(11 B) 덧붙여 코드순 정렬(+0xA = 기록 수). OCRB10 끝에 한글 그림(4bpp, 256 폭, VRAM 448,256 용)
  · 실행 파일 동굴 0x8001A384~0x8001A550(아무도 안 부름, tools/deadcode.py):
      kfetch = 글자 읽기(@0x80088DF0 기본값 0x8005147C 대신) — 앞 바이트가 한글이면 2바이트 코드
      kdraw  = 글자 하나 그리기(@0x80088DE4 기본값 0x80050DBC 대신) — 그림 y ≥ 256 이면 글꼴 칸 위치를 (448,256)으로 잠깐 바꿔 그림
      kinst  = 프런트엔드 OCRB10 설치(FENDCD 0x8009B748 jal) 뒤 한글 그림 올리기(0x80051BA8 = LoadImage+DrawSync)
  · 커진 파일(OCRB10·OCRB7)은 트랙 1 파일 영역 끝(LBA 264666~)으로 옮기고 뒷간격 150섹터 유지, CREDITS.FOO LBA·PVD 볼륨 크기 같이 늘림
  python tools/build_poc.py"""
import os, sys, struct, shutil, hashlib
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import idf, disc, cdecc, bdf
import keystone

SEC = 2352
LEAD0, NT, TRAIL0 = 0xB0, 127, 0x80       # 뒤 바이트 0x80~0xFE(ASCII·% 와 안 겹침)
KX, KY = 448, 256                      # 한글 그림 VRAM 자리(4bpp 쪽 = x448 y256, 프런트엔드 빈 곳)
GW, GH, PER = 12, 12, 21               # 칸 12×12, 한 줄 21자(252 px)
CAVE, CAVE_END = 0x8001A384, 0x8001A550
EXE_BASE = 0x80010000
FE_BASE = 0x80097F44
BDF = r'C:\claude\utils\font\Galmuri-v2.40.3\Galmuri11.bdf'
EXTRA = '·'


def load_ko(name):
    ko = {}
    for fn in ('ko_%s.tsv' % name, 'ko_add_%s.tsv' % name):
        p = os.path.join(ROOT, 'work', 'tr', fn)
        if not os.path.exists(p): continue
        for l in open(p, encoding='utf-8').read().splitlines():
            if '\t' not in l: continue
            k, _, v = l.partition('\t'); ko[int(k.split(':')[1])] = v
    return ko


class Codec:
    def __init__(self, texts):
        s = set()
        for t in texts: s |= {c for c in t if '가' <= c <= '힣'}
        self.chars = sorted(s) + [EXTRA]
        self.k = {c: i for i, c in enumerate(self.chars)}

    def code(self, k): return ((LEAD0 + k // NT) << 8) | (TRAIL0 + k % NT)

    def encode(self, s):
        out = bytearray()
        for c in s:
            if c in self.k: out += struct.pack('>H', self.code(self.k[c])); continue
            if c == '…': out.append(0x85); continue
            o = ord(c)
            if 0x20 <= o < 0x7F: out.append(o); continue
            raise ValueError('인코딩 불가 글자 %r in %r' % (c, s))
        return bytes(out)


def glyphs(chars):
    """[12행 × 12열 0/1]"""
    g, meta = bdf.load(BDF); out = []
    for c in chars:
        px = bdf.render(g[ord(c)], meta['ascent'], cell=16)
        ink = [y for y in range(16) if any(px[y])]
        top = ink[0] if ink else 0
        if c == EXTRA: top = meta['ascent'] - 11
        out.append([[1 if 0 <= top + y < 16 and px[top + y][x] else 0 for x in range(GW)] for y in range(GH)])
    return out


def ko_blob(gl):
    """한글 그림 4bpp(왼쪽 화소 = 아래 니블, VRAM 그대로) 256 × 행수. 잉크 = 15"""
    rows = (len(gl) + PER - 1) // PER * GH
    assert rows <= 512 - KY - 32, rows          # x448 y256~479 = 프런트엔드 빈 곳
    img = bytearray(128 * rows)
    for k, g in enumerate(gl):
        x0 = (k % PER) * GW; y0 = (k // PER) * GH
        for y in range(GH):
            for x in range(GW):
                if g[y][x]:
                    X = x0 + x; o = (y0 + y) * 128 + X // 2
                    img[o] |= 0x0F if X % 2 == 0 else 0xF0
    return bytes(img), rows


def build_pfn(d, codec, yoff, adv, blob=None):
    n = struct.unpack_from('<H', d, 0xA)[0]; io = struct.unpack_from('<I', d, 0x1C)[0]
    assert 0x20 + 11 * n <= io
    recs = [d[0x20 + 11 * i:0x20 + 11 * i + 11] for i in range(n)]
    codes = [struct.unpack_from('<H', r)[0] for r in recs]
    assert codes == sorted(codes) and max(codes) < (LEAD0 << 8), '원본 기록 정렬'
    for k in range(len(codec.chars)):
        recs.append(struct.pack('<HBBHHbbb', codec.code(k), GW, GH, (k % PER) * GW, KY + (k // PER) * GH, adv, 0, yoff))
    recs.sort(key=lambda r: struct.unpack_from('<H', r)[0])
    c2 = [struct.unpack_from('<H', r)[0] for r in recs]
    assert c2 == sorted(set(c2)) and c2[:n] == codes          # 원본 기록 자리 그대로(직접 색인 유지)
    head = bytearray(d[:0x20]); struct.pack_into('<H', head, 0xA, len(recs))
    body = head + b''.join(recs)
    body += b'\0' * (-len(body) % 4)
    img = d[io:]
    struct.pack_into('<I', body, 0x1C, len(body))
    out = body + img
    koff = None
    if blob is not None:
        out += b'\0' * (-len(out) % 4); koff = len(out); out += blob
    out = bytearray(out); struct.pack_into('<I', out, 4, len(out))      # FNTP 덩이 길이 = 파일 전체
    return bytes(out), koff


def build_idf(d, ko, codec):
    S = idf.strings(d)
    dat = bytearray(); offs = []
    for i, s in enumerate(S):
        b = codec.encode(ko[i]) if ko.get(i) else s
        assert b'\0' not in b
        offs.append(len(dat)); dat += b + b'\0'
    dat += b'\0' * (-len(dat) % 4)
    tl = struct.pack('<I', len(S)) + b''.join(struct.pack('<II', o, 0) for o in offs)
    order = [t for t, _ in idf.chunks(d)]
    assert order == [b'taDI', b'TLDI'], order
    return b'taDI' + struct.pack('<I', len(dat) + 8) + dat + b'TLDI' + struct.pack('<I', len(tl) + 8) + tl


ASM = r'''
.set noreorder
.set noat
kfetch:
  lw    $v1, 0($a0)
  nop
  lbu   $v0, 0($v1)
  addiu $v1, $v1, 1
  addiu $at, $v0, -{LEAD0}
  sltiu $at, $at, {NLEAD}
  beqz  $at, kf_done
  sw    $v1, 0($a0)
  lbu   $at, 0($v1)
  sll   $v0, $v0, 8
  or    $v0, $v0, $at
  addiu $v1, $v1, 1
  sw    $v1, 0($a0)
kf_done:
  jr    $ra
  nop

kdraw:
  lw    $t0, 0x10($sp)
  nop
  slti  $at, $t0, 0x100
  beqz  $at, kd_ko
  nop
  j     0x80050dbc
  nop
kd_ko:
  lw    $t1, 0x14($sp)
  lw    $t2, 0x18($sp)
  addiu $sp, $sp, -0x30
  addiu $t0, $t0, -0x100
  sw    $t0, 0x10($sp)
  sw    $t1, 0x14($sp)
  sw    $t2, 0x18($sp)
  sw    $ra, 0x2c($sp)
  sw    $a2, 0x28($sp)
  lw    $t3, 0xc($a2)
  nop
  sw    $t3, 0x24($sp)
  andi  $t4, $t3, 0xfc00
  ori   $t4, $t4, {KX}
  lui   $t5, {KY}
  or    $t4, $t4, $t5
  jal   0x80050dbc
  sw    $t4, 0xc($a2)
  lw    $a2, 0x28($sp)
  lw    $t3, 0x24($sp)
  lw    $ra, 0x2c($sp)
  sw    $t3, 0xc($a2)
  jr    $ra
  addiu $sp, $sp, 0x30

kinst:
  addiu $sp, $sp, -0x28
  sw    $ra, 0x24($sp)
  jal   0x80050ea8
  sw    $a0, 0x20($sp)
  lw    $a0, 0x20($sp)
  nop
  lw    $a1, 4($a0)
  lui   $t0, {KY}
  ori   $t0, $t0, {KX}
  sw    $t0, 0x10($sp)
  lui   $t0, {KH}
  ori   $t0, $t0, 64
  sw    $t0, 0x14($sp)
  lui   $at, {KOFF_HI}
  ori   $at, $at, {KOFF_LO}
  addu  $a1, $a1, $at
  jal   0x80051ba8
  addiu $a0, $sp, 0x10
  lw    $ra, 0x24($sp)
  nop
  jr    $ra
  addiu $sp, $sp, 0x28
'''


def assemble(src, base):
    """조각(이름: 줄)마다 이어서 조립 → (바이트, {이름: 주소})"""
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS32 + keystone.KS_MODE_LITTLE_ENDIAN)
    parts = []; cur = None
    for line in src.splitlines():
        t = line.strip()
        if t.endswith(':') and not line.startswith(' ') and t[:-1] in ('kfetch', 'kdraw', 'kinst'):
            cur = [t[:-1], []]; parts.append(cur); continue
        if cur is not None: cur[1].append(line)
    out = b''; syms = {}
    for name, lines in parts:
        a = base + len(out); syms[name] = a
        b, _ = ks.asm('.set noreorder\n.set noat\n' + '\n'.join(lines), a)
        out += bytes(b)
    return out, syms


def check_load_delay(code, base):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN); md.detail = True
    ins = list(md.disasm(code, base)); bad = []
    for a, b in zip(ins, ins[1:]):
        if a.mnemonic in ('lw', 'lh', 'lhu', 'lb', 'lbu'):
            rt = a.op_str.split(',')[0].strip()
            if rt in [x.strip().split('(')[-1].rstrip(')') for x in b.op_str.split(',')]:
                bad.append('%08x %s %s / %s %s' % (a.address, a.mnemonic, a.op_str, b.mnemonic, b.op_str))
    return bad


def li_pair(v):
    return (v >> 16) & 0xFFFF, v & 0xFFFF


def patch_lui_addiu(blob, base, at, reg_target):
    """at: lui 자리. lui/addiu 쌍을 새 주소로"""
    o = at - base
    w0, w1 = struct.unpack_from('<II', blob, o)
    assert w0 >> 26 == 0xF and w1 >> 26 == 9, hex(at)
    hi = (reg_target + 0x8000) >> 16; lo = (reg_target - (hi << 16)) & 0xFFFF
    struct.pack_into('<II', blob, o, (w0 & 0xFFFF0000) | hi, (w1 & 0xFFFF0000) | lo)


def main():
    src_bin = disc.bin_path(0)
    files = {n: (l, s) for n, l, s in disc.files(src_bin)}
    def rd(n):
        l, s = files[n]; return disc.sec(open(src_bin, 'rb'), l, (s + 2047) // 2048)[:s]

    ko = load_ko('STRKTEXT')
    codec = Codec(ko.values())
    gl = glyphs(codec.chars)
    blob, kh = ko_blob(gl)
    print('음절', len(codec.chars), '한글 그림 행', kh)

    strk = build_idf(rd('/DATA/STRKTEXT.IDF'), ko, codec)
    ocrb10, koff = build_pfn(rd('/DATA/OCRB10.PFN'), codec, yoff=4, adv=12, blob=blob)
    ocrb7, _ = build_pfn(rd('/DATA/OCRB7.PFN'), codec, yoff=1, adv=12)

    src = ASM.format(LEAD0=LEAD0, NLEAD=(len(codec.chars) + NT - 1) // NT, KX=KX, KY=KY, KH=kh,
                     KOFF_HI=koff >> 16, KOFF_LO=koff & 0xFFFF)
    code, syms = assemble(src, CAVE)
    assert CAVE + len(code) <= CAVE_END, len(code)
    bad = check_load_delay(code, CAVE)
    assert not bad, bad
    print('훅', len(code), 'B', {k: hex(v) for k, v in syms.items()})

    exe = bytearray(rd('/SLUS_000.61'))
    o = CAVE - EXE_BASE + 0x800
    exe[o:o + len(code)] = code
    patch_lui_addiu(exe, EXE_BASE - 0x800, 0x80051AC8, syms['kfetch'])      # 글자 읽기 기본값
    patch_lui_addiu(exe, EXE_BASE - 0x800, 0x80050E80, syms['kdraw'])       # 그리기 기본값(0x80050E78 a0=0)
    patch_lui_addiu(exe, EXE_BASE - 0x800, 0x80051008, syms['kdraw'])       # 그리기 기본값 되돌리기
    fe = bytearray(rd('/DATA/FENDCD.OVL'))
    o = 0x8009B748 - FE_BASE
    assert struct.unpack_from('<I', fe, o)[0] == (3 << 26) | (0x80050EA8 >> 2 & 0x3FFFFFF)
    struct.pack_into('<I', fe, o, (3 << 26) | (syms['kinst'] >> 2 & 0x3FFFFFF))

    new = {'/SLUS_000.61': bytes(exe), '/DATA/FENDCD.OVL': bytes(fe), '/DATA/STRKTEXT.IDF': strk,
           '/DATA/OCRB10.PFN': ocrb10, '/DATA/OCRB7.PFN': ocrb7}
    for n, b in new.items(): print('%-22s %6d → %6d' % (n, files[n][1], len(b)))
    out = os.path.join(ROOT, 'work', 'build', 'ss_kr_poc.bin')
    write_image(src_bin, out, files, new)
    print(out, hashlib.md5(open(out, 'rb').read()).hexdigest())


def write_image(src, dst, files, new):
    img = bytearray(open(src, 'rb').read())
    nsec = len(img) // SEC
    last_end = max(l + (s + 2047) // 2048 for n, (l, s) in files.items() if l < nsec)
    assert nsec - last_end == 150
    post = img[last_end * SEC:]
    img = img[:last_end * SEC]
    cur = last_end
    place = {}
    for n, b in new.items():
        l, s = files[n]
        if (len(b) + 2047) // 2048 <= (s + 2047) // 2048:
            place[n] = l
            for k in range(0, len(b), 2048):
                p = (l + k // 2048) * SEC; sec = bytearray(img[p:p + SEC])
                ch = b[k:k + 2048]; sec[24:24 + 2048] = ch + b'\0' * (2048 - len(ch))
                cdecc.fix_any(sec, l + k // 2048); img[p:p + SEC] = sec
        else:
            place[n] = cur; ns = (len(b) + 2047) // 2048
            for k in range(ns):
                sec = bytearray(SEC); sec[1:11] = b'\xff' * 10
                sub = bytes([0, 0, 0x89 if k == ns - 1 else 0x08, 0]); sec[16:20] = sub; sec[20:24] = sub
                ch = b[k * 2048:k * 2048 + 2048]; sec[24:24 + len(ch)] = ch
                cdecc.set_header(sec, cur + k); cdecc.fix_sector(sec); img += sec
            cur += ns
    grow = cur - last_end
    for k in range(150):                                  # 뒷간격 다시(헤더 MSF 새로)
        sec = bytearray(post[k * SEC:(k + 1) * SEC]); cdecc.fix_any(sec, cur + k); img += sec
    # 디렉터리 기록
    def fix_rec(name, lba=None, size=None):
        parts = name.strip('/').split('/')
        pvd_p = 16 * SEC + 24
        root = struct.unpack_from('<I', img, pvd_p + 158)[0]; rsz = struct.unpack_from('<I', img, pvd_p + 166)[0]
        dl, dsz = root, rsz
        for i, part in enumerate(parts):
            found = None
            for sn in range((dsz + 2047) // 2048):
                base = (dl + sn) * SEC + 24; j = 0
                while j < 2048:
                    L = img[base + j]
                    if L == 0: break
                    nm = bytes(img[base + j + 33:base + j + 33 + img[base + j + 32]]).decode('latin1').split(';')[0]
                    if nm == part: found = (base + j, dl + sn); break
                    j += L
                if found: break
            assert found, name
            p, secl = found
            if i < len(parts) - 1:
                dl = struct.unpack_from('<I', img, p + 2)[0]; dsz = struct.unpack_from('<I', img, p + 10)[0]; continue
            if lba is not None: struct.pack_into('<I', img, p + 2, lba); struct.pack_into('>I', img, p + 6, lba)
            if size is not None: struct.pack_into('<I', img, p + 10, size); struct.pack_into('>I', img, p + 14, size)
            sec = bytearray(img[secl * SEC:(secl + 1) * SEC]); cdecc.fix_any(sec); img[secl * SEC:(secl + 1) * SEC] = sec
    for n, b in new.items(): fix_rec(n, place[n], len(b))
    if grow:
        l, s = files['/CREDITS.FOO']; fix_rec('/CREDITS.FOO', l + grow)
        p = 16 * SEC + 24; v = struct.unpack_from('<I', img, p + 80)[0] + grow
        struct.pack_into('<I', img, p + 80, v); struct.pack_into('>I', img, p + 84, v)
        sec = bytearray(img[16 * SEC:17 * SEC]); cdecc.fix_any(sec); img[16 * SEC:17 * SEC] = sec
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    open(dst, 'wb').write(img)
    print('옮김', {n: place[n] for n in new if place[n] != files[n][0]}, '늘어난 섹터', grow)


if __name__ == '__main__':
    main()
