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


def launch_browser(headless=False, import_cookies=True, profile=None):
    from playwright.sync_api import sync_playwright
    # 内置 Chromium 缺失时自动安装（装不上也不阻塞：系统 Chrome/Edge 仍可用）
    ok, note = ensure_chromium()
    print("[browser] %s" % note, flush=True)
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
    for channel in ("chrome", "msedge", None):
        try:
            ctx = pw.chromium.launch_persistent_context(
                str(pf), channel=channel, headless=headless,
                viewport={"width": 1440, "height": 900}, locale="zh-CN",
                ignore_default_args=["--enable-automation"],
                args=["--disable-blink-features=AutomationControlled",
                      "--no-first-run", "--no-default-browser-check",
                      "--remote-debugging-port=%d" % port],
            )
            (pf / "driver-port.txt").write_text(str(port), encoding="utf-8")
            return pw, ctx, channel
        except Exception as exc:
            last = exc
    raise last


def ensure_page(ctx):
    page = ctx.pages[-1] if ctx.pages else ctx.new_page()
    return page


def logged_in(ctx) -> bool:
    names = {c["name"] for c in ctx.cookies("https://www.doubao.com")}
    return bool(names & {"sessionid", "sessionid_ss"})


# ---------------- 命令：login ----------------

def cmd_login(args):
    pf = account_dir(getattr(args, "account", None) or "")
    pw, ctx, channel = launch_browser(headless=args.headless, profile=pf)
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
        page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60000)
    except Exception as exc:
        print("[warn] 打开聊天页：%s" % exc, flush=True)
    page.wait_for_timeout(4000)
    if logged_in(ctx):
        print("[login] 已登录（Cookie 搬运成功）", flush=True)
    else:
        print("[login] 未检测到登录态，请在打开的浏览器中扫码登录（最长等 5 分钟）...", flush=True)
        for _ in range(150):
            page.wait_for_timeout(2000)
            if logged_in(ctx):
                break
        else:
            print("[login] 超时未登录", flush=True)
            ctx.close(); pw.stop(); sys.exit(2)
        print("[login] 登录成功", flush=True)
    try:
        page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        print("[login] 聊天页已加载：%s" % page.url, flush=True)
    except Exception as exc:
        print("[warn] 二次打开聊天页：%s" % exc, flush=True)
    print("[login] 登录态已持久化到 %s" % pf, flush=True)
    if getattr(args, "account", None):
        register_account(args.account)
        print("[login] 账号「%s」已登记进账号池" % args.account, flush=True)
    ctx.close(); pw.stop()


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
            page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60000)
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
    pw, ctx, channel = launch_browser(headless=args.headless, profile=pf)
    try:
        if not logged_in(ctx):
            print("[generate] 账号「%s」未登录，请先执行 login --account %s" % (account, account), flush=True)
            print("ERROR_KIND: not_logged_in", flush=True)
            sys.exit(2)
        page = ensure_page(ctx)
        page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        print("[generate] 账号=%s 模型=%s 比例=%s 变清晰=%s 透明=%s" %
              (account, args.model, args.ratio, "是" if args.enhance else "否",
               "是" if args.transparent else "否"), flush=True)
        print("[generate] 正在提交（含探针验证签名）...", flush=True)
        try:
            result = page.evaluate(build_generate_js(
                args.prompt, args.ratio, args.resolution, args.model, args.transparent, args.enhance))
        except Exception as exc:
            lines = [l for l in str(exc).strip().splitlines() if l.strip()]
            err = (lines[-1] if lines else str(exc))[:400]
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
        ctx.close(); pw.stop()


def acquire_browser(headless=False, profile=None):
    """优先复用已运行的浏览器（capture/驱动模式），否则新开持久化实例。

    返回 (pw, ctx, reused)；reused=True 时不关闭 ctx，仅断开 CDP 连接。
    """
    pf = Path(profile) if profile else PROFILE
    port_file = pf / "driver-port.txt"
    if port_file.exists():
        try:
            port = int(port_file.read_text().strip())
            import socket
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
            from playwright.sync_api import sync_playwright
            pw = sync_playwright().start()
            browser = pw.chromium.connect_over_cdp("http://127.0.0.1:%d" % port)
            ctx = browser.contexts[0]
            return pw, ctx, True
        except Exception:
            pass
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
        page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60000)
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
    ok = logged_in(ctx)
    names = sorted({c["name"] for c in ctx.cookies("https://www.doubao.com")})
    print("[profile] 账号=%s 内核=%s 登录=%s" % (args.account or "默认",
          channel or "bundled", ok), flush=True)
    print("[profile] Cookie：%s" % ", ".join(names[:20]), flush=True)
    ctx.close(); pw.stop()
    sys.exit(0 if ok else 2)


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

    args = parser.parse_args()
    if args.command == "generate" and args.resolution and args.resolution.lower() in ("none", "default", "-", ""):
        args.resolution = None
    {"login": cmd_login, "capture": cmd_capture, "cookieinfo": cmd_cookieinfo,
     "generate": cmd_generate, "enhance": cmd_enhance, "snap": cmd_snap,
     "click": cmd_click, "type": cmd_type, "key": cmd_key, "eval": cmd_eval}[args.command](args)


if __name__ == "__main__":
    main()
