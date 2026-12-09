#!/usr/bin/env bash
# Stop the detached demo server started by demo_server.sh.
PID_FILE=/tmp/seekdb_demo_server.pid
if [ -f "$PID_FILE" ]; then
  pid=$(cat "$PID_FILE")
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    echo "[demo] stopped pid $pid"
  else
    echo "[demo] pid $pid is not running"
  fi
  rm -f "$PID_FILE"
else
  if pkill -f "python app.py" 2>/dev/null; then
    echo "[demo] stopped by pkill"
  else
    echo "[demo] no running server found"
  fi
fi
