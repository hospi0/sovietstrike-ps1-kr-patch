# -*- coding: utf-8 -*-
r"""소비에트 스트라이크 PS1 한글 빌더 (2026-12-09, docs §7·§8) — 메뉴 + 게임 안 글
  원본 트랙 1(읽기만) → work/build/ss_kr.bin
  글: STRKTEXT·작전 5개 *TEXT.IDF ← work/tr/ko_<파일>.tsv(새턴 번역 옮김) + ko_add_*.tsv(PS1 전용, 뒤에 읽어 덮어씀). CREDITS 글은 ⛔그대로(스태프 롤).
  부호: 한글 1자 = 2바이트(앞 0xB0+k//127, 뒤 0x80+k%127). {XX} = 바이트 그대로(0B 등). … = 0x85.
        글자 번호 k = STRKTEXT 음절(+·) 먼저, 그다음 나머지(메뉴 큰 글꼴은 STRKTEXT 만 씀 → 큰 글자는 앞부분만 올림).
  글자 세트 두 벌:
    세트 1(큰, OCRB10 메뉴 글꼴) = 갈무리11 12×12, 21자/띠, 띠 12행. STRKTEXT 음절만.
    세트 2(작은, OCRB7 = 게임 안·메뉴 작은 글씨) = 갈무리9 9×9(칸 10×9), 25자/띠, 띠 9행. 전부.
    글꼴 기록: 그림 x 칸 = k, y 칸 = 0x100×세트(표식).
  한글 그림 = CREDITS.IDF 끝 'KOFN' 덩이(불러오기 0x80042730 은 모르는 덩이를 건너뜀) — 설치 직후 kload 가 잠깐 읽어 VRAM 에 올리고 풀어 줌.
    배치(띠 b → 쪽 b//R: x = X0+64·쪽, 줄 b%R: y = Y0+GH·줄)
      메뉴: 세트1 (320,256) R18 · 세트2 (384,256) R24      게임: 세트2 (512,320) R7 (32×32 물체 칸 (512,0) 16×12 → 16×10 으로 비운 y320~383)
  코드(죽은 함수 자리, tools/deadcode.py): kload = 0x8001A384 · kdraw = 0x8001B478 · kfetch = 0x8006A624 · kinst_fe/game = 0x8003FECC · 자료 = 0x800606E0
  python tools/build.py"""
import os, sys, struct, hashlib, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path.insert(0, HERE)
import idf, disc, cdecc, bdf
import keystone
from build_poc import write_image, check_load_delay, patch_lui_addiu, EXTRA

LEAD0, NT, TRAIL0 = 0xB0, 127, 0x80
FONTDIR = r'C:\claude\utils\font\Galmuri-v2.40.3'
SET1 = dict(bdf='Galmuri11.bdf', W=12, GH=12, PER=21, adv=12, yoff=4)      # OCRB10: 대문자 4~15행
SET2 = dict(bdf='Galmuri9.bdf', W=10, GH=9, PER=25, adv=10, yoff=2)        # OCRB7: 대문자 2~10행, 줄 간격 ≈10
FE_SET1 = (320, 256, 18)
FE_SET2 = (384, 256, 24)
GAME_SET2 = (512, 320, 7)
CAVES = dict(kload=(0x8001A384, 0x8001A550), kdraw=(0x8001B478, 0x8001B584), kfetch=(0x8006A624, 0x8006A6B4),
             kinst=(0x8003FECC, 0x8003FF5C), data=(0x800606E0, 0x8006078C),
             krel=(0x80019560, 0x800195D8), misc=(0x8001E9E4, 0x8001EA54))   # krel = 아무도 안 부르는 행렬 함수(deadcode·스테이트 RAM 참조 0)
EXE_BASE, FE_BASE = 0x80010000, 0x80097F44
TEXTS = ['STRKTEXT', 'CRIMTEXT', 'DRACTEXT', 'BLACTEXT', 'KHYBTEXT', 'KREMTEXT']
GRID_TABLES = [0x80077564, 0x80077848, 0x80077A8C, 0x80077D50, 0x80077FD4]   # 작전별 32×32 칸 위치 목록
# 음성(XA) 자막 (docs §9) — 새턴 번역 work/tr_xa/ko_xa_*.tsv(새턴 시각) → DATA/LOG.BAK(개발 로그, 아무도 안 읽음) 자리에 자막 묶음
SUBCAVES = dict(sframe=(0x800185B8, 0x8001877C), sopen=(0x8005E18C, 0x8005E254), sopen2=(0x80060E64, 0x80060F14), sdraw=(0x80069264, 0x8006930C))
XA_SCALE = 18900 / 16000      # PS1 음성 = 새턴 시각 × 1.18125(소리 모양 대조 7클립, 상관 0.87~0.97)
XA_U = 150                    # 시각 단위 = 섹터(2배속 초당 150, 32채널 교차라 한 채널 = 초당 4.69섹터)
SUB_W, SUB_MAXL, SUB_LH, SUB_YB = 300, 3, 11, 224     # 줄 폭(px)·쪽당 줄·줄 간격·마지막 줄 y
SUB_TAIL = 0.4
SUB_MAPUP_SH = 5     # 12-09 실기 «지도 화면 자막이 아래 메뉴 글자와 섞임»: 지도 열림(gp+0xB4 = 1)이면 자막 32 px 위로
FONT7_FE, FONT7_GAME = 0x800A413C, 0x80075B58          # OCRB7 글꼴 기술자(메뉴 덧붙이 / 실행 파일)


