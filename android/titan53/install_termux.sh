#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

REPO="https://raw.githubusercontent.com/erfanhaghhag-pixel/super-duper-memory/main/android/titan53"
DEST="$HOME/titan53"

pkg update -y
pkg install -y python curl
mkdir -p "$DEST"
curl -fL "$REPO/titan53.py" -o "$DEST/titan53.py"
curl -fL "$REPO/start_termux.sh" -o "$DEST/start_termux.sh"
chmod 700 "$DEST/start_termux.sh"
cd "$DEST"

echo
echo "TITAN 53 local starter is installed."
echo "It listens only on 127.0.0.1:8765. Keep Termux running."
echo "Starting service now..."
exec python "$DEST/titan53.py"
