#!/usr/bin/env bash
# 采蘑菇小女孩的画坊 · macOS 一键构建脚本
# 用法：在 macOS 终端进入本项目目录，执行   bash build_mac.sh
# 产物：dist/生图工坊.app（双击运行）+ dist/生图工坊-macOS.zip（分发用）
# 说明：
#   - 需要网络下载依赖与构建工具（首次约几分钟）
#   - 浏览器 Chromium 不打进包：客户机首次生成图片时由程序自动下载（仅一次）
#   - 未做 Apple 公证签名：客户首次打开若提示「无法验证开发者」，
#     请右键 .app → 打开，或到 系统设置 -> 隐私与安全性 点「仍要打开」
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "未找到 python3。请先安装："
  echo "  官网安装包 https://www.python.org/downloads/macos/"
  echo "  或 Homebrew:  brew install python"
  exit 1
fi

echo "[1/4] 创建虚拟环境 .venv-mac ..."
python3 -m venv .venv-mac
# shellcheck disable=SC1091
source .venv-mac/bin/activate

echo "[2/4] 安装依赖（pyinstaller / playwright / cryptography）..."
python -m pip install --upgrade pip
pip install pyinstaller playwright cryptography

echo "[3/4] PyInstaller 打包（windowed .app，ARCH=${ARCH:-native}）..."
# 强制目标架构：GitHub Actions 双架构矩阵构建时，确保产物位数与 runner 一致
if [ -n "${ARCH:-}" ]; then
  export ARCHFLAGS="-arch $ARCH"
fi
python -m PyInstaller --noconfirm --clean \
  --windowed --name "生图工坊" \
  --icon "assets/app_icon.icns" \
  --add-data "styles.json:." \
  --add-data "bg_banner.png:." \
  --add-data "assets:assets" \
  --collect-all playwright \
  --collect-all cryptography \
  --hidden-import playwright.sync_api \
  --hidden-import cryptography.hazmat.primitives.ciphers.aead \
  --hidden-import mj_prompts \
  --hidden-import mj_style_lib \
  doubao_gui.py

echo "[4/4] 压缩产物 ..."
(cd dist && zip -qry "生图工坊-macOS.zip" "生图工坊.app")

echo ""
echo "构建完成："
echo "  应用包：dist/生图工坊.app（可直接双击运行）"
echo "  分发包：dist/生图工坊-macOS.zip"
echo ""
echo "可选自检（需要图形界面）：python .venv-mac/bin/python doubao_gui.py --selftest"
