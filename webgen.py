# -*- coding: utf-8 -*-
"""豆包网页版 Seedream 5.5 生图工作流工具（独立版）。

不依赖梦源AI与画布工作台，直接驱动网页版豆包：
  login    导入/登录账号（优先从画布工作台搬运 Cookie，免扫码）
  capture  打开浏览器全程抓包，记录生成请求的真实格式
  generate 画布直连生成（可选 --enhance 自动「变清晰」）
  enhance  对画布里已有图片执行「变清晰」
  cookieinfo 检查当前 profile 的登录态
  snap/click/type/key/eval  CDP 驱动命令（配合 capture 调试 UI）

generate/enhance 成功时最后输出一行：
  RESULT_JSON: {"ok":..,"files":[..],"gen":{..},"enhance":{..}}
供 GUI 工具解析。
"""
import argparse
import base64
import ctypes
import json
import os
import re
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

if sys.platform == "win32":
    import ctypes.wintypes as wt
else:
    wt = None  # 非 Windows 占位：Cookie DPAPI 解密相关代码不会被触碰

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

try:
    import app_paths
    ROOT = app_paths.data_dir()
except Exception:
    ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / "profile"
ACCOUNTS_DIR = ROOT / "accounts"
ACCOUNTS_FILE = ROOT / "accounts.json"
CAPTURES = ROOT / "captures"
RESULTS = ROOT / "results"
WORKBENCH_DATA = Path(os.environ.get("APPDATA", "")) / "DoubaoCanvasDesktop"
DRIVER_PORT_FILE = PROFILE / "driver-port.txt"
CHAT_URL = "https://www.doubao.com/chat/"

for folder in (PROFILE, ACCOUNTS_DIR, CAPTURES, RESULTS):
    folder.mkdir(parents=True, exist_ok=True)


# ---------------- 账号池 ----------------

def load_accounts():
    """账号池列表：[{name, note, added, last_used}]。「默认」账号（旧 profile/）不在文件里，
    由调用方组合。"""
    if ACCOUNTS_FILE.exists():
        try:
            data = json.load(open(ACCOUNTS_FILE, encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def save_accounts(accounts):
    json.dump(accounts, open(ACCOUNTS_FILE, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def account_dir(name: str) -> Path:
    """账号名 → 独立 Playwright profile 目录。空 / 「默认」 → 旧 profile/。"""
    if not name or name.strip() in ("", "默认", "default"):
        return PROFILE
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", name.strip())
    d = ACCOUNTS_DIR / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def register_account(name: str, note=""):
    """把账号登记进 accounts.json（已存在则更新备注）。"""
    if not name or name.strip() in ("", "默认", "default"):
        return
    accounts = load_accounts()
    for a in accounts:
        if a.get("name") == name:
            if note:
                a["note"] = note
            save_accounts(accounts)
            return
    accounts.append({"name": name, "note": note,
                     "added": time.strftime("%Y-%m-%d %H:%M")})
    save_accounts(accounts)


def touch_account(name: str):
    """记录账号最近使用时间。"""
    accounts = load_accounts()
    for a in accounts:
        if a.get("name") == name:
            a["last_used"] = time.strftime("%Y-%m-%d %H:%M")
    save_accounts(accounts)


# 额度用尽特征：错误文本命中即视为该账号免费额度耗尽
QUOTA_PAT = re.compile(
    r"额度|上限|次数已|配额|余额不足|今日免|免费次数|达到最大|限流|冻结|封禁"
    r"|quota|limit|exceed", re.I)


def is_quota_error(text) -> bool:
    return bool(text) and bool(QUOTA_PAT.search(str(text)))


def _err_line(text, max_len=400):
    """从异常文本里挑出有意义的一行。

    page.evaluate 抛出的 JS 异常 str() 形如：
        Error: /creativity/... 业务码 4010：免费额度已用尽，升级…
            at async <anonymous>:337:30
    末行是堆栈帧（看不出真因）——必须取含业务信息的行，
    否则「额度用尽」被显示成 at async xxx，也无法归类为 quota。
    """
    lines = [l.strip() for l in str(text).strip().splitlines() if l.strip()]
    if not lines:
        return str(text)[:max_len]
    for l in lines:
        if l.startswith("at ") or l.startswith("at\t"):
            continue
        if any(k in l for k in ("业务码", "HTTP", "额度", "失败", "Error")):
            return l[:max_len]
    return lines[0][:max_len]


# ---------------- Chromium Cookie 解密（与豆包客户端同源方案，仅 Windows） ----------------

if sys.platform == "win32":
    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_byte))]


def dpapi_unprotect(raw: bytes) -> bytes:
    if sys.platform != "win32":
        raise OSError("DPAPI 仅支持 Windows")
    ci = Blob(len(raw), ctypes.cast(ctypes.create_string_buffer(raw), ctypes.POINTER(ctypes.c_byte)))
    co = Blob()
    ok = ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(ci), None, None, None, None, 0, ctypes.byref(co))
    if not ok:
        raise OSError("DPAPI unprotect failed")
    out = ctypes.string_at(co.pbData, co.cbData)
    ctypes.windll.kernel32.LocalFree(co.pbData)
    return out


def chromium_aes_key(user_data_dir: Path) -> bytes:
    with open(user_data_dir / "Local State", encoding="utf-8") as f:
        state = json.load(f)
    enc = base64.b64decode(state["os_crypt"]["encrypted_key"])
    return dpapi_unprotect(enc[5:])


def pick_cookie_value(val: bytes) -> str:
    for cand in (val, val[32:]):
        try:
            text = cand.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if text and all(32 <= ord(ch) < 127 for ch in text):
            return text
    return ""


def decrypt_cookie(key: bytes, enc: bytes) -> str:
    if not enc:
        return ""
    if enc[:3] in (b"v10", b"v11"):
        blob = enc[3:]
        try:
            plain = AESGCM(key).decrypt(blob[:12], blob[12:], None)
        except Exception:
            return ""
        return pick_cookie_value(plain)
    return ""


def _read_cookie_db(db: Path):
    """只读打开 Cookies 库；被占用时复制到临时目录再读（不做任何写入）。"""
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        rows = con.execute(
            "select name,value,encrypted_value,host_key,path,expires_utc,is_secure,is_httponly,samesite,last_access_utc from cookies"
        ).fetchall()
        con.close()
        return rows
    except Exception:
        tmp = Path(tempfile.mkdtemp(prefix="wbcookie-")) / "Cookies"
        try:
            for suffix in ("", "-wal", "-shm"):
                src = db.with_name(db.name + suffix)
                if src.exists():
                    shutil.copy2(src, tmp.with_name(tmp.name + suffix))
            con = sqlite3.connect(f"file:{tmp.as_posix()}?mode=ro", uri=True)
            rows = con.execute(
                "select name,value,encrypted_value,host_key,path,expires_utc,is_secure,is_httponly,samesite,last_access_utc from cookies"
            ).fetchall()
            con.close()
            return rows
        except Exception:
            return None
        finally:
            shutil.rmtree(tmp.parent, ignore_errors=True)


def load_workbench_cookies():
    """从画布工作台分区中选取最近活跃的豆包登录态，转为 Playwright Cookie。"""
    if sys.platform != "win32":
        return None, "登录态自动搬运仅支持 Windows，使用全新登录"
    if not (WORKBENCH_DATA / "Local State").exists():
        return None, "画布工作台数据目录不存在"
    try:
        key = chromium_aes_key(WORKBENCH_DATA)
    except Exception as exc:
        return None, "解密密钥失败：%s" % exc

    candidates = [WORKBENCH_DATA / "Network" / "Cookies"]
    parts = WORKBENCH_DATA / "Partitions"
    if parts.exists():
        candidates += sorted(parts.glob("*/Network/Cookies"))

    best, best_time = None, -1
    for db in candidates:
        if not db.exists():
            continue
        rows = _read_cookie_db(db)
        if not rows:
            continue
        sessions = [r for r in rows if "doubao.com" in (r[3] or "") and r[0] in
                    ("sessionid", "sessionid_ss", "sid_tt", "sid_guard", "uid")]
        if not sessions:
            continue
        fresh = max((r[9] or 0) for r in sessions)
        if fresh > best_time:
            best, best_time = (db, rows), fresh
    if not best:
        return None, "未找到含豆包登录态的分区"

    db, rows = best
    now = time.time()
    jar = []
    for name, value, enc, host, path, exp, secure, httponly, samesite, _ in rows:
        if "doubao.com" not in (host or ""):
            continue
        val = value if value else decrypt_cookie(key, enc)
        if not val:
            continue
        expires = -1 if not exp else int(exp / 1_000_000 - 11644473600)
        if expires != -1 and expires < now - 3600:
            continue
        cookie = {"name": name, "value": val, "domain": host, "path": path or "/"}
        if expires != -1:
            cookie["expires"] = expires
        cookie["secure"] = bool(secure)
        cookie["httpOnly"] = bool(httponly)
        if samesite == 0:
            cookie["sameSite"] = "None" if secure else "Lax"
        elif samesite == 1:
            cookie["sameSite"] = "Lax"
        elif samesite == 2:
            cookie["sameSite"] = "Strict"
        jar.append(cookie)
    if not any(c["name"] in ("sessionid", "sessionid_ss") for c in jar):
        return None, "分区 Cookie 解密后缺少会话"
    return jar, "来源 %s（%d 条 Cookie）" % (db.parent.parent.name[:40], len(jar))


# ---------------- 浏览器启动 ----------------

def ensure_chromium(timeout_s: int = 1800) -> tuple:
    """确保 Playwright 内置 Chromium 可用；缺失时用自带驱动自动安装。

    源码与 PyInstaller 打包（--collect-all playwright 会带上 driver/node）
    两种模式均可用。返回 (ok, 说明)。
    """
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            exe = p.chromium.executable_path
        if exe and Path(exe).exists():
            return True, "chromium 已就绪"
    except Exception as exc:
        return False, "playwright 初始化失败：%s" % exc
    try:
        import playwright as _pw
        drv = Path(_pw.__file__).resolve().parent / "driver"
        node = drv / ("node.exe" if sys.platform == "win32" else "node")
        cli = drv / "package" / "cli.js"
        if not (node.exists() and cli.exists()):
            return False, ("浏览器驱动缺失，请手动执行："
                           "pip install playwright && playwright install chromium")
        flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
                 if sys.platform == "win32" else 0)
        print("[browser] 首次运行：正在下载 Chromium（约 120MB，仅一次）…",
              flush=True)
        subprocess.run([str(node), str(cli), "install", "chromium"],
                       capture_output=True, text=True, timeout=timeout_s,
                       creationflags=flags)
        with sync_playwright() as p:
            exe = p.chromium.executable_path
        if exe and Path(exe).exists():
            return True, "chromium 已自动安装"
        return False, "Chromium 安装未完成，请检查网络后重试"
    except Exception as exc:
        return False, "浏览器安装失败：%s" % exc


