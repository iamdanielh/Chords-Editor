#!/usr/bin/env bash
# Arranca HymnChords en Linux (crea el entorno la primera vez).
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
fi
exec .venv/bin/python main.py
