#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ "$(uname -s)" != Linux ]]; then
  echo '请在 Ubuntu 中运行此脚本。' >&2
  exit 1
fi
if [[ "$(id -u)" == 0 ]]; then
  echo '请以普通桌面用户运行 bash install-ubuntu.sh；脚本会自行调用 sudo。' >&2
  exit 1
fi
sudo apt-get update
sudo apt-get install -y --no-install-recommends python3 python3-venv python3-pip fonts-noto-cjk xwayland libusb-1.0-0 \
  libx11-6 libxext6 libxi6 libxrandr2 libxcursor1 libxfixes3 \
  libwayland-client0 libwayland-cursor0 libwayland-egl1 libxkbcommon0 \
  libgl1 libegl1 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0 libdbus-1-3
python3 -m venv "$project_dir/.venv-qt"
"$project_dir/.venv-qt/bin/python" -m pip install --only-binary=:all: -r "$project_dir/requirements.txt"
install_user="$(id -un)"
needs_login=0
if ! id -nG "$install_user" | tr ' ' '\n' | grep -qx dialout; then
  sudo usermod -a -G dialout "$install_user"
  needs_login=1
fi
rule_path=/etc/udev/rules.d/99-robomaster-dual.rules
if [[ -f "$rule_path" ]] && ! cmp -s "$project_dir/scripts/99-robomaster-dual.rules" "$rule_path"; then
  sudo cp -- "$rule_path" "$rule_path.backup.$(date +%Y%m%d%H%M%S)"
fi
sudo install -m 644 "$project_dir/scripts/99-robomaster-dual.rules" "$rule_path"
# Retire only an unchanged rule from this project's previous installer.
legacy_rule=/etc/udev/rules.d/99-dt07-linux.rules
if [[ -f "$legacy_rule" ]] && cmp -s "$project_dir/scripts/99-robomaster-dual.rules" "$legacy_rule"; then
  sudo mv -- "$legacy_rule" "$legacy_rule.backup.$(date +%Y%m%d%H%M%S)"
fi
sudo udevadm control --reload-rules
chmod +x "$project_dir/launch.sh"
"$project_dir/.venv-qt/bin/python" "$project_dir/scripts/install-desktop.py"
cd -- "$project_dir"
"$project_dir/.venv-qt/bin/python" -m robomaster_dual self-test
echo '安装完成。运行 bash launch.sh，或从应用菜单打开 RoboMaster Dual。'
if [[ "$needs_login" == 1 ]]; then
  echo '已加入 dialout 组。请注销并重新登录后使用 USB 串口。'
fi
echo '插入遥控器前若已连接 USB，请重新插拔，使 udev 规则生效。'