def load_xa():
    """→ {새턴 클립: [(시작, 끝, 문장)]}"""
    rows = {}
    d = os.path.join(ROOT, 'work', 'tr_xa')
    for fn in sorted(os.listdir(d)):
        for l in open(os.path.join(d, fn), encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t')
            if not v.strip(): continue
            c, t = k[3:].split('@'); a, b = map(float, t.split('-'))
            rows.setdefault(int(c), []).append((a, b, v))
    for c in rows: rows[c].sort()
    return rows


def xa_map():
    """work/xa_map.tsv(PS1 AXA 표 이름 ↔ 새턴 이름 해시, 369/369) → {(axa, 채널 번호 0~): 새턴 클립}"""
    m = {}
    for l in open(os.path.join(ROOT, 'work', 'xa_map.tsv')).read().splitlines()[1:]:
        r = l.split('\t'); m[(int(r[0]), int(r[1]))] = int(r[4])
    return m


def wrap_px(text, cw, width):
    lines, cur = [], ''
    for word in text.split(' '):
        cand = (cur + ' ' + word) if cur else word
        if sum(cw(c) for c in cand) <= width or not cur: cur = cand
        else: lines.append(cur); cur = word
    if cur: lines.append(cur)
    return lines


def sub_blob(codec, pfn7):
    """LOG.BAK = 색인 384×(u32 위치, u32 크기) [열쇠 = axa×32 + 채널] + 클립 덩이
    덩이 = (u16 시작, u16 끝, u16 문장 위치)… u16 0xFFFF, 문장 = u8 줄 수 + 줄마다 NUL 끝. 시각 = (현재 섹터 − 시작 섹터), LE"""
    n = struct.unpack_from('<H', pfn7, 0xA)[0]
    adv = {}
    for i in range(n):
        c, w, h, tx, ty, a, xo, yo = struct.unpack_from('<HBBHHbbb', pfn7, 0x20 + 11 * i); adv[c] = a
    cw = lambda c: SET2['adv'] if c in codec.k else (adv[0x85] if c == '…' else adv[ord(c)])
    rows = load_xa(); mp = xa_map()
    U = lambda sec: max(0, int(round(sec * XA_SCALE * XA_U)))
    idx = bytearray(8 * 384); body = bytearray(); mx = 0; nent = 0
    for (ax, ch), sid in sorted(mp.items()):
        rr = rows.get(sid)
        if not rr: continue
        ents = []
        for i, (a, b, v) in enumerate(rr):
            b += SUB_TAIL
            if i + 1 < len(rr) and rr[i + 1][0] - b < 1.0: b = rr[i + 1][0]
            lines = wrap_px(v, cw, SUB_W)
            for ln in lines: assert sum(cw(c) for c in ln) <= 316, ('자막 줄 폭', sid, ln)
            npg = -(-len(lines) // SUB_MAXL); per = -(-len(lines) // npg)
            pages = [lines[j:j + per] for j in range(0, len(lines), per)]
            tot = sum(len(''.join(pg)) for pg in pages); t = a
            for j, pg in enumerate(pages):
                t1 = b if j == len(pages) - 1 else t + (b - a) * len(''.join(pg)) / tot
                ents.append([U(t), max(U(t1), U(t) + 1), pg]); t = t1
        for i in range(len(ents) - 1):
            if ents[i][1] > ents[i + 1][0]: ents[i][1] = max(ents[i][0] + 1, ents[i + 1][0])
        head = bytearray(); texts = bytearray(); tb = 6 * len(ents) + 2
        for s0, e0, pg in ents:
            head += struct.pack('<HHH', s0, e0, tb + len(texts))
            texts += bytes([len(pg)]) + b''.join(codec.encode(x) + b'\0' for x in pg)
        blk = bytes(head + struct.pack('<H', 0xFFFF) + texts)
        body += b'\0' * (-len(body) % 4)
        struct.pack_into('<II', idx, 8 * (ax * 32 + ch), len(idx) + len(body), len(blk))
        body += blk; mx = max(mx, len(blk)); nent += len(ents)
    print('자막 클립', sum(1 for i in range(384) if struct.unpack_from('<I', idx, 8 * i + 4)[0]), '쪽', nent, '최대 덩이', mx, 'B')
    return bytes(idx + body)


# 게임 중 짧은 무전(WLD 안 음성 = 묶음 0, AF = 묶음 1) 자막 (2026-12-10, docs §15)
#  번역 = 새턴 ko_wld·ko_af 를 (맵, 파일 번호, 조각)으로 옮긴 work/tr/ko_wld_ps1.tsv·ko_af_ps1.tsv (tools/wld_map.py)
#  자리 = 스택 아래(힙 끝 0x801FBFF8 위, 스택 16 KB 중 실측 최대 1.8 KB) VR = 0x801FC000~0x801FE800: 작전마다 «모듈 코드 + 열쇠표 + 덩이» 묶음을
#  그 작전 첫 무전 때 LOG.BAK 에서 한 번 읽음(vensure). 동굴엔 입구만(vplay·vensure·ve_open·ve_chk·vaf, 자료 VTAB·VAF).
VR, VR_END = 0x801FC000, 0x801FE800
VMAGIC = 0x3153564B                  # 'KVS1'
VCAVES = dict(vplay=(0x80018E60, 0x80018ECC), vens=(0x8005FE94, 0x8005FEFC), vopen=(0x80061EE0, 0x80061F44),
              vchk=(0x800184B8, 0x80018514), vdata=(0x80060A9C, 0x80060AF0))   # deadcode + 스테이트 RAM 참조 0 (12-10)
VMAPS = ['BLACKSEA', 'CRIMEA', 'DRACULA', 'KHYBER', 'KREMLIN']
V_MINF = 90                          # 쪽 최소 표시 1.5 초(짧은 외침)
VCOUNT = 0x8007C474                  # VSync(-1) 값(0x8005C430 이 돌려줌, 60 Hz)


def fapg_pieces(d, x):
    """PS1 FAPG(x 에서) → [(조각 바이트 수, 율 Hz)]  (자료 시작 = u16@+0x0E + 0x1C, 율 = u16×126)"""
    size, n = struct.unpack_from('<I', d, x + 4)[0], struct.unpack_from('<H', d, x + 10)[0]
    E = [struct.unpack_from('<HHH', d, x + 0x14 + 6 * k) for k in range(n)]
    hl = struct.unpack_from('<H', d, x + 14)[0] + 0x1C; tot = size - hl
    st = [e[2] for e in E] + [tot]
    return [(st[k + 1] - st[k], max(1, E[k][0]) * 126) for k in range(n)]


def load_voice():
    """→ {맵: {열쇠: 번역}}  열쇠 = WLD (파일 번호<<8 | 조각) · AF (AF 번호<<24 | 조각)"""
    out = {m: {} for m in VMAPS}
    for l in open(os.path.join(ROOT, 'work', 'tr_voice', 'ko_wld_ps1.tsv'), encoding='utf-8').read().splitlines():
        m, fid, k, v = l.split('\t')[:4]
        if v.strip(): out[m][(int(fid, 16) << 8) | int(k)] = v.strip().replace('…', '...')   # OCRB7 엔 0x85(…) 그림 없음
    for l in open(os.path.join(ROOT, 'work', 'tr_voice', 'ko_af_ps1.tsv'), encoding='utf-8').read().splitlines():
        key, v = l.split('\t')[:2]
        m, af, k = key.rsplit('_', 2)
        if v.strip(): out[m][(int(af[2:]) << 24) | int(k)] = v.strip().replace('…', '...')
    return out


def make_codec(ko):
    xa_txt = [v for rr in load_xa().values() for _, _, v in rr]
    v_txt = [v for m in load_voice().values() for v in m.values()]          # 12-10 짧은 무전
    return Codec(ko['STRKTEXT'].values(), [v for f in TEXTS[1:] for v in ko[f].values()] + xa_txt + v_txt)


def voice_blobs(codec, pfn7, rd, module):
    """작전마다 묶음 = 모듈(꼬리표 +4) + 열쇠표 {u32 열쇠, u32 묶음 안 위치} … −1 + 덩이(XA 덩이 꼴, 시각 = VSync 수) → [(맵, 꼬리표, 바이트)]"""
    n = struct.unpack_from('<H', pfn7, 0xA)[0]
    adv = {}
    for i in range(n):
        c, w, h, tx, ty, a, xo, yo = struct.unpack_from('<HBBHHbbb', pfn7, 0x20 + 11 * i); adv[c] = a
    cw = lambda c: SET2['adv'] if c in codec.k else (adv[0x85] if c == '…' else adv[ord(c)])
    vo = load_voice(); res = []
    for m in VMAPS:
        dur = {}
        d = rd('/DATA/%s.WLD' % m); x = d.find(b'FAPG')
        while x >= 0:
            fid = struct.unpack_from('<H', d, x + 12)[0]
            for k, (nb, sr) in enumerate(fapg_pieces(d, x)): dur[(fid << 8) | k] = nb / 16 * 28 / sr
            x = d.find(b'FAPG', x + 4)
        for af in range(1, 10):
            try: d = rd('/DATA/%s.AF%d' % (m, af))
            except KeyError: continue
            for k, (nb, sr) in enumerate(fapg_pieces(d, 0)): dur[(af << 24) | k] = nb / 16 * 28 / sr
        keys = sorted(vo[m]); body = bytearray(); tab = bytearray()
        base = len(module) + 8 * len(keys) + 4
        for key in keys:
            v = vo[m][key]; assert key in dur, (m, hex(key), v)
            b = max(int(round((dur[key] + SUB_TAIL) * 60)), V_MINF)
            lines = wrap_px(v, cw, SUB_W)
            for ln in lines: assert sum(cw(c) for c in ln) <= 316, ('자막 줄 폭', m, hex(key), ln)
            npg = -(-len(lines) // SUB_MAXL); per = -(-len(lines) // npg)
            pages = [lines[j:j + per] for j in range(0, len(lines), per)]
            tot = sum(len(''.join(pg)) for pg in pages); t = 0; ents = []
            for j, pg in enumerate(pages):
                t1 = b if j == len(pages) - 1 else t + b * len(''.join(pg)) / tot
                ents.append((int(round(t)), max(int(round(t1)), int(round(t)) + 1), pg)); t = t1
            head = bytearray(); texts = bytearray(); tb = 6 * len(ents) + 2
            for s0, e0, pg in ents:
                head += struct.pack('<HHH', s0, e0, tb + len(texts))
                texts += bytes([len(pg)]) + b''.join(codec.encode(x) + b'\0' for x in pg)
            body += b'\0' * (-len(body) % 2)
            tab += struct.pack('<II', key, base + len(body)); body += head + struct.pack('<H', 0xFFFF) + texts
        tag = ord(m[0].lower()) << 8 | ord(m[1].lower())
        blob = bytearray(module) + tab + struct.pack('<i', -1) + body
        struct.pack_into('<H', blob, 4, tag)
        blob += b'\0' * (-len(blob) % 2048)
        assert VR + len(blob) <= VR_END, ('작전 무전 묶음이 자리 초과', m, len(blob))
        res.append((m, tag, bytes(blob), len(keys)))
    return res


VMOD_ASM = r"""
vmod:
  .word {VMAGIC}
  .word 0
  j     vstart
  nop
  j     vframe
  nop
vchunk:
  .word 0
vstart_t:
  .word 0
vstart:
  andi  $a2, $a2, 0xff
  beqz  $a0, vs_w
  andi  $a1, $a1, 0xffff
  lui   $t0, %hi({VAF})
  lw    $t0, %lo({VAF})($t0)
  nop
  addiu $t0, $t0, 1
  sll   $t0, $t0, 24
  b     vs_k
  or    $t0, $t0, $a2
vs_w:
  sll   $t0, $a1, 8
  or    $t0, $t0, $a2
vs_k:
  lui   $t1, %hi({VKEYS})
  addiu $t1, $t1, %lo({VKEYS})
  addiu $t4, $zero, -1
vs_l:
  lw    $t2, 0($t1)
  lw    $t3, 4($t1)
  beq   $t2, $t4, vs_ret
  nop
  bne   $t2, $t0, vs_l
  addiu $t1, $t1, 8
  lui   $t1, %hi({VMOD})
  addiu $t1, $t1, %lo({VMOD})
  addu  $t3, $t3, $t1
  lui   $t5, 0x8008
  lw    $t5, -0x3b8c($t5)
  lui   $t4, %hi({VCHUNK})
  sw    $t3, %lo({VCHUNK})($t4)
  lui   $t4, %hi({VSTART_T})
  sw    $t5, %lo({VSTART_T})($t4)
vs_ret:
  jr    $ra
  nop

vframe:
  lui   $t0, %hi({VCHUNK})
  lw    $t0, %lo({VCHUNK})($t0)
  nop
  beqz  $t0, vf_ret0
  nop
  addiu $sp, $sp, -0x120
  sw    $ra, 0x11c($sp)
  sw    $s0, 0x118($sp)
  sw    $s1, 0x114($sp)
  sw    $s2, 0x110($sp)
  sw    $s3, 0x10c($sp)
  sw    $s4, 0x108($sp)
  sw    $a0, 0x104($sp)
  sw    $a1, 0x100($sp)
  sw    $a2, 0xfc($sp)
  sw    $a3, 0xf8($sp)
  move  $s0, $t0
  lui   $t1, 0x8008
  lw    $t1, -0x3b8c($t1)
  lui   $t2, %hi({VSTART_T})
  lw    $t2, %lo({VSTART_T})($t2)
  nop
  subu  $s1, $t1, $t2
  move  $t0, $s0
vf_loop:
  lhu   $t1, 0($t0)
  lhu   $t2, 2($t0)
  lhu   $t3, 4($t0)
  ori   $at, $zero, 0xffff
  beq   $t1, $at, vf_end
  slt   $at, $s1, $t1
  bnez  $at, vf_out
  slt   $at, $s1, $t2
  bnez  $at, vf_hit
  nop
  b     vf_loop
  addiu $t0, $t0, 6
vf_end:
  lui   $t0, %hi({VCHUNK})
  b     vf_out
  sw    $zero, %lo({VCHUNK})($t0)
vf_hit:
  addu  $s2, $s0, $t3
  lui   $t0, %hi({BUSY})
  ori   $t1, $zero, 1
  sw    $t1, %lo({BUSY})($t0)
  lui   $t0, 0x8009
  addiu $t0, $t0, -0x72d8
  addiu $t1, $sp, 0x20
  addiu $t2, $t0, 204
vf_sv:
  lw    $t3, 0($t0)
  addiu $t0, $t0, 4
  sw    $t3, 0($t1)
  bne   $t0, $t2, vf_sv
  addiu $t1, $t1, 4
  jal   {SDRAW}
  nop
  lui   $t0, 0x8009
  addiu $t0, $t0, -0x72d8
  addiu $t1, $sp, 0x20
  addiu $t2, $t0, 204
vf_rl:
  lw    $t3, 0($t1)
  addiu $t1, $t1, 4
  sw    $t3, 0($t0)
  addiu $t0, $t0, 4
  bne   $t0, $t2, vf_rl
  nop
  lui   $t0, %hi({BUSY})
  sw    $zero, %lo({BUSY})($t0)
vf_out:
  lw    $ra, 0x11c($sp)
  lw    $s0, 0x118($sp)
  lw    $s1, 0x114($sp)
  lw    $s2, 0x110($sp)
  lw    $s3, 0x10c($sp)
  lw    $s4, 0x108($sp)
  lw    $a0, 0x104($sp)
  lw    $a1, 0x100($sp)
  lw    $a2, 0xfc($sp)
  lw    $a3, 0xf8($sp)
  addiu $sp, $sp, 0x120
vf_ret0:
  jr    $ra
  nop
  .align 2
vkeys:
"""


def vmodule(fmt):
    # ★keystone 은 이름표의 %hi/%lo 를 0 으로 만든다(숫자만 됨) → 이름표 주소를 숫자로 넣고 두 번 조립(vkeys = 모듈 끝)
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS32 + keystone.KS_MODE_LITTLE_ENDIAN)
    f = dict(fmt, VMOD=VR, VCHUNK=VR + 0x18, VSTART_T=VR + 0x1C, VKEYS=VR)
    n = len(ks.asm('.set noreorder\n.set noat\n' + VMOD_ASM.format(**f), VR)[0])
    f['VKEYS'] = VR + n
    b, _ = ks.asm('.set noreorder\n.set noat\n' + VMOD_ASM.format(**f), VR)
    b = bytes(b); assert len(b) == n and struct.unpack_from('<I', b, 0)[0] == VMAGIC
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)
    for i in md.disasm(b[0x20:], VR + 0x20):            # 이름표 자리 검산: lui 0 이 없어야
        assert not (i.mnemonic == 'lui' and i.op_str.endswith(', 0')), ('lui 0', hex(i.address))
    bad = check_load_delay(b[0x20:], VR + 0x20); assert not bad, ('vmod', bad)
    return b


def load_ko():
    ko = {n: {} for n in TEXTS}
    d = os.path.join(ROOT, 'work', 'tr')
    for fn in sorted(os.listdir(d)):                     # ko_STRKTEXT < ko_add_STRKTEXT (대문자 먼저) → add 가 덮어씀
        if not (fn.startswith('ko_') and fn.endswith('.tsv')): continue
        for l in open(os.path.join(d, fn), encoding='utf-8').read().splitlines():
            if '\t' not in l: continue
            k, _, v = l.partition('\t'); f, i = k.split(':')
            if f in ko and v: ko[f][int(i)] = v
    return ko


class Codec:
    def __init__(self, first, rest):
        syl = lambda ts: {c for t in ts for c in t if '가' <= c <= '힣'}
        a = sorted(syl(first)) + [EXTRA]
        b = sorted(syl(rest) - set(a))
        self.chars = a + b; self.nfirst = len(a)
        self.k = {c: i for i, c in enumerate(self.chars)}
        self.nlead = (len(self.chars) + NT - 1) // NT

    def code(self, k): return ((LEAD0 + k // NT) << 8) | (TRAIL0 + k % NT)

    def encode(self, s):
        out = bytearray(); i = 0
        while i < len(s):
            m = re.match(r'\{([0-9A-F]{2})\}', s[i:])
            if m: out.append(int(m.group(1), 16)); i += 4; continue
            c = s[i]; i += 1
            if c in self.k: out += struct.pack('>H', self.code(self.k[c])); continue
            if c == '…': out.append(0x85); continue
            o = ord(c)
            if 0x20 <= o < 0x7F: out.append(o); continue
            raise ValueError('인코딩 불가 글자 %r in %r' % (c, s))
        return bytes(out)


def fix_tokens(src, ko):
    """원문 끝 0x0B(여러 개 가능) 를 번역 끝에 맞춤"""
    body = src.rstrip(b'\x0b'); tail = len(src) - len(body)
    assert not [b for b in body if b < 0x20], src
    return re.sub(r'\{0B\}', '', ko) + '{0B}' * tail


def glyph_set(chars, st):
    """[GH행 × W열 0/1] — 잉크 맨 위를 0행으로(가운뎃점은 한글 행 기준 그대로)"""
    g, meta = bdf.load(os.path.join(FONTDIR, st['bdf']))
    full = bdf.render(g[ord('뷁')], meta['ascent'], cell=16)
    hh = sum(1 for r in full if any(r))
    out = []
    for c in chars:
        px = bdf.render(g[ord(c)], meta['ascent'], cell=16)
        ink = [y for y in range(16) if any(px[y])]
        top = ink[0] if ink else 0
        if c == EXTRA: top = meta['ascent'] - hh
        out.append([[1 if 0 <= top + y < 16 and px[top + y][x] else 0 for x in range(st['W'])] for y in range(st['GH'])])
    return out


def band_blob(gl, st):
    W, GH, PER = st['W'], st['GH'], st['PER']
    band = 128 * GH; nb = (len(gl) + PER - 1) // PER
    img = bytearray(band * nb)
    for k, g in enumerate(gl):
        b, c = divmod(k, PER); x0 = c * W
        for y in range(GH):
            for x in range(W):
                if g[y][x]:
                    X = x0 + x; o = b * band + y * 128 + X // 2
                    img[o] |= 0x0F if X % 2 == 0 else 0xF0
    return bytes(img), nb, band


def build_pfn(d, codec, st, setno, nchars=None):
    n = struct.unpack_from('<H', d, 0xA)[0]; io = struct.unpack_from('<I', d, 0x1C)[0]
    assert 0x20 + 11 * n <= io
    recs = [d[0x20 + 11 * i:0x20 + 11 * i + 11] for i in range(n)]
    codes = [struct.unpack_from('<H', r)[0] for r in recs]
    assert codes == sorted(codes) and max(codes) < (LEAD0 << 8)
    for k in range(nchars or len(codec.chars)):
        recs.append(struct.pack('<HBBHHbbb', codec.code(k), st['W'], st['GH'], k, 0x100 * setno, st['adv'], 0, st['yoff']))
    c2 = [struct.unpack_from('<H', r)[0] for r in recs]
    assert c2 == sorted(set(c2)) and c2[:n] == codes
    body = bytearray(d[:0x20]); struct.pack_into('<H', body, 0xA, len(recs))
    body += b''.join(recs); body += b'\0' * (-len(body) % 4)
    struct.pack_into('<I', body, 0x1C, len(body))
    out = body + d[io:]
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out)


def build_idf(d, ko, codec):
    S = idf.strings(d)
    dat = bytearray(); offs = []
    for i, s in enumerate(S):
        b = codec.encode(fix_tokens(s, ko[i])) if ko.get(i) else s
        assert b'\0' not in b
        offs.append(len(dat)); dat += b + b'\0'
    dat += b'\0' * (-len(dat) % 4)
    tl = struct.pack('<I', len(S)) + b''.join(struct.pack('<II', o, 0) for o in offs)
    assert [t for t, _ in idf.chunks(d)] == [b'taDI', b'TLDI']
    return b'taDI' + struct.pack('<I', len(dat) + 8) + dat + b'TLDI' + struct.pack('<I', len(tl) + 8) + tl


def credits_with_blob(d, blob):
    d = d + b'\0' * (-len(d) % 4)
    assert sum(8 + len(c) for _, c in idf.chunks(d)) <= len(d)
    out = d + b'KOFN' + struct.pack('<I', len(blob) + 8) + blob
    assert [t for t, _ in idf.chunks(out)][-1] == b'KOFN'
    return out, len(d) + 8


# 자료(0x800606E0): KNAME 12 · KV1 24 · KV2 24 · FEDESC 2×28+4 · GDESC 28+4
#   KV = PER, W, GH, X0, V0(=Y0−256), R     DESC = kv 주소, X0, Y0, R, 파일 위치, 띠 수, 띠 바이트 (kv=0 이면 끝)
ASM = r'''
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
  addiu $sp, $sp, -0x30
  sw    $ra, 0x2c($sp)
  sw    $a2, 0x28($sp)
  srl   $t0, $t0, 8
  addiu $t0, $t0, -1
  sll   $t1, $t0, 4
  sll   $t0, $t0, 3
  addu  $t0, $t0, $t1
  lui   $t9, %hi({KV1})
  addiu $t9, $t9, %lo({KV1})
  addu  $t9, $t9, $t0
  lw    $t1, 0($t9)
  lw    $t2, 4($t9)
  divu  $zero, $a3, $t1
  lw    $t5, 20($t9)
  lw    $t6, 12($t9)
  lw    $t7, 16($t9)
  lw    $t8, 8($t9)
  mflo  $t3
  mfhi  $t4
  nop
  nop
  multu $t4, $t2
  mflo  $a3
  nop
  nop
  divu  $zero, $t3, $t5
  mflo  $t3
  mfhi  $t4
  sll   $t3, $t3, 6
  addu  $t6, $t6, $t3
  multu $t4, $t8
  mflo  $t4
  lw    $t1, 0x44($sp)
  lw    $t2, 0x48($sp)
  addu  $t7, $t7, $t4
  sw    $t7, 0x10($sp)
  sw    $t1, 0x14($sp)
  sw    $t2, 0x18($sp)
  lw    $t3, 0xc($a2)
  nop
  sw    $t3, 0x24($sp)
  andi  $t4, $t3, 0xfc00
  or    $t4, $t4, $t6
  lui   $t5, 0x100
  or    $t4, $t4, $t5
  jal   0x80050dbc
  sw    $t4, 0xc($a2)
  lw    $a2, 0x28($sp)
  lw    $t3, 0x24($sp)
  lw    $ra, 0x2c($sp)
  sw    $t3, 0xc($a2)
  jr    $ra
  addiu $sp, $sp, 0x30

kload:
  addiu $sp, $sp, -0x38
  sw    $ra, 0x34($sp)
  sw    $s0, 0x30($sp)
  sw    $s1, 0x2c($sp)
  sw    $s2, 0x28($sp)
  sw    $s3, 0x24($sp)
  move  $s3, $a0
  sw    $zero, 0x18($sp)
  lui   $a0, %hi({KNAME})
  addiu $a0, $a0, %lo({KNAME})
  lui   $a1, 0x8008
  lw    $a1, -0x20c8($a1)
  addiu $a2, $sp, 0x18
  addiu $a3, $sp, 0x1c
  ori   $t0, $zero, 1
  jal   0x8001ece0
  sw    $t0, 0x10($sp)
  lw    $s2, 0x18($sp)
  nop
  beqz  $s2, kl_end
  nop
kl_desc:
  lw    $t9, 0($s3)
  nop
  beqz  $t9, kl_free
  nop
  lw    $t1, 4($s3)
  lw    $t2, 8($s3)
  lw    $t3, 12($s3)
  sw    $t1, 12($t9)
  addiu $t4, $t2, -0x100
  sw    $t4, 16($t9)
  sw    $t3, 20($t9)
  lw    $s0, 16($s3)
  move  $s1, $zero
  addu  $s0, $s0, $s2
kl_band:
  lw    $t0, 20($s3)
  nop
  slt   $at, $s1, $t0
  beqz  $at, kl_next
  nop
  lw    $t9, 0($s3)
  nop
  lw    $t5, 20($t9)
  lw    $t8, 8($t9)
  divu  $zero, $s1, $t5
  lw    $t6, 12($t9)
  lw    $t7, 8($s3)
  mflo  $t0
  mfhi  $t1
  sll   $t0, $t0, 6
  addu  $t6, $t6, $t0
  multu $t1, $t8
  mflo  $t1
  sll   $t0, $t8, 16
  addu  $t7, $t7, $t1
  sll   $t7, $t7, 16
  or    $t6, $t6, $t7
  sw    $t6, 0x10($sp)
  ori   $t0, $t0, 64
  sw    $t0, 0x14($sp)
  move  $a1, $s0
  jal   0x80051ba8
  addiu $a0, $sp, 0x10
  lw    $t0, 24($s3)
  addiu $s1, $s1, 1
  b     kl_band
  addu  $s0, $s0, $t0
kl_next:
  b     kl_desc
  addiu $s3, $s3, 28
kl_free:
  lui   $v0, 0x8008
  lw    $v0, -0x20d4($v0)
  move  $a0, $s2
  jalr  $v0
  nop
kl_end:
  lw    $ra, 0x34($sp)
  lw    $s0, 0x30($sp)
  lw    $s1, 0x2c($sp)
  lw    $s2, 0x28($sp)
  lw    $s3, 0x24($sp)
  jr    $ra
  addiu $sp, $sp, 0x38

kreload:
  b     kr_go
  addiu $sp, $sp, -0x30
kr_close:
  jal   0x8001d828
  move  $a0, $s0
kr_end:
  lw    $ra, 0x2c($sp)
  lw    $s0, 0x28($sp)
  lw    $s1, 0x24($sp)
  lw    $s2, 0x20($sp)
  lw    $s3, 0x1c($sp)
  jr    $ra
  addiu $sp, $sp, 0x30
kr_go:
  sw    $ra, 0x2c($sp)
  sw    $s0, 0x28($sp)
  sw    $s1, 0x24($sp)
  sw    $s2, 0x20($sp)
  sw    $s3, 0x1c($sp)
  lui   $a0, %hi({KNAME})
  addiu $a0, $a0, %lo({KNAME})
  lui   $a1, 0x8008
  jal   0x8001db4c
  lw    $a1, -0x20c8($a1)
  bltz  $v0, kr_end
  move  $s0, $v0
  lw    $v0, 0x50($gp)
  ori   $a0, $zero, {KCHUNK}
  jalr  $v0
  ori   $a1, $zero, 1
  beqz  $v0, kr_close
  move  $s1, $v0
  move  $s2, $zero
  lui   $s3, {KOFF_HI}
  j     {KRLOOP}
  ori   $s3, $s3, {KOFF_LO}

kr_b:
kr_loop:
  move  $a0, $s0
  move  $a1, $s3
  jal   0x8001dd78
  move  $a2, $zero
  move  $a0, $s0
  move  $a1, $s1
  ori   $a2, $zero, {KCHUNK}
  jal   0x8001e070
  move  $a3, $zero
  sll   $t0, $s2, 6
  addiu $t0, $t0, {KX0}
  lui   $t1, {KY0}
  or    $t0, $t0, $t1
  sw    $t0, 0x10($sp)
  lui   $t1, {KH}
  ori   $t1, $t1, 64
  sw    $t1, 0x14($sp)
  addiu $a0, $sp, 0x10
  jal   0x80051ba8
  move  $a1, $s1
  addiu $s2, $s2, 1
  slti  $t0, $s2, {KNCOL}
  bnez  $t0, kr_loop
  addiu $s3, $s3, {KCHUNK}
  lw    $v0, 0x4c($gp)
  move  $a0, $s1
  jalr  $v0
  nop
  j     {KRCLOSE}
  nop

kinst_fe:
  addiu $sp, $sp, -0x18
  sw    $ra, 0x14($sp)
  jal   0x80050ea8
  nop
  lui   $a0, %hi({FEDESC})
  jal   {KLOAD}
  addiu $a0, $a0, %lo({FEDESC})
  lui   $t0, %hi({F7FE})
  addiu $t0, $t0, %lo({F7FE})
  lui   $t1, %hi({SUBFONT})
  sw    $t0, %lo({SUBFONT})($t1)
  lw    $ra, 0x14($sp)
  nop
  jr    $ra
  addiu $sp, $sp, 0x18

kvid:
  addiu $sp, $sp, -0x18
  sw    $ra, 0x14($sp)
  jal   0x800543a8
  nop
  b     kv_tail
  nop
  addiu $sp, $sp, -0x18
  sw    $ra, 0x14($sp)
  jal   0x8005472c
  nop
kv_tail:
  sw    $v0, 0x10($sp)
  jal   {KRELOAD}
  nop
  lw    $v0, 0x10($sp)
  lw    $ra, 0x14($sp)
  nop
  jr    $ra
  addiu $sp, $sp, 0x18

kinst_game:
  addiu $sp, $sp, -0x18
  sw    $ra, 0x14($sp)
  jal   0x80050ea8
  nop
  lui   $a0, %hi({GDESC})
  jal   {KLOAD}
  addiu $a0, $a0, %lo({GDESC})
  lui   $t0, %hi({F7GAME})
  addiu $t0, $t0, %lo({F7GAME})
  lui   $t1, %hi({SUBFONT})
  sw    $t0, %lo({SUBFONT})($t1)
  lw    $ra, 0x14($sp)
  nop
  jr    $ra
  addiu $sp, $sp, 0x18
'''
ASM += r'''
sopen:
  addiu $sp, $sp, -0x40
  sw    $ra, 0x3c($sp)
  sw    $s0, 0x38($sp)
  sw    $s1, 0x34($sp)
  sw    $s2, 0x28($sp)
  sw    $a0, 0x30($sp)
  sw    $a1, 0x2c($sp)
  lw    $t0, 0x5e4($gp)
  nop
  beqz  $t0, so_nostop
  nop
  jal   0x8005634c
  nop
so_nostop:
  lui   $s2, %hi({SUBBUF})
  lw    $a0, %lo({SUBBUF})($s2)
  nop
  beqz  $a0, so_key
  sw    $zero, %lo({SUBBUF})($s2)
  lw    $v0, 0x4c($gp)
  nop
  jalr  $v0
  nop
so_key:
  lw    $a0, 0x30($sp)
  nop
  lbu   $t0, 4($a0)
  lbu   $t1, 5($a0)
  lw    $t2, 0x1c($a0)
  addiu $t0, $t0, -48
  sll   $t3, $t0, 3
  sll   $t0, $t0, 1
  addu  $t0, $t0, $t3
  addiu $t1, $t1, -48
  addu  $t0, $t0, $t1
  addiu $t2, $t2, -1
  sltiu $at, $t0, 12
  beqz  $at, so_done
  sltiu $at, $t2, 32
  beqz  $at, so_done
  sll   $t0, $t0, 5
  j     {SOPEN2}
  addu  $s1, $t0, $t2
so_done:
  lw    $ra, 0x3c($sp)
  lw    $s0, 0x38($sp)
  lw    $s1, 0x34($sp)
  lw    $s2, 0x28($sp)
  lw    $a0, 0x30($sp)
  lw    $a1, 0x2c($sp)
  j     0x80056740
  addiu $sp, $sp, 0x40

sopen2:
  lui   $a0, %hi({LOGNAME})
  addiu $a0, $a0, %lo({LOGNAME})
  lui   $a1, 0x8008
  jal   0x8001db4c
  lw    $a1, -0x20c8($a1)
  bltz  $v0, so2_out
  move  $s0, $v0
  move  $a0, $s0
  sll   $a1, $s1, 3
  jal   0x8001dd78
  move  $a2, $zero
  move  $a0, $s0
  addiu $a1, $sp, 0x18
  ori   $a2, $zero, 8
  jal   0x8001e070
  move  $a3, $zero
  lw    $a0, 0x1c($sp)
  lw    $v0, 0x50($gp)
  beqz  $a0, so2_close
  ori   $a1, $zero, 1
  jalr  $v0
  nop
  beqz  $v0, so2_close
  move  $s1, $v0
  move  $a0, $s0
  lw    $a1, 0x18($sp)
  jal   0x8001dd78
  move  $a2, $zero
  move  $a0, $s0
  move  $a1, $s1
  lw    $a2, 0x1c($sp)
  jal   0x8001e070
  move  $a3, $zero
  sw    $s1, %lo({SUBBUF})($s2)
so2_close:
  jal   0x8001d828
  move  $a0, $s0
so2_out:
  j     {SODONE}
  nop

sdraw:
  move  $s1, $ra
  lw    $t3, 0x0b4($gp)
  lui   $a0, %hi({SUBFONT})
  lw    $a0, %lo({SUBFONT})($a0)
  nop
  beqz  $a0, sd_ret
  nop
  jal   0x80050e54
  nop
  jal   0x80050b78
  move  $a0, $zero
  lbu   $s3, 0($s2)
  addiu $s2, $s2, 1
  addiu $t0, $s3, -1
  sll   $t1, $t0, 3
  sll   $t2, $t0, 1
  addu  $t1, $t1, $t2
  addu  $t1, $t1, $t0
  ori   $s4, $zero, {SUB_YB}
  subu  $s4, $s4, $t1
  sll   $t3, $t3, {SUB_MAPUP_SH}
  subu  $s4, $s4, $t3
sf_ln:
  beqz  $s3, sd_ret
  move  $a0, $s2
  ori   $a1, $zero, 160
  jal   0x800506a8
  move  $a2, $s4
sf_sk:
  lbu   $t0, 0($s2)
  addiu $s2, $s2, 1
  bnez  $t0, sf_sk
  nop
  addiu $s3, $s3, -1
  b     sf_ln
  addiu $s4, $s4, {SUB_LH}
sd_ret:
  jr    $s1
  nop

sframe_end:
  lui   $t0, %hi({SUBBUF})
  lw    $t1, %lo({SUBBUF})($t0)
  lui   $t0, %hi({BUSY})
  beqz  $t1, sfe_v
  ori   $t1, $zero, 2
  sw    $t1, %lo({BUSY})($t0)
sfe_j:
  j     {SFRAME}
  nop
sfe_v:
  lui   $t1, 0x8020
  lw    $t2, -0x4000($t1)
  lui   $t3, {VM_HI}
  ori   $t3, $t3, {VM_LO}
  bne   $t2, $t3, sfe_j
  nop
  addiu $sp, $sp, -0x20
  sw    $ra, 0x1c($sp)
  jal   {VFRAME}
  nop
  lw    $ra, 0x1c($sp)
  j     {SFRAME}
  addiu $sp, $sp, 0x20
sframe:
  lui   $t0, %hi({BUSY})
  lw    $t1, %lo({BUSY})($t0)
  lw    $t2, 0x818($gp)
  lui   $t3, %hi({SUBBUF})
  addiu $at, $t1, -2
  beqz  $at, sf_go
  lw    $t3, %lo({SUBBUF})($t3)
  bnez  $t1, sf_orig
  nop
  blez  $t2, sf_orig
  nop
sf_go:
  nop
  beqz  $t3, sf_orig
  ori   $t1, $zero, 1
  sw    $t1, %lo({BUSY})($t0)
  addiu $sp, $sp, -0x120
  sw    $ra, 0x11c($sp)
  sw    $s0, 0x118($sp)
  sw    $s1, 0x114($sp)
  sw    $s2, 0x110($sp)
  sw    $s3, 0x10c($sp)
  sw    $s4, 0x108($sp)
  sw    $a0, 0x104($sp)
  sw    $a1, 0x100($sp)
  sw    $a2, 0xfc($sp)
  sw    $a3, 0xf8($sp)
  move  $s0, $t3
  lw    $t0, 0x618($gp)
  lw    $t3, 0x5e4($gp)
  beqz  $t0, sf_free
  nop
  lw    $t1, 0($t0)
  ori   $t2, $zero, 1
  bne   $t1, $t2, sf_free
  nop
  beqz  $t3, sf_free
  nop
  lw    $t3, 0x60c($gp)
  lbu   $t0, 0x5fe($gp)
  bnez  $t3, sf_out
  lbu   $t1, 0x5ff($gp)
  lbu   $t2, 0x600($gp)
  sb    $t0, 0x10($sp)
  sb    $t1, 0x11($sp)
  sb    $t2, 0x12($sp)
  sb    $zero, 0x13($sp)
  jal   0x8006f440
  addiu $a0, $sp, 0x10
  move  $s1, $v0
  lui   $a0, 0x8008
  jal   0x8006f440
  addiu $a0, $a0, -0x1b1c
  subu  $s1, $s1, $v0
  addiu $s1, $s1, 150
  move  $t0, $s0
sf_loop:
  lhu   $t1, 0($t0)
  lhu   $t2, 2($t0)
  lhu   $t3, 4($t0)
  ori   $at, $zero, 0xffff
  beq   $t1, $at, sf_out
  slt   $at, $s1, $t1
  bnez  $at, sf_out
  slt   $at, $s1, $t2
  bnez  $at, sf_hit
  nop
  b     sf_loop
  addiu $t0, $t0, 6
sf_hit:
  addu  $s2, $s0, $t3
  lui   $t0, 0x8009
  addiu $t0, $t0, -0x72d8
  addiu $t1, $sp, 0x20
  addiu $t2, $t0, 204
sf_sv:
  lw    $t3, 0($t0)
  addiu $t0, $t0, 4
  sw    $t3, 0($t1)
  bne   $t0, $t2, sf_sv
  addiu $t1, $t1, 4
  jal   {SDRAW}
  nop
sf_rs:
  lui   $t0, 0x8009
  addiu $t0, $t0, -0x72d8
  addiu $t1, $sp, 0x20
  addiu $t2, $t0, 204
sf_rl:
  lw    $t3, 0($t1)
  addiu $t1, $t1, 4
  sw    $t3, 0($t0)
  addiu $t0, $t0, 4
  bne   $t0, $t2, sf_rl
  nop
  b     sf_out
  nop
sf_free:
  lui   $t0, %hi({SUBBUF})
  sw    $zero, %lo({SUBBUF})($t0)
  lw    $v0, 0x4c($gp)
  nop
  jalr  $v0
  move  $a0, $s0
sf_out:
  lw    $ra, 0x11c($sp)
  lw    $s0, 0x118($sp)
  lw    $s1, 0x114($sp)
  lw    $s2, 0x110($sp)
  lw    $s3, 0x10c($sp)
  lw    $s4, 0x108($sp)
  lw    $a0, 0x104($sp)
  lw    $a1, 0x100($sp)
  lw    $a2, 0xfc($sp)
  lw    $a3, 0xf8($sp)
  addiu $sp, $sp, 0x120
  lui   $t0, %hi({BUSY})
  sw    $zero, %lo({BUSY})($t0)
sf_orig:
  lw    $v0, 0x818($gp)
  j     0x80013780
  addiu $sp, $sp, -0x30

vplay:
  addiu $sp, $sp, -0x38
  sw    $ra, 0x24($sp)
  sw    $a0, 0x20($sp)
  sw    $a1, 0x1c($sp)
  sw    $a2, 0x18($sp)
  lw    $t0, 0x19c($gp)
  sw    $a3, 0x14($sp)
  beqz  $t0, vp_out
  lbu   $a0, 0($t0)
  lbu   $t1, 1($t0)
  sll   $a0, $a0, 8
  jal   {VENS}
  or    $a0, $a0, $t1
  beqz  $v0, vp_out
  lw    $a0, 0x18($sp)
  move  $a1, $s2
  jal   {VSTART}
  move  $a2, $s4
vp_out:
  lw    $ra, 0x24($sp)
  lw    $a0, 0x20($sp)
  lw    $a1, 0x1c($sp)
  lw    $a2, 0x18($sp)
  lw    $a3, 0x14($sp)
  j     0x80024dcc
  addiu $sp, $sp, 0x38

vens:
  sw    $ra, 0x34($sp)
  sw    $s0, 0x30($sp)
  sw    $s1, 0x2c($sp)
  sw    $s2, 0x28($sp)
  lui   $s0, 0x8020
  lw    $t1, -0x4000($s0)
  lhu   $t3, -0x3ffc($s0)
  lui   $t2, {VM_HI}
  ori   $t2, $t2, {VM_LO}
  bne   $t1, $t2, ve_ld
  ori   $v0, $zero, 1
  beq   $t3, $a0, ve_jr
  nop
ve_ld:
  sw    $zero, -0x4000($s0)
  lui   $t0, %hi({VTAB})
  addiu $t0, $t0, %lo({VTAB})
ve_f:
  lw    $s1, 0($t0)
  lhu   $t1, 4($t0)
  beqz  $s1, ve_jn
  lhu   $s2, 6($t0)
  bne   $t1, $a0, ve_f
  addiu $t0, $t0, 8
  j     {VOPEN}
ve_jn:
  move  $v0, $zero
ve_jr:
  j     {VRET}
  nop

vopen:
  lui   $a0, %hi({LOGNAME})
  addiu $a0, $a0, %lo({LOGNAME})
  lui   $a1, 0x8008
  jal   0x8001db4c
  lw    $a1, -0x20c8($a1)
  bltz  $v0, vo_no
  move  $s0, $v0
  move  $a0, $s0
  move  $a1, $s1
  jal   0x8001dd78
  move  $a2, $zero
  move  $a0, $s0
  lui   $a1, 0x8020
  addiu $a1, $a1, -0x4000
  move  $a2, $s2
  jal   0x8001e070
  move  $a3, $zero
  jal   0x8001d828
  move  $a0, $s0
  j     {VCHK}
  nop
vo_no:
  j     {VRET}
  move  $v0, $zero

vchk:
  lui   $t0, 0x8020
  lw    $t1, -0x4000($t0)
  lui   $t2, {VM_HI}
  ori   $t2, $t2, {VM_LO}
  xor   $v0, $t1, $t2
  sltiu $v0, $v0, 1
vret:
  lw    $ra, 0x34($sp)
  lw    $s0, 0x30($sp)
  lw    $s1, 0x2c($sp)
  lw    $s2, 0x28($sp)
  jr    $ra
  nop
vaf:
  lui   $t0, %hi({VAF})
  j     0x80028524
  sw    $a0, %lo({VAF})($t0)
'''
WHERE = dict(kfetch='kfetch', kdraw='kdraw', kload='kload', kreload='kload', kr_b='krel', kinst_fe='kinst', kvid='kfetch', kinst_game='kinst', sopen='sopen', sopen2='sopen2', sframe_end='misc', sframe='sframe', sdraw='sdraw')
WHERE.update(vplay='vplay', vens='vens', vopen='vopen', vchk='vchk', vret='vchk', vaf='vchk')

# ───────── 동영상 자막 (2026-12-10, 하스피 «플스 동영상 ㄱ», docs §16) ─────────
#  재생기 0x800539FC(FSV·WVE, MDEC 덩이 +0xC = 프레임 번호 BE — 새턴과 프레임 수 같음 → 새턴 시각 / 0.0809 그대로)
#  · 영상 열기 jal 0x8001DB4C 두 곳(0x80054110 = 0x800540B4 메뉴·컷신, 0x800543F8 = 0x800543A8 게임 안 정보) → mvopen:
#    LOG.BAK 의 «영상 모듈(코드+목록)» 을 VR 에 읽고(무전 모듈 자리 — 꼬리표 −1 이라 다음 무전 때 vens 가 다시 읽음) → 모듈 mstart(이름 해시 → 그 영상 덩이 읽기)
#  · 표시 jal 0x800524F4 (0x80053D60) → mvpres: VR 이 영상 모듈이면 mframe — 보일 프레임(덩이 번호−1, 디코드가 한 박자 늦음)의 쪽을
#    VRAM 버퍼(24비트면 바이트 3) 줄마다 StoreImage → 반 어둡게 + 흰 글자 → LoadImage (CPU 그리기, GPU 는 24비트 위에 못 그림)
#    버퍼 자리: 0x128=0(디코더 1) x = arg(sp+0x28)×f/2, y = arg(sp+0x68) + 256×표시 번호 · 0x128≠0(디코더 2) = ctx + 8×표시 번호 사각형
MVCAVES = dict(mvopen=(0x80017B9C, 0x80017BE4), mvl=(0x800513F4, 0x80051438), mvpres=(0x80060C3C, 0x80060C80))   # deadcode·스테이트 5장 참조 0
MV_P = 0.0809                  # 새턴 프레임 주기(초) — PS1 MDEC 프레임 수 = 새턴 프레임 수(176개 대조)
MV_GH, MV_LH, MV_MB = 13, 15, 4      # 글자 행(갈무리11 위 3행부터 13행) · 줄 간격(위아래 1행 띠) · 아래 여백
MV_MAXL, MV_MARGIN, MV_TAIL = 3, 8, 0.4
MV_MOD = 0x1000                # 모듈+목록 자리(VR 앞 2섹터) — 영상 덩이는 VR+0x1000 ~ VR_END(6 KB, 섹터 단위 읽기)
MV_FR = 0x440                  # mframe 스택(줄 버퍼 976 B: 320×3)
MV_ASM = r'''
mvopen:
  addiu $sp, $sp, -0x38
  sw    $ra, 0x20($sp)
  sw    $a0, 0x18($sp)
  sw    $a1, 0x1c($sp)
  lui   $t0, 0x8020
  jal   {MVL}
  sw    $zero, -0x4000($t0)
  beqz  $v0, mo_out
  lw    $a0, 0x18($sp)
  jal   {MSTART}
  nop
mo_out:
  lw    $ra, 0x20($sp)
  lw    $a0, 0x18($sp)
  lw    $a1, 0x1c($sp)
  j     0x8001db4c
  addiu $sp, $sp, 0x38

mvl:
  sw    $ra, 0x34($sp)
  sw    $s0, 0x30($sp)
  sw    $s1, 0x2c($sp)
  sw    $s2, 0x28($sp)
  lui   $s1, {MOFF_HI}
  ori   $s1, $s1, {MOFF_LO}
  ori   $s2, $zero, {MSIZE}
  j     {VOPEN}
  nop

mvpres:
  lui   $t0, 0x8020
  lw    $t1, -0x4000($t0)
  lui   $t2, {VM_HI}
  ori   $t2, $t2, {VM_LO}
  bne   $t1, $t2, mp_out
  lw    $t1, -0x3ffc($t0)
  addiu $t2, $zero, -1
  bne   $t1, $t2, mp_out
  nop
  j     {MFRAME}
  nop
mp_out:
  j     0x800524f4
  nop
'''
ASM += MV_ASM
WHERE.update(mvopen='mvopen', mvl='mvl', mvpres='mvpres')

MVMOD_ASM = r"""
mvmod:
  .word {VMAGIC}
  .word 0xffffffff
  j     mstart
  nop
  jr    $ra
  nop
  j     mframe
  nop
  .word 0
  .word 0x2E474F4C
  .word 0x004B4142

mstart:
  addiu $sp, $sp, -0x28
  sw    $ra, 0x24($sp)
  sw    $s0, 0x20($sp)
  sw    $s1, 0x1c($sp)
  sw    $s2, 0x18($sp)
  lui   $t0, %hi({MCUR})
  sw    $zero, %lo({MCUR})($t0)
  move  $s0, $a0
  move  $t1, $a0
ms_b:
  lbu   $t2, 0($t1)
  addiu $t1, $t1, 1
  beqz  $t2, ms_h0
  xori  $t3, $t2, 0x5c
  beqz  $t3, ms_bs
  xori  $t3, $t2, 0x2f
  beqz  $t3, ms_bs
  xori  $t3, $t2, 0x3a
  bnez  $t3, ms_b
  nop
ms_bs:
  b     ms_b
  move  $s0, $t1
ms_h0:
  move  $t0, $zero
ms_h:
  lbu   $t2, 0($s0)
  addiu $s0, $s0, 1
  beqz  $t2, ms_f0
  xori  $t3, $t2, 0x3b
  beqz  $t3, ms_f0
  sltiu $t3, $t2, 0x61
  bnez  $t3, ms_h1
  sltiu $t3, $t2, 0x7b
  beqz  $t3, ms_h1
  nop
  addiu $t2, $t2, -0x20
ms_h1:
  sll   $t3, $t0, 5
  subu  $t0, $t3, $t0
  b     ms_h
  addu  $t0, $t0, $t2
ms_f0:
  lui   $t1, %hi({MDIR})
  addiu $t1, $t1, %lo({MDIR})
ms_f:
  lw    $t2, 0($t1)
  lw    $s1, 4($t1)
  beqz  $t2, ms_ret
  lw    $s2, 8($t1)
  bne   $t2, $t0, ms_f
  addiu $t1, $t1, 12
  lui   $a0, %hi({MLOG})
  addiu $a0, $a0, %lo({MLOG})
  lui   $a1, 0x8008
  jal   0x8001db4c
  lw    $a1, -0x20c8($a1)
  bltz  $v0, ms_ret
  move  $s0, $v0
  move  $a0, $s0
  srl   $a1, $s1, 11
  jal   0x8001dd78
  sll   $a1, $a1, 11
  andi  $s1, $s1, 0x7ff
  addu  $a2, $s1, $s2
  addiu $a2, $a2, 0x7ff
  srl   $a2, $a2, 11
  sll   $a2, $a2, 11
  move  $a0, $s0
  lui   $a1, %hi({MBUF})
  addiu $a1, $a1, %lo({MBUF})
  jal   0x8001e070
  move  $a3, $zero
  jal   0x8001d828
  move  $a0, $s0
  lui   $t0, %hi({MBUF})
  addiu $t0, $t0, %lo({MBUF})
  addu  $t0, $t0, $s1
  lui   $t1, %hi({MCUR})
  sw    $t0, %lo({MCUR})($t1)
ms_ret:
  lw    $ra, 0x24($sp)
  lw    $s0, 0x20($sp)
  lw    $s1, 0x1c($sp)
  lw    $s2, 0x18($sp)
  jr    $ra
  addiu $sp, $sp, 0x28

mframe:
  lui   $t0, %hi({MCUR})
  lw    $t0, %lo({MCUR})($t0)
  lw    $t1, 0x2c4($gp)
  beqz  $t0, mf_j
  lw    $t2, 0($s1)
  lw    $t3, 0x11c($t1)
  lui   $t4, 0x4345
  ori   $t4, $t4, 0x444d
  bne   $t2, $t4, mf_j
  nop
  beqz  $t3, mf_j
  nop
  addiu $sp, $sp, -{FR}
  sw    $ra, {FR4}($sp)
  sw    $fp, {FR8}($sp)
  sw    $s7, {FR12}($sp)
  sw    $s6, {FR16}($sp)
  sw    $s5, {FR20}($sp)
  sw    $s4, {FR24}($sp)
  sw    $s3, {FR28}($sp)
  sw    $s2, {FR32}($sp)
  sw    $s1, {FR36}($sp)
  sw    $s0, {FR40}($sp)
  move  $s0, $t0
  move  $s7, $t1
  lbu   $t2, 0xe($s1)
  lbu   $t3, 0xf($s1)
  sll   $t2, $t2, 8
  or    $t2, $t2, $t3
  addiu $s5, $t2, -1
  lbu   $t2, 8($s1)
  lbu   $t3, 9($s1)
  sll   $t2, $t2, 8
  or    $s3, $t2, $t3
  lbu   $t2, 0xa($s1)
  lbu   $t3, 0xb($s1)
  sll   $t2, $t2, 8
  or    $s4, $t2, $t3
  lw    $s6, 0x2cc($gp)
  lw    $t0, 0x128($s7)
  lw    $t1, 0x114($s7)
  beqz  $t0, mf_d1
  nop
  sll   $t2, $t1, 3
  addu  $t2, $t2, $s7
  lh    $fp, 0($t2)
  lh    $s2, 2($t2)
  b     mf_pg
  lh    $s4, 6($t2)
mf_d1:
  lw    $t2, {ARGX}($sp)
  sll   $t1, $t1, 8
  mult  $t2, $s6
  lw    $s2, {ARGY}($sp)
  mflo  $fp
  sra   $fp, $fp, 1
  addu  $s2, $s2, $t1
mf_pg:
  lhu   $t0, 0($s0)
  addiu $t1, $s0, 8
mf_pl:
  beqz  $t0, mf_out
  lhu   $t2, 0($t1)
  lhu   $t3, 2($t1)
  slt   $at, $s5, $t2
  bnez  $at, mf_out
  slt   $at, $s5, $t3
  bnez  $at, mf_hit
  addiu $t0, $t0, -1
  b     mf_pl
  addiu $t1, $t1, 8
mf_hit:
  lhu   $t2, 4($t1)
  lhu   $t3, 2($s0)
  addu  $s1, $s0, $t2
  addu  $s0, $s0, $t3
  lbu   $s7, 0($s1)
  addiu $s1, $s1, 1
  sll   $t1, $s7, 4
  sll   $t2, $s7, 0
  subu  $t1, $t1, $t2
  subu  $s5, $s4, $t1
  addiu $s5, $s5, -{MB}
mf_line:
  beqz  $s7, mf_out
  lbu   $t0, 0($s1)
  lbu   $t1, 1($s1)
  lbu   $t2, 2($s1)
  sll   $t1, $t1, 8
  or    $t0, $t0, $t1
  sw    $t0, 0x18($sp)
  sw    $t2, 0x1c($sp)
  addiu $t3, $s1, 3
  sw    $t3, 0x2c($sp)
  addu  $s1, $t3, $t2
  addiu $s4, $t0, 7
  srl   $s4, $s4, 2
  sll   $s4, $s4, 2
  srl   $t4, $s3, 2
  sll   $t4, $t4, 2
  slt   $at, $t4, $s4
  beqz  $at, mf_l1
  nop
  move  $s4, $t4
mf_l1:
  subu  $t2, $s4, $t0
  sra   $t2, $t2, 1
  bgez  $t2, mf_l2
  nop
  move  $t2, $zero
mf_l2:
  sw    $t2, 0x28($sp)
  subu  $t3, $s3, $s4
  srl   $t3, $t3, 2
  sll   $t3, $t3, 1
  mult  $t3, $s6
  mflo  $t3
  sra   $t3, $t3, 1
  addu  $t3, $fp, $t3
  sh    $t3, 0x10($sp)
  mult  $s4, $s6
  mflo  $t1
  sra   $t1, $t1, 1
  sh    $t1, 0x14($sp)
  ori   $t1, $zero, 1
  sh    $t1, 0x16($sp)
  sw    $zero, 0x24($sp)
mf_row:
  lw    $t0, 0x24($sp)
  addu  $t1, $s2, $s5
  addu  $t1, $t1, $t0
  sh    $t1, 0x12($sp)
  addiu $a0, $sp, 0x10
  jal   0x8005d878
  addiu $a1, $sp, 0x40
  jal   0x8005d5ec
  move  $a0, $zero
  addiu $t1, $sp, 0x40
  xori  $at, $s6, 3
  bnez  $at, mf_dk2
  sll   $t0, $s4, 1
  addu  $t0, $t0, $s4
  addu  $t0, $t0, $t1
mf_dk3:
  lbu   $t2, 0($t1)
  addiu $t1, $t1, 1
  srl   $t2, $t2, 1
  bne   $t1, $t0, mf_dk3
  sb    $t2, -1($t1)
  b     mf_gr
  nop
mf_dk2:
  addu  $t0, $t0, $t1
mf_dk2l:
  lhu   $t2, 0($t1)
  addiu $t1, $t1, 2
  srl   $t3, $t2, 1
  andi  $t3, $t3, 0x3def
  andi  $t2, $t2, 0x8000
  or    $t2, $t2, $t3
  bne   $t1, $t0, mf_dk2l
  sh    $t2, -2($t1)
mf_gr:
  lw    $t0, 0x24($sp)
  nop
  addiu $t0, $t0, -1
  sltiu $at, $t0, {GH}
  beqz  $at, mf_ld
  sll   $t8, $t0, 1
  addiu $t8, $t8, 2
  lw    $t1, 0x2c($sp)
  lw    $t2, 0x1c($sp)
  lw    $t3, 0x28($sp)
mf_g:
  beqz  $t2, mf_ld
  nop
  lbu   $t4, 0($t1)
  nop
  sll   $t5, $t4, 5
  sll   $t4, $t4, 2
  subu  $t5, $t5, $t4
  addu  $t5, $t5, $s0
  lbu   $t6, 0($t5)
  addu  $t7, $t5, $t8
  lhu   $t7, 0($t7)
  move  $t9, $t3
mf_b:
  andi  $at, $t7, 0x8000
  beqz  $at, mf_bn
  sltu  $at, $t9, $s4
  beqz  $at, mf_bn
  addiu $a2, $sp, 0x40
  xori  $at, $s6, 3
  bnez  $at, mf_p2
  sll   $a3, $t9, 1
  addu  $a3, $a3, $t9
  addu  $a3, $a3, $a2
  addiu $a1, $zero, -1
  sb    $a1, 0($a3)
  sb    $a1, 1($a3)
  b     mf_bn
  sb    $a1, 2($a3)
mf_p2:
  addu  $a3, $a3, $a2
  ori   $a1, $zero, 0x7fff
  sh    $a1, 0($a3)
mf_bn:
  sll   $t7, $t7, 1
  andi  $t7, $t7, 0xffff
  bnez  $t7, mf_b
  addiu $t9, $t9, 1
  addu  $t3, $t3, $t6
  addiu $t1, $t1, 1
  b     mf_g
  addiu $t2, $t2, -1
mf_ld:
  addiu $a0, $sp, 0x10
  jal   0x8005d814
  addiu $a1, $sp, 0x40
  jal   0x8005d5ec
  move  $a0, $zero
  lw    $t0, 0x24($sp)
  nop
  addiu $t0, $t0, 1
  sw    $t0, 0x24($sp)
  sltiu $at, $t0, {LH}
  bnez  $at, mf_row
  nop
  addiu $s5, $s5, {LH}
  b     mf_line
  addiu $s7, $s7, -1
mf_out:
  lw    $ra, {FR4}($sp)
  lw    $fp, {FR8}($sp)
  lw    $s7, {FR12}($sp)
  lw    $s6, {FR16}($sp)
  lw    $s5, {FR20}($sp)
  lw    $s4, {FR24}($sp)
  lw    $s3, {FR28}($sp)
  lw    $s2, {FR32}($sp)
  lw    $s1, {FR36}($sp)
  lw    $s0, {FR40}($sp)
  addiu $sp, $sp, {FR}
mf_j:
  j     0x800524f4
  nop
"""


def mvmodule(dirb):
    """영상 모듈 = 코드 + 목록(dirb) → 바이트(VR 에서 돌아감). 머리: +0 VMAGIC · +4 −1(무전 꼬리표 아님) · +8 mstart · +0x10 jr ra(sframe_end 의 vframe 자리) · +0x18 mframe · +0x20 mcur · +0x24 'LOG.BAK'"""
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS32 + keystone.KS_MODE_LITTLE_ENDIAN)
    F = MV_FR
    f = dict(VMAGIC=VMAGIC, MCUR=VR + 0x20, MLOG=VR + 0x24, MBUF=VR + MV_MOD, MDIR=VR, FR=F, ARGX=F + 0x28, ARGY=F + 0x68,
             GH=MV_GH, LH=MV_LH, MB=MV_MB, **{'FR%d' % k: F - k for k in range(4, 44, 4)})
    src = '.set noreorder\n.set noat\n' + MVMOD_ASM.format(**f)
    n = len(ks.asm(src, VR)[0]); f['MDIR'] = VR + n
    b, _ = ks.asm('.set noreorder\n.set noat\n' + MVMOD_ASM.format(**f), VR)
    b = bytes(b); assert len(b) == n and struct.unpack_from('<I', b, 0)[0] == VMAGIC
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS32 + capstone.CS_MODE_LITTLE_ENDIAN)
    for i in md.disasm(b[0x30:], VR + 0x30):
        assert not (i.mnemonic == 'lui' and i.op_str.endswith(', 0')), ('lui 0', hex(i.address))
    bad = check_load_delay(b[0x30:], VR + 0x30); assert not bad, ('mvmod', bad)
    out = b + dirb
    assert len(out) <= MV_MOD, len(out)
    return out + b'\0' * (MV_MOD - len(out))


