# -*- coding: utf-8 -*-
r"""새턴 WLD·AF 번역 → PS1 (맵, 파일 번호, 조각) 로 옮기기 (2026-12-10)
  새턴: work/voice/wld_scan.tsv (id→fid,n) + work/tr/ko_wld_*.tsv (wld:ID 또는 wld:ID#k) + ko_af.tsv (af:MAP_AFn_k)
  PS1 : DATA/*.WLD 'FAPG' (u16@+0x0A 조각 수, u16@+0x0C 파일 번호) · DATA/*.AF? 조각 수
  → work/tr_voice/ko_wld_ps1.tsv (MAP\tfid\tpiece\tko\ten)·ko_af_ps1.tsv, 짝 안 맞는 것 보고"""
import sys, struct, glob, os, csv
P1 = r'C:\claude\project\sovietstrike-ps1-kr-patch'; SAT = r'C:\claude\project\sovietstrike-kr-patch'
NM = {'BLKSEA': 'BLACKSEA', 'DRACLA': 'DRACULA'}
def tsv(p):
    return [l.rstrip('\n').split('\t') for l in open(p, encoding='utf-8')]
def ps1_fapg(d):
    x = d.find(b'FAPG')
    while x >= 0:
        yield x, struct.unpack_from('<H', d, x + 10)[0], struct.unpack_from('<H', d, x + 12)[0]
        x = d.find(b'FAPG', x + 4)
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    scan = {r[0]: (r[1], int(r[2])) for r in tsv(SAT + r'\work\voice\wld_scan.tsv')[1:]}
    ko = {}
    for p in sorted(glob.glob(SAT + r'\work\tr\ko_wld_*.tsv')):
        for r in tsv(p):
            if len(r) >= 2 and r[1].strip():
                k = r[0][4:]; i, _, pc = k.partition('#'); m, fid = i.split('@')[0], scan[i][0]
                key = (NM.get(m, m), int(fid, 16), int(pc or 0))
                if key in ko and ko[key] != r[1]: print('겹침 다름', key, ko[key], '|', r[1])
                ko[key] = r[1]
    en = {}
    for r in tsv(P1 + r'\work\voice\wld_asr.tsv')[1:]:
        en[(r[0].split('@')[0], r[0].split('@')[1])] = r[4] if len(r) > 4 else ''
    out = []; seen = set(); miss = 0
    for p in sorted(glob.glob(P1 + r'\work\disc0\DATA\*.WLD')):
        d = open(p, 'rb').read(); nm = os.path.basename(p)[:-4]
        for x, n, fid in ps1_fapg(d):
            for k in range(n):
                t = ko.get((nm, fid, k)); e = en.get((nm, '%X_%d' % (x, k)), '')
                if t: out.append((nm, fid, k, t, e)); seen.add((nm, fid, k))
                elif len(e) > 3: miss += 1; print('번역 없음', nm, '%02X' % fid, k, e[:70])
    for k in ko:
        if k not in seen: print('PS1 에 없음', k, ko[k][:40])
    open(P1 + r'\work\tr_voice\ko_wld_ps1.tsv', 'w', encoding='utf-8', newline='\n').write(
        ''.join('%s\t%02X\t%d\t%s\t%s\n' % r for r in out))
    print('WLD 옮김', len(out), '/ 새턴', len(ko), '· PS1 받아쓰기 있는데 번역 없음', miss)
    # AF
    kaf = {r[0][3:]: r[1] for r in tsv(SAT + r'\work\tr\ko_af.tsv') if len(r) >= 2 and r[1].strip()}
    ex = P1 + r'\work\tr_voice\ko_af_ps1_extra.tsv'   # 새턴에 없는 PS1 AF 파일(CRIMEA.AF6·KHYBER.AF3) 번역
    if os.path.exists(ex): kaf.update({'PS1:' + r[0]: r[1] for r in tsv(ex) if len(r) >= 2 and r[1].strip()})
    aen = {r[0]: r[3] for r in tsv(P1 + r'\work\voice\af_asr126.tsv')[1:] if len(r) > 3}
    o2 = []
    for k, e in aen.items():
        m, rest = k.split('_', 1); sk = {v: s for s, v in NM.items()}.get(m, m) + '_' + rest
        if sk in kaf: o2.append((k, kaf[sk], e))
        elif 'PS1:' + k in kaf: o2.append((k, kaf['PS1:' + k], e))
        elif len(e) > 3: print('AF 번역 없음', k, e[:70])
    open(P1 + r'\work\tr_voice\ko_af_ps1.tsv', 'w', encoding='utf-8', newline='\n').write(''.join('%s\t%s\t%s\n' % r for r in o2))
    print('AF 옮김', len(o2), '/ 새턴', len(kaf), '/ PS1 조각', len(aen))
