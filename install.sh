#!/bin/bash
# Mac and Linux. Downloads the project into your home folder and starts it:
#   curl -fsSL https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/install.sh | bash
# Run it again to get the newest version. Everything stays in that one folder; delete the folder to remove it.
main() {
  local name=hpe-workload-behavior-analyzer branch=${WBA_BRANCH:-main}
  local folder=${WBA_FOLDER:-$HOME/$name}
  if [ -d "$folder/.git" ]; then
    echo "> Using your own copy in $folder"
  else
    echo "> Downloading the project to $folder"
    local temp
    temp=$(mktemp -d) || exit 1
    trap 'rm -rf "$temp"' EXIT
    if ! curl -fsSL --retry 3 "https://codeload.github.com/samK777/$name/tar.gz/refs/heads/$branch" -o "$temp/project.tar.gz"; then
      echo "The download did not work. Check the internet connection and try again."
      exit 1
    fi
    # unpacked as a whole first, so a broken download never leaves half a project behind
    mkdir -p "$temp/new" "$folder" && tar -xzf "$temp/project.tar.gz" --strip-components 1 -C "$temp/new" && cp -R "$temp/new/." "$folder/" || {
      echo "The project could not be saved in $folder. Check free disk space."
      exit 1
    }
    rm -rf "$temp"
  fi
  echo "> Next time, double-click start.command in that folder"
  # in "curl ... | bash" the keyboard is not connected, and the first start asks one question
  if [ -t 1 ] && [ -r /dev/tty ]; then exec bash "$folder/start.command" "$@" < /dev/tty; fi
  exec bash "$folder/start.command" "$@"
}
main "$@"