def mv_hash(name):
    h = 0
    for c in name.upper().replace('\\', '/').split('/')[-1].split(':')[-1].split(';')[0]:
        h = (h * 31 + ord(c)) & 0xFFFFFFFF
    return h


def mv_rows():
    """새턴 vid_rows 와 같은 규칙(번역표 시각 → vid_words 단어 시각) — work/tr_vid 는 새턴 work/tr·work/voice 사본(md5 같음)"""
    import glob
    rows = {}
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr_vid', 'ko_vid_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t')
            if not v.strip(): continue
            c, t = k[4:].split('@'); a, b = map(float, t.split('-'))
            rows.setdefault(int(c), []).append((a, b, v))
    for c in rows: rows[c].sort()
    W = {}
    for l in open(os.path.join(ROOT, 'work', 'tr_vid', 'vid_words.tsv'), encoding='utf-8').read().splitlines():
        k, wa, wb, sa, sb, _ = l.split('\t', 5); W.setdefault(int(k), []).append((float(sa), float(sb), float(wa), float(wb)))
    for c, rr in rows.items():
        pick = []
        for a, b, v in rr:
            ov = lambda t: min(b, t[3]) - max(a, t[2])
            best = max(W.get(c, []), key=ov, default=None)
            pick.append(best if best and ov(best) > 0 else None)
        new = []
        for (a, b, v), t in zip(rr, pick):
            if t is not None and pick.count(t) == 1: a, b = t[2], t[3]
            new.append((a, b, v))
        rows[c] = sorted(new)
    return rows