def _find_system_browser() -> str | None:
    """探测系统已安装的 Chrome/Edge，返回 channel 名（"chrome"/"msedge"）。

    Windows：查注册表（含 HKCU，覆盖用户级安装）+ 常见安装路径；
    macOS：查 /Applications 与 ~/Applications 下的 .app 包。
    找不到返回 None——此时 launch_browser 才会走 Playwright 内置 Chromium
    下载。
    """
    import os
    if sys.platform == "darwin":
        apps = ("/Applications", os.path.expanduser("~/Applications"))
        for base in apps:
            chrome = Path(base) / "Google Chrome.app/Contents/MacOS/Google Chrome"
            if chrome.exists():
                return "chrome"
        for base in apps:
            edge = Path(base) / "Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
            if edge.exists():
                return "msedge"
        return None
    if sys.platform == "win32":
        import winreg
        for channel, keys in (
            ("chrome", (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
                        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")),
            ("msedge", (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe",
                        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe")),
        ):
            for key in keys:
                for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                    try:
                        with winreg.OpenKey(root, key) as k:
                            val = winreg.QueryValueEx(k, "")[0]
                            if val and Path(val).exists():
                                return channel
                    except OSError:
                        continue
        # 注册表查不到时兜底查常见路径（便携版/绿色版注册表可能缺失）
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            (pf + r"\Google\Chrome\Application\chrome.exe", "chrome"),
            (pf86 + r"\Google\Chrome\Application\chrome.exe", "chrome"),
            (local + r"\Google\Chrome\Application\chrome.exe", "chrome"),
            (pf + r"\Microsoft\Edge\Application\msedge.exe", "msedge"),
            (pf86 + r"\Microsoft\Edge\Application\msedge.exe", "msedge"),
            (local + r"\Microsoft\Edge\Application\msedge.exe", "msedge"),
        ]
        for path, channel in candidates:
            if path and Path(path).exists():
                return channel
    # 其他平台（Linux 等）：无 channel 探测，走内置 Chromium
    return None


def _kill_stale_profile_browsers(pf) -> int:
    """清理占用指定 profile 目录的残留 Chromium 进程，返回杀掉的个数。

    上一轮浏览器异常退出（崩溃/进程没随 playwright 关干净）时，profile
    目录仍被锁着，下次 launch 会报「已在另一个浏览器会话中打开」。
    只杀命令行里精确挂着该 user-data-dir 的进程——都是本工具自己开的
    浏览器，不会误伤用户自己装的 Chrome/Edge。
    """
    marker = ("--user-data-dir=" + str(pf)).replace("'", "")
    if sys.platform == "win32":
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                 "Where-Object { $_.CommandLine -like '*--user-data-dir=" +
                 str(pf).replace("'", "") + "*' } | "
                 "Select-Object -ExpandProperty ProcessId"],
                capture_output=True, text=True, timeout=20)
            pids = [l.strip() for l in (r.stdout or "").split()
                    if l.strip().isdigit()]
            kill_cmd = lambda pid: ["taskkill", "/F", "/PID", pid]
        except Exception:
            return 0
    else:
        # macOS/Linux：pgrep 按完整命令行匹配（-f），只认本 profile
        try:
            r = subprocess.run(["pgrep", "-f", marker],
                               capture_output=True, text=True, timeout=20)
            pids = [l.strip() for l in (r.stdout or "").split()
                    if l.strip().isdigit() and l.strip() != str(os.getpid())]
            kill_cmd = lambda pid: ["kill", "-9", pid]
        except Exception:
            return 0
    killed = 0
    for pid in pids:
        try:
            subprocess.run(kill_cmd(pid), capture_output=True, timeout=10)
            killed += 1
        except Exception:
            pass
    if killed:
        time.sleep(1.2)
    return killed


def launch_browser(headless=False, import_cookies=True, profile=None):
    from playwright.sync_api import sync_playwright
    # 只有系统里既没有 Chrome 也没有 Edge 时，才需要 Playwright 内置
    # Chromium（channel=None 兜底）。用户已装浏览器就绝不再提示下载。
    has_system_browser = _find_system_browser()
    if not has_system_browser:
        ok, note = ensure_chromium()
        print("[browser] %s" % note, flush=True)
    else:
        print("[browser] 检测到系统已安装浏览器，直接使用，无需下载", flush=True)
    pf = Path(profile) if profile else PROFILE
    pf.mkdir(parents=True, exist_ok=True)
    pw = sync_playwright().start()
    port = 9333
    while True:
        import socket
        with socket.socket() as s:
            busy = s.connect_ex(("127.0.0.1", port)) == 0
        if not busy:
            break
        port += 1
    last = None
    # 最多两轮：第一轮直接试；全失败（典型是残留进程占着 profile 目录）
    # 就清理残留进程后再试一轮
    for attempt in (0, 1):
        for channel in ("chrome", "msedge", None):
            try:
                ctx = pw.chromium.launch_persistent_context(
                    str(pf), channel=channel, headless=headless,
                    viewport={"width": 1440, "height": 900}, locale="zh-CN",
                    # --no-sandbox 是 Playwright 默认参数，会在窗口顶部
                    # 挂「不受支持的命令行标记」警告条；Windows 本机环境
                    # 不需要它，去掉后提示条消失
                    ignore_default_args=["--enable-automation", "--no-sandbox"],
                    args=["--disable-blink-features=AutomationControlled",
                          "--no-first-run", "--no-default-browser-check",
                          "--remote-debugging-port=%d" % port],
                )
                (pf / "driver-port.txt").write_text(str(port), encoding="utf-8")
                return pw, ctx, channel
            except Exception as exc:
                last = exc
        if attempt == 0:
            # 该 profile 的 CDP 端口还活着 = 登录保活/其他会话正在用
            # 这个浏览器。绝不能杀（会关掉用户登录着的窗口），
            # 直接给出明确指引。
            port_alive = False
            try:
                _p = int((pf / "driver-port.txt").read_text().strip())
                import socket as _sk
                with _sk.socket() as _s:
                    port_alive = _s.connect_ex(("127.0.0.1", _p)) == 0
            except Exception:
                port_alive = False
            if port_alive:
                raise RuntimeError(
                    "该账号的浏览器已被登录会话保活在用（端口 %d）。\n"
                    "无需重新启动浏览器：直接点「智能识别」会自动接入"
                    "这个在线窗口。" % _p)
            killed = _kill_stale_profile_browsers(pf)
            if killed:
                print("[browser] 清理了 %d 个占用「%s」的残留浏览器进程，重试…"
                      % (killed, pf), flush=True)
    if last is not None and ("launch" in str(last).lower()):
        raise RuntimeError(
            "浏览器启动失败：%s 被其他浏览器会话占用且清理未生效，"
            "请关闭所有本工具的浏览器窗口后重试。" % pf) from last
    raise last


def ensure_page(ctx):
    page = ctx.pages[-1] if ctx.pages else ctx.new_page()
    return page


def goto_chat(page, timeout=60000, tries=3, log=None) -> bool:
    """打开豆包聊天页，带重试与空白页自检。

    豆包偶发导航被中断（net::ERR_ABORTED 等），失败后页面停在
    about:blank——登录/识别/生图全部卡死在一个白页上。这里连续
    重试导航，直到 URL 离开 about:blank 为止。
    返回 True=页面已打开；False=重试后仍是空白页。
    """
    for i in range(max(1, tries)):
        try:
            page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=timeout)
        except Exception as exc:
            if log:
                log("[warn] 打开聊天页（第 %d 次尝试）：%s"
                    % (i + 1, str(exc)[:120]))
        if not (page.url or "").startswith("about:"):
            return True
        page.wait_for_timeout(1800)
    return False


def logged_in(ctx) -> bool:
    names = {c["name"] for c in ctx.cookies("https://www.doubao.com")}
    return bool(names & {"sessionid", "sessionid_ss"})


def page_login_state(page) -> dict:
    """页面级登录检测：Cookie 存在不代表会话有效（可能已过期被服务端踢掉），
    用 DOM 特征判断页面是否真的处于登录状态。

    返回 {"logged_in": bool, "signals": [...]}，signals 记录命中的未登录特征，
    方便日志与诊断。
    """
    js = """
    () => {
      const btns = Array.from(
        document.querySelectorAll('button, a, div[role="button"]'))
        .map(el => (el.innerText || '').trim())
        .filter(s => s && s.length <= 10);
      const loginBtn = btns.find(
        s => s === '登录' || s.includes('扫码') || s.includes('登录/注册'));
      const phoneInput = !!document.querySelector(
        "input[type='tel'], input[placeholder*='手机号']");
      return { loginBtn: loginBtn || null, phoneInput };
    }"""
    try:
        r = page.evaluate(js)
    except Exception:
        return {"logged_in": True, "signals": []}  # 探测失败时不误判
    signals = []
    if r.get("loginBtn"):
        signals.append("页面存在「%s」按钮" % r["loginBtn"])
    if r.get("phoneInput"):
        signals.append("页面存在手机号输入框")
    return {"logged_in": not signals, "signals": signals}


def ensure_page_login(ctx, page, account="", allow_import=True) -> bool:
    """确保页面处于登录态；失效时的恢复策略由 allow_import 决定。

    allow_import=True（生图等一次性场景）：Cookie 失效时自动重搬工作台
    登录态并刷新一次。
    allow_import=False（AI 常驻浏览器专用）：**绝不搬工作台 Cookie 覆盖
    本 profile 已有的登录态**——工作台 Cookie 多为死会话，搬进来会把
    扫码得来的有效登录态覆盖坏（此前「登录态始终不稳」的主因）。仅在
    profile 里一条 doubao Cookie 都没有（从未登录过）时搬一次作为起点；
    搬完仍不行就直接走扫码。

    返回 True=已登录（含自动恢复）；False=彻底未登录（需人工扫码）。
    """
    # SPA 渲染慢：「登录」按钮可能要几秒才出现，单次检测会误判已登录。
    # 轮询观察一段时间，期间一旦出现未登录信号即确定为未登录。
    deadline = time.time() + 8
    st = page_login_state(page)
    while st["logged_in"] and time.time() < deadline:
        page.wait_for_timeout(800)
        st = page_login_state(page)
    if st["logged_in"]:
        return True
    print("[AI] ⚠ Cookie 已失效（页面实际未登录：%s）" % "；".join(st["signals"]),
          flush=True)
    try:
        has_local = bool(ctx.cookies("https://www.doubao.com"))
    except Exception:
        has_local = True  # 探测失败时保守处理：不覆盖
    if allow_import or not has_local:
        jar, note = load_workbench_cookies()
        if jar:
            print("[AI] 尝试自动恢复：重新搬运工作台 Cookie（%s，%d 条）…" % (note, len(jar)),
                  flush=True)
            try:
                ctx.add_cookies(jar)
                page.reload(wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3500)
            except Exception:
                return False
            if page_login_state(page)["logged_in"]:
                print("[AI] ✓ 登录态已自动恢复，继续识别", flush=True)
                return True
    elif has_local:
        print("[AI] 本 profile 已有登录 Cookie，不用死 Cookie 覆盖"
              "（避免把扫码登录的会话冲掉）", flush=True)
    print("[AI] 账号「%s」登录态已失效且无法自动恢复，请重新扫码登录" % (account or "默认"),
          flush=True)
    return False


# ---------------- 命令：login ----------------

