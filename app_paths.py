# -*- coding: utf-8 -*-
"""路径解析：源码运行与 PyInstaller 打包后统一入口。

源码运行：数据目录 = 资源目录 = 脚本所在目录。
打包运行（onefile）：
  Windows  DATA_DIR = exe 所在目录（可写：config/activation/styles/results/accounts/profile）
  macOS    DATA_DIR = ~/Library/Application Support/生图工坊
           （.app 包内目录可能只读——DMG 拖拽运行/Gatekeeper 隔离，数据必须放用户目录）
  RES_DIR  = _MEIPASS 临时解压目录（只读内置资源：assets 精灵图、styles.json 初始副本）
这样客户拿到单个可执行文件也能正常保存配置与激活凭证，且软件更新不会覆盖数据。
"""
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def is_frozen() -> bool:
    return FROZEN


def data_dir() -> Path:
    """可写数据目录：Windows 打包后为 exe 所在目录；macOS 为用户数据目录；
    源码运行为脚本目录。"""
    if FROZEN:
        exe_dir = Path(sys.executable).resolve().parent
        if sys.platform == "darwin":
            d = Path.home() / "Library" / "Application Support" / "生图工坊"
            try:
                d.mkdir(parents=True, exist_ok=True)
                return d
            except Exception:
                return exe_dir
        return exe_dir
    return Path(__file__).resolve().parent


def res_dir() -> Path:
    """只读资源目录：打包后为 _MEIPASS，源码为脚本目录。"""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", str(Path(__file__).resolve().parent)))
    return Path(__file__).resolve().parent


def resource(rel: str) -> Path:
    """资源路径：优先数据目录的副本（可更新），否则用内置资源。"""
    p = data_dir() / rel
    if p.exists():
        return p
    return res_dir() / rel
