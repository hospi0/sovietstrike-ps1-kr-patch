# -*- coding: utf-8 -*-
"""이미지 없이 흉내 검사 전부 (2026-12-10) — build.prepare() 결과를 disc.read 대신 넘김(빌드·디스크 쓰기 전 검산용)
  python tools/sim_noimg.py   (sim_hooks · sim_sub · sim_voice)"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import disc, build
sys.stdout.reconfigure(encoding='utf-8')
new, files, src = build.prepare()
_orig = disc.read
disc.read = lambda name, path: new[name] if name in new else _orig(name, src)
import runpy, sim_voice
sys.argv = [sys.argv[0], 'NOIMG']
print('=== sim_hooks'); runpy.run_path(os.path.join(HERE, 'sim_hooks.py'), run_name='__main__')
print('=== sim_sub'); runpy.run_path(os.path.join(HERE, 'sim_sub.py'), run_name='__main__')
print('=== sim_voice'); sim_voice.run(new)