def cmd_login(args):
    pf = account_dir(getattr(args, "account", None) or "")
    if getattr(args, "reset", False):
        # 「恢复网页对话」：彻底关掉该 profile 的旧浏览器（可能已卡死/页面
        # 状态损坏）+ 删掉 CDP 端口记录，强制全新开一个干净窗口重新扫码。
        # 不这么做的话 acquire_browser 会 CDP 复用那个坏窗口，扫码/登录都
        # 在坏窗口上完成，识别照样卡死（用户实测）。
        killed = _kill_stale_profile_browsers(pf)
        print("[reset] 已关闭 %d 个旧浏览器进程（仅本工具 profile）" % killed,
              flush=True)
        try:
            port_file = pf / "driver-port.txt"
            if port_file.exists():
                port_file.unlink()
                print("[reset] 已清除旧 CDP 端口记录，将全新开窗口", flush=True)
        except Exception as exc:
            print("[reset] 清除端口记录失败：%s" % exc, flush=True)
        pw, ctx, _ch = launch_browser(headless=args.headless, profile=pf)
        reused = False
    else:
        # 复用已在线的浏览器（识别/生图正在用的那个）；不在线才新开
        pw, ctx, reused = acquire_browser(headless=args.headless, profile=pf)
    jar, note = load_workbench_cookies() if not args.fresh else (None, "使用全新登录")
    print("[cookie] %s" % note, flush=True)
    if jar:
        try:
            ctx.add_cookies(jar)
            print("[cookie] 已导入 %d 条" % len(jar), flush=True)
        except Exception as exc:
            print("[cookie] 导入失败：%s" % exc, flush=True)
    page = ensure_page(ctx)
    try:
        goto_chat(page, log=print)
    except Exception as exc:
        print("[warn] 打开聊天页：%s" % exc, flush=True)
    page.wait_for_timeout(4000)

    def _page_logged_in() -> bool:
        """页面级登录校验：轮询等 SPA 渲染，「登录」按钮出现即未登录。"""
        deadline = time.time() + 8
        st = page_login_state(page)
        while st["logged_in"] and time.time() < deadline:
            page.wait_for_timeout(800)
            st = page_login_state(page)
        return st["logged_in"]

    if _page_logged_in():
        print("[login] 已登录（登录态有效）", flush=True)
    else:
        print("[login] 登录态无效/已过期，请在打开的浏览器中扫码登录（最长等 5 分钟）...",
              flush=True)
        for _ in range(150):
            page.wait_for_timeout(2000)
            if logged_in(ctx) and _page_logged_in():
                break
        else:
            print("[login] 超时未登录", flush=True)
            if not reused:
                ctx.close()
            pw.stop()
            sys.exit(2)
        print("[login] 登录成功", flush=True)
    try:
        goto_chat(page, log=print)
        page.wait_for_timeout(3000)
        print("[login] 聊天页已加载：%s" % page.url, flush=True)
    except Exception as exc:
        print("[warn] 二次打开聊天页：%s" % exc, flush=True)
    print("[login] 登录态已持久化到 %s" % pf, flush=True)
    if getattr(args, "account", None):
        register_account(args.account)
        print("[login] 账号「%s」已登记进账号池" % args.account, flush=True)
    if reused:
        # 复用的在线浏览器归原持有者管理，本进程只断开连接
        pw.stop()
        return
    # 新开的浏览器保持在线：识别/生图通过 CDP 直接复用这个窗口，
    # 不再关闭重开——用户关掉浏览器窗口时登录进程才结束。
    print("[login] 浏览器保持在线——智能识别/生图将直接复用这个窗口；"
          "关闭浏览器窗口即可结束本次登录。", flush=True)
    # 保活循环必须抗瞬时异常：识别引擎会通过 CDP 并行操作同一个
    # 窗口（导航/取回复），本进程持有的 page 对象可能抛一次瞬时
    # 错误——绝不能因此退出进程把浏览器带走（之前"粘贴内容后浏览
    # 器就关了"就是这个机制）。只有 CDP 端口确认死亡才退出。
    try:
        keep_port = int((pf / "driver-port.txt").read_text().strip())
    except Exception:
        keep_port = None
    err_streak = 0
    while True:
        try:
            if not ctx.pages:
                time.sleep(1.5)
                if not ctx.pages:   # 连续两次空 → 窗口真关了
                    break
            try:
                page.wait_for_timeout(3000)
            except Exception:
                # page 可能被并行识别会话导航/替换：换最新页面继续
                if ctx.pages:
                    page = ctx.pages[-1]
            err_streak = 0
        except Exception:
            err_streak += 1
            time.sleep(1.5)
            if err_streak >= 3 and keep_port:
                try:
                    import socket as _sk
                    with _sk.socket() as _s:
                        alive = _s.connect_ex(("127.0.0.1", keep_port)) == 0
                except Exception:
                    alive = False
                if not alive:
                    break   # 浏览器已死，保活结束
    try:
        pw.stop()
    except Exception:
        pass


# ---------------- 命令：capture ----------------

INTERESTING = re.compile(r"/samantha/|/alice/|/creativity/|/talk/|/im/|/chat/")
KEEP_HEADERS = re.compile(
    r"^(content-type|cookie|x-|agw-|msToken|user-agent|referer|origin|authorization|accept|accept-language)",
    re.I,
)


def attach_capture(ctx, writer):
    def on_request(req):
        try:
            path = urllib.parse.urlparse(req.url).path
            if req.method != "POST" and not INTERESTING.search(path):
                return
            if "doubao.com" not in urllib.parse.urlparse(req.url).netloc:
                return
            entry = {
                "at": round(time.time(), 3), "kind": "request",
                "method": req.method, "url": req.url,
                "headers": {k: v[:600] for k, v in req.headers.items() if KEEP_HEADERS.match(k)},
            }
            if req.method == "POST":
                pd = req.post_data
                if pd:
                    entry["post_data"] = pd[:300000]
            writer.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def on_response(resp):
        try:
            req, path = resp.request, urllib.parse.urlparse(resp.url).path
            if "doubao.com" not in urllib.parse.urlparse(resp.url).netloc:
                return
            if not (req.method == "POST" or INTERESTING.search(path)):
                return
            ctype = resp.headers.get("content-type", "")
            entry = {"at": round(time.time(), 3), "kind": "response",
                     "status": resp.status, "url": resp.url}
            if "json" in ctype and "event-stream" not in ctype:
                try:
                    entry["body"] = resp.text()[:200000]
                except Exception:
                    pass
            writer.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def on_ws(ws):
        def frame(direction):
            def handler(payload):
                try:
                    data = payload.decode("utf-8", "ignore") if isinstance(payload, bytes) else str(payload)
                    if not re.search(r"canvas|gen_task|exec|generate|image", data, re.I):
                        return
                    writer.write(json.dumps({"at": round(time.time(), 3), "kind": "ws-" + direction,
                                             "url": ws.url, "data": data[:20000]}, ensure_ascii=False) + "\n")
                except Exception:
                    pass
            return handler
        ws.on("framesent", frame("sent"))
        ws.on("framereceived", frame("received"))

    ctx.on("page", lambda page: (page.on("request", on_request),
                                 page.on("response", on_response),
                                 page.on("websocket", on_ws)))
    for page in ctx.pages:
        page.on("request", on_request)
        page.on("response", on_response)
        page.on("websocket", on_ws)


def cmd_capture(args):
    stop_file = CAPTURES / "STOP"
    if stop_file.exists():
        stop_file.unlink()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = CAPTURES / ("capture-%s.jsonl" % stamp)
    pw, ctx, channel = launch_browser(headless=args.headless,
                                      profile=account_dir(getattr(args, "account", None) or ""))
    print("[capture] 内核=%s 抓包文件=%s" % (channel or "bundled", out.name), flush=True)
    if not logged_in(ctx):
        print("[capture] 未登录，请先执行 login", flush=True)
        ctx.close(); pw.stop(); sys.exit(2)
    with open(out, "a", encoding="utf-8") as writer:
        attach_capture(ctx, writer)
        page = ensure_page(ctx)
        try:
            goto_chat(page, log=print)
        except Exception as exc:
            print("[capture] 打开聊天页：%s" % exc, flush=True)
        print("[capture] 已开始抓包。请在浏览器里手动生成一张 Seedream 5.5 图片", flush=True)
        print("[capture] （选模型 5.5、画幅；分辨率若界面有选项请选 2K）。", flush=True)
        if args.duration:
            print("[capture] %d 秒后自动结束，或创建 captures\\STOP 提前结束" % args.duration, flush=True)
            deadline = time.time() + args.duration
            while time.time() < deadline:
                page.wait_for_timeout(2000)
                if stop_file.exists():
                    break
        else:
            input("[capture] 完成后按回车结束抓包...")
    print("[capture] 结束，文件：%s" % out, flush=True)
    ctx.close(); pw.stop()


# ---------------- 命令：generate / enhance（页面内 fetch 直连，自动继承 a_bogus 签名） ----------------

SIZES = {"16:9": [2560, 1440], "9:16": [1440, 2560], "1:1": [2048, 2048],
         "4:3": [2048, 1536], "3:4": [1536, 2048], "3:2": [2496, 1664], "2:3": [1664, 2496]}


def image_size(data: bytes):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        import struct
        return struct.unpack(">II", data[16:24])
    if data[:3] == b"\xff\xd8\xff":
        i = 2
        while i < len(data):
            if data[i] != 0xFF:
                break
            marker, size = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = int.from_bytes(data[i + 5:i + 7], "big"), int.from_bytes(data[i + 7:i + 9], "big")
                return w, h
            i += 2 + size
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if data[12:16] == b"VP8X":
            w = int.from_bytes(data[24:27], "little") + 1
            h = int.from_bytes(data[27:30], "little") + 1
            return w, h
        if data[12:16] == b"VP8 ":
            w = int.from_bytes(data[26:29], "little") & 0x3FFF
            h = int.from_bytes(data[29:32], "little") & 0x3FFF
            return w, h
    return None


# ---- 页面内 JS 公共段：参数采集 + 带签 fetch ----
_JS_COMMON = """
  // 从页面自身请求中采集豆包接口通用参数
  const allowed = ['aid','real_aid','device_id','device_platform','doubao_device_platform',
    'doubao_pc_version','language','pc_version','pkg_type','region','sys_region','samantha_web',
    'tea_uuid','tz_name','use-olympus-account','version_code','web_id','web_platform','os'];
  const params = new URLSearchParams();
  for (const entry of performance.getEntriesByType('resource')) {
    let u; try { u = new URL(entry.name); } catch { continue; }
    if (u.origin !== location.origin || !/^\\/(samantha|alice|chat|im|creativity)\\//.test(u.pathname) || !u.searchParams.has('aid')) continue;
    for (const k of allowed) if (u.searchParams.has(k)) params.set(k, u.searchParams.get(k));
    if (params.get('aid') && params.get('device_id')) break;
  }
  params.set('version_code','20800'); params.set('language','zh');
  params.set('device_platform','web'); params.set('doubao_device_platform','web');
  params.set('pkg_type','release_version'); params.set('samantha_web','1');
  params.set('web_platform','browser'); params.set('use-olympus-account','1');
  if (!params.get('os')) params.set('os','windows');
  params.set('web_tab_id', crypto.randomUUID());
  const QS = params.toString();
  const post = async (path, req) => {
    const r = await fetch(path + '?' + QS, {method:'POST', headers:{'content-type':'application/json'},
      credentials:'include', body: JSON.stringify({req})});
    const text = await r.text();
    if (!text.trim()) throw new Error(path + ' HTTP ' + r.status + ' 空响应');
    const packet = JSON.parse(text);
    if (packet.code !== 0 || !packet.data) throw new Error(path + ' 业务码 ' + packet.code + '：' + String(packet.msg || '').slice(0,150));
    return packet.data;
  };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const rand = n => Array.from(crypto.getRandomValues(new Uint8Array(n)))
    .map(b => b.toString(16).padStart(2,'0')).join('');
  const EXEC = '/creativity/canvas_workspace/tool/exec';
  const pickUrl = v => typeof v === 'string' && v.startsWith('http') ? v : (v && typeof v.url === 'string' ? v.url : null);
"""

