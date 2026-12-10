import sys, struct, glob, os, numpy as np
sys.path.insert(0, r'C:\claude\project\sovietstrike-ps1-kr-patch\tools'); import af_dump
from faster_whisper import WhisperModel
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
out = open(r'C:\claude\project\sovietstrike-ps1-kr-patch\work\voice\af_asr126.tsv', 'w', encoding='utf-8'); out.write('id\trate\tsec\ten\n')
for p in sorted(glob.glob(r'C:\claude\project\sovietstrike-ps1-kr-patch\work\disc0\DATA\*.AF?')):
    d = open(p, 'rb').read(); n = struct.unpack_from('<H', d, 10)[0]
    E = [struct.unpack_from('<HHH', d, 0x14 + 6 * k) for k in range(n)]
    hl = struct.unpack_from("<H", d, 14)[0] + 0x1C; body = d[hl:]; st = [e[2] for e in E] + [len(body)]
    nm = os.path.basename(p).replace('.', '_')
    for k in range(n):
        pcm = af_dump.spu(body[st[k]:st[k + 1]]).astype(np.float32) / 32768; sr = E[k][0] * 126
        x = np.interp(np.arange(0, len(pcm), sr / 16000), np.arange(len(pcm)), pcm).astype(np.float32)
        segs, _ = m.transcribe(x, language='en', vad_filter=False, beam_size=5)
        out.write('%s_%d\t%d\t%.2f\t%s\n' % (nm, k, sr, len(pcm) / sr, ' '.join(s.text.strip() for s in segs))); out.flush()
