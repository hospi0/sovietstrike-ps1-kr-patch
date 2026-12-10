# -*- coding: utf-8 -*-
r"""PS1 WLD 조각 중 새턴 번역이 없는 것 분류 (2026-12-10) → work/tr_voice/wld_missing.tsv
  열: map fid piece sec rate 분류 ps1_en sat_id sat_en
  분류: 헛것(Thank you/watching/Amara·자막 류) · 새턴없음(새턴 훑기에 그 파일 없음) · 새턴빈칸(새턴엔 있는데 번역 안 함)"""
import sys, struct, glob, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import wld_map as W
HALL = re.compile(r'thank(s)? (you|for watching)|amara\.org|to be continued|subtitles by|^bye', re.I)
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    S = W.SAT + r'\work\voice\\'
    scan = {}
    for r in W.tsv(S + 'wld_scan.tsv')[1:]:
        m = r[0].split('@')[0]; scan[(W.NM.get(m, m), int(r[1], 16))] = r[0]
    sen = {}
    for r in W.tsv(S + 'wld_asr.tsv')[1:]: sen[r[0] + '#0'] = r[-1]
    for r in W.tsv(S + 'wld_asr2.tsv')[1:]: sen[r[0] + '#' + r[2]] = r[-1]
    done = {(r[0], int(r[1], 16), int(r[2])) for r in W.tsv(W.P1 + r'\work\tr_voice\ko_wld_ps1.tsv')}
    pen = {r[0]: r for r in W.tsv(W.P1 + r'\work\voice\wld_asr.tsv')[1:]}
    out = ['map\tfid\tpiece\tsec\trate\tcls\tps1_en\tsat_id\tsat_en']; cnt = {}
    for p in sorted(glob.glob(W.P1 + r'\work\disc0\DATA\*.WLD')):
        d = open(p, 'rb').read(); nm = os.path.basename(p)[:-4]
        for x, n, fid in W.ps1_fapg(d):
            for k in range(n):
                if (nm, fid, k) in done: continue
                r = pen.get('%s@%X_%d' % (nm, x, k)); e = r[4] if r and len(r) > 4 else ''
                if len(e) <= 3: continue
                sid = scan.get((nm, fid), ''); se = sen.get('%s#%d' % (sid, k), '') if sid else ''
                cls = '헛것' if HALL.search(e) else ('새턴없음' if not sid else '새턴빈칸')
                cnt[cls] = cnt.get(cls, 0) + 1
                out.append('%s\t%02X\t%d\t%s\t%s\t%s\t%s\t%s\t%s' % (nm, fid, k, r[3], r[2], cls, e, sid, se))
    open(W.P1 + r'\work\tr_voice\wld_missing.tsv', 'w', encoding='utf-8', newline='\n').write('\n'.join(out) + '\n')
    print(cnt)