# ---- 页面内 JS 任务段：轮询 + 变清晰（协议来自真实抓包） ----
_JS_TASKS = """
  const pollItem = async (cid, ws, itemId, label, timeoutMs) => {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      await sleep(3000);
      const d = await post('/creativity/canvas_workspace/doc/get',
        {conversation_id:cid, canvas_workspace_id:ws, item_ids:[itemId]});
      const item = d.snapshot && d.snapshot.doc && d.snapshot.doc.items && d.snapshot.doc.items[itemId];
      if (!item) continue;
      const asset = item.asset || {};
      const info = asset.gen_task_info;
      if (info && info.code != null && Number(info.code) !== 0)
        throw new Error(label + '失败 code=' + info.code + '：' + String(info.message || '').slice(0,180));
      if (asset.status === 2) {
        const ii = asset.image_info || {};
        return {ok:true, item_id:itemId,
                url: pickUrl(ii.image_ori_raw) || pickUrl(ii.image_ori) || pickUrl(ii.image_thumb),
                width: ii.image_thumb && ii.image_thumb.width,
                height: ii.image_thumb && ii.image_thumb.height};
      }
      if (asset.status === 3) throw new Error(label + '失败（status=3）');
    }
    throw new Error(label + '等待超时');
  };

  // 变清晰：为源图片节点创建派生节点（type:1，source_item_ids 指向源图），
  // 再提交 canvas_type:5 后处理（request_id 为裸 UUID，无 canvas_context）
  const doEnhanceOnce = async (cid, ws, srcId) => {
    const g = await post('/creativity/canvas_workspace/doc/get',
      {conversation_id:cid, canvas_workspace_id:ws, item_ids:[srcId], need_idgen_session:true});
    const item = g.snapshot && g.snapshot.doc && g.snapshot.doc.items && g.snapshot.doc.items[srcId];
    if (!item) throw new Error('未找到源图片节点 ' + srcId);
    const asset = item.asset || {};
    const ii = asset.image_info || {};
    const uri = ii.image_uri;
    if (!uri) throw new Error('源节点缺少 image_uri（asset.status=' + asset.status + '）');
    const meta = asset.meta || {};
    const w = meta.natural_width || (ii.image_thumb && ii.image_thumb.width) || (item.transform && item.transform.width);
    const h = meta.natural_height || (ii.image_thumb && ii.image_thumb.height) || (item.transform && item.transform.height);
    const previewUrl = pickUrl(ii.image_thumb) || pickUrl(ii.image_preview) || '';
    const eid = rand(8) + '-' + g.idgen_session + '-0202';
    const tf = item.transform || {x:0, y:0, width:w, height:h};
    const tfNew = {x:(tf.x||0) + (tf.width||w) + 40, y:(tf.y||0), width:w, height:h, rotation:0,
                   z_index:(tf.z_index||0) + 1};
    const node = {id:eid, type:1, title:'图片_变清晰', frame_id:'',
      transform:Object.assign({flip_horizontal:false, flip_vertical:false}, tfNew),
      status:0, version:1, created_by:2, source_item_ids:[srcId], ext:{},
      asset:{asset_key:eid, asset_short_url:'', type:1, meta:{natural_width:w, natural_height:h},
             ext:{}, status:1,
             image_info:{key:eid, image_uri:uri, image_preview:{url:previewUrl, url_formats:{}}}}};
    const add = await post('/creativity/canvas_workspace/doc/actions',
      {canvas_workspace_id:ws, workspace_version:String(g.snapshot.version),
       actions:[{type:101, base_version:'0', target_item:node}]});
    if (add.is_success !== true) throw new Error('变清晰节点创建未确认');
    await post(EXEC, {canvas_workspace_id:ws,
      biding_item:{id:eid, type:1, title:'图片_变清晰', status:0, created_by:2, frame_id:'',
        transform:tfNew, source_item_ids:[srcId], source_item_version:String(item.version || 1)},
      execute_request:{request_id:crypto.randomUUID(),
        operation:{canvas_type:5, generate_type:1, origin_image:{uri:uri, width:w, height:h}}},
      callback_args: crypto.randomUUID(), workspace_version:String(add.workspace_version || g.snapshot.version)});
    return await pollItem(cid, ws, eid, '变清晰', 300000);
  };
  // 失败自动重试一次（服务端偶发 code=3「生成失败，请重试」）；等待超时不重试，避免翻倍耗时
  const doEnhance = async (cid, ws, srcId) => {
    let lastErr = null;
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        return await doEnhanceOnce(cid, ws, srcId);
      } catch (e) {
        lastErr = e;
        const msg = String(e && e.message || e);
        if (msg.includes('等待超时') || attempt === 2) throw e;
        console.log('[enhance] 第 ' + attempt + ' 次失败（' + msg.slice(0,80) + '），2 秒后重试');
        await sleep(2000);
      }
    }
    throw lastErr;
  };
"""

# ---- 页面内 JS 探针段：验证 fetch 自动加签（不消耗额度） ----
_JS_PROBE = """
  // 探针：无效节点调 exec，验证页面 fetch 是否被自动加签（不消耗额度）
  const probeBody = {req:{canvas_workspace_id:'cws_00000000000000000',
    biding_item:{id:'aaaaaaaaaaaa-bbbbbbbbbb-0202', type:101, title:'图片',
      transform:{x:0,y:0,width:2560,height:1440,rotation:0,z_index:0,flip_horizontal:false,flip_vertical:false},
      status:1, version:1, created_by:2, ext:{},
      asset:{asset_key:'',asset_short_url:'',type:1,ext:{},status:0,image_info:{key:'',image_uri:''}}},
    execute_request:{request_id:'canvas-image:aaaaaaaaaaaa-bbbbbbbbbb-0202:11111111-1111-1111-1111-111111111111',
      operation:{canvas_type:10,generate_type:1,use_model:CFG.model,prompt:'probe',attachments:[],image_param:{ratio:'16:9'}},
      canvas_context:{conversation_id:'0', trigger_scene:'infinite_canvas_image_generator'}},
    callback_args:'22222222-2222-2222-2222-222222222222', workspace_version:'1'}};
  let probeR, probeText = '';
  try {
    probeR = await fetch(EXEC, {method:'POST', headers:{'content-type':'application/json'},
      credentials:'include', body: JSON.stringify(probeBody)});
    probeText = await probeR.text();
  } catch (e) { return {ok:false, stage:'probe', error:'exec 请求异常：' + String(e).slice(0,150)}; }
  if (!probeText.trim()) {
    const hooks = Object.keys(window).filter(k => /bogus|acrawler|mssdk|sign|slardar/i.test(k));
    return {ok:false, stage:'probe', error:'exec 空响应：页面 fetch 未被自动加签（HTTP ' + probeR.status + '）',
            window_hooks: hooks.slice(0, 12)};
  }
  let probePacket = null; try { probePacket = JSON.parse(probeText); } catch {}
  if (probePacket === null || probePacket.code === undefined)
    return {ok:false, stage:'probe', error:'exec 探针响应异常：' + probeText.slice(0,150)};
  // 签名通过（业务码非零是预期的：节点不存在）
"""

# ---- 页面内 JS 画布创建与生成提交段 ----
_JS_SUBMIT = """
  // 1) 创建画布工作区
  const created = await post('/creativity/canvas_workspace/doc/create',
    {conversation_id:'0', title:'画布生图 ' + new Date().toLocaleString('zh-CN'),
     initial_assets:[], create_new_conversation:true,
     conversation_init_ext: JSON.stringify({agent_task_param: JSON.stringify({runtime_type:1}),
       mode_id:'3', model_item_key:'9', reasoning_effort:'8'})});
  const cid = created.conversation_id, ws = created.snapshot.canvas_workspace_id;

  // 2) 取 idgen_session 与版本
  const g = await post('/creativity/canvas_workspace/doc/get',
    {conversation_id:cid, canvas_workspace_id:ws, need_idgen_session:true});
  const idgen = g.idgen_session;
  let version = String(g.snapshot.version);
  const itemId = rand(6) + '-' + idgen + '-0202';

  // 3) 创建图片节点
  const SIZES = __SIZES__;
  const [w, h] = SIZES[CFG.ratio] || SIZES['1:1'];
  const node = {id:itemId, type:101, title:'图片', frame_id:'',
    transform:{x:-w/2, y:-h/2, width:w, height:h, rotation:0, z_index:0,
               flip_horizontal:false, flip_vertical:false},
    status:1, version:1, created_by:2, ext:{},
    asset:{asset_key:'', asset_short_url:'', type:1, ext:{}, status:0,
           image_info:{key:'', image_uri:''}}};
  const add = await post('/creativity/canvas_workspace/doc/actions',
    {canvas_workspace_id:ws, workspace_version:version,
     actions:[{type:101, base_version:'0', target_item:node}]});
  if (add.is_success !== true) throw new Error('节点创建未确认');
  version = String(add.workspace_version || version);

  // 4) 节点比例定形
  const shaped = Object.assign({}, node, {version:2,
    transform:Object.assign({}, node.transform, {width:w, height:h})});
  const upd = await post('/creativity/canvas_workspace/doc/actions',
    {canvas_workspace_id:ws, workspace_version:version,
     actions:[{type:103, base_version:'1', target_item:shaped}]});
  if (upd.is_success !== true) throw new Error('节点比例更新未确认');
  version = String(upd.workspace_version || version);

  // 5) 提交生成（resolution 服务端当前忽略，仅透传）
  const op = {canvas_type:10, generate_type:1, use_model:CFG.model, prompt:CFG.prompt,
              attachments:[], image_param:Object.assign({ratio:CFG.ratio},
                CFG.resolution ? {resolution:CFG.resolution} : {})};
  if (CFG.model === 'Seedream 5.5')
    op.extras = {transparent_mode: CFG.transparent ? 'enable' : 'disable'};
  const requestId = 'canvas-image:' + itemId + ':' + crypto.randomUUID();
  await post(EXEC, {canvas_workspace_id:ws, biding_item:shaped,
    execute_request:{request_id:requestId, operation:op,
      canvas_context:{conversation_id:cid, trigger_scene:'infinite_canvas_image_generator'}},
    callback_args: crypto.randomUUID(), workspace_version:version});
"""


def build_generate_js(prompt, ratio, resolution, model, transparent, enhance):
    cfg = {"prompt": prompt, "ratio": ratio, "resolution": resolution,
           "model": model, "transparent": transparent}
    js = ("async () => {\n  const CFG = __CFG__;\n"
          + _JS_COMMON + _JS_TASKS + _JS_PROBE + _JS_SUBMIT
          + "\n  // 6) 轮询生成结果\n  const gen = await pollItem(cid, ws, itemId, '生成', 300000);\n")
    if enhance:
        js += """
  // 7) 画布「变清晰」
  let enh;
  try { enh = await doEnhance(cid, ws, gen.item_id); }
  catch (e) { enh = {ok:false, error:String(e && e.message || e).slice(0,200)}; }
  return {ok:true, gen:Object.assign({conversation_id:cid, workspace_id:ws}, gen), enhance:enh};
"""
    else:
        js += "  return {ok:true, gen:Object.assign({conversation_id:cid, workspace_id:ws}, gen)};\n"
    js += "}"
    return js.replace("__CFG__", json.dumps(cfg, ensure_ascii=False)).replace("__SIZES__", json.dumps(SIZES))


def build_enhance_js(conversation, workspace, item):
    cfg = {"conversation": conversation, "workspace": workspace, "item": item}
    js = ("async () => {\n  const CFG = __CFG__;\n"
          + _JS_COMMON + _JS_TASKS
          + "\n  try { return await doEnhance(CFG.conversation, CFG.workspace, CFG.item); }\n"
            "  catch (e) { return {ok:false, error:String(e && e.message || e).slice(0,220)}; }\n}")
    return js.replace("__CFG__", json.dumps(cfg, ensure_ascii=False))


def build_refetch_js(conversation, workspace):
    """读取画布工作区里全部已完成图片节点（按时间倒序）。

    用途：生成流程卡在「生成中」但图片实际已在云端画布完成时，
    不重新提交（不消耗额度）直接把图抓回来下载。
    画布里暂时没有已完成图片时每 3 秒重查一次，最多等 60 秒。
    """
    cfg = {"conversation": conversation, "workspace": workspace}
    js = ("async () => {\n  const CFG = __CFG__;\n"
          + _JS_COMMON
          + """
  const cid = CFG.conversation, ws = CFG.workspace;
  let imgs = [];
  for (let round = 0; round < 20; round++) {
    const d = await post('/creativity/canvas_workspace/doc/get',
      {conversation_id: cid, canvas_workspace_id: ws});
    const doc = (d.snapshot && d.snapshot.doc) || {};
    let items = doc.items || {};
    const arr = Array.isArray(items) ? items : Object.values(items);
    imgs = [];
    for (const it of arr) {
      const a = (it && it.asset) || {};
      if (a.status !== 2) continue;          // 只取已完成节点
      const ii = a.image_info || {};
      const url = pickUrl(ii.image_ori_raw) || pickUrl(ii.image_ori)
        || pickUrl(ii.image_preview) || pickUrl(ii.image_thumb);
      if (!url) continue;
      imgs.push({item_id: it.id || '', url,
                 order: Number(it.created_at) || Number(a.created_at)
                        || Number(it.version) || 0});
    }
    if (imgs.length) break;
    await sleep(3000);   // 图片可能仍在服务端生成，稍等再查
  }
  imgs.sort((x, y) => y.order - x.order);   // 最新在前
  return {ok: true, count: imgs.length, images: imgs.slice(0, 8)};
}""")
    return js.replace("__CFG__", json.dumps(cfg, ensure_ascii=False))


_NAME_MAX = 60   # Windows 文件名上限 255 字符，留足序号/路径余量，截断保可读


def _safe_stem(name: str) -> str:
    """文件名清洗：替换 Windows 非法字符并截断，避免 [Errno 22] 路径过长/非法。"""
    if not name:
        return ""
    s = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", str(name)).strip().strip(".")
    if len(s) > _NAME_MAX:
        s = s[:_NAME_MAX].rstrip(". ")
    return s


def download_image(url: str, out_dir: Path, stem: str):
    import urllib.request
    stem = _safe_stem(stem) or ("gen-%s" % time.strftime("%Y%m%d-%H%M%S"))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    data = urllib.request.urlopen(req, timeout=180).read()
    ext = ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else (".webp" if data[:4] == b"RIFF" else ".jpg")
    out = out_dir / (stem + ext)
    n = 2
    while out.exists():                     # 同名自动改为 张三-2 / 张三-3 …
        out = out_dir / ("%s-%d%s" % (stem, n, ext))
        n += 1
    out.write_bytes(data)
    return out, image_size(data)