def mv_font(chars):
    """갈무리11 → {글자: (앞 폭, [MV_GH 행 u16 (bit15 = 왼쪽)])} — 위 3행(한글 꼭대기)부터 13행(아래 꼬리 포함)"""
    g, meta = bdf.load(os.path.join(FONTDIR, 'Galmuri11.bdf'))
    top = meta['ascent'] - 11
    out = {}
    for c in chars:
        if c == ' ': out[c] = (4, [0] * MV_GH); continue
        assert ord(c) in g, ('갈무리11 에 없는 글자', c)
        w, h, xo, yo, _ = g[ord(c)]
        px = bdf.render(g[ord(c)], meta['ascent'], cell=16)
        assert not any(any(px[y]) for y in range(16) if not top <= y < top + MV_GH), ('글자 행 밖', c)
        rows = [sum(0x8000 >> x for x in range(16) if px[top + y][x]) for y in range(MV_GH)]
        adv = 12 if 0xAC00 <= ord(c) <= 0xD7A3 else max(3, xo + w + 1)
        out[c] = (adv, rows)
    return out


def mv_dims(rd_raw):
    """PS1 영상 파일 첫 MDEC 덩이의 (폭, 높이) — 2 KB 블록마다 머리 8 B(aabbccdd+번호) 떼고 덩이(BE 꼬리표·크기, 크기 = 머리 포함)"""
    d = b''.join(rd_raw[i + 8:i + 2048] for i in range(0, len(rd_raw), 2048))
    pos = 0
    while pos + 12 <= len(d):
        tag, sz = d[pos:pos + 4], struct.unpack_from('>I', d, pos + 4)[0]
        if tag == b'MDEC': return struct.unpack_from('>HH', d, pos + 8)
        assert tag[:2] in (b'ad', b'Ad') and sz >= 8, tag
        pos += sz
    raise ValueError('MDEC 없음')


