# -*- coding: utf-8 -*-
"""在线补丁：从 GitHub 仓库拉取增量补丁并应用到本地，免重下整包。

仓库侧约定（publish_patch.py 负责发布）：
  patch/manifest.json   {"patch_version": 整数递增, "notes": "说明",
                         "files": {"webgen.py": "sha256hex", ...}}
  patch/files/<name>    补丁文件原文（manifest.files 里登记了 sha256）

加载端（doubao_gui.py 顶部引导）：
  - 数据目录 patches/ 插到 sys.path 最前，补丁版模块优先于打包内置版；
  - patches/doubao_gui.py 存在时直接以补丁版主程序执行（内置版只当引导壳）。

设计要点：
  - 只走 api.github.com（contents API raw 模式；github.com/raw 在部分
    国内网络环境不可达，API 实测可达）；
  - 文件落盘前校验 sha256，与本地已有补丁同 sha 的跳过（断点续传效果）；
  - 版本号只增不减：本地 patch_version < 远端 patch_version 才下载。
"""
import base64
import hashlib
import json
import urllib.request
import urllib.error
from pathlib import Path

REPO = "hxy489264/mogu-image-studio"
BRANCH = "main"
MANIFEST_URL = ("https://api.github.com/repos/%s/contents/patch/manifest.json"
                "?ref=%s" % (REPO, BRANCH))
FILE_URL = ("https://api.github.com/repos/%s/contents/patch/files/%%s"
            "?ref=%s" % (REPO, BRANCH))

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60


def patch_dir() -> Path:
    """补丁目录：数据目录/patches（与激活凭证同盘可写）。"""
    import app_paths
    d = Path(app_paths.data_dir()) / "patches"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _http_get_raw(url: str, timeout: int = READ_TIMEOUT) -> bytes:
    req = urllib.request.Request(url)
    # raw 模式：contents API 直接返回文件原文（≤1MB 文件适用）
    req.add_header("Accept", "application/vnd.github.raw")
    req.add_header("User-Agent", "shengtu-studio-updater")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def local_version(pdir: Path = None) -> int:
    pdir = pdir or patch_dir()
    try:
        return int((pdir / "version.txt").read_text(encoding="utf-8").strip())
    except Exception:
        return 0


def fetch_manifest() -> dict:
    """拉取远端补丁清单。网络失败/清单不存在 → 抛异常由调用方处理。"""
    return json.loads(_http_get_raw(MANIFEST_URL, CONNECT_TIMEOUT)
                      .decode("utf-8"))


def apply_manifest(manifest: dict, pdir: Path = None, log=print,
                   fetch=None) -> list:
    """把 manifest 登记的文件下载写入补丁目录（校验 sha256）。

    fetch：下载通道，默认走 GitHub contents API；测试可注入
    ``lambda name: bytes`` 实现离线验证。
    返回实际更新的文件名列表。任一文件下载/校验失败 → 抛异常，
    已写好的文件保留（下次重试只补差集）。
    """
    pdir = pdir or patch_dir()
    _fetch = fetch or (lambda name: _http_get_raw(FILE_URL % name))
    ver = int(manifest.get("patch_version") or 0)
    files = manifest.get("files") or {}
    if not ver or not files:
        raise ValueError("补丁清单缺少 patch_version 或 files")
    changed = []
    for name, want_sha in files.items():
        data = _fetch(name)
        got_sha = hashlib.sha256(data).hexdigest()
        if want_sha and got_sha != want_sha:
            raise ValueError("%s 校验失败（sha256 不符，疑似下载不完整）" % name)
        target = pdir / name
        if target.is_file() and \
                hashlib.sha256(target.read_bytes()).hexdigest() == got_sha:
            continue  # 已是同版本，跳过
        target.write_bytes(data)
        changed.append(name)
        log("[补丁] 已更新 %s（%d 字节）" % (name, len(data)))
    (pdir / "version.txt").write_text(str(ver), encoding="utf-8")
    return changed


def check_only(pdir: Path = None):
    """轻量检查：只比对版本号。返回 (has_new, 远端版本, 说明) 或 None（离线）。"""
    pdir = pdir or patch_dir()
    try:
        m = fetch_manifest()
    except Exception:
        return None
    ver = int(m.get("patch_version") or 0)
    return (ver > local_version(pdir), ver, m.get("notes") or "")


def check_and_apply(log=print, pdir: Path = None):
    """一键补丁：有新版本就下载应用。返回 (状态, 说明)。

    状态：applied=已应用需重启 / uptodate=已是最新 / error=失败。
    """
    pdir = pdir or patch_dir()
    try:
        m = fetch_manifest()
    except urllib.error.HTTPError as exc:
        return ("error", "补丁服务器返回 HTTP %d（清单不存在或网络受限）" % exc.code)
    except Exception as exc:
        return ("error", "连接补丁服务器失败：%s" % exc)
    ver = int(m.get("patch_version") or 0)
    cur = local_version(pdir)
    if ver <= cur:
        return ("uptodate", "已是最新（补丁版本 %d）" % cur)
    try:
        changed = apply_manifest(m, pdir, log=log)
    except Exception as exc:
        return ("error", "补丁下载/校验失败：%s\n请重试一次；仍失败请反馈开发者。"
                % exc)
    log("[补丁] 版本 %d → %d，共更新 %d 个文件" % (cur, ver, len(changed)))
    return ("applied", m.get("notes")
            or "已更新 %d 个文件" % len(changed))
