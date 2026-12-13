#!/bin/bash
# Mac and Linux: double-click this file, or run it in a terminal. It finds Python and runs start.py.
cd "$(dirname "$0")" || exit 1

good() {  # Python 3.10 to 3.13 that can make a private folder for packages
  "$1" -c 'import sys, venv, ensurepip; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))' > /dev/null 2>&1
}

for name in python3.12 python3.13 python3.11 python3.10 python3; do
  for path in "$(command -v $name)" "/opt/homebrew/bin/$name" "/usr/local/bin/$name"; do
    [ -x "$path" ] || continue
    # on a Mac without developer tools this one only opens an installation window
    [ "$path" = /usr/bin/python3 ] && [ "$(uname)" = Darwin ] && ! xcode-select -p > /dev/null 2>&1 && continue
    good "$path" && exec "$path" start.py "$@"
  done
done

page=https://www.python.org/downloads/release/python-31210/
echo "This needs Python 3.10 to 3.13, which is not on this computer yet."
if [ "$(uname)" = Darwin ]; then
  echo "Its official page is opening. Install \"macOS 64-bit universal2 installer\", then start this again."
  open "$page"
else
  echo "Install it with your package manager (Ubuntu and Debian: sudo apt install python3 python3-venv), then start this again."
fi
exit 1
