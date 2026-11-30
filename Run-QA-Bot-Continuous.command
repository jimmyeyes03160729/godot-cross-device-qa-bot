#!/bin/bash
cd "$(dirname "$0")" || exit 1
exec caffeinate -i python3 -u run_qa_bot.py --soak "$@"
