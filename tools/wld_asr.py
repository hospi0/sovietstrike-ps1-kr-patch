import sys, struct, glob, os, numpy as np
sys.path.insert(0, r'C:\claude\project\sovietstrike-ps1-kr-patch\tools'); import af_dump
from faster_whisper import WhisperModel
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
out = open(r'C:\claude\project\sovietstrike-ps1-kr-patch\work\voice\wld_asr.tsv', 'w', encoding='utf-8'); out.write('id\tn\trate\tsec\ten\n')
for p in sorted(glob.glob(r'C:\claude\project\sovietstrike-ps1-kr-patch\work\disc0\DATA\*.WLD')):
    d = open(p, 'rb').read(); nm = os.path.basename(p)[:-4]; x = d.find(b'FAPG')
    while x >= 0:
        size, n = struct.unpack_from('<I', d, x + 4)[0], struct.unpack_from('<H', d, x + 10)[0]
        E = [struct.unpack_from('<HHH', d, x + 0x14 + 6 * k) for k in range(n)]
        hl = struct.unpack_from('<H', d, x + 14)[0] + 0x1C; body = d[x + hl:x + size]; st = [e[2] for e in E] + [len(body)]
        for k in range(n):
            pcm = af_dump.spu(body[st[k]:st[k + 1]]).astype(np.float32) / 32768; sr = max(1, E[k][0]) * 126
            xx = np.interp(np.arange(0, len(pcm), sr / 16000), np.arange(len(pcm)), pcm).astype(np.float32)
            t = ''
            if len(xx) > 1600:
                segs, _ = m.transcribe(xx, language='en', vad_filter=False, beam_size=5); t = ' '.join(s.text.strip() for s in segs)
            out.write('%s@%X_%d\t%d\t%d\t%.2f\t%s\n' % (nm, x, k, n, sr, len(pcm) / sr, t)); out.flush()
        x = d.find(b'FAPG', x + 4)