def save_result(payload: dict, out_dir: Path, base: str = None):
    """下载结果图。变清晰成功时只保存清晰版（命名为 base，如角色名）；
    变清晰失败/未开启时回退保存原图。base 为文件名（默认 gen-时间戳）。
    首选名下载失败时自动改用时间戳短名重试一次，保住已生成的图。"""
    files = []
    base = base or ("gen-%s" % time.strftime("%Y%m%d-%H%M%S"))
    enh = payload.get("enhance") or {}
    gen = payload.get("gen") or {}

    def _grab(item, label):
        try:
            f, size = download_image(item["url"], out_dir, base)
        except Exception as exc:
            print("[result] %s下载失败：%s" % (label, exc), flush=True)
            try:    # 兜底：换时间戳短名重试，避免白白丢掉已生成图片
                fb = "gen-%s" % time.strftime("%Y%m%d-%H%M%S")
                f, size = download_image(item["url"], out_dir, fb)
                print("[result] %s已改用短名保存：%s" % (label, f.name), flush=True)
            except Exception as exc2:
                print("[result] %s兜底下载也失败：%s" % (label, exc2), flush=True)
                return
        item["file"] = str(f)
        item["pixels"] = list(size) if size else None
        files.append(str(f))
        print("[result] %s：%s（%s）" % (label, f, "×".join(map(str, size)) if size else "未知格式"), flush=True)

    if enh.get("url"):
        # 只下载清晰版本（不重复保存原图）
        _grab(enh, "清晰版")
    elif gen.get("url"):
        # 无清晰图（未开启变清晰或失败回退）→ 保存原图
        _grab(gen, "生成图")
    return files


def cmd_generate(args):
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    account = getattr(args, "account", None) or "默认"
    pf = account_dir(args.account)
    # 单账号常驻浏览器：识别浏览器在线时直接 CDP 复用同一个浏览器
    # （同一个登录态、零目录锁冲突）；不在线才新开
    pw, ctx, reused = acquire_browser(headless=args.headless, profile=pf)
    try:
        if not logged_in(ctx):
            print("[generate] 账号「%s」未登录，请先执行 login --account %s" % (account, account), flush=True)
            print("ERROR_KIND: not_logged_in", flush=True)
            sys.exit(2)
        page = ensure_page(ctx)
        goto_chat(page, log=print)
        page.wait_for_timeout(3000)
        print("[generate] 账号=%s 模型=%s 比例=%s 变清晰=%s 透明=%s" %
              (account, args.model, args.ratio, "是" if args.enhance else "否",
               "是" if args.transparent else "否"), flush=True)
        print("[generate] 正在提交（含探针验证签名）...", flush=True)
        try:
            result = page.evaluate(build_generate_js(
                args.prompt, args.ratio, args.resolution, args.model, args.transparent, args.enhance))
        except Exception as exc:
            err = _err_line(exc)
            print("[generate] 失败：%s" % err, flush=True)
            kind = "quota" if is_quota_error(err) else "other"
            print("ERROR_KIND: %s" % kind, flush=True)
            print("RESULT_JSON: " + json.dumps({"ok": False, "error": err, "error_kind": kind,
                                                "account": account}, ensure_ascii=False), flush=True)
            sys.exit(3)
        if not result or not result.get("ok"):
            err = json.dumps(result, ensure_ascii=False)
            print("[generate] 失败：%s" % err, flush=True)
            kind = "quota" if is_quota_error(result) else "other"
            print("ERROR_KIND: %s" % kind, flush=True)
            print("RESULT_JSON: " + json.dumps({"ok": False, "error": err, "error_kind": kind,
                                                "account": account}, ensure_ascii=False), flush=True)
            sys.exit(3)
        touch_account(args.account) if args.account else None
        gen = result.get("gen") or {}
        print("[generate] 已受理：会话=%s 画布=%s" % (gen.get("conversation_id"), gen.get("workspace_id")), flush=True)
        if args.name:
            args.name = _safe_stem(args.name) or None
        files = save_result(result, out_dir, args.name or args.stem)
        if args.name:
            print("[result] 命名：%s" % args.name, flush=True)
        enh = result.get("enhance") or {}
        if args.enhance and not enh.get("ok"):
            print("[generate] 变清晰未成功：%s" % enh.get("error"), flush=True)
        summary = {"ok": bool(files) and (not args.enhance or bool(enh.get("ok"))),
                   "files": files, "gen": gen, "enhance": enh, "account": account}
        print("RESULT_JSON: " + json.dumps(summary, ensure_ascii=False), flush=True)
        if not files:
            sys.exit(4)
        if args.enhance and not enh.get("ok"):
            sys.exit(5)
    finally:
        # 复用在线浏览器时绝不能 close 整个 context（会把常驻浏览器关掉）
        if not reused:
            ctx.close()
        pw.stop()


def cmd_refetch(args):
    """从画布重新获取已生成的图片（生成卡死后救回，不消耗额度）。"""
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    account = getattr(args, "account", None) or "默认"
    pf = account_dir(args.account)
    pw, ctx, reused = acquire_browser(headless=False, profile=pf)
    try:
        if not logged_in(ctx):
            print("[refetch] 账号「%s」未登录，请先登录" % account, flush=True)
            print("ERROR_KIND: not_logged_in", flush=True)
            sys.exit(2)
        page = ensure_page(ctx)
        goto_chat(page, log=print)
        page.wait_for_timeout(2500)
        print("[refetch] 会话=%s 画布=%s 正在读取画布节点（无图时最多等 60 秒）…" %
              (args.conversation, args.workspace), flush=True)
        try:
            result = page.evaluate(build_refetch_js(args.conversation, args.workspace))
        except Exception as exc:
            err = _err_line(exc)
            print("[refetch] 失败：%s" % err, flush=True)
            print("ERROR_KIND: other", flush=True)
            print("RESULT_JSON: " + json.dumps({"ok": False, "error": err,
                                                "account": account}, ensure_ascii=False), flush=True)
            sys.exit(3)
        if not result or not result.get("ok"):
            err = json.dumps(result, ensure_ascii=False)
            print("[refetch] 失败：%s" % err, flush=True)
            print("ERROR_KIND: other", flush=True)
            print("RESULT_JSON: " + json.dumps({"ok": False, "error": err,
                                                "account": account}, ensure_ascii=False), flush=True)
            sys.exit(3)
        imgs = result.get("images") or []
        if not imgs:
            print("[refetch] 画布里没有已完成的图片节点（任务可能未提交成功）", flush=True)
            print("RESULT_JSON: " + json.dumps(
                {"ok": False, "error": "画布里没有已完成的图片",
                 "account": account}, ensure_ascii=False), flush=True)
            sys.exit(4)
        n = max(1, int(args.count or 1))
        print("[refetch] 画布共 %d 张已完成图片，下载最新 %d 张" %
              (len(imgs), min(len(imgs), n)), flush=True)
        base = (_safe_stem(args.name or args.stem)
                or ("refetch-%s" % time.strftime("%Y%m%d-%H%M%S")))
        files = []
        for img in imgs[:n]:
            try:
                f, size = download_image(img["url"], out_dir, base)
            except Exception as exc:
                print("[result] 图片下载失败：%s" % exc, flush=True)
                continue
            files.append(str(f))
            print("[result] 重新获取：%s（%s）" % (
                f, "×".join(map(str, size)) if size else "未知格式"), flush=True)
        summary = {"ok": bool(files), "files": files, "account": account,
                   "refetch": True}
        print("RESULT_JSON: " + json.dumps(summary, ensure_ascii=False), flush=True)
        if not files:
            sys.exit(4)
    finally:
        if not reused:
            ctx.close()
        pw.stop()


def agnes_endpoint_url(base: str) -> str:
    """拼出生图端点：base 已带 /images/generations 就不重复追加。

    OpenAI 兼容平台的「API 地址」用户常填成 https://host/v1 或完整的
    https://host/v1/images/generations 两种；后者若再拼一次会得到
    /images/generations/images/generations → HTTP 404（用户实测）。
    """
    b = (base or "").strip().rstrip("/")
    endpoint = "/images/generations"
    return b if b.endswith(endpoint) else (b + endpoint)


def cmd_agnes(args):
    """Agnes AI API 生图（文生图，不依赖豆包/浏览器/登录态）。

    Key 等配置从环境变量读取（GUI 传入，不落命令行）：
      AGNES_API_KEY / AGNES_BASE_URL / AGNES_MODEL / AGNES_SIZE
    输出协议与 generate 相同：RESULT_JSON + ERROR_KIND，供 GUI 解析。
    """
    import urllib.request
    import urllib.error

    api_key = os.environ.get("AGNES_API_KEY", "").strip()
    if not api_key:
        print("[agnes] 失败：未配置 Agnes API Key（点「⚙ 模型设置」填写）", flush=True)
        print("ERROR_KIND: no_key", flush=True)
        print("RESULT_JSON: " + json.dumps(
            {"ok": False, "error": "未配置 Agnes API Key"}, ensure_ascii=False), flush=True)
        sys.exit(3)
    base = (os.environ.get("AGNES_BASE_URL", "").strip()
            or "https://apihub.agnes-ai.com/v1").rstrip("/")
    model = os.environ.get("AGNES_MODEL", "").strip() or "agnes-image-2.1-flash"
    size = os.environ.get("AGNES_SIZE", "").strip() or "2K"
    ratio = args.ratio
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[agnes] 引擎=Agnes AI | 模型=%s | 档位=%s | 画幅=%s" % (model, size, ratio),
          flush=True)
    print("[agnes] 正在提交…", flush=True)
    payload = {"model": model, "prompt": args.prompt,
               "extra_body": {"response_format": "url"}}
    # TT Image 2.6：size 只接受像素写法，1K/2K/4K 属清晰度档位，
    # 必须改用 resolution + aspect_ratio（平台实测 400 报错已明确提示）。
    if "tt-image" in model.lower() or "lk888" in base.lower():
        # resolution 档位只有 auto/1K/2K/4K；3K 就近取 4K
        payload["resolution"] = {"3K": "4K"}.get(size, size if size in ("1K", "2K", "4K") else "auto")
        if ratio:
            payload["aspect_ratio"] = ratio
    else:
        payload["size"] = size
        if ratio:
            payload["ratio"] = ratio
    # 地址已带完整端点就不再追加（用户实测拼两次 → HTTP 404）。
    api_url = agnes_endpoint_url(base)
    print("[agnes] 请求地址：%s" % api_url, flush=True)
    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + api_key,
                 "Content-Type": "application/json"},
        method="POST")
    data0 = None
    try:
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=360) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))
                items = resp_data.get("data") or []
                if not items:
                    raise RuntimeError("响应无 data 字段")
                data0 = items[0]
                break
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                msg = _err_line(body or ("HTTP %d" % e.code))
                if e.code == 429 and attempt < 2:
                    wait = 30 * (attempt + 1)
                    print("[agnes] 限流（429），%ds 后重试…" % wait, flush=True)
                    time.sleep(wait)
                    continue
                raise RuntimeError("HTTP %d：%s" % (e.code, msg))
            except Exception as exc:
                if attempt < 2:
                    print("[agnes] 请求异常：%s，30s 后重试…" % exc, flush=True)
                    time.sleep(30)
                    continue
                raise
        if data0 is None:
            raise RuntimeError("重试耗尽，仍未拿到结果")
    except Exception as exc:
        err = _err_line(exc)
        kind = ("auth" if re.search(r"401|403|api key|密钥|key", err, re.I)
                else ("quota" if is_quota_error(err) else "other"))
        print("[agnes] 失败：%s" % err, flush=True)
        print("ERROR_KIND: %s" % kind, flush=True)
        print("RESULT_JSON: " + json.dumps(
            {"ok": False, "error": err, "error_kind": kind}, ensure_ascii=False),
            flush=True)
        sys.exit(3)

    url = data0.get("url") or ""
    b64 = data0.get("b64_json") or ""
    print("[agnes] 已受理：模型=%s 出图完成（耗时约 10-30s）" % model, flush=True)
    print("[agnes] 图片已生成，开始下载…", flush=True)
    print("[result] 下载中", flush=True)
    files = []
    stem = args.name or args.stem or time.strftime("agnes-%Y%m%d-%H%M%S")
    try:
        if url:
            f, sz = download_image(url, out_dir, stem)
        elif b64:
            import base64 as _b64
            out = out_dir / (str(stem) + ".png")
            n = 2
            while out.exists():
                out = out_dir / ("%s-%d.png" % (stem, n))
                n += 1
            out.write_bytes(_b64.b64decode(b64))
            f, sz = out, None
        else:
            raise RuntimeError("响应里既没有 url 也没有 b64_json")
        files.append(str(f))
        print("[result] 生成：%s（%s）" % (
            f, "×".join(map(str, sz)) if sz else "未知格式"), flush=True)
    except Exception as exc:
        print("[agnes] 下载失败：%s" % _err_line(exc), flush=True)
    print("RESULT_JSON: " + json.dumps(
        {"ok": bool(files), "files": files, "engine": "agnes"},
        ensure_ascii=False), flush=True)
    if not files:
        sys.exit(4)


