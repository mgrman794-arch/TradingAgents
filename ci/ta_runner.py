#!/usr/bin/env python3
"""Runs run_signal.py with a per-engine time cap. run_signal.py on disk is NOT modified.

It reads run_signal.py, inserts a time-cap helper and wraps the single
graph.propagate call, then executes the patched source in memory.
If the anchor text is not found, it prints a warning and runs run_signal.py
unchanged, so the signal is never lost because of this wrapper.
"""
import os
import sys

ROOT = os.getcwd()
sys.path.insert(0, ROOT)
SRC_PATH = os.path.join(ROOT, 'run_signal.py')
src = open(SRC_PATH, encoding='utf-8').read()

def _apply(src):
    anchor = "SERVER = env('NTFY_SERVER', 'https://ntfy.sh').rstrip('/')"
    call = "            run_state, run_decision = graph.propagate(research_ticker, today)"
    if src.count(anchor) != 1 or src.count(call) != 1:
        print('ta_runner WARNING: anchors not found; running run_signal.py WITHOUT engine time cap', flush=True)
        return src
    helper = (
        "import signal\n"
        "import threading\n\n"
        "class EngineTimeout(Exception):\n"
        "    \"\"\"One engine ran past its own time limit; only that engine is skipped.\"\"\"\n\n"
        "ENGINE_TIMEOUT_S = int(env('TA_ENGINE_TIMEOUT', '420'))\n\n"
        "def run_with_timeout(fn, seconds):\n"
        "    if threading.current_thread() is not threading.main_thread():\n"
        "        return fn()\n"
        "    def _on_alarm(signum, frame):\n"
        "        raise EngineTimeout(f'بیش از {seconds} ثانیه طول کشید')\n"
        "    old = signal.signal(signal.SIGALRM, _on_alarm)\n"
        "    signal.setitimer(signal.ITIMER_REAL, seconds)\n"
        "    try:\n"
        "        return fn()\n"
        "    finally:\n"
        "        signal.setitimer(signal.ITIMER_REAL, 0)\n"
        "        signal.signal(signal.SIGALRM, old)\n\n"
    )
    src = src.replace(anchor, helper + anchor)
    src = src.replace(call,
        "            run_state, run_decision = run_with_timeout(\n"
        "                lambda: graph.propagate(research_ticker, today), ENGINE_TIMEOUT_S)")
    return src

if 'def run_with_timeout' not in src:
    src = _apply(src)

g = {'__name__': '__main__', '__file__': SRC_PATH}
exec(compile(src, SRC_PATH, 'exec'), g)
