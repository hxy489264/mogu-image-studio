# -*- coding: utf-8 -*-
"""补丁发布工具：把指定文件发布到仓库 patch/ 目录，客户点「检查更新」即得。

用法（在工具目录下）：
  python publish_patch.py webgen.py doubao_gui.py updater.py \
      --notes "修复场景/道具识别反复弹窗"

流程：
  1. 读远端 patch/manifest.json，patch_version 自动 +1；
  2. 逐个文件 PUT 到 patch/files/<name>（contents API，自动建提交）；
  3. 重写 patch/manifest.json（含每个文件的 sha256，客户端校验用）。

鉴权：使用本机 git 凭证（与 push 相同的 token，需 repo + workflow 权限）。
"""
import argparse
import base64
import hashlib
import json
import subprocess
import sys
import urllib.request
import urllib.error
from pathlib import Path

REPO = "hxy489264/mogu-image-studio"
BRANCH = "main"
API = "https://api.github.com/repos/%s" % REPO


def token() -> str:
    p = subprocess.run(["git", "credential", "fill"],
                       input="protocol=https\nhost=github.com\n\n",
                       capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1]
    raise SystemExit("拿不到 git 凭证（token），请在本机先 git push 过一次")


def api(method: str, path: str, body: dict = None, tok: str = ""):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + tok)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = r.read()
            return json.loads(out) if out else None
    except urllib.error.HTTPError as exc:
        print("HTTP %d %s" % (exc.code, exc.read().decode(errors="replace")[:400]))
        raise


def get_file(tok: str, path: str):
    """返回 (base64 内容或 None, 现有文件 sha 或 None)。404 视为不存在。"""
    try:
        d = api("GET", "/contents/%s?ref=%s" % (path, BRANCH), tok=tok)
        return d.get("content"), d.get("sha")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, None
        raise


def put_file(tok: str, path: str, data: bytes, msg: str, sha=None):
    body = {
        "message": msg,
        "content": base64.b64encode(data).decode(),
        "branch": BRANCH,
    }
    if sha:
        body["sha"] = sha
    return api("PUT", "/contents/%s" % path, body, tok=tok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", help="要打包进补丁的文件（相对工具目录）")
    ap.add_argument("--notes", default="", help="本次补丁说明（展示给客户）")
    ap.add_argument("--version", type=int, default=0,
                    help="手动指定 patch_version（默认远端+1）")
    args = ap.parse_args()
    tok = token()

    raw, msha = get_file(tok, "patch/manifest.json")
    manifest = {}
    if raw:
        manifest = json.loads(base64.b64decode(raw).decode("utf-8"))
    cur = int(manifest.get("patch_version") or 0)
    ver = args.version or cur + 1
    print("补丁版本：%d → %d" % (cur, ver))

    files = {}
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            raise SystemExit("文件不存在：%s" % f)
        data = p.read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        print("上传 patch/files/%s（%d 字节，sha256 %s…）"
              % (f, len(data), sha256[:12]))
        _old_b64, old_sha = get_file(tok, "patch/files/%s" % f)
        put_file(tok, "patch/files/%s" % f, data,
                 "patch: %s v%d" % (f, ver), sha=old_sha)
        files[f] = sha256

    manifest = {
        "patch_version": ver,
        "notes": args.notes,
        "files": files,
    }
    put_file(tok, "patch/manifest.json",
             json.dumps(manifest, ensure_ascii=False, indent=2)
             .encode("utf-8"),
             "patch: manifest v%d" % ver, sha=msha)
    print("发布完成：patch_version=%d，files=%s" % (ver, list(files)))
    print("客户侧：点「🩹 检查更新」即可自动下载应用。")


if __name__ == "__main__":
    main()