def acquire_browser(headless=False, profile=None):
    """优先复用已运行的浏览器（capture/驱动模式），否则新开持久化实例。

    返回 (pw, ctx, reused)；reused=True 时不关闭 ctx，仅断开 CDP 连接。
    接入在线浏览器最多重试 4 次——绝不能在登录保活窗口还活着时
    轻易回落到 launch_browser（那会走"清残留进程"把登录窗口杀掉）。
    """
    pf = Path(profile) if profile else PROFILE
    port_file = pf / "driver-port.txt"
    port = None
    if port_file.exists():
        try:
            port = int(port_file.read_text().strip())
        except Exception:
            port = None
    if port:
        from playwright.sync_api import sync_playwright
        for _ in range(4):
            pw = None
            try:
                import socket
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    pass
                pw = sync_playwright().start()
                browser = pw.chromium.connect_over_cdp(
                    "http://127.0.0.1:%d" % port)
                ctx = browser.contexts[0]
                return pw, ctx, True
            except Exception:
                try:
                    if pw is not None:
                        pw.stop()
                except Exception:
                    pass
                time.sleep(1.5)
    pw, ctx, _channel = launch_browser(headless=headless, profile=pf)
    return pw, ctx, False


def cmd_enhance(args):
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    pw, ctx, reused = acquire_browser(headless=args.headless,
                                      profile=account_dir(args.account))
    try:
        if not logged_in(ctx):
            print("[enhance] 未登录，请先执行 login", flush=True)
            sys.exit(2)
        page = ensure_page(ctx)
        goto_chat(page, log=print)
        page.wait_for_timeout(3000)
        print("[enhance] 会话=%s 画布=%s 源节点=%s" % (args.conversation, args.workspace, args.item), flush=True)
        result = page.evaluate(build_enhance_js(args.conversation, args.workspace, args.item))
        if not result or not result.get("ok"):
            print("[enhance] 失败：%s" % json.dumps(result, ensure_ascii=False), flush=True)
            sys.exit(3)
        files = save_result({"gen": {}, "enhance": result}, out_dir)
        print("RESULT_JSON: " + json.dumps({"ok": bool(files), "files": files, "enhance": result},
                                           ensure_ascii=False), flush=True)
        if not files:
            sys.exit(4)
    finally:
        if not reused:
            ctx.close()
        pw.stop()


# ---------------- 命令：cookieinfo ----------------

def cmd_cookieinfo(args):
    pw, ctx, channel = launch_browser(headless=True, profile=account_dir(args.account))
    names = sorted({c["name"] for c in ctx.cookies("https://www.doubao.com")})
    cookie_ok = logged_in(ctx)
    # Cookie 存在≠会话有效：打开页面做 DOM 级登录校验（轮询等 SPA 渲染）
    page_ok = False
    if cookie_ok:
        try:
            page = ensure_page(ctx)
            goto_chat(page, log=print)
            deadline = time.time() + 8
            st = page_login_state(page)
            while st["logged_in"] and time.time() < deadline:
                page.wait_for_timeout(800)
                st = page_login_state(page)
            page_ok = st["logged_in"]
        except Exception:
            page_ok = False
    print("[profile] 账号=%s 内核=%s Cookie存在=%s 页面登录=%s" % (
        args.account or "默认", channel or "bundled", cookie_ok, page_ok), flush=True)
    print("[profile] Cookie：%s" % ", ".join(names[:20]), flush=True)
    if cookie_ok and not page_ok:
        print("[profile] ⚠ Cookie 已被服务端作废，请用「重新登录」扫码恢复", flush=True)
    ctx.close(); pw.stop()
    sys.exit(0 if page_ok else 2)


# ---------------- 命令：aiextract（复用豆包登录态的智能体精准识别） ----------------

# 聊天页输入框候选选择器（2026-12-03 对豆包线上 DOM 实测校准）：
# 真实输入框 = [data-testid='chat_input'] 内的 div.tiptap.ProseMirror
_INPUT_SELECTORS = [
    "[data-testid='chat_input'] div[contenteditable='true']",
    "div.tiptap.ProseMirror",
    "div[contenteditable='true'][data-testid*='input']",
    "div[contenteditable='true']",
    "textarea[placeholder*='发消息']",
    "textarea[placeholder*='输入']",
    "textarea",
]

# 助手回复消息候选选择器（2026-12-03 对豆包线上 DOM 实测校准）：
#   用户消息 = [data-testid='send_message']
#   助手回复 = [data-testid='receive_message']，正文在其内部
#   [data-testid='message_text_content']；receive_message 同层还混有
#   「猜你想问」建议气泡和「下载豆包电脑版」横幅，必须取内层正文。
_ASSISTANT_SELECTORS = [
    "[data-testid='receive_message'] [data-testid='message_text_content']",
    "[data-testid='receive_message']",
    "[data-testid='message_text_content']",
    "[class*='message_text_content']",
    "[class*='markdown']",
]

# 回复尾部的推广横幅文字，抓到后截掉
_DOWNLOAD_MARK = "下载豆包电脑版"


def _read_chat_text(page) -> str:
    """读取聊天页当前全部可见文本（兜底用；再做精确回复抓取）。"""
    try:
        return page.evaluate("() => (document.body && document.body.innerText) || ''")
    except Exception:
        return ""


def _grab_last_reply(page):
    """抓取最后一条助手回复文本。返回 (text, 文本长度)。

    豆包流式输出会把长回复拆成多个 message_text_content 段落节点，
    只取最后一个节点会抓到尾部片段（JSON 缺右括号、解析必败）——
    所以优先取最后一条 receive_message 内**全部**正文节点拼接。
    """
    js = """
    (sels) => {
      // 1) 最后一条 receive_message：把其中所有正文节点按序拼接
      const recv = document.querySelectorAll("[data-testid='receive_message']");
      if (recv.length) {
        const last = recv[recv.length - 1];
        const parts = Array.from(
          last.querySelectorAll("[data-testid='message_text_content']"))
          .map(n => (n.innerText || n.textContent || '').trim())
          .filter(t => t);
        if (parts.length) return parts.join('\\n');
        const t = (last.innerText || '').trim();
        if (t.length >= 4) return t;
      }
      // 2) 兜底：其余选择器从后往前取有实质内容的节点
      for (const sel of sels) {
        const nodes = Array.from(document.querySelectorAll(sel));
        if (!nodes.length) continue;
        for (let i = nodes.length - 1; i >= 0; i--) {
          const t = (nodes[i].innerText || nodes[i].textContent || '').trim();
          if (t.length >= 4) return t;
        }
      }
      return '';
    }
    """
    try:
        t = page.evaluate(js, _ASSISTANT_SELECTORS)
    except Exception:
        t = ""
    if t:
        i = t.find(_DOWNLOAD_MARK)
        if i >= 0:
            t = t[:i].strip()
    return t


def _click_login_entry(page):
    """点击页面上的「登录」入口，弹出二维码登录层。"""
    js = """
    () => {
      const els = Array.from(document.querySelectorAll(
        'button, a, div[role="button"]'));
      for (const el of els) {
        const s = (el.innerText || '').trim();
        if (s === '登录' || s === '登录/注册') { el.click(); return true; }
      }
      return false;
    }"""
    try:
        return bool(page.evaluate(js))
    except Exception:
        return False


def _borrow_copy_os_crypt(src_pf: Path, dst_pf: Path) -> bool:
    """把源 profile 的 Cookie 加密密钥（Local State os_crypt）并入目标。

    Chromium 的 Cookies 数据库用 profile 各自的 AES 密钥加密，密钥本身
    由本机用户 DPAPI 包裹——同机同用户下，把密钥连同 Cookies 一起搬，
    目标 profile 即可解密使用（同工具同 Chromium 版本）。
    """
    src = src_pf / "Local State"
    dst = dst_pf / "Local State"
    try:
        sdata = json.loads(src.read_text(encoding="utf-8"))
        osc = sdata.get("os_crypt")
        if not osc:
            return False
        data = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else {}
        if "os_crypt" in data:   # 备份目标原密钥，失败可回滚
            (dst.parent / "Local State.bak-oscrypt").write_text(
                json.dumps(data), encoding="utf-8")
        data["os_crypt"] = osc
        dst.write_text(json.dumps(data), encoding="utf-8")
        return True
    except Exception:
        return False


def borrow_login(dst_pf: Path, log=None):
    """目标 profile 未登录时：把本机最近活跃 profile 的豆包登录态借过来。

    背景：登录态散落在多个 profile（共用账号/独立 AI profile/账号池各
    账号），账号选择一变就可能打开"没登录过"的目录 → 每次都要扫码。
    本函数按 Cookies 文件修改时间从新到旧扫描，把最近活跃的会话搬进
    目标 profile；目标浏览器必须已关闭（Cookies 数据库未被占用）。
    借来的会话由页面级登录检测把关——死会话骗不过验证。

    返回来源描述（成功）或 ""（无可借/失败）。
    """
    def _log(s):
        if log:
            log(s)
    cands, seen = [], {dst_pf.resolve()}
    for p in ([PROFILE, PROFILE.parent / "profile-ai"] +
              sorted(ACCOUNTS_DIR.glob("*"))):
        try:
            rp = p.resolve()
        except Exception:
            continue
        if not p.is_dir() or rp in seen:
            continue
        seen.add(rp)
        for rel in ("Default/Network/Cookies", "Default/Cookies"):
            f = p / rel
            if f.exists():
                cands.append((f.stat().st_mtime, p, f))
                break
    cands.sort(reverse=True)   # 最近活跃的会话最可能还活着
    if not cands:
        _log("[AI] 本机没有其他可借用的 profile 登录态")
        return ""
    now = time.time()
    for mtime, src_pf, src_cookies in cands[:2]:
        lbl = src_pf.name or str(src_pf)
        age_h = max(0, int((now - mtime) / 3600))
        _log("[AI] 尝试借用 profile「%s」的登录态（最近活跃约 %d 小时前）…"
             % (lbl, age_h))
        try:
            rel = src_cookies.relative_to(src_pf)
            dst_cookies = dst_pf / rel
            dst_cookies.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_cookies, dst_cookies)
            for ext in ("-journal", "-wal"):
                j = src_cookies.with_name(src_cookies.name + ext)
                dj = dst_cookies.with_name(dst_cookies.name + ext)
                if j.exists():
                    shutil.copy2(j, dj)
                elif dj.exists():
                    dj.unlink()   # 源没有 journal 时目标残留会导致库损坏
            if not _borrow_copy_os_crypt(src_pf, dst_pf):
                _log("[AI] 加密密钥复制失败，跳过该来源")
                continue
            _log("[AI] ✓ 已把「%s」的登录态搬入当前 profile，重新验证…" % lbl)
            return "%s（约 %d 小时前活跃）" % (lbl, age_h)
        except Exception as exc:
            _log("[AI] 借用失败：%s" % str(exc)[:120])
            continue
    return ""


