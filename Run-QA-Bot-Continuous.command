#!/bin/bash
cd "$(dirname "$0")" || exit 1
echo "Starting 24H Unattended macOS QA Soak Bot (Ctrl+C to stop)..."
caffeinate -i python3 run_qa_bot.py --soak "$@"
