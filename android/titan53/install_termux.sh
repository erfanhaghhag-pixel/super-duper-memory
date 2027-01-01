#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

if ! command -v pkg >/dev/null 2>&1; then
  echo "این اسکریپت فقط داخل Termux اجرا می‌شود."
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

pkg update -y
pkg install -y python curl

echo "اجرای آزمون‌های TITAN 53..."
python -m unittest discover -s tests -v

echo "همهٔ آزمون‌ها موفق بودند؛ سرویس محلی شروع می‌شود."
exec python titan53.py