def import_login(ctx, account="", log=None) -> bool:
    """把画布（工作台）登录态导入给定 AI 浏览器上下文并页面级复核。

    仅应在「页面已确认未登录」之后调用：此时本地 Cookie 已是死会话，
    导入不会覆盖任何有效登录态（安全）。导入后轮询验证，只有页面真的
    处于登录态才返回 True——死 Cookie 导入进来也不会误报成功。
    """
    def _log(s):
        if log:
            log(s)
    page = ensure_page(ctx)
    goto_chat(page, log=_log)
    page.wait_for_timeout(2000)
    if page_login_state(page)["logged_in"]:
        return True
    jar, note = load_workbench_cookies()
    if not jar:
        _log("[AI] 画布（工作台）没有可导入的登录态（%s）" % note)
        return False
    _log("[AI] 正在导入画布登录态（%s，%d 条 Cookie）并页面级验证…" % (
        note, len(jar)))
    try:
        ctx.add_cookies(jar)
        page.reload(wait_until="domcontentloaded", timeout=60000)
    except Exception as exc:
        _log("[AI] 导入失败：%s" % str(exc)[:120])
        return False
    deadline = time.time() + 8
    while time.time() < deadline:
        page.wait_for_timeout(1000)
        if page_login_state(page)["logged_in"]:
            return True
    _log("[AI] 导入的画布 Cookie 未通过页面级验证（会话可能已被服务端作废）")
    return False


def wait_login_scan(ctx, seconds=300, log=None):
    """在已打开的浏览器里引导扫码登录：自动点「登录」弹出二维码，轮询等待。

    返回 True=登录成功；False=超时。适用于常驻浏览器场景（登录一次长期复用）。
    """
    def _log(s):
        if log:
            log(s)
    page = ensure_page(ctx)
    goto_chat(page, log=_log)
    page.wait_for_timeout(2500)
    if _click_login_entry(page):
        _log("[AI] 已点开登录入口，请在浏览器窗口里扫码登录豆包账号…")
    deadline = time.time() + seconds
    n = 0
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        n += 1
        st = page_login_state(page)
        if st["logged_in"]:
            _log("[AI] ✓ 扫码登录成功，登录态已保存在该账号的浏览器数据目录（下次自动复用）")
            return True
        # 登录层可能被手动关掉：每 10 秒补点一次登录入口
        if n % 5 == 0 and st["signals"]:
            _click_login_entry(page)
    return False


def force_relogin_scan(ctx, seconds=300, log=None):
    """清掉豆包 Cookie 后引导重新扫码。

    针对「会话半死」场景：页面看着已登录（DOM 检测通过），但服务端
    会话已作废——发送指令静默失败（回车发不出去）。这种状态骗过了
    wait_login_scan 的已登录短路，必须先清 Cookie 让登录墙出现。
    """
    try:
        ctx.clear_cookies()
    except Exception:
        pass
    return wait_login_scan(ctx, seconds=seconds, log=log)


# 豆包人机验证（反自动化风控）弹层特征文本：出现即需要人工点选图片
_CAPTCHA_MARKS = ("请选择所有符合上文描述的图片", "拖拽到这里", "拖拽到下方")


def page_captcha(page) -> bool:
    """检测豆包人机验证弹层是否出现（点选图片+拖拽+提交）。"""
    try:
        body = page.evaluate("document.body ? document.body.innerText : ''")
    except Exception:
        return False
    return any(m in (body or "") for m in _CAPTCHA_MARKS)


def wait_captcha_clear(page, seconds=180, log=None):
    """等待用户在可见浏览器窗口完成豆包人机验证。

    返回 True=弹层消失（验证通过）；False=超时未完成。
    """
    def _log(s):
        if log:
            log(s)
    deadline = time.time() + seconds
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        if not page_captcha(page):
            _log("[AI] ✓ 人机验证已通过，继续识别")
            return True
    _log("[AI] ⚠ 等待人机验证超时（%d 秒未完成）" % seconds)
    return False


def run_ai_extract(ctx, prompt, specs, timeout=120, min_fields=2,
                   account="", log=None, headless=False,
                   cancel_check=None, regrab=False):
    """在给定浏览器上下文里执行一次豆包智能识别（常驻浏览器复用入口）。

    返回 (parsed_fields, last_text, err_kind)。
    err_kind: "" 成功 / not_logged_in / no_input / login_recovered /
              empty_fields / parse_empty / captcha（人机验证未完成）/
              cancelled（用户取消）
    specs: [(key,label,default),...] 或 None
    headless: 调用方浏览器是否无窗口——无窗口下验证弹层无法操作，
              检测到验证立即返回 captcha（由调用方切出可见窗口重试）；
              可见窗口下检测到验证就地等待用户完成点选。
    cancel_check: 无参回调，返回 True 时尽快中止并返回 cancelled
                  （在等待回复的每轮轮询里检查，用于 GUI 取消按钮）。
    regrab: 重新获取模式——不发送指令，直接抓取当前页面上模型的
            上一条回复并解析（指令已发出但回复卡住/解析失败时用，
            避免重发指令造成连发）。
    """
    import ai_extract as ax

    def _log(s):
        if log:
            log(s)

    page = ensure_page(ctx)
    # 导航失败（网络慢/超时）不算致命：页面可能已在豆包域内，继续走
    # 登录检测；浏览器已死等异常才会向上抛（由常驻线程捕获并重试）
    goto_chat(page, log=_log)
    page.wait_for_timeout(2500)
    # Cookie 存在≠会话有效：页面级校验。AI 常驻浏览器禁止搬工作台 Cookie
    # 覆盖已有登录态（扫码得来的会话被死 Cookie 冲掉是失效主因）
    if not ensure_page_login(ctx, page, account, allow_import=False):
        return {}, "", "not_logged_in"
    # 上一轮触发的人机验证可能还残留在页面上，发送前先处理
    if page_captcha(page):
        _log("[AI] ⚠ 检测到豆包人机验证弹层（点选图片+拖拽+提交）")
        if headless:
            return {}, "", "captcha"
        if not wait_captcha_clear(page, log=_log):
            return {}, "", "captcha"
    if cancel_check is not None and cancel_check():
        _log("[AI] 已取消（用户请求）")
        return {}, "", "cancelled"
    # 定位输入框
    box = None
    sel = ""
    for sel in _INPUT_SELECTORS:
        try:
            loc = page.locator(sel).last
            if loc.count() and loc.is_visible():
                box = loc
                break
        except Exception:
            continue
    if box is None and not regrab:
        # 重新获取模式不需要输入框（不发送指令），缺输入框不算致命
        _log("[AI] 未找到聊天输入框（豆包界面可能改版）")
        return {}, "", "no_input"
    _log("[AI] 账号=%s 输入框=%s 正在发送提取指令…" % (account or "默认", sel))

    # 发送前页面文本快照：轮询时只把「新增部分」当回复，避免把历史
    # 消息 / 自己发的指令误当模型回复解析
    before_text = _read_chat_text(page)

    # 用剪贴板粘贴（contenteditable 下比 fill 稳），再回车发送
    try:
        ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        page.evaluate("(t) => navigator.clipboard.writeText(t)", prompt)
        box.click()
        page.keyboard.press("Control+V")
    except Exception:
        # 剪贴板不可用时退回 fill/type
        try:
            box.fill(prompt)
        except Exception:
            box.click()
            page.keyboard.type(prompt, delay=2)
    page.wait_for_timeout(600)

    def _input_text() -> str:
        try:
            return page.evaluate(
                """(sel) => {
                    const els = document.querySelectorAll(sel);
                    const e = els[els.length - 1];
                    if (!e) return '';
                    if (e.tagName === 'TEXTAREA') return e.value || '';
                    return (e.innerText || '').trim();
                }""", sel) or ""
        except Exception:
            return ""

    # 回车发送；发送确认的唯一可靠判据：聊天消息流里是否真的出现了
    # 本条指令（输入框残留不可作判据——豆包发送成功后输入框可能保留
    # 文本，之前拿残留当"没发出去"导致清空重发、同一指令连发好几条）
    p_head = re.sub(r"\s+", "", prompt)[:40]

    def _full_no_input() -> str:
        """全页文本，剔除输入框内容（避免残留被误当已发送/回复）。"""
        full = _read_chat_text(page)
        it = _input_text()
        if it and len(it) > 10 and it in full:
            full = full.replace(it, " ")
        return full

    def _sent_confirmed() -> bool:
        """指令前 40 字（去空白）出现在用户消息气泡里 → 已发送。

        直接查 send_message 消息节点（豆包 DOM：用户消息 = send_message）。
        旧判据「全页文本剔除输入框文本」不可靠：str.replace 会把聊天流里
        刚发出的同文指令一并删掉——豆包发送成功后输入框常保留原文，此时
        用户消息与输入框残留是同一段文字，全部被剔除后判定恒为「未发送」，
        明明已发送却报 send_failed 反复重发/弹窗（场景/道具长指令最易踩中）。
        """
        if not p_head:
            return False
        try:
            if page.evaluate(
                """(head) => {
                    const norm = (s) => (s || '').replace(/\\s+/g, '');
                    const sels = ["[data-testid='send_message']",
                        "[data-testid='send_message'] "
                        + "[data-testid='message_text_content']",
                        "[class*='message_text_content']"];
                    for (const sel of sels) {
                        for (const n of document.querySelectorAll(sel)) {
                            if (norm(n.innerText || n.textContent)
                                    .includes(head))
                                return true;
                        }
                    }
                    return false;
                }""", p_head):
                return True
        except Exception:
            pass
        # 兜底：send_message 选择器失效（页面改版）时退回近似法
        norm = re.sub(r"\s+", "", _full_no_input())
        return p_head in norm

    def _click_send() -> None:
        try:
            page.locator(
                "button[type='submit'], [class*='send' i], "
                "[aria-label*='发送']").last.click(timeout=2000)
        except Exception:
            pass
        try:
            box.click()
            page.keyboard.press("Enter")
        except Exception:
            pass

    if not regrab:
        page.keyboard.press("Enter")
        page.wait_for_timeout(1500)
        sent = _sent_confirmed()
        for _try in range(3):
            if sent:
                break
            _click_send()
            page.wait_for_timeout(1500)
            sent = _sent_confirmed()
        if not sent:
            # 补发仍无消息出现 → 清空输入框重新粘贴发送一次
            _log("[AI] ⚠ 指令疑似未发送（聊天里没出现指令）→ 清空后重发一次…")
            try:
                box.click()
                page.keyboard.press("Control+A")
                page.keyboard.press("Delete")
                page.evaluate("(t) => navigator.clipboard.writeText(t)", prompt)
                box.click()
                page.keyboard.press("Control+V")
                page.wait_for_timeout(600)
                page.keyboard.press("Enter")
                page.wait_for_timeout(1800)
            except Exception:
                pass
            sent = _sent_confirmed()
            if not sent:
                _click_send()
                page.wait_for_timeout(1800)
                sent = _sent_confirmed()
        if not sent:
            _log("[AI] ✗ 指令多次尝试仍未出现在聊天消息流中")
            return {}, "", "send_failed"
    else:
        _log("[AI] 重新获取模式：不重发指令，直接抓取上一条回复（最长等 %d 秒）…"
             % max(30, int(timeout or 120)))
        if cancel_check is not None and cancel_check():
            _log("[AI] 已取消（用户请求）")
            return {}, "", "cancelled"

    # 轮询抓回复：只解析发送后的新增文本；「停止生成」按钮在 → 还在流式输出
    deadline = time.time() + max(30, int(timeout or 120))
    last_text, parsed = "", {}
    stable_rounds = 0
    prev_len = 0
    while time.time() < deadline:
        if cancel_check is not None and cancel_check():
            _log("[AI] 已取消（用户请求）")
            return {}, last_text, "cancelled"
        page.wait_for_timeout(2000)
        # 豆包风控人机验证：发送指令后才弹出。后台模式看不见 → 立即返回
        # 由调用方切出可见窗口；可见窗口就地等待用户完成点选。
        if page_captcha(page):
            if headless:
                _log("[AI] ⚠ 豆包弹出人机验证（后台模式无法操作）")
                return {}, last_text, "captcha"
            _log("[AI] ⚠ 豆包弹出人机验证：请在浏览器窗口点选符合描述的图片，"
                 "拖到下方后点「提交」…")
            if not wait_captcha_clear(page, log=_log):
                return {}, last_text, "captcha"
            deadline = time.time() + max(30, int(timeout or 120))  # 验证后重新计时
        reply = _grab_last_reply(page)
        if not reply or len(reply) < 10 or reply[:60] in before_text:
            # 选择器没抓到 / 抓到的是发送前就存在的旧内容 → 用全页增量
            # （_full_no_input 已剔除输入框残留，指令原文不会被误当回复）
            full = _full_no_input()
            if before_text and full.startswith(before_text):
                reply = full[len(before_text):]
            else:
                reply = full[-4000:]
        # 指令回显守卫：抓到的文本以指令正文开头（前 40 字去空白后相同）
        # = 输入框残留或自己刚发的消息，不是模型回复 → 本轮跳过继续等
        r_head = re.sub(r"\s+", "", reply or "")[:len(p_head)]
        if p_head and r_head == p_head:
            continue
        last_text = reply
        got = ax.parse_reply(reply, specs)
        if got and len(got) >= max(1, int(min_fields or 2)):
            parsed = got
            break
        # 「停止生成」按钮仍在 → 模型还在输出，继续等（不算稳定）
        generating = False
        try:
            generating = page.locator(
                "[class*='stop' i], [aria-label*='停止']").count() > 0
        except Exception:
            pass
        # JSON 未闭合（{ 多于 }）或本轮回复仍在增长 = 流式输出没结束。
        # 停止按钮检测偶尔失效，若此时按「连续稳定」收尾，长回复会被
        # 截断解析失败（实测场景识别连续 parse_empty 的元凶）。
        incomplete = (reply or "").count("{") > (reply or "").count("}")
        if not generating:
            if incomplete or len(reply) != prev_len:
                stable_rounds = 0        # 内容仍在演化 → 继续等
            else:
                stable_rounds += 1
                # 回复停止增长且连续 5 轮解析不出 → 提前收尾
                if stable_rounds >= 5 and len(reply) > 10:
                    break
        else:
            stable_rounds = 0
        prev_len = len(reply)
    if not parsed:
        # 最后再解析一次全量兜底
        parsed = ax.parse_reply(last_text, specs)
    _log("[AI] 回复原文（前240字）：%s" % last_text[:240].replace("\n", " "))
    if not parsed:
        # 迟到复核：登录墙可能在发送后才完全显现，先看页面真实登录态
        if not page_login_state(page)["logged_in"]:
            if ensure_page_login(ctx, page, account, allow_import=False):
                _log("[AI] 登录态已自动恢复，请再点一次「智能识别」")
                return {}, last_text, "login_recovered"
            _log("[AI] 页面未登录，指令没有发送出去")
            return {}, last_text, "not_logged_in"
        if ax.is_empty_skeleton(last_text):
            # 字段齐全但值全空：页面未登录/描述未送达的典型症状
            _log("[AI] 豆包返回了全空字段模板（未登录或描述未送达）")
            return {}, last_text, "empty_fields"
        # 完整原文落盘，方便把文件发给开发者定位豆包回复格式
        try:
            dump = ROOT / "ai_last_reply.txt"
            dump.write_text(last_text, encoding="utf-8")
            _log("[AI] 完整回复原文已保存：%s" % dump)
        except Exception:
            pass
        _log("[AI] 未能从回复中解析出字段")
        return {}, last_text, "parse_empty"
    return parsed, last_text, ""