def mv_blobs(files, src_bin):
    """→ (목록 바이트, 덩이 [(이름, 바이트)])  덩이 = u16 쪽 수, u16 글자표 위치, u16 글자 수, 0 · 쪽 (u16 시작·끝 프레임, u16 글 위치, 0)…
       · 글(u8 줄 수, 줄마다 u16 폭 px · u8 글자 수 · 글자 번호…) · 글자표(2 정렬, 글자마다 u8 앞 폭 · 0 · u16×MV_GH)"""
    names = {}
    for l in open(os.path.join(ROOT, 'work', 'tr_vid', 'vid_names.tsv'), encoding='utf-8').read().splitlines()[1:]:
        r = l.split('\t'); names[int(r[0])] = r[1].upper()
    rows = mv_rows()
    byname = {n.split('/')[-1]: (l, s) for n, (l, s) in files.items()}
    allc = sorted({c for rr in rows.values() for _, _, v in rr for c in v})
    font = mv_font(allc)
    cw = lambda c: font[c][0]
    F = lambda sec: max(0, int(round(sec / MV_P)))
    f = open(src_bin, 'rb'); blobs = []; seen = {}
    for k in sorted(rows):
        nm = names[k]
        if nm not in byname: print('  영상 자막: PS1 에 없는 영상', k, nm); continue
        l, s = byname[nm]
        W, H = mv_dims(disc.sec(f, l, 24))
        width = W - 2 * MV_MARGIN
        rr = rows[k]; ents = []
        for i, (a, b, v) in enumerate(rr):
            b += MV_TAIL
            if i + 1 < len(rr) and rr[i + 1][0] - b < 1.0: b = rr[i + 1][0]
            lines = wrap_px(v, cw, width)
            for ln in lines: assert sum(cw(c) for c in ln) <= W - 4, ('영상 자막 줄 폭 넘침', k, ln)
            npg = -(-len(lines) // MV_MAXL); per = -(-len(lines) // npg)
            pages = [lines[j:j + per] for j in range(0, len(lines), per)]
            tot = sum(len(''.join(pg)) for pg in pages); t = a
            for j, pg in enumerate(pages):
                t1 = b if j == len(pages) - 1 else t + (b - a) * len(''.join(pg)) / tot
                ents.append([F(t), max(F(t1), F(t) + 1), pg]); t = t1
        for j in range(len(ents) - 1):
            if ents[j][1] > ents[j + 1][0]: ents[j][1] = max(ents[j][0] + 1, ents[j + 1][0])
        used = sorted({c for _, _, pg in ents for ln in pg for c in ln}); gi = {c: j for j, c in enumerate(used)}
        assert len(used) < 256
        texts = bytearray(); tofs = []
        tb = 8 + 8 * len(ents)
        for sf, ef, pg in ents:
            tofs.append(tb + len(texts)); texts.append(len(pg))
            for ln in pg:
                texts += struct.pack('<HB', sum(cw(c) for c in ln), len(ln)) + bytes(gi[c] for c in ln)
        gofs = tb + len(texts); gofs += gofs & 1
        blob = bytearray(struct.pack('<HHHH', len(ents), gofs, len(used), 0))
        for (sf, ef, pg), to in zip(ents, tofs): blob += struct.pack('<HHHH', sf, ef, to, 0)
        blob += texts; blob += b'\0' * (gofs - len(blob))
        for c in used: blob += struct.pack('<BB', font[c][0], 0) + struct.pack('<%dH' % MV_GH, *font[c][1])
        h = mv_hash(nm); assert h and seen.setdefault(h, nm) == nm, ('해시 겹침', nm, seen.get(h))
        blobs.append((nm, h, bytes(blob)))
    return blobs


def asm_all(fmt):
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS32 + keystone.KS_MODE_LITTLE_ENDIAN)
    parts = []; cur = None
    for line in ASM.format(**fmt).splitlines():
        t = line.strip()
        if t.endswith(':') and not line.startswith(' ') and t[:-1] in WHERE:
            cur = [t[:-1], []]; parts.append(cur); continue
        if cur is not None: cur[1].append(line)
    allc = dict(CAVES, **SUBCAVES, **VCAVES, **MVCAVES)
    fill = {k: v[0] for k, v in allc.items()}; out = {}; syms = {}
    for name, lines in parts:
        cave = WHERE[name]; a = fill[cave]; syms[name] = a
        b, _ = ks.asm('.set noreorder\n.set noat\n' + '\n'.join(lines), a)
        out.setdefault(cave, b'')
        out[cave] += bytes(b); fill[cave] = a + len(b)
        assert fill[cave] <= allc[cave][1], (name, hex(fill[cave]))
    return out, syms, fill