def cmd_aiextract(args):
    """CLI 入口：launch → run_ai_extract → 协议输出 → 退出码。"""
    account = getattr(args, "account", None) or ""
    pf = account_dir(account)
    pw, ctx, channel = launch_browser(headless=args.headless, profile=pf)
    try:
        specs = None
        if args.fields:
            try:
                specs = json.loads(args.fields)
                specs = [(x[0], x[1], x[2] if len(x) > 2 else "") for x in specs]
            except Exception:
                specs = None
        parsed, last_text, err = run_ai_extract(
            ctx, args.prompt, specs, timeout=int(args.timeout or 120),
            min_fields=int(args.min_fields or 2), account=account)
        code_map = {"": 0, "not_logged_in": 2, "no_input": 3,
                    "parse_empty": 4, "empty_fields": 5, "login_recovered": 6,
                    "captcha": 7, "send_failed": 8}
        if not err:
            print("AI_TEXT: " + json.dumps(last_text[:2000], ensure_ascii=False),
                  flush=True)
            print("AI_FIELD_JSON: " + json.dumps(parsed, ensure_ascii=False),
                  flush=True)
        print("ERROR_KIND: %s" % (err or "none"), flush=True)
        sys.exit(code_map.get(err, 1))
    finally:
        ctx.close(); pw.stop()


# ---------------- CDP 驱动命令 ----------------

def connect_driver():
    from playwright.sync_api import sync_playwright
    port = int(DRIVER_PORT_FILE.read_text().strip())
    pw = sync_playwright().start()
    browser = pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % port)
    ctx = browser.contexts[0]
    return pw, ctx


def active_page(ctx):
    pages = [p for p in ctx.pages if not p.url.startswith(("devtools:", "about:"))]
    return pages[-1] if pages else ctx.pages[0]


def cmd_snap(args):
    pw, ctx = connect_driver()
    page = active_page(ctx)
    page.screenshot(path=args.out)
    print("saved %s (%s)" % (args.out, page.url), flush=True)
    pw.stop()


def cmd_click(args):
    pw, ctx = connect_driver()
    page = active_page(ctx)
    page.mouse.click(args.x, args.y)
    page.wait_for_timeout(500)
    pw.stop()
    print("clicked (%d,%d)" % (args.x, args.y), flush=True)


def cmd_type(args):
    pw, ctx = connect_driver()
    page = active_page(ctx)
    page.keyboard.type(args.text, delay=40)
    pw.stop()
    print("typed", flush=True)


def cmd_key(args):
    pw, ctx = connect_driver()
    page = active_page(ctx)
    page.keyboard.press(args.key)
    page.wait_for_timeout(400)
    pw.stop()
    print("pressed %s" % args.key, flush=True)


def cmd_eval(args):
    pw, ctx = connect_driver()
    page = active_page(ctx)
    print(json.dumps(page.evaluate(args.js), ensure_ascii=False, default=str)[:3000], flush=True)
    pw.stop()


# ---------------- 入口 ----------------

def main():
    # 无窗口模式（打包 --windowed / pythonw）下 sys.stdout 可能为 None，
    # 不兜底的话任何 print 都会崩，worker 输出管道也就断了。
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    parser = argparse.ArgumentParser(description="豆包网页版 5.5 生图工作流工具")
    parser.add_argument("--output", default=str(RESULTS), help="结果保存目录")
    sub = parser.add_subparsers(dest="command", required=True)

    login = sub.add_parser("login", help="导入 Cookie 或扫码登录（--account 登记新账号）")
    login.add_argument("--headless", action="store_true")
    login.add_argument("--fresh", action="store_true", help="不搬运 Cookie，全新扫码")
    login.add_argument("--reset", action="store_true",
                       help="恢复网页对话：强关旧浏览器+清 CDP 端口，全新开窗口扫码")
    login.add_argument("--account", default=None, help="账号名（存入 accounts/<名>/ 独立 profile）")

    capture = sub.add_parser("capture", help="抓包模式：手动生成一次 5.5，全程记录请求")
    capture.add_argument("--headless", action="store_true")
    capture.add_argument("--duration", type=int, default=0, help="自动结束秒数（0=手动结束）")
    capture.add_argument("--account", default=None, help="账号名")

    cookieinfo = sub.add_parser("cookieinfo", help="检查账号登录态")
    cookieinfo.add_argument("--account", default=None, help="账号名（默认=旧 profile）")

    gen = sub.add_parser("generate", help="画布直连生成 Seedream 5.5 图片")
    gen.add_argument("--prompt", required=True)
    gen.add_argument("--model", default="Seedream 5.5")
    gen.add_argument("--ratio", default="16:9", choices=list(SIZES))
    gen.add_argument("--resolution", default=None, help="1K/1.5K/2K；服务端当前忽略，默认不传")
    gen.add_argument("--enhance", action="store_true", help="生成完成后自动执行画布「变清晰」")
    gen.add_argument("--stem", default=None, help="输出文件名前缀（默认 gen-时间戳；批量时用序号）")
    gen.add_argument("--name", default=None, help="图片命名（如角色名，优先于 --stem；同名自动加序号）")
    gen.add_argument("--transparent", action="store_true", help="透明背景")
    gen.add_argument("--account", default=None, help="账号名（额度用尽时可切换）")
    gen.add_argument("--headless", action="store_true")

    enh = sub.add_parser("enhance", help="对画布里已有图片执行「变清晰」")
    enh.add_argument("--conversation", required=True, help="会话 ID（chat/<数字>）")
    enh.add_argument("--workspace", required=True, help="画布工作区 ID（cws_ 开头）")
    enh.add_argument("--item", required=True, help="源图片节点 ID")
    enh.add_argument("--account", default=None, help="账号名")
    enh.add_argument("--headless", action="store_true")

    ag = sub.add_parser("agnes", help="Agnes AI API 生图（免豆包登录，Key 计费）")
    ag.add_argument("--prompt", required=True, help="提示词")
    ag.add_argument("--ratio", default="16:9",
                    help="画幅：16:9 9:16 1:1 4:3 3:4 3:2 2:3（默认 16:9）")
    ag.add_argument("--name", default=None, help="输出文件命名")
    ag.add_argument("--stem", default=None, help="输出文件基础名（批量序号）")

    rf = sub.add_parser("refetch", help="从画布重新获取已生成但未下载的图片（不消耗额度）")
    rf.add_argument("--conversation", required=True, help="会话 ID")
    rf.add_argument("--workspace", required=True, help="画布工作区 ID（cws_ 开头）")
    rf.add_argument("--name", default=None, help="图片命名（同名自动加序号）")
    rf.add_argument("--stem", default=None, help="输出文件名前缀")
    rf.add_argument("--count", default="1", help="下载最新几张（默认 1）")
    rf.add_argument("--account", default=None, help="账号名")

    snap = sub.add_parser("snap", help="截取当前浏览器画面")
    snap.add_argument("--out", default=str(ROOT / "shot.png"))
    click = sub.add_parser("click", help="按屏幕坐标点击")
    click.add_argument("--x", type=int, required=True)
    click.add_argument("--y", type=int, required=True)
    typ = sub.add_parser("type", help="键入文本")
    typ.add_argument("--text", required=True)
    key = sub.add_parser("key", help="按键（Enter/Tab...）")
    key.add_argument("--key", required=True)
    ev = sub.add_parser("eval", help="在页面执行 JS")
    ev.add_argument("--js", required=True)

    ai = sub.add_parser("aiextract", help="复用豆包登录态的智能体精准识别（免费）")
    ai.add_argument("--prompt", required=True, help="发给豆包的结构化提取指令")
    ai.add_argument("--fields", default=None, help="字段 spec 的 JSON（供解析映射）")
    ai.add_argument("--min-fields", default="2", help="至少解析出几个字段才算成功")
    ai.add_argument("--timeout", default="90", help="等待回复最长秒数")
    ai.add_argument("--account", default=None, help="账号名（默认账号留空）")
    ai.add_argument("--headless", action="store_true", help="后台静默运行")

    args = parser.parse_args()
    if args.command == "generate" and args.resolution and args.resolution.lower() in ("none", "default", "-", ""):
        args.resolution = None
    try:
        {"login": cmd_login, "capture": cmd_capture, "cookieinfo": cmd_cookieinfo,
         "generate": cmd_generate, "enhance": cmd_enhance, "refetch": cmd_refetch,
         "snap": cmd_snap,
         "click": cmd_click, "type": cmd_type, "key": cmd_key, "eval": cmd_eval,
         "aiextract": cmd_aiextract, "agnes": cmd_agnes}[args.command](args)
    except SystemExit:
        raise
    except Exception as exc:
        # 启动类异常不再裸崩：GUI 日志只显示一堆英文 traceback 没法看，
        # 转成一行可读错误 + 统一退出码，方便上层判断失败原因
        print("[错误] 执行 %s 失败：%s" % (
            args.command, _err_line(exc, 300)), flush=True)
        if "占用" in str(exc) or "another" in str(exc).lower():
            print("ERROR_KIND: browser_locked", flush=True)
        else:
            print("ERROR_KIND: launch_failed", flush=True)
        sys.exit(3)


if __name__ == "__main__":
    main()