def prepare():
    """이미지 안 쓰고 바뀐 파일만 만듦 → (new, files, src_bin)  (12-10: 흉내 검사가 빌드 없이 쓰도록 나눔)"""
    src_bin = disc.bin_path(0)
    files = {n: (l, s) for n, l, s in disc.files(src_bin)}
    def rd(n):
        l, s = files[n]; return disc.sec(open(src_bin, 'rb'), l, (s + 2047) // 2048)[:s]

    ko = load_ko()
    codec = make_codec(ko)
    g1 = glyph_set(codec.chars[:codec.nfirst], SET1); g2 = glyph_set(codec.chars, SET2)
    b1, nb1, bb1 = band_blob(g1, SET1); b2, nb2, bb2 = band_blob(g2, SET2)
    assert nb1 <= FE_SET1[2] and nb2 <= FE_SET2[2] * 2 and nb2 <= GAME_SET2[2] * 8, (nb1, nb2)
    assert FE_SET1[1] + FE_SET1[2] * SET1['GH'] <= 504 and FE_SET2[1] + FE_SET2[2] * SET2['GH'] <= 480
    assert GAME_SET2[1] + GAME_SET2[2] * SET2['GH'] <= 384
    print('음절', len(codec.chars), '(STRKTEXT', codec.nfirst, ') 큰 띠', nb1, '작은 띠', nb2, '앞 바이트', codec.nlead)

    new = {}
    for f in TEXTS:
        p = '/DATA/%s.IDF' % f
        new[p] = build_idf(rd(p), ko[f], codec)
    new['/DATA/OCRB10.PFN'] = build_pfn(rd('/DATA/OCRB10.PFN'), codec, SET1, 1, codec.nfirst)
    new['/DATA/OCRB7.PFN'] = build_pfn(rd('/DATA/OCRB7.PFN'), codec, SET2, 2)
    # 12-10: 작은 띠(b2)를 앞에 — kreload 는 세로 한 줄(7띠)씩 읽어서 마지막 줄이 모자라면 뒤 큰 띠 자료를 읽어 안 쓰는 칸에 올림(빈 띠 채움 없이)
    cred, koff = credits_with_blob(rd('/DATA/CREDITS.IDF'), b2 + b1)
    new['/DATA/CREDITS.IDF'] = cred
    koff2, koff1 = koff, koff + len(b2)

    D = CAVES['data'][0]
    KNAME, KV1, KV2, FEDESC, GDESC = D, D + 12, D + 36, D + 60, D + 120
    data = bytearray(152)
    data[0:12] = b'CREDITS.IDF\0'
    kv = lambda st, lay: struct.pack('<6I', st['PER'], st['W'], st['GH'], lay[0], lay[1] - 256, lay[2])
    data[12:36] = kv(SET1, FE_SET1); data[36:60] = kv(SET2, FE_SET2)
    desc = lambda kvp, lay, ko_, nb, bb: struct.pack('<7I', kvp, lay[0], lay[1], lay[2], ko_, nb, bb)
    data[60:120] = desc(KV1, FE_SET1, koff1, nb1, bb1) + desc(KV2, FE_SET2, koff2, nb2, bb2) + b'\0' * 4
    data[120:152] = desc(KV2, GAME_SET2, koff2, nb2, bb2) + b'\0' * 4
    assert D + len(data) <= CAVES['data'][1]
    BUSY, SUBBUF, SUBFONT, LOGNAME = D + 152, D + 156, D + 160, D + 164   # BUSY: 0 쉼 · 1 그리는 중 · 2 프레임 끝·자막 있음(수 0 이어도 그림)
    data += struct.pack('<III', 0, 0, 0) + b'LOG.BAK\0'
    assert D + len(data) <= CAVES['data'][1], len(data)
    fmt = dict(LEAD0=LEAD0, NLEAD=codec.nlead, KV1=KV1, KNAME=KNAME, FEDESC=FEDESC, GDESC=GDESC, KLOAD=CAVES['kload'][0],
               BUSY=BUSY, SUBBUF=SUBBUF, SUBFONT=SUBFONT, LOGNAME=LOGNAME, F7FE=FONT7_FE, F7GAME=FONT7_GAME,
               SUB_YB=SUB_YB, SUB_LH=SUB_LH, SUB_MAPUP_SH=SUB_MAPUP_SH, SOPEN2=SUBCAVES['sopen2'][0], SFRAME=SUBCAVES['sframe'][0], SODONE=0, SDRAW=SUBCAVES['sdraw'][0])
    VD = VCAVES['vdata'][0]; VAF, VTAB = VD, VD + 4
    fmt.update(VM_HI=VMAGIC >> 16, VM_LO=VMAGIC & 0xFFFF, VENS=VCAVES['vens'][0], VSTART=VR + 8, VFRAME=VR + 0x10,
               VOPEN=VCAVES['vopen'][0], VCHK=VCAVES['vchk'][0], VRET=0, VTAB=VTAB, VAF=VAF)
    # 12-09 실기 «플스 한글 전부 깨짐»: 게임 중 영상 뒤 다시 올리기를 CREDITS.IDF 통째(71 KB)로 읽으면 게임 중 힙(최대 ≈41 KB)에 안 들어가 실패
    #  → kreload: 게임 세트 띠를 세로 한 줄(R 띠)씩 작은 버퍼로 읽어 올림
    R7, GH = GAME_SET2[2], SET2['GH']
    fmt.update(KCHUNK=R7 * 128 * GH, KX0=GAME_SET2[0], KY0=GAME_SET2[1], KH=R7 * GH, KNCOL=-(-nb2 // R7),
               KOFF_HI=koff2 >> 16, KOFF_LO=koff2 & 0xFFFF, KRLOOP=CAVES['krel'][0], KRELOAD=0, KRCLOSE=0)
    assert fmt['KCHUNK'] < 0x8000 and fmt['KNCOL'] * fmt['KCHUNK'] <= len(b2) + len(b1) and fmt['KNCOL'] <= 8, (nb2, R7)
    # LOG.BAK = XA 자막 · 작전 무전 묶음 5 · (12-10) 영상 모듈(2섹터) + 영상 덩이 — 위치가 훅 상수라 조립 전에 만듦
    module = vmodule(dict(VMAGIC=VMAGIC, VAF=VAF, BUSY=BUSY, SDRAW=SUBCAVES['sdraw'][0]))
    logb = bytearray(sub_blob(codec, rd('/DATA/OCRB7.PFN')))
    vtab = bytearray(4)                                     # VAF
    for m, tag, blob, nk in voice_blobs(codec, rd('/DATA/OCRB7.PFN'), rd, module):
        logb += b'\0' * (-len(logb) % 2048)
        vtab += struct.pack('<IHH', len(logb), tag, len(blob)); logb += blob
        print('  무전 묶음 %-8s 꼬리표 %s 줄 %3d  %5d B (모듈 %d)' % (m, struct.pack('>H', tag).decode(), nk, len(blob), len(module)))
    vtab += bytes(8)
    assert VD + len(vtab) <= VCAVES['vdata'][1], len(vtab)
    logb += b'\0' * (-len(logb) % 2048); moff = len(logb)
    mvb = mv_blobs(files, src_bin); area = bytearray(); dirb = bytearray()
    for nm, h, blob in mvb:
        o = moff + MV_MOD + len(area)
        if o % 2048 + len(blob) > VR_END - VR - MV_MOD:
            area += b'\0' * (-o % 2048); o = moff + MV_MOD + len(area)
        assert o % 2048 + len(blob) <= VR_END - VR - MV_MOD, (nm, len(blob))
        dirb += struct.pack('<III', h, o, len(blob)); area += blob
    dirb += bytes(12)
    mvmod = mvmodule(bytes(dirb)); logb += mvmod + area
    print('  영상 자막 %d개 · 모듈+목록 %d B · 덩이 %d B (최대 %d)' % (len(mvb), MV_MOD, len(area), max(len(b) for _, _, b in mvb)))
    assert MV_LH == 15                                     # mframe 의 줄 수×15 = (n<<4)−n
    fmt.update(MVL=MVCAVES['mvl'][0], MSTART=VR + 8, MFRAME=VR + 0x18, MOFF_HI=moff >> 16, MOFF_LO=moff & 0xFFFF, MSIZE=MV_MOD)
    pre = ASM.format(**fmt); pre = pre[pre.index('\nsopen:') + 8:pre.index('so_done:')]
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS32 + keystone.KS_MODE_LITTLE_ENDIAN)
    fmt['SODONE'] = SUBCAVES['sopen'][0] + len(ks.asm('.set noreorder\n.set noat\n' + pre + 'so_done:\n  nop\n', SUBCAVES['sopen'][0])[0]) - 4
    code, syms, fill = asm_all(fmt)
    fmt.update(KRELOAD=syms['kreload'], KRCLOSE=syms['kreload'] + 8, VRET=syms['vret'])
    code, syms2, fill = asm_all(fmt); assert syms2 == syms and syms['kr_b'] == CAVES['krel'][0]
    assert syms['vens'] == VCAVES['vens'][0] and syms['vopen'] == VCAVES['vopen'][0] and syms['vchk'] == VCAVES['vchk'][0]
    allc = dict(CAVES, **SUBCAVES, **VCAVES, **MVCAVES)
    for cave, c in code.items():
        bad = check_load_delay(c, allc[cave][0]); assert not bad, (cave, bad)
    print('훅', {k: '%#x' % v for k, v in syms.items()}, {k: '%d/%d' % (fill[k] - allc[k][0], allc[k][1] - allc[k][0]) for k in code})

    exe = bytearray(rd('/SLUS_000.61'))
    X = lambda a: a - EXE_BASE + 0x800
    for cave, c in code.items(): exe[X(allc[cave][0]):X(allc[cave][0]) + len(c)] = c
    exe[X(D):X(D) + len(data)] = data
    base = EXE_BASE - 0x800
    patch_lui_addiu(exe, base, 0x80051AC8, syms['kfetch'])
    patch_lui_addiu(exe, base, 0x80050E80, syms['kdraw'])
    patch_lui_addiu(exe, base, 0x80051008, syms['kdraw'])
    J = lambda t: (3 << 26) | (t >> 2 & 0x3FFFFFF)
    assert struct.unpack_from('<I', exe, X(0x80037004))[0] == J(0x80050EA8)
    struct.pack_into('<I', exe, X(0x80037004), J(syms['kinst_game']))
    # 12-09 실기 «플스 무전(지도) 한글 깨짐»: 게임 안 영상(정보 0x800543A8 = 24비트 (540,0)→(540,256) 옮김 /
    #  컷신 0x8005472C = VRAM 전체 지움)이 한글 띠 (512,320) 를 덮음 → 재생 뒤 kvid 가 게임 한글 그림 다시 올림(kvid+24 = 컷신용)
    for at, tgt, k in ((0x80021690, 0x800543A8, 0), (0x800131E8, 0x8005472C, 24)):   # 게임 안 영상 뒤 한글 다시 올림
        assert struct.unpack_from('<I', exe, X(at))[0] == J(tgt), hex(at)
        struct.pack_into('<I', exe, X(at), J(syms['kvid'] + k))
    for t in GRID_TABLES:                                   # 32×32 칸 (512,0) 16×12 → 16×10
        o = X(t)
        while struct.unpack_from('<hh', exe, o) != (512, 0): o += 4
        assert struct.unpack_from('<hh', exe, o + 4) == (-16, -12), hex(t)
        struct.pack_into('<hh', exe, o + 4, -16, -10)
    for at in (0x80056860, 0x800568A4):                    # XA 재생 시작 → 자막 덩이 읽기
        assert struct.unpack_from('<I', exe, X(at))[0] == J(0x80056740), hex(at)
        struct.pack_into('<I', exe, X(at), J(syms['sopen']))
    assert struct.unpack_from('<2I', exe, X(0x80013778)) == (0x8F820818, 0x27BDFFD0)   # lw v0,0x818(gp) · addiu sp,-0x30
    struct.pack_into('<2I', exe, X(0x80013778), (2 << 26) | (syms['sframe'] >> 2 & 0x3FFFFFF), 0)
    # 12-09 실기 «게임 중 무전 자막 안 나옴»: 게임 루프 프레임 끝 비우기(0x800132E8) 는 쌓인 수가 0 이어도 자막을 그림
    #  (함수 입구만으로는 지형 그리는 도중 첫 비우기에서 그려져 지형에 덮이고, 끝에선 수 0 이라 건너뜀)
    assert struct.unpack_from('<I', exe, X(0x800132E8))[0] == J(0x80013778)
    struct.pack_into('<I', exe, X(0x800132E8), J(syms['sframe_end']))
    # 12-10 게임 중 짧은 무전(WLD·AF) 자막: 무전 대본 재생(명령 0xC) 앞 vplay · AF 적재(번호 기록) 앞 vaf
    assert struct.unpack_from('<I', exe, X(0x8002A97C))[0] == J(0x80024DCC)
    struct.pack_into('<I', exe, X(0x8002A97C), J(syms['vplay']))
    for at in (0x8002A990, 0x80028B24):
        assert struct.unpack_from('<I', exe, X(at))[0] == J(0x80028524), hex(at)
        struct.pack_into('<I', exe, X(at), J(syms['vaf']))
    exe[X(VD):X(VD) + len(vtab)] = vtab
    # 12-10 동영상 자막: 영상 열기 2곳 → mvopen · 표시 → mvpres
    for at in (0x80054110, 0x800543F8):
        assert struct.unpack_from('<I', exe, X(at))[0] == J(0x8001DB4C), hex(at)
        struct.pack_into('<I', exe, X(at), J(syms['mvopen']))
    assert struct.unpack_from('<I', exe, X(0x80053D60))[0] == J(0x800524F4)
    struct.pack_into('<I', exe, X(0x80053D60), J(syms['mvpres']))
    new['/SLUS_000.61'] = bytes(exe)
    new['/DATA/LOG.BAK'] = bytes(logb)

    fe = bytearray(rd('/DATA/FENDCD.OVL'))
    o = 0x8009B748 - FE_BASE
    assert struct.unpack_from('<I', fe, o)[0] == J(0x80050EA8)
    struct.pack_into('<I', fe, o, J(syms['kinst_fe']))
    new['/DATA/FENDCD.OVL'] = bytes(fe)

    for n, b in new.items(): print('%-22s %7d → %7d' % (n, files[n][1], len(b)))
    return new, files, src_bin


def main():
    new, files, src_bin = prepare()
    out = os.path.join(ROOT, 'work', 'build', 'ss_kr.bin')
    write_image(src_bin, out, files, new)
    print(out, hashlib.md5(open(out, 'rb').read()).hexdigest())


if __name__ == '__main__':
    main()
