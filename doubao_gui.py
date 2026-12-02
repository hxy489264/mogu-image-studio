# -*- coding: utf-8 -*-
"""豆包画布生图工具（Seedream 5.5 · 生成 + 变清晰 + 风格库 + 剧集模板 + 角色资产）GUI。

双击「启动生图工具.bat」打开。底层调用同目录 webgen.py：
  默认「后台静默执行」：无窗口完成生成（可关闭弹浏览器），结束后弹窗提示；
  图片只保存清晰版本（变清晰成功时不再下载原图），并按「命名」改名。
  生成期间显示采蘑菇小女孩进度条（从左往右跑，蘑菇被采进篮子）。

三种模式（顶部切换）：
  普通生图：输入提示词直接生成，可选风格库前缀与自定义命名
  剧集模板：神魔修仙剧十三套设定图模板（人物/内景/外景/场景多机位/道具/
            道具设定板/三视图展示板/单体渲染/系统光幕设定板/神兽/同种群像/
            异种群像/群像关系，drama_builder.py 融合 docx 模版 + 中式神怪
            十要素保底 + 真人质感词库），表单填空 → 一键组装 → 图片按名称
            自动命名
            「粘贴识别」：复制一段元素描述后一键判定模板类别并自动填表
            （drama_extract.py 本地识别，无需联网）
            「⚡ 资产提取」：复制一段简短资产描述（如：一把冰霜长剑，寒光
            凛凛），自动判定资产类别并选择资产模板（道具设定板/三视图展示板/
            单体渲染/系统光幕设定板，下拉已手选资产模板时沿用所选），提取不到的栏目按类别知识库自动补齐（结构分解部件、
            细节特写、意境诗句），asset_extract.py 本地识别，无需联网
            「跟随左区风格库」：勾选后组装时替换模板内置画面风格段，
            与左区选中的风格提示词组合使用
            内景/外景/道具采用 2×2 四宫格多机位构图（全景/正面/侧向/特写）
  角色资产：填写角色表单 → 一键组装设定图提示词（16:9 四视图布局，
            整合自 character-asset-prompts skill）→ 直接生成或保存为角色
            「粘贴识别」：复制一段人物描述后一键解析并自动填表
            （smart_extract.py 本地词典识别，无需联网）

风格库 styles.json（275 个模板）：真人 / 2D漫剧 / 3D漫剧 / 华丽幻想 / 场景风格 / 道具风格 / 艺术风格
  / 简洁风格，选中后生图自动把该风格完整提示词拼接到提示词前面。

账号池：每个账号一个独立登录 profile（accounts/<名字>/）。「添加账号」自动
  搬运登录态或扫码；生成时用当前账号；免费额度用尽（识别额度/上限/限流等
  错误特征）自动切换下一个账号重试，也可下拉手动切换。

提示词预设 prompts.json。
"""
import base64
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

# 版本号：显示在窗口标题与顶部横幅（发版时同步更新）
APP_VERSION = "v1.0.0"

import app_paths
import asset_extract as ae
import character_builder as cb
import drama_builder as db
import drama_extract as de
import layout_templates as ltm
import license_manager as lm
import smart_extract as se
import webgen as wg

HERE = app_paths.data_dir()           # 可写数据目录（打包后=exe 所在目录）
RES = app_paths.res_dir()             # 只读资源目录（打包后=_MEIPASS）
WEBGEN = Path(__file__).resolve().parent / "webgen.py"
RESULTS = HERE / "results"
CONFIG_FILE = HERE / "config.json"
PROMPTS_FILE = HERE / "prompts.json"
STYLES_FILE = HERE / "styles.json"
STYLES_BUNDLED = RES / "styles.json"  # 打包内置副本，首次运行复制到数据目录


def worker_cmd(extra_args):
    """生成子进程命令：源码用 python+脚本；打包后用 exe --worker 避免递归启动 GUI。"""
    if app_paths.is_frozen():
        return [sys.executable, "--worker"] + list(extra_args)
    return [sys.executable, str(WEBGEN)] + list(extra_args)


# 子进程一律不创建控制台窗口：源码模式下 python 子进程默认会弹新黑框，
# 加 CREATE_NO_WINDOW 后彻底静默；stdout 管道通信不受影响。
# 非 Windows 平台无此常量，回落 0（POSIX 传 creationflags=0 合法）。
POPEN_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 平台相关 UI 常量：字体回落（macOS 无微软雅黑/Segoe Emoji）
_IS_MAC = sys.platform == "darwin"
_UI_FONT = "PingFang SC" if _IS_MAC else "Microsoft YaHei UI"
_EMOJI_FONT = "Apple Color Emoji" if _IS_MAC else "Segoe UI Emoji"


def _open_in_system(path):
    """用系统默认方式打开文件/文件夹（跨平台替代 os.startfile）。"""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass

STYLE_FALLBACK = Path(r"C:\Users\Administrator\Doubao\chats\2026-11-04\new-chat"
                      r"\梦源AI提示词提取\风格模板提示词.json")
RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3"]
STYLE_TAGS = ["真人", "2D漫剧", "3D漫剧", "华丽幻想", "华丽幻想3D",
              "华丽幻想仿真人", "简洁风格", "场景风格", "道具风格", "艺术风格"]

try:
    ctypes_ = __import__("ctypes")
    ctypes_.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass


def load_config():
    """读取 config.json（自定义保存位置等），坏文件回落空配置。"""
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg: dict):
    try:
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    except Exception:
        pass


def _passcode_encode(plain: str) -> str:
    """密令混淆存储（本地防肩窥，非安全加密）。"""
    try:
        raw = plain.encode("utf-8")
        return base64.b64encode(bytes(b ^ 0x5A for b in raw)).decode("ascii")
    except Exception:
        return ""


def _passcode_decode(stored: str) -> str:
    try:
        raw = base64.b64decode(str(stored).encode("ascii"))
        return bytes(b ^ 0x5A for b in raw).decode("utf-8")
    except Exception:
        return ""


def resolve_output_dir(raw) -> Path:
    """路径校验：空/不存在/非目录 → 默认 results；存在的目录 → 绝对路径。"""
    s = str(raw or "").strip().strip('"').strip("'")
    if not s:
        return RESULTS
    try:
        p = Path(s).expanduser().resolve()
        return p if p.is_dir() else RESULTS
    except Exception:
        return RESULTS


def ensure_styles_file():
    """首次运行时准备风格库：优先打包内置副本，其次豆包聊天目录。"""
    if STYLES_FILE.exists():
        return
    try:
        HERE.mkdir(parents=True, exist_ok=True)
        for src in (STYLES_BUNDLED, STYLE_FALLBACK):
            if src.exists():
                shutil.copy2(src, STYLES_FILE)
                return
    except Exception:
        pass


def load_styles():
    try:
        data = json.loads(STYLES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for it in data if isinstance(data, list) else []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        remark = str(it.get("remark") or "").strip()
        if not name:
            continue
        m = re.match(r"【(.+?)】", name)
        out.append({"id": str(it.get("id") or ""),
                    "name": name,
                    "tag": m.group(1) if m else "简洁风格",
                    "remark": remark})
    return out


def load_prompts():
    try:
        data = json.loads(PROMPTS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [{"name": str(p.get("name") or "").strip(), "text": str(p.get("text") or "")}
                    for p in data if isinstance(p, dict) and str(p.get("name") or "").strip()]
    except Exception:
        pass
    return []


def save_prompts(items):
    PROMPTS_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


class MushroomProgress(tk.Canvas):
    """采蘑菇小女孩进度条（水彩版）：小人提着蘑菇篮从左往右走，
    沿途蘑菇被采进篮。精灵图 assets/girl_a.png / girl_b.png 缺失时
    回退为简笔画模式。"""

    SPRITE_H = 78      # 精灵显示高度
    GROUND_PAD = 16    # 地面线距底边

    def __init__(self, master, height=92, **kw):
        super().__init__(master, height=height, highlightthickness=0,
                         bg="#fffdf5", **kw)
        self.frac = 0.0
        self.target = 0.0
        self.running = False
        self.tick = 0
        self._girl_a = self._girl_b = None      # 水彩精灵两帧（ImageTk）
        self._load_sprite()
        self.bind("<Configure>", lambda _e: self.redraw())
        self._loop()

    def _load_sprite(self):
        """加载水彩小女孩精灵；文件缺失或 Pillow/tk 桥不可用则简笔画兜底。"""
        try:
            from PIL import Image, ImageTk
            a = Image.open(RES / "assets" / "girl_a.png").convert("RGBA")
            b = Image.open(RES / "assets" / "girl_b.png").convert("RGBA")
            w = max(1, int(round(a.width * self.SPRITE_H / a.height)))
            w2 = max(1, int(round(b.width * self.SPRITE_H / b.height)))
            self._girl_a = ImageTk.PhotoImage(
                a.resize((w, self.SPRITE_H), Image.LANCZOS))
            self._girl_b = ImageTk.PhotoImage(
                b.resize((w2, self.SPRITE_H), Image.LANCZOS))
        except Exception:
            self._girl_a = self._girl_b = None

    def _loop(self):
        self.tick += 1
        # 运行中虚推进：估算卡住时也保持缓慢前进（0.8%/秒），永不原地踏步
        if self.running:
            self.target = min(self.target + 0.0008, 0.985)
        self.frac += (self.target - self.frac) * 0.12
        if abs(self.target - self.frac) < 0.003:
            self.frac = self.target
        if self.running or self.frac > 0.001:
            self.redraw()
        self.after(100, self._loop)

    def set_target(self, frac, running=True, force=False):
        """设置目标进度。默认单调不减——阶段重置/账号轮转的估算回落
        不会让小人倒退；force=True（完成时）才允许直接跳变。"""
        frac = max(0.0, min(1.0, frac))
        if force or frac > self.target:
            self.target = frac
        self.running = running

    def reset(self):
        self.target = 0.0
        self.frac = 0.0
        self.running = False
        self.delete("all")

    def redraw(self):
        self.delete("all")
        w = max(self.winfo_width(), 300)
        h = max(self.winfo_height(), 60)
        gy = h - self.GROUND_PAD                      # 地面线
        # 水彩林间背景（浅绿渐变带 + 柔光斑）
        for col, a_, b_ in (("#f5f9ea", 0.0, 0.34), ("#e9f2d8", 0.34, 0.62),
                            ("#dcebcb", 0.62, 1.0)):
            self.create_rectangle(0, h * a_, w, h * b_, fill=col, outline="")
        for fx, fy, rx, ry, col in ((0.12, 0.30, 70, 22, "#e2f0c6"),
                                    (0.45, 0.20, 95, 26, "#eef5dd"),
                                    (0.80, 0.32, 82, 24, "#ddefc2")):
            x = fx * w
            self.create_oval(x - rx, fy * h - ry, x + rx, fy * h + ry,
                             fill=col, outline="")
        # 草地 + 林间小路 + 石子
        self.create_rectangle(0, gy, w, h, fill="#cfe6b4", outline="")
        self.create_rectangle(0, gy + 5, w, gy + 15, fill="#f0e4c6", outline="")
        for k in range(6, w, 46):
            self.create_oval(k, gy + 8, k + 7, gy + 13, fill="#e2d3ae", outline="")
        # 蘑菇（均布；被小人采走的只留残桩）
        n = 12
        girl_x = 30 + self.frac * (w - 130)
        for k in range(n):
            mx = w * (0.055 + 0.89 * k / (n - 1))
            if mx < girl_x + 30:
                self.create_oval(mx - 3, gy + 1, mx + 3, gy + 7,
                                 fill="#e6d5b2", outline="#c9b48c")
            else:
                self._mushroom(mx, gy + 3)
        # 小女孩（水彩精灵走路两帧；无精灵时简笔画兜底）
        if self._girl_a is not None:
            frame = self._girl_b if (self.tick // 3) % 2 else self._girl_a
            self.create_image(girl_x, gy - self.SPRITE_H + 6,
                              image=frame, anchor="nw")
        else:
            self._stick_girl(girl_x + 8, gy)
        self.create_text(w - 12, 8, anchor="ne", text="%d%%" % round(self.frac * 100),
                         font=(_UI_FONT, 10, "bold"), fill="#5b8c5a")

    def _mushroom(self, x, y):
        self.create_rectangle(x - 2, y - 1, x + 2, y + 8,
                              fill="#fff3e0", outline="#d8c5a0")
        self.create_arc(x - 8, y - 8, x + 8, y + 3, start=0, extent=180,
                        fill="#e05252", outline="#b23c3c")
        for dx, dy in ((-4, -4), (1, -6), (4, -3)):
            self.create_oval(x + dx - 1, y + dy - 1, x + dx + 1, y + dy + 1,
                             fill="#ffffff", outline="")

    def _stick_girl(self, x, gy):
        """简笔画兜底（精灵缺失时）。"""
        f = (self.tick // 3) % 2                     # 跑步两帧
        bob = 1 if f else 0
        hy = gy - 40 - bob                           # 头部基准
        self.create_line(x - 1, hy + 1, x - 3, hy + 12, width=3, fill="#8a5a2b")
        self.create_line(x + 14, hy + 1, x + 16, hy + 12, width=3, fill="#8a5a2b")
        self.create_oval(x - 1, hy - 6, x + 13, hy + 8, fill="#ffe3cf", outline="#d9a077")
        self.create_arc(x - 3, hy - 10, x + 15, hy + 3, start=0, extent=180,
                        fill="#8a5a2b", outline="")
        self.create_oval(x + 2, hy, x + 4, hy + 2, fill="#333333", outline="")
        self.create_oval(x + 8, hy, x + 10, hy + 2, fill="#333333", outline="")
        self.create_arc(x + 3, hy + 1, x + 10, hy + 7, start=200, extent=140,
                        style="arc", outline="#cc6666")
        by = hy + 8
        self.create_polygon(x + 1, by, x + 12, by, x + 16, by + 13, x - 3, by + 13,
                            fill="#b7d8a8", outline="#8fb77e")
        if f:
            self.create_line(x + 2, by + 2, x - 6, by + 8, width=2, fill="#ffe3cf")
            self.create_line(x + 11, by + 2, x + 17, by + 6, width=2, fill="#ffe3cf")
        else:
            self.create_line(x + 2, by + 2, x - 5, by + 5, width=2, fill="#ffe3cf")
            self.create_line(x + 11, by + 2, x + 16, by + 9, width=2, fill="#ffe3cf")
        bx = x + 17 if f else x + 16
        self.create_arc(bx, by + 4, bx + 11, by + 13, start=180, extent=180,
                        fill="#c98d4f", outline="#9a6a35")
        self.create_line(bx, by + 6, bx + 11, by + 6, fill="#9a6a35")
        if self.frac > 0.02:
            self.create_oval(bx + 2, by + 5, bx + 7, by + 9, fill="#e05252", outline="")
        ly = by + 13
        if f:
            self.create_line(x + 3, ly, x - 2, gy - 1, width=3, fill="#ffe3cf")
            self.create_line(x + 9, ly, x + 13, gy - 1, width=3, fill="#ffe3cf")
            self.create_line(x - 5, gy - 1, x - 1, gy - 1, width=3, fill="#b26a4a")
            self.create_line(x + 13, gy - 1, x + 17, gy - 1, width=3, fill="#b26a4a")
        else:
            self.create_line(x + 3, ly, x + 1, gy - 1, width=3, fill="#ffe3cf")
            self.create_line(x + 9, ly, x + 7, gy - 1, width=3, fill="#ffe3cf")
            self.create_line(x - 1, gy - 1, x + 5, gy - 1, width=3, fill="#b26a4a")
            self.create_line(x + 3, gy - 1, x + 9, gy - 1, width=3, fill="#b26a4a")


class Splash(tk.Toplevel):
    """启动画面：采蘑菇小女孩提篮走入林间，进度走满后进入登录。点击/ESC 可跳过。"""

    DURATION_MS = 2200
    SPRITE_H = 82

    def __init__(self, root, on_done):
        super().__init__(root)
        self._on_done = on_done
        self._done = False
        self._start = time.time()
        self.title("采蘑菇小女孩的画坊 " + APP_VERSION)
        self.overrideredirect(True)          # 无边框开机画面
        self.configure(bg="#8a6b4a")
        w, h = 560, 344
        self.geometry("%dx%d+%d+%d" % (
            w, h, max(0, (self.winfo_screenwidth() - w) // 2),
            max(0, (self.winfo_screenheight() - h) // 2)))
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self._build()
        self.bind("<Button-1>", lambda _e: self.finish())
        self.bind("<Escape>", lambda _e: self.finish())
        self.lift()
        self.after(24, self._frame)

    def _build(self):
        outer = tk.Frame(self, bg="#8a6b4a", padx=3, pady=3)
        outer.pack(fill="both", expand=True)
        inner = tk.Frame(outer, bg="#fffdf5")
        inner.pack(fill="both", expand=True)
        tk.Label(inner, text="🍄", font=(_EMOJI_FONT, 40),
                 bg="#fffdf5").pack(pady=(14, 0))
        tk.Label(inner, text="采蘑菇小女孩的画坊",
                 font=(_UI_FONT, 17, "bold"),
                 fg="#6e5338", bg="#fffdf5").pack(pady=(2, 2))
        tk.Label(inner, text=APP_VERSION + " · 正 在 准 备 画 坊 …",
                 font=(_UI_FONT, 9), fg="#8a7a62",
                 bg="#fffdf5").pack()

        self.cv = tk.Canvas(inner, width=520, height=124, bg="#f5f9ea",
                            highlightthickness=0)
        self.cv.pack(padx=18, pady=(12, 6))
        self._sprites = self._load_sprites()
        self.x0, self.x1, self.by, self.gy = 26, 494, 114, 94
        self.cv.create_rectangle(0, self.gy, 520, 112, fill="#cfe6b4", outline="")
        self.cv.create_rectangle(0, self.gy + 6, 520, 112, fill="#f0e4c6", outline="")
        for k in range(14, 520, 44):
            self.cv.create_oval(k, 103, k + 7, 108, fill="#e2d3ae", outline="")
        for k in range(12):
            self._mushroom(26 + 42 * k, self.gy)
        self.cv.create_rectangle(self.x0, self.by, self.x1, self.by + 7,
                                 fill="#d7e8bc", outline="")
        self.bar = self.cv.create_rectangle(self.x0, self.by, self.x0, self.by + 7,
                                            fill="#c9524f", outline="")
        self.pct = self.cv.create_text(self.x1, 14, anchor="ne", text="0%",
                                       font=(_UI_FONT, 10, "bold"),
                                       fill="#4f7040")
        tk.Label(inner, text="点击任意处跳过", font=(_UI_FONT, 8),
                 fg="#a99a80", bg="#fffdf5").pack(pady=(0, 10))

    def _load_sprites(self):
        try:
            from PIL import Image, ImageTk
            imgs = []
            for fn in ("girl_a.png", "girl_b.png"):
                im = Image.open(RES / "assets" / fn).convert("RGBA")
                w = max(1, int(round(im.width * self.SPRITE_H / im.height)))
                imgs.append(ImageTk.PhotoImage(im.resize((w, self.SPRITE_H), Image.LANCZOS)))
            return imgs
        except Exception:
            return []

    def _mushroom(self, x, y):
        self.cv.create_rectangle(x - 2, y - 6, x + 2, y + 1,
                                 fill="#fff3e0", outline="#d8c5a0")
        self.cv.create_arc(x - 8, y - 15, x + 8, y - 4, start=0, extent=180,
                           fill="#e05252", outline="#b23c3c")
        for dx, dy in ((-4, -11), (1, -13), (4, -10)):
            self.cv.create_oval(x + dx - 1, y + dy - 1, x + dx + 1, y + dy + 1,
                                fill="#ffffff", outline="")

    def _frame(self):
        if self._done:
            return
        elapsed = (time.time() - self._start) * 1000
        frac = min(1.0, elapsed / self.DURATION_MS)
        eased = 1 - (1 - frac) ** 2                  # 先快后慢，收尾柔和
        self.cv.coords(self.bar, self.x0, self.by,
                       self.x0 + (self.x1 - self.x0) * eased, self.by + 7)
        self.cv.itemconfigure(self.pct, text="%d%%" % round(eased * 100))
        self.cv.delete("girl")
        gx = self.x0 + eased * (self.x1 - self.x0 - 46)
        frame_no = int(elapsed // 160) % 2
        if self._sprites:
            self.cv.create_image(gx, self.gy - self.SPRITE_H,
                                 image=self._sprites[frame_no], anchor="nw", tags="girl")
        else:
            sw = 6 if frame_no else -6
            self.cv.create_oval(gx + 6, self.gy - 56, gx + 24, self.gy - 38,
                                fill="#ffe3cf", outline="#d9a077", tags="girl")
            self.cv.create_arc(gx + 4, self.gy - 60, gx + 26, self.gy - 46,
                               start=0, extent=180, fill="#8a5a2b", outline="", tags="girl")
            self.cv.create_polygon(gx + 6, self.gy - 38, gx + 24, self.gy - 38,
                                   gx + 28, self.gy - 12, gx + 2, self.gy - 12,
                                   fill="#b7d8a8", outline="#8fb77e", tags="girl")
            self.cv.create_line(gx + 10, self.gy - 12, gx + 10 + sw, self.gy,
                                width=3, fill="#ffe3cf", tags="girl")
            self.cv.create_line(gx + 20, self.gy - 12, gx + 20 - sw, self.gy,
                                width=3, fill="#ffe3cf", tags="girl")
            self.cv.create_arc(gx + 26, self.gy - 24, gx + 40, self.gy - 10,
                               start=180, extent=180, fill="#c98d4f",
                               outline="#9a6a35", tags="girl")
        if frac >= 1.0:
            self.finish()
        else:
            self.after(24, self._frame)

    def finish(self):
        if self._done:
            return
        self._done = True
        cb = self._on_done
        self.destroy()
        if cb:
            cb()


class _AuthBase(tk.Toplevel):
    """授权类窗口公共骨架：木质标题栏 + 奶油卡片 + 居中。"""

    def __init__(self, root, title, width=460, height=360):
        super().__init__(root)
        self.title(title)
        self.resizable(False, False)
        self.geometry("%dx%d+%d+%d" % (
            width, height,
            max(0, (self.winfo_screenwidth() - width) // 2),
            max(0, (self.winfo_screenheight() - height) // 2)))
        head = tk.Frame(self, bg="#8a6b4a", height=56)
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text="🍄  采蘑菇小女孩的画坊 · " + APP_VERSION,
                 font=(_UI_FONT, 13, "bold"),
                 fg="#fffdf5", bg="#8a6b4a").pack(side="left", padx=16)
        self.box = tk.Frame(self, bg="#f6efdf")
        self.box.pack(fill="both", expand=True, padx=14, pady=14)
        self.card = tk.Frame(self.box, bg="#fffdf5", padx=20, pady=18,
                             highlightbackground="#dccbaa", highlightthickness=1)
        self.card.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.attributes("-topmost", True)

    def _title(self, text, sub=""):
        tk.Label(self.card, text=text, font=(_UI_FONT, 14, "bold"),
                 fg="#6e5338", bg="#fffdf5").pack(anchor="w")
        if sub:
            tk.Label(self.card, text=sub, font=(_UI_FONT, 8),
                     fg="#8a7a62", bg="#fffdf5", justify="left",
                     wraplength=390).pack(anchor="w", pady=(2, 10))

    def _entry(self, show="*", width=40):
        e = tk.Entry(self.card, show=show, width=width,
                     font=(_UI_FONT, 11), relief="flat",
                     bg="#fffef9", fg="#55432e", highlightthickness=1,
                     highlightbackground="#dccbaa")
        e.pack(fill="x", ipady=5, pady=3)
        return e

    def _msg(self):
        m = tk.Label(self.card, text="", font=(_UI_FONT, 9),
                     fg="#c9524f", bg="#fffdf5", anchor="w", justify="left",
                     wraplength=400)
        m.pack(fill="x", pady=(8, 0))
        return m

    def _buttons(self, items):
        """items: [(文字, 回调, 主按钮bool), ...]"""
        row = tk.Frame(self.card, bg="#fffdf5")
        row.pack(fill="x", pady=(14, 0))
        for text, cmd, primary in items:
            tk.Button(row, text=text, command=cmd,
                      bg="#6f9455" if primary else "#faf6e8",
                      fg="white" if primary else "#6e5338",
                      activebackground="#4f7040" if primary else "#f0e6cd",
                      activeforeground="white" if primary else "#6e5338",
                      relief="flat", font=(_UI_FONT, 10,
                                           "bold" if primary else "normal"),
                      padx=14, pady=5).pack(side="left", padx=(0, 8))
        return row

    def _close(self):
        self.master.destroy()        # 授权窗口关闭 = 退出工具


class OwnerInitWindow(_AuthBase):
    """开发机首次启动：设置主密令 + 登录密令，生成并显示恢复码（一次性）。"""

    def __init__(self, root, on_success):
        super().__init__(root, "首次启动 · 开发者初始化", 480, 440)
        self._on_success = on_success
        self._title("🍄 欢迎！先设置两把钥匙",
                    "主密令：进入「密令管理」后台（签发客户授权、改密令）用\n"
                    "登录密令：每天打开工具进入界面用。两者都至少 3 个字符。")
        self.admin = self._entry()
        self.admin2 = self._entry()
        self.login = self._entry()
        self.login2 = self._entry()
        self.msg = self._msg()
        self._buttons([("完成初始化", self.submit, True)])

    def submit(self):
        a, a2 = self.admin.get().strip(), self.admin2.get().strip()
        p, p2 = self.login.get().strip(), self.login2.get().strip()
        if len(a) < 3 or len(p) < 3:
            self.msg.configure(text="主密令和登录密令都至少 3 个字符")
            return
        if a != a2:
            self.msg.configure(text="两次输入的主密令不一致")
            return
        if p != p2:
            self.msg.configure(text="两次输入的登录密令不一致")
            return
        info = lm.initialize(a, p)
        # 显示恢复码（一次性，务必抄下）
        win = tk.Toplevel(self)
        win.title("请抄下恢复码")
        win.geometry("420x240+%d+%d" % (
            max(0, (self.winfo_screenwidth() - 420) // 2),
            max(0, (self.winfo_screenheight() - 240) // 2)))
        win.configure(bg="#fffdf5")
        win.attributes("-topmost", True)
        tk.Label(win, text="恢复码（忘记主密令时可用它重置）",
                 font=(_UI_FONT, 12, "bold"),
                 fg="#6e5338", bg="#fffdf5").pack(pady=(18, 8))
        tk.Label(win, text=info["recovery"], font=("Consolas", 20, "bold"),
                 fg="#c9524f", bg="#fffdf5").pack()
        tk.Label(win, text="只显示这一次！请抄在安全的地方。\n"
                 "发激活码给客户：登录工具 → 密令管理 → 随机生成激活码",
                 font=(_UI_FONT, 9), fg="#8a7a62", bg="#fffdf5",
                 justify="center").pack(pady=10)
        tk.Button(win, text="我已抄下，进入工具", command=lambda: (
            win.destroy(), self._success()), bg="#6f9455", fg="white",
            relief="flat", font=(_UI_FONT, 10, "bold"),
            padx=16, pady=5).pack(pady=(4, 12))

    def _success(self):
        cb = self._on_success
        self.destroy()
        if cb:
            cb()


class ClientActivateWindow(_AuthBase):
    """客户机首次启动：输入随机激活码 + 设置登录密令。"""

    def __init__(self, root, on_success):
        super().__init__(root, "首次启动 · 输入激活码激活", 480, 320)
        self._on_success = on_success
        self._title("输入激活码激活画坊",
                    "填入激活码 + 设一个登录密令即可进入。激活码永久有效，\n"
                    "激活后会绑定本机（硬件指纹 + 系统加密），文件夹转发到\n"
                    "别的电脑无法使用；软件更新不影响，无需再次激活。")
        self.token = self._entry(show="")
        self.login = self._entry()
        self.login2 = self._entry()
        # 本机硬件指纹（可复制发给开发者，做严格一机一码绑定）
        mc = lm.machine_code()
        mrow = tk.Frame(self.card, bg="#faf6e8")
        mrow.pack(fill="x", pady=(6, 0))
        tk.Label(mrow, text="本机机器码：", font=(_UI_FONT, 8),
                 fg="#8a7a62", bg="#faf6e8").pack(side="left", padx=(6, 2))
        tk.Label(mrow, text=mc, font=("Consolas", 9, "bold"),
                 fg="#6e5338", bg="#faf6e8").pack(side="left")
        tk.Button(mrow, text="复制", command=lambda: self.clipboard_append(mc)
                  or self._msg_cfg("机器码已复制，可发给开发者做一机一码绑定"),
                  bg="#faf6e8", fg="#6f9455", relief="flat",
                  font=(_UI_FONT, 8)).pack(side="right", padx=4)
        self.msg = self._msg()
        self._buttons([("激活并进入", self.submit, True)])

    def _msg_cfg(self, text):
        if hasattr(self, "msg"):
            self.msg.configure(text=text, fg="#4f7040")

    def submit(self):
        token = self.token.get().strip()
        p, p2 = self.login.get().strip(), self.login2.get().strip()
        if not token:
            self.msg.configure(text="请输入激活码")
            return
        if len(p) < 3 or p != p2:
            self.msg.configure(text="登录密令至少 3 个字符且两次一致")
            return
        ok, msg = lm.activate(token, p)
        if not ok:
            self.msg.configure(text=msg)
            return
        self._success()

    def _success(self):
        cb = self._on_success
        self.destroy()
        if cb:
            cb()


class LoginWindow(_AuthBase):
    """日常登录：输入登录密令 → 校验授权（机器码/到期）→ 放行。
    提供「密令管理」入口，凭主密令或恢复码进入后台。"""

    def __init__(self, root, on_success):
        super().__init__(root, "采蘑菇的小女孩 · 密令登录", 460, 330)
        self._on_success = on_success
        self._title("请输入密令进入画坊", "登录密令仅保存在本机配置文件中。")
        self.entry = self._entry()
        self.msg = self._msg()
        self._buttons([("进入画坊", self.submit, True),
                       ("密令管理", self._open_admin, False)])
        self.bind("<Return>", lambda _e: self.submit())
        self.lift()
        self.entry.focus_set()

    def submit(self):
        val = self.entry.get().strip()
        if not val:
            self.msg.configure(text="请输入密令")
            return
        if not lm.valid_login(val):
            self.msg.configure(text="密令不正确，请重试")
            self.entry.delete(0, "end")
            self.entry.focus_set()
            return
        ok, msg = lm.check_access()
        if not ok:
            hint = ""
            if ("其他设备" in msg or "不匹配" in msg) and lm.is_owner():
                hint = "（可点「密令管理」→ 重置本机激活 一键解绑）"
            self.msg.configure(text="授权校验未通过：" + msg + hint)
            return
        self._success()

    def _open_admin(self):
        AdminPanel(self, on_close_refresh=self.msg.configure)

    def _success(self):
        cb = self._on_success
        self.destroy()
        if cb:
            cb()


class AdminGate(_AuthBase):
    """管理后台门禁：主密令 或 恢复码（忘记主密令时）二选一。"""

    def __init__(self, root, on_success):
        super().__init__(root, "密令管理 · 身份验证", 460, 330)
        self._on_success = on_success
        self._title("验证管理员身份", "方式一：输入主密令　方式二：输入恢复码 + 新主密令（重置）")
        self.pwd = self._entry()
        self.rec = self._entry(show="")
        self.newpwd = self._entry()
        self.msg = self._msg()
        self._buttons([("验证进入", self.submit, True)])
        self.lift()

    def submit(self):
        pwd = self.pwd.get().strip()
        rec = self.rec.get().strip()
        new = self.newpwd.get().strip()
        if rec:
            if not new or len(new) < 3:
                self.msg.configure(text="用恢复码重置时，请填写新主密令（至少3字）")
                return
            ok, msg = lm.reset_admin_by_recovery(rec, new)
            if not ok:
                self.msg.configure(text=msg)
                return
            messagebox.showinfo(
                "主密令已重置",
                "新主密令：%s\n\n新的恢复码：%s\n\n请立即抄下新恢复码（旧恢复码已作废）。"
                % (new, lm.get_recovery()), parent=self)
            self._success()
            return
        if not pwd:
            self.msg.configure(text="请输入主密令，或用恢复码重置")
            return
        if not lm.valid_admin(pwd):
            self.msg.configure(text="主密令不正确")
            return
        self._success()

    def _success(self):
        cb = self._on_success
        self.destroy()
        if cb:
            cb()


class AdminPanel(tk.Toplevel):
    """管理后台：密令管理 + 授权签发 + 客户台账 + 客户版配置导出。"""

    def __init__(self, master, on_close_refresh=None):
        super().__init__(master)
        self.title("🍄 密令管理后台")
        self.geometry("880x620+%d+%d" % (
            max(0, (self.winfo_screenwidth() - 880) // 2),
            max(0, (self.winfo_screenheight() - 620) // 2)))
        self.configure(bg="#f6efdf")
        self._refresh_cb = on_close_refresh
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.attributes("-topmost", True)
        self._build()
        self.refresh()

    def _build(self):
        tk.Label(self, text="🍄 密令管理后台", font=(_UI_FONT, 15, "bold"),
                 fg="#6e5338", bg="#f6efdf").pack(anchor="w", padx=16, pady=(12, 6))
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        self.nb = nb

        # —— 页1：密令管理 ——
        p1 = tk.Frame(nb, bg="#fffdf5")
        nb.add(p1, text="  密令管理  ")
        tk.Label(p1, text="日常登录密令（给用户进入工具）",
                 font=(_UI_FONT, 11, "bold"),
                 fg="#6e5338", bg="#fffdf5").pack(anchor="w", padx=18, pady=(16, 4))
        self.login_pwd = tk.Entry(p1, show="*", width=40, font=(_UI_FONT, 11))
        self.login_pwd.pack(anchor="w", padx=18, ipady=4)
        tk.Button(p1, text="修改登录密令", command=self._set_login,
                  bg="#6f9455", fg="white", relief="flat",
                  font=(_UI_FONT, 10)).pack(anchor="w", padx=18, pady=8)
        tk.Frame(p1, bg="#dccbaa", height=1).pack(fill="x", padx=18, pady=10)
        # 本机激活自救：指纹算法升级/换硬件后可一键重绑，避免被锁在工具外
        tk.Label(p1, text="本机激活（开发机自救）",
                 font=(_UI_FONT, 11, "bold"),
                 fg="#6e5338", bg="#fffdf5").pack(anchor="w", padx=18, pady=(2, 4))
        self.mc_label = tk.Label(p1, text="本机机器码：%s" % lm.machine_code(),
                                 font=("Consolas", 10), fg="#8a7a62", bg="#fffdf5")
        self.mc_label.pack(anchor="w", padx=18)
        tk.Button(p1, text="重置本机激活（重绑当前机器）", command=self._rebind,
                  bg="#c9803f", fg="white", relief="flat",
                  font=(_UI_FONT, 10)).pack(anchor="w", padx=18, pady=8)
        self.rebind_msg = tk.Label(p1, text="", font=(_UI_FONT, 9),
                                   fg="#4f7040", bg="#fffdf5", wraplength=760,
                                   justify="left")
        self.rebind_msg.pack(anchor="w", padx=18)
        tk.Frame(p1, bg="#dccbaa", height=1).pack(fill="x", padx=18, pady=10)
        tk.Label(p1, text="主密令（管理员专用）",
                 font=(_UI_FONT, 11, "bold"),
                 fg="#6e5338", bg="#fffdf5").pack(anchor="w", padx=18)
        self.admin_old = tk.Entry(p1, show="*", width=40, font=(_UI_FONT, 11))
        self.admin_old.pack(anchor="w", padx=18, ipady=4, pady=(4, 0))
        self.admin_new = tk.Entry(p1, show="*", width=40, font=(_UI_FONT, 11))
        self.admin_new.pack(anchor="w", padx=18, ipady=4, pady=(4, 0))
        tk.Button(p1, text="修改主密令", command=self._change_admin,
                  bg="#faf6e8", fg="#6e5338", relief="flat",
                  font=(_UI_FONT, 10)).pack(anchor="w", padx=18, pady=8)
        tk.Label(p1, text="当前恢复码（忘记主密令时可重置，请妥善保管）",
                 font=(_UI_FONT, 9), fg="#8a7a62", bg="#fffdf5").pack(
                     anchor="w", padx=18, pady=(6, 2))
        self.rec_show = tk.Label(p1, text="", font=("Consolas", 14, "bold"),
                                 fg="#c9524f", bg="#fffdf5")
        self.rec_show.pack(anchor="w", padx=18)
        tk.Button(p1, text="显示/重新生成恢复码", command=self._regen_recovery,
                  bg="#faf6e8", fg="#6e5338", relief="flat",
                  font=(_UI_FONT, 10)).pack(anchor="w", padx=18, pady=8)
        self.msg1 = tk.Label(p1, text="", fg="#4f7040", bg="#fffdf5",
                             font=(_UI_FONT, 9), wraplength=760, justify="left")
        self.msg1.pack(anchor="w", padx=18, pady=(10, 0))

        # —— 页2：随机生成激活码 ——
        p2 = tk.Frame(nb, bg="#fffdf5")
        nb.add(p2, text="  随机生成激活码  ")
        tip = ("激活码永久有效：客户首次启动 → 填入激活码 + 自设登录密令 → 一次激活，终身使用。\n"
               "激活后会自动绑定客户本机（硬件指纹 + 系统加密），工具文件夹转发到别的电脑无法使用。\n"
               "如需更严格的一机一码，可在下方填客户机器码（客户激活页可查看）。")
        tk.Label(p2, text=tip, font=(_UI_FONT, 9), fg="#8a7a62",
                 bg="#faf6e8", justify="left", wraplength=800).pack(
                     anchor="w", padx=18, pady=14)
        # 备注（有效期固定永久，无需选择）
        row_a = tk.Frame(p2, bg="#fffdf5")
        row_a.pack(anchor="w", padx=18, pady=(4, 0))
        tk.Label(row_a, text="备注（客户名等，选填）：",
                 font=(_UI_FONT, 10), fg="#6e5338", bg="#fffdf5").pack(side="left")
        self.c_note = tk.Entry(row_a, width=30, font=(_UI_FONT, 10))
        self.c_note.pack(side="left")
        # 机器码绑定（选填）
        tk.Label(p2, text="绑定机器码（选填，留空则任意电脑可用）：",
                 font=(_UI_FONT, 10), fg="#6e5338", bg="#fffdf5").pack(
                     anchor="w", padx=18, pady=(8, 0))
        self.c_machine = tk.Entry(p2, width=46, font=(_UI_FONT, 10))
        self.c_machine.pack(anchor="w", padx=18)
        tk.Button(p2, text="🎲 随机生成激活码", command=self._issue,
                  bg="#6f9455", fg="white", relief="flat",
                  font=(_UI_FONT, 11, "bold")).pack(anchor="w", padx=18, pady=12)
        tk.Label(p2, text="生成的激活码（可连续生成，逐条发给客户）：",
                 font=(_UI_FONT, 10), fg="#6e5338", bg="#fffdf5").pack(
                     anchor="w", padx=18)
        self.token_out = tk.Text(p2, height=4, width=76, font=("Consolas", 10),
                                 bg="#faf6e8", fg="#55432e", relief="flat")
        self.token_out.pack(anchor="w", padx=18, pady=(4, 6))
        tk.Button(p2, text="复制全部激活码", command=self._copy_token,
                  bg="#faf6e8", fg="#6e5338", relief="flat",
                  font=(_UI_FONT, 10)).pack(anchor="w", padx=18, pady=(0, 4))
        self.msg2 = tk.Label(p2, text="", fg="#4f7040", bg="#fffdf5",
                             font=(_UI_FONT, 9), wraplength=760, justify="left")
        self.msg2.pack(anchor="w", padx=18, pady=6)

        # —— 页3：客户台账 ——
        p3 = tk.Frame(nb, bg="#fffdf5")
        nb.add(p3, text="  客户台账  ")
        cols = ("客户", "状态", "绑定机器码", "到期日", "签发时间", "激活时间", "授权码")
        self.tree = ttk.Treeview(p3, columns=cols, show="headings", height=14)
        widths = (100, 70, 130, 90, 120, 120, 250)
        for c, wd in zip(cols, widths):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=wd, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=14, pady=14)
        bar = tk.Frame(p3, bg="#fffdf5")
        bar.pack(fill="x", padx=14, pady=(0, 12))
        tk.Button(bar, text="刷新台账", command=self.refresh, bg="#faf6e8",
                  fg="#6e5338", relief="flat", font=(_UI_FONT, 10)).pack(
                      side="left", padx=(0, 8))
        tk.Button(bar, text="导出台账 CSV", command=self._export_csv, bg="#faf6e8",
                  fg="#6e5338", relief="flat", font=(_UI_FONT, 10)).pack(
                      side="left", padx=(0, 8))
        tk.Button(bar, text="停用选中授权", command=self._revoke, bg="#faf6e8",
                  fg="#6e5338", relief="flat", font=(_UI_FONT, 10)).pack(
                      side="left")
        tk.Button(bar, text="导出客户版配置", command=self._export_client_cfg,
                  bg="#faf6e8", fg="#6e5338", relief="flat",
                  font=(_UI_FONT, 10)).pack(side="right")
        self.msg3 = tk.Label(p3, text="", fg="#4f7040", bg="#fffdf5",
                             font=(_UI_FONT, 9), wraplength=800, justify="left")
        self.msg3.pack(anchor="w", padx=14)

    def refresh(self):
        rows = lm.list_clients()
        self.rec_show.configure(text=lm.get_recovery())
        for i in self.tree.get_children():
            self.tree.delete(i)
        for r in rows:
            exp_show = "永久" if r["expire"] == lm.PERMANENT_EXPIRE else r["expire"]
            self.tree.insert("", "end", values=(r["label"], r["status"], r["machine"],
                                                 exp_show, r["issued_at"],
                                                 r["activated_at"], r["token"]))

    def _rebind(self):
        """重绑本机激活：指纹算法升级/换硬件后自救，避免被锁在外面。"""
        if not messagebox.askyesno(
                "重置本机激活",
                "把本机授权重新绑定到当前硬件指纹？\n\n本机机器码：%s\n\n"
                "适用：换了硬件/重装系统/提示「授权绑定的是其他设备」。" % lm.machine_code(),
                parent=self):
            return
        ok, msg = lm.rebind_current_machine()
        self.rebind_msg.configure(text=msg, fg="#4f7040" if ok else "#c9524f")
        if ok:
            self.refresh()

    def _set_login(self):
        ok, msg = lm.set_login(self.login_pwd.get().strip())
        self.msg1.configure(text=msg, fg="#4f7040" if ok else "#c9524f")
        self.login_pwd.delete(0, "end")

    def _change_admin(self):
        ok, msg = lm.change_admin(self.admin_old.get().strip(), self.admin_new.get().strip())
        self.msg1.configure(text=msg, fg="#4f7040" if ok else "#c9524f")
        self.admin_old.delete(0, "end"); self.admin_new.delete(0, "end")

    def _regen_recovery(self):
        cfg = lm.load()
        cfg["admin"]["recovery"] = lm.obfuscate(lm.gen_recovery())
        lm.save(cfg)
        self.rec_show.configure(text=lm.get_recovery())
        self.msg1.configure(text="新恢复码已生成，旧恢复码作废。请抄下新码。", fg="#4f7040")

    def _issue(self):
        """一键随机生成激活码；连续生成时逐条追加，方便批量分发。"""
        ok, msg, info = lm.gen_random_code(
            self.c_note.get().strip(), self.c_machine.get().strip())
        if not ok:
            self.msg2.configure(text=msg, fg="#c9524f")
            return
        existing = self.token_out.get("1.0", "end").strip()
        self.token_out.delete("1.0", "end")
        self.token_out.insert("1.0", (existing + "\n" if existing else "") + info["token"])
        bind = info["bind_machine"] or "任意电脑"
        self.msg2.configure(text="%s · %s · 永久有效 · %s" % (
            info["label"], msg, bind), fg="#4f7040")
        self.refresh()

    def _copy_token(self):
        text = self.token_out.get("1.0", "end").strip()
        if not text:
            self.msg2.configure(text="还没有授权码", fg="#c9524f")
            return
        self.clipboard_clear(); self.clipboard_append(text)
        self.msg2.configure(text="授权码已复制到剪贴板", fg="#4f7040")

    def _revoke(self):
        sel = self.tree.selection()
        if not sel:
            self.msg3.configure(text="请先选中一条授权", fg="#c9524f")
            return
        vals = self.tree.item(sel[0], "values")
        if not messagebox.askyesno("停用授权", "确定停用「%s」的授权码？该客户将无法进入工具。" % vals[0],
                                   parent=self):
            return
        ok, msg = lm.revoke_token(vals[6])
        self.msg3.configure(text=msg, fg="#4f7040" if ok else "#c9524f")
        self.refresh()

    def _export_csv(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="导出客户台账", defaultextension=".csv",
            filetypes=[("CSV 表格", "*.csv")], initialfile="客户台账.csv")
        if not path:
            return
        ok, msg = lm.export_csv(path)
        self.msg3.configure(text=msg, fg="#4f7040" if ok else "#c9524f")

    def _export_client_cfg(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="导出客户版配置", defaultextension=".json",
            filetypes=[("JSON 配置", "*.json")], initialfile="config.client.json")
        if not path:
            return
        ok, msg = lm.export_client_config(path)
        self.msg3.configure(
            text=msg + "（把工具目录里原 config.json 换成它，客户首次启动即需授权码）",
            fg="#4f7040" if ok else "#c9524f")

    def destroy(self):
        if self._refresh_cb:
            try:
                self._refresh_cb(text="")
            except Exception:
                pass
        super().destroy()


class App:
    # —— 采蘑菇小女孩 · 水彩童话风主题 ——
    BG_WIN = "#f6efdf"      # 窗口奶油米
    BG_PANEL = "#fffdf5"    # 面板奶白
    BG_INPUT = "#fffef9"    # 输入框
    BG_PAPER = "#faf6e8"    # 纸色（日志/预览）
    BORDER = "#dccbaa"      # 浅木边框
    WOOD = "#8a6b4a"        # 木棕（标题栏）
    WOOD_DK = "#6e5338"     # 深木
    INK = "#55432e"         # 主文字深棕
    INK_SOFT = "#8a7a62"    # 次要文字
    GREEN = "#6f9455"       # 森林绿
    GREEN_DK = "#4f7040"
    GREEN_LT = "#d7e8bc"    # 选中浅绿
    RED = "#c9524f"         # 蘑菇红
    RED_HV = "#d96a66"

    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("采蘑菇小女孩的画坊 " + APP_VERSION)
        root.geometry("1280x920")
        root.minsize(1120, 800)
        self.q = queue.Queue()
        self.running = False
        self.files = []
        self.styles = load_styles()
        self.current_style = None
        self.output_dir = resolve_output_dir(load_config().get("output_dir"))
        self._apply_theme()
        self._build()
        self.refresh_presets()
        self.refresh_styles()
        root.after(120, self._poll)

    # ---------------- 主题 ----------------
    def _apply_theme(self):
        """水彩童话风 ttk 全套样式（clam 基础定制）。"""
        self.root.configure(bg=self.BG_WIN)
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        G = lambda c: self.__getattribute__(c)
        base = dict(background=self.BG_WIN, foreground=self.INK,
                    fieldbackground=self.BG_INPUT, bordercolor=self.BORDER,
                    darkcolor=self.BORDER, lightcolor=self.BG_PANEL,
                    troughcolor=self.BG_PAPER)
        st.configure(".", font=(_UI_FONT, 9), **base)
        st.configure("TFrame", background=self.BG_WIN)
        st.configure("TLabel", background=self.BG_WIN, foreground=self.INK)
        st.configure("Soft.TLabel", background=self.BG_WIN,
                     foreground=self.INK_SOFT)
        # 面板（奶白 + 浅木边框 + 木棕标题）
        st.configure("TLabelframe", background=self.BG_PANEL,
                     bordercolor=self.BORDER, relief="solid", borderwidth=1)
        st.configure("TLabelframe.Label", background=self.BG_PANEL,
                     foreground=self.WOOD, font=(_UI_FONT, 9, "bold"))
        st.configure("Panel.TFrame", background=self.BG_PANEL)
        st.configure("Panel.TLabel", background=self.BG_PANEL)
        st.configure("Panel.Soft.TLabel", background=self.BG_PANEL,
                     foreground=self.INK_SOFT)
        # 按钮
        st.configure("TButton", background="#efe7d2", foreground=self.INK,
                     bordercolor=self.BORDER, darkcolor="#d9cdb0",
                     lightcolor="#f7f1e0", relief="raised", focalthickness=0,
                     padding=(10, 4))
        st.map("TButton", background=[("pressed", "#e0d6bd"),
                                      ("active", "#f7f0da")],
               foreground=[("disabled", "#b0a48c")])
        st.configure("Accent.TButton", background=self.RED,
                     foreground="#fffdf5", font=(_UI_FONT, 10, "bold"),
                     padding=(18, 6))
        st.map("Accent.TButton", background=[("pressed", "#a93e3b"),
                                             ("active", self.RED_HV),
                                             ("disabled", "#ddb0ae")],
               foreground=[("disabled", "#f7e4e3")])
        st.configure("Green.TButton", background=self.GREEN,
                     foreground="#fffdf5", font=(_UI_FONT, 9, "bold"))
        st.map("Green.TButton", background=[("pressed", self.GREEN_DK),
                                            ("active", "#7ea565"),
                                            ("disabled", "#b7c9a4")],
               foreground=[("disabled", "#eef3e5")])
        # 单选/复选
        for k in ("TRadiobutton", "TCheckbutton"):
            st.configure(k, background=self.BG_WIN, foreground=self.INK,
                         focuscolor=self.GREEN, indicatorcolor=self.BG_INPUT,
                         bordercolor=self.BORDER, darkcolor=self.BORDER,
                         lightcolor=self.BG_PANEL)
            st.map(k, background=[("active", self.BG_WIN)],
                   indicatorcolor=[("selected", self.GREEN),
                                   ("pressed", self.GREEN)])
        # 面板内的单选/复选（奶白底）
        st.configure("Panel.TRadiobutton", background=self.BG_PANEL)
        st.configure("Panel.TCheckbutton", background=self.BG_PANEL)
        st.map("Panel.TRadiobutton", background=[("active", self.BG_PANEL)])
        st.map("Panel.TCheckbutton", background=[("active", self.BG_PANEL)])
        # 输入框 / 下拉 / 微调
        st.configure("TEntry", fieldbackground=self.BG_INPUT,
                     foreground=self.INK, insertcolor=self.WOOD_DK,
                     bordercolor=self.BORDER, lightcolor=self.BG_INPUT,
                     darkcolor=self.BORDER)
        st.map("TEntry", lightcolor=[("focus", self.GREEN)])
        st.configure("TCombobox", fieldbackground=self.BG_INPUT,
                     background="#efe7d2", foreground=self.INK,
                     arrowcolor=self.WOOD_DK, bordercolor=self.BORDER,
                     lightcolor=self.BG_INPUT, darkcolor=self.BORDER)
        st.map("TCombobox", fieldbackground=[("readonly", self.BG_INPUT)],
               foreground=[("disabled", "#b0a48c")])
        st.configure("TSpinbox", fieldbackground=self.BG_INPUT,
                     background="#efe7d2", foreground=self.INK,
                     arrowcolor=self.WOOD_DK, bordercolor=self.BORDER,
                     lightcolor=self.BG_INPUT, darkcolor=self.BORDER)
        # 滚动条（浅木槽 + 木棕滑块）
        st.configure("Vertical.TScrollbar", background="#e6dcc3",
                     troughcolor=self.BG_PAPER, bordercolor=self.BG_PAPER,
                     arrowcolor=self.WOOD, darkcolor="#e6dcc3",
                     lightcolor="#e6dcc3")
        st.configure("Horizontal.TScrollbar", background="#e6dcc3",
                     troughcolor=self.BG_PAPER, bordercolor=self.BG_PAPER,
                     arrowcolor=self.WOOD, darkcolor="#e6dcc3",
                     lightcolor="#e6dcc3")

    def _soft(self, text, master=None, panel=False):
        """次要说明文字快捷构造。"""
        style = "Panel.Soft.TLabel" if panel else "Soft.TLabel"
        return ttk.Label(master, text=text, style=style)

    # ---------------- 界面 ----------------
    def _build(self):
        # ===== 顶部标题栏（木质横幅）=====
        header = tk.Frame(self.root, bg=self.WOOD, height=46)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="🍄", bg=self.WOOD, fg="#f7f1e0",
                 font=(_EMOJI_FONT, 15)).pack(side="left", padx=(14, 6))
        tk.Label(header, text="采蘑菇小女孩的画坊", bg=self.WOOD, fg="#f9f3e3",
                 font=(_UI_FONT, 13, "bold")).pack(side="left")
        tk.Label(header, text=APP_VERSION, bg=self.WOOD, fg="#c9b88f",
                 font=(_UI_FONT, 9)).pack(side="left", padx=(7, 0))
        # 中央艺术字祝福语：行楷/楷体按平台回落（Windows=华文行楷/楷体，
        # macOS=Xingkai SC 行楷-简/Kaiti SC 楷体-简），大号暖金
        import tkinter.font as _tkfont
        _fams = set(_tkfont.families())
        if "华文行楷" in _fams:
            _art = "华文行楷"
        elif "Xingkai SC" in _fams:
            _art = "Xingkai SC"
        elif "Kaiti SC" in _fams:
            _art = "Kaiti SC"
        else:
            _art = "楷体"
        tk.Label(header, text="今天也要开心采图哦 ✿", bg=self.WOOD,
                 fg="#f3e6bd", font=(_art, 20)).place(
            relx=0.5, rely=0.5, anchor="center")

        main = ttk.Frame(self.root)
        main.pack(fill="both", expand=True)

        # ===== 左侧：风格收集册 =====
        left = ttk.Frame(main)
        left.pack(side="left", fill="y", padx=(10, 6), pady=8)

        # —— 风格收集册 ——
        style_box = ttk.LabelFrame(left, text=" 🎨 风格收集册（选中即套用画风） ")
        style_box.pack(fill="both", expand=True)
        tags = ttk.Frame(style_box, style="Panel.TFrame")
        tags.pack(fill="x", padx=6, pady=(6, 2))
        self.tag_var = tk.StringVar(value="全部")
        # 10+ 个标签分两行网格排布，避免左侧栏被撑宽挤压右区
        for i, t in enumerate(["全部"] + STYLE_TAGS):
            ttk.Radiobutton(tags, text=t, value=t, variable=self.tag_var,
                            style="Panel.TRadiobutton",
                            command=self.refresh_styles).grid(
                                row=i // 6, column=i % 6, sticky="w", padx=(0, 4))
        srow = ttk.Frame(style_box, style="Panel.TFrame")
        srow.pack(fill="x", padx=6, pady=(2, 4))
        ttk.Label(srow, text="搜索", style="Panel.TLabel").pack(side="left")
        self.search = tk.StringVar()
        ent = ttk.Entry(srow, textvariable=self.search, width=20)
        ent.pack(side="left", fill="x", expand=True, padx=(4, 0))
        ent.bind("<KeyRelease>", lambda _e: self.refresh_styles())
        self.style_list = tk.Listbox(
            style_box, width=32, height=9, exportselection=False,
            font=(_UI_FONT, 9), relief="flat",
            background=self.BG_INPUT, foreground=self.INK,
            selectbackground=self.GREEN_LT, selectforeground=self.GREEN_DK,
            highlightthickness=1, highlightbackground=self.BORDER,
            highlightcolor=self.GREEN, activestyle="none")
        self.style_list.pack(fill="both", expand=True, padx=6, pady=(0, 4))
        self.style_list.bind("<<ListboxSelect>>", lambda _e: self.on_style_select())
        self.style_preview = tk.Text(style_box, height=4, wrap="word",
                                     font=(_UI_FONT, 8),
                                     background=self.BG_PAPER, foreground=self.INK_SOFT,
                                     relief="flat", highlightthickness=0)
        self.style_preview.pack(fill="x", padx=6)
        self.style_preview.configure(state="disabled")
        brow = ttk.Frame(style_box, style="Panel.TFrame")
        brow.pack(fill="x", padx=6, pady=(4, 6))
        ttk.Button(brow, text="清除已选风格", width=13,
                   command=self.clear_style).pack(side="left")
        self.style_count = ttk.Label(brow, text="", style="Panel.Soft.TLabel")
        self.style_count.pack(side="left", padx=(10, 0))

        # ===== 右侧：功能区 =====
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)

        # 模式切换行
        mrow = ttk.Frame(right)
        mrow.pack(fill="x", padx=12, pady=(8, 0))
        ttk.Label(mrow, text="模式：").pack(side="left")
        self.mode = tk.StringVar(value="normal")
        ttk.Radiobutton(mrow, text="普通生图", value="normal", variable=self.mode,
                        command=self.switch_mode).pack(side="left")
        ttk.Radiobutton(mrow, text="剧集模板（人物/场景/道具）", value="drama",
                        variable=self.mode,
                        command=self.switch_mode).pack(side="left", padx=(8, 0))
        ttk.Radiobutton(mrow, text="角色资产（设定图四视图）", value="char", variable=self.mode,
                        command=self.switch_mode).pack(side="left", padx=(8, 0))
        self.batch = tk.BooleanVar(value=False)
        self.batch_cb = ttk.Checkbutton(mrow, text="批量模式（每行一条，忽略数量）",
                                        variable=self.batch)
        self.batch_cb.pack(side="left", padx=(16, 0))

        # 预设行（普通模式显示）
        self.prow = ttk.Frame(right)
        prow = self.prow
        prow.pack(fill="x", padx=12, pady=(6, 0))
        ttk.Label(prow, text="预设：").pack(side="left")
        self.preset = ttk.Combobox(prow, width=22, state="readonly")
        self.preset.pack(side="left", padx=(4, 6))
        ttk.Button(prow, text="载入", width=6, command=self.load_preset).pack(side="left")
        ttk.Button(prow, text="存为预设", width=8, command=self.save_preset).pack(side="left", padx=(6, 0))
        ttk.Button(prow, text="删除", width=6, command=self.del_preset).pack(side="left", padx=(6, 14))
        ttk.Label(prow, text="图片命名").pack(side="left")
        self.name_entry = ttk.Entry(prow, width=10)
        self.name_entry.pack(side="left", padx=(4, 0))
        self._soft("（如：张三，下载自动改名）", prow).pack(side="left", padx=(2, 0))

        # 角色表单（默认隐藏，放在预设行与提示词之间）
        _lvals, _llabels = ltm.choices()
        self.layout_cb_index = tk.IntVar(value=0)
        self.char_frame = ttk.LabelFrame(right, text=" 🧒 角色表单（填关键项即可，其余留空） ")
        grid = ttk.Frame(self.char_frame, style="Panel.TFrame")
        grid.pack(fill="x", padx=6, pady=(4, 2))
        self.fields = {}
        spec = [
            ("name", "角色名称", "entry", "林岚"),
            ("gender", "性别", ("combo", cb.GENDERS), ""),
            ("age", "年龄段", "entry", "38岁"),
            ("occupation", "身份/职业", "entry", "骑士"),
            ("physique", "体型", "entry", ""),
            ("hair", "发型发色", "entry", "深棕色编发"),
            ("face", "面部特征", "entry", "左眉有一道愈合旧疤"),
            ("expression", "表情气质", "entry", "表情沉静"),
            ("outfit", "服装描述", "wide", "结构实用的钢制盔甲与酒红色披风"),
            ("color", "服装主色", "entry", "酒红"),
            ("accessories", "配饰/道具（含左右）", "wide", "角色自身左腰佩一把带鞘长剑"),
            ("background", "背景/场景（留空=浅灰棚拍）", "entry", ""),
            ("style", "画风", ("combo", cb.STYLES), ""),
            ("style_custom", "自定义画风描述", "entry", ""),
            ("intensity", "设计强度", ("combo", cb.INTENSITIES), ""),
            ("extra", "补充要求", "entry", ""),
        ]
        for i, (key, label, kind, sample) in enumerate(spec):
            r_, c_ = divmod(i, 2)
            ttk.Label(grid, text=label, style="Panel.TLabel").grid(
                row=r_, column=c_ * 2, sticky="e", padx=(0, 4), pady=2)
            if kind in ("entry", "wide"):
                wgt = ttk.Entry(grid, width=(36 if kind == "wide" else 20))
                if sample:
                    wgt.insert(0, sample)
            else:
                wgt = ttk.Combobox(grid, width=(34 if kind == "wide" else 18),
                                   values=kind[1], state="readonly")
            wgt.grid(row=r_, column=c_ * 2 + 1, sticky="w", pady=2)
            self.fields[key] = wgt
        for c_ in (1, 3):
            grid.columnconfigure(c_, weight=1)
        self.fields["style"].set("电影感3D")
        self.fields["intensity"].set("鲜明")

        # 组装按钮行
        arow = ttk.Frame(self.char_frame, style="Panel.TFrame")
        arow.pack(fill="x", padx=6, pady=(2, 4))
        ttk.Button(arow, text="粘贴识别填表", command=self.paste_extract).pack(side="left")
        self._soft("← 先在外部复制一段人物描述，点此自动识别并填写（再点①组装）",
                   arow, panel=True).pack(side="left", padx=(8, 0))
        ttk.Button(arow, text="① 组装角色提示词", style="Green.TButton",
                   command=self.assemble_character).pack(side="left", padx=(12, 0))
        self.char_stat = ttk.Label(arow, text="", style="Panel.Soft.TLabel")
        self.char_stat.pack(side="left", padx=(10, 0))
        self.follow_char = tk.BooleanVar(value=True)
        ttk.Checkbutton(arow, text="跟随左区风格库", style="Panel.TCheckbutton",
                        variable=self.follow_char).pack(side="right")
        self.layout_char_cb = ttk.Combobox(arow, width=22, state="readonly", values=_llabels)
        self.layout_char_cb.current(0)
        self.layout_char_cb.pack(side="right", padx=(8, 10))
        self.layout_char_cb.bind("<<ComboboxSelected>>",
                                 lambda _e: self._on_layout_change(self.layout_char_cb))
        ttk.Label(arow, text="展板版式：", style="Panel.TLabel").pack(side="right")
        self._soft("组装后自动填入下方提示词（可手动微调），画幅自动按版式设置，点「开始生成」即可出图。",
                   self.char_frame, panel=True).pack(anchor="w", padx=8, pady=(0, 2))

        # 剧集模板表单（默认隐藏，与角色表单同一位置）
        self.drama_frame = ttk.LabelFrame(right, text=" 📖 剧集模板（神魔修仙剧 · 十二套设定图 + 资产提取） ")
        krow = ttk.Frame(self.drama_frame, style="Panel.TFrame")
        krow.pack(fill="x", padx=6, pady=(4, 2))
        ttk.Label(krow, text="模板：", style="Panel.TLabel").pack(side="left")
        self.drama_kind = ttk.Combobox(krow, width=30, state="readonly",
                                       values=[db.TPL[k]["label"] for k in db.TPL_ORDER])
        self.drama_kind.set(db.TPL[db.TPL_ORDER[0]]["label"])
        self.drama_kind.pack(side="left", padx=(4, 12))
        self.drama_kind.bind("<<ComboboxSelected>>", self._on_drama_kind_picked)
        # 识别填表是否按判定结果切换模板：用户手动选过模板后自动锁定，
        # 避免「已选场景多机位设定板 → 粘贴识别 → 跳到内景」。
        self.auto_switch_kind = tk.BooleanVar(value=True)
        self._kind_user_picked = False
        self.shibao = tk.BooleanVar(value=True)
        self.shibao_cb = ttk.Checkbutton(krow, text="中式神怪十要素保底",
                                         style="Panel.TCheckbutton",
                                         variable=self.shibao)
        self.shibao_cb.pack(side="left")
        self.realism = tk.BooleanVar(value=False)
        self.realism_cb = ttk.Checkbutton(krow, text="真人质感增强", style="Panel.TCheckbutton",
                                          variable=self.realism)
        self.realism_cb.pack(side="left", padx=(10, 0))
        self.follow_style = tk.BooleanVar(value=True)
        ttk.Checkbutton(krow, text="跟随左区风格库", style="Panel.TCheckbutton",
                        variable=self.follow_style).pack(side="left", padx=(10, 0))
        ttk.Checkbutton(krow, text="识别后自动切换模板", style="Panel.TCheckbutton",
                        variable=self.auto_switch_kind).pack(side="left", padx=(10, 0))
        ttk.Label(krow, text="展板版式：", style="Panel.TLabel").pack(side="left", padx=(10, 0))
        self.layout_cb = ttk.Combobox(krow, width=26, state="readonly", values=_llabels)
        self.layout_cb.current(0)
        self.layout_cb.pack(side="left", padx=(2, 0))
        self.layout_cb.bind("<<ComboboxSelected>>",
                            lambda _e: self._on_layout_change(self.layout_cb))
        self.drama_layout_label = ttk.Label(krow, text="", style="Panel.Soft.TLabel")
        self.drama_layout_label.pack(side="left", padx=(4, 0))
        ttk.Button(krow, text="粘贴识别填表", command=self.paste_extract_drama).pack(side="right")
        self._soft("（按判定或锁定模板填表）", krow, panel=True).pack(side="right", padx=(4, 6))
        self.dform_grid = ttk.Frame(self.drama_frame, style="Panel.TFrame")
        self.dform_grid.pack(fill="x", padx=6, pady=(2, 2))
        arow2 = ttk.Frame(self.drama_frame, style="Panel.TFrame")
        arow2.pack(fill="x", padx=6, pady=(2, 4))
        ttk.Button(arow2, text="② 组装模板提示词", style="Green.TButton",
                   command=self.assemble_drama).pack(side="left")
        ttk.Button(arow2, text="⚡ 资产提取",
                   command=self.paste_extract_asset).pack(side="left", padx=(12, 0))
        self._soft("← 复制一段简短资产描述（如：一把冰霜长剑，寒光凛凛），"
                   "点此自动选资产模板并扩写填表",
                   arow2, panel=True).pack(side="left", padx=(8, 0))
        self.drama_stat = ttk.Label(arow2, text="", style="Panel.Soft.TLabel")
        self.drama_stat.pack(side="right", padx=(0, 8))
        self._soft("表单填空 → 组装 → 生成；图片自动按名称字段命名（同名自动加序号），只保存清晰版本。",
                   self.drama_frame, panel=True).pack(anchor="w", padx=8, pady=(0, 2))
        self.dfields = {}
        self.rebuild_drama_form()

        # 提示词
        top = ttk.Frame(right)
        top.pack(fill="x", padx=12, pady=(6, 2))
        trow = ttk.Frame(top)
        trow.pack(fill="x")
        ttk.Label(trow, text="✨ 提示词：").pack(side="left")
        ttk.Button(trow, text="🗑 一键清空", command=self.clear_prompt).pack(
            side="left", padx=(8, 0))
        self.style_state = ttk.Label(trow, text="（未选风格，直接使用下方提示词）",
                                     foreground=self.INK_SOFT)
        self.style_state.pack(side="left", padx=(8, 0))
        self.use_style = tk.BooleanVar(value=True)
        ttk.Checkbutton(trow, text="套用风格库前缀", variable=self.use_style,
                        command=self.update_style_state).pack(side="right")
        self.prompt = tk.Text(top, height=5, wrap="word", font=(_UI_FONT, 10),
                              background=self.BG_INPUT, foreground=self.INK,
                              insertbackground=self.WOOD_DK, relief="flat",
                              highlightthickness=1, highlightbackground=self.BORDER,
                              highlightcolor=self.GREEN, padx=6, pady=4)
        self.prompt.pack(fill="x")
        self.prompt.insert("1.0", "一只橘猫坐在窗台上看雪，写实摄影风格")

        # 生成设置（参数 + 账号池合并面板）
        settings = ttk.LabelFrame(right, text=" ⚙️ 生成设置 ")
        settings.pack(fill="x", padx=12, pady=(5, 0))
        row = ttk.Frame(settings, style="Panel.TFrame")
        row.pack(fill="x", padx=8, pady=(4, 2))
        ttk.Label(row, text="画幅", style="Panel.TLabel").pack(side="left")
        self.ratio = ttk.Combobox(row, values=RATIOS, width=6, state="readonly")
        self.ratio.set("16:9")
        self.ratio.pack(side="left", padx=(4, 16))
        ttk.Label(row, text="数量", style="Panel.TLabel").pack(side="left")
        self.count = ttk.Spinbox(row, from_=1, to=4, width=4)
        self.count.set(1)
        self.count.pack(side="left", padx=(4, 16))
        self.enhance = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="生成后自动变清晰", style="Panel.TCheckbutton",
                        variable=self.enhance).pack(side="left", padx=(0, 16))
        self.transparent = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="透明背景", style="Panel.TCheckbutton",
                        variable=self.transparent).pack(side="left")

        # 账号池行
        accrow = ttk.Frame(settings, style="Panel.TFrame")
        accrow.pack(fill="x", padx=8, pady=(2, 2))
        ttk.Label(accrow, text="账号池", style="Panel.TLabel").pack(side="left")
        self.account_cb = ttk.Combobox(accrow, width=14, state="readonly")
        self.account_cb.pack(side="left", padx=(4, 8))
        ttk.Button(accrow, text="添加账号", width=8, command=self.add_account).pack(side="left")
        ttk.Button(accrow, text="删除", width=5, command=self.del_account).pack(side="left", padx=(6, 0))
        ttk.Button(accrow, text="检查登录", width=8, command=self.check_account).pack(side="left", padx=(6, 0))
        self.auto_switch = tk.BooleanVar(value=True)
        ttk.Checkbutton(accrow, text="额度用尽自动切换下一个账号", style="Panel.TCheckbutton",
                        variable=self.auto_switch).pack(side="left", padx=(14, 0))
        self.refresh_accounts()

        # 图片保存位置行（可粘贴路径回车生效，或浏览选择；持久化到 config.json）
        outrow = ttk.Frame(settings, style="Panel.TFrame")
        outrow.pack(fill="x", padx=8, pady=(0, 6))
        ttk.Label(outrow, text="保存位置", style="Panel.TLabel").pack(side="left")
        self.output_entry = ttk.Entry(outrow)
        self.output_entry.insert(0, str(self.output_dir))
        self.output_entry.pack(side="left", fill="x", expand=True, padx=(4, 6))
        self.output_entry.bind("<Return>", lambda _e: self.apply_output_dir())
        self.output_entry.bind("<FocusOut>", lambda _e: self.apply_output_dir())
        ttk.Button(outrow, text="浏览…", width=7,
                   command=self.choose_output_dir).pack(side="left")

        # 按钮行
        btns = ttk.Frame(right)
        btns.pack(fill="x", padx=12, pady=(6, 2))
        self.go = ttk.Button(btns, text="🍄 开始生成", style="Accent.TButton",
                             command=self.start)
        self.go.pack(side="left")
        self.silent = tk.BooleanVar(value=True)
        ttk.Checkbutton(btns, text="后台静默执行（不弹浏览器窗口）",
                        variable=self.silent).pack(side="left", padx=(12, 0))
        ttk.Button(btns, text="打开保存位置", command=self.open_folder).pack(side="right")
        ttk.Button(btns, text="打开选中图片", command=self.open_selected).pack(side="right", padx=(0, 8))
        self.status = ttk.Label(btns, text="就绪", foreground=self.GREEN_DK)
        self.status.pack(side="left", padx=(14, 0))

        # 工作日志
        logbox = ttk.LabelFrame(right, text=" 🌱 工作日志 ")
        logbox.pack(fill="both", expand=True, padx=12, pady=(2, 2))
        self.log = scrolledtext.ScrolledText(logbox, height=4, state="disabled",
                                             font=("Consolas", 9), wrap="word",
                                             background=self.BG_PAPER,
                                             foreground="#6b5a44",
                                             relief="flat",
                                             highlightthickness=0)
        self.log.pack(fill="both", expand=True, padx=2, pady=2)

        # 结果列表
        lst = ttk.LabelFrame(right, text=" 🖼️ 采到的图（双击打开） ")
        lst.pack(fill="x", padx=12, pady=(2, 4))
        self.listbox = tk.Listbox(lst, height=2, font=(_UI_FONT, 9),
                                  relief="flat", background=self.BG_INPUT,
                                  foreground=self.INK,
                                  selectbackground=self.GREEN_LT,
                                  selectforeground=self.GREEN_DK,
                                  highlightthickness=1,
                                  highlightbackground=self.BORDER,
                                  highlightcolor=self.GREEN, activestyle="none")
        self.listbox.pack(fill="x", padx=2, pady=2)
        self.listbox.bind("<Double-Button-1>", lambda _e: self.open_selected())

        # 进度条（采蘑菇小女孩，窗口最底部）
        self.progress = MushroomProgress(right, height=92)
        self.progress.pack(fill="x", padx=12, pady=(0, 10))
        self.phase_info = None          # ((i, total, phase), 开始时间)

    # ---------------- 模式切换 ----------------
    def switch_mode(self):
        mode = self.mode.get()
        if mode != "normal":
            self.batch.set(False)   # 批量仅普通生图模式支持，切换时复位
        if mode == "drama":
            self.prow.pack_forget()
            self.batch_cb.pack_forget()
            self.char_frame.pack_forget()
            self.drama_frame.pack(fill="x", padx=12, pady=(6, 0), before=self.prompt.master)
        elif mode == "char":
            self.prow.pack_forget()
            self.batch_cb.pack_forget()
            self.drama_frame.pack_forget()
            self.char_frame.pack(fill="x", padx=12, pady=(6, 0), before=self.prompt.master)
        else:
            self.drama_frame.pack_forget()
            self.char_frame.pack_forget()
            self.prow.pack(fill="x", padx=12, pady=(6, 0), before=self.prompt.master)
            self.batch_cb.pack(side="left", padx=(16, 0))
        names = {"normal": "普通生图", "drama": "剧集模板（神魔修仙剧七套设定图）",
                 "char": "角色资产（设定图四视图）"}
        self.log_write("[模式] %s\n" % names[mode])

    # ---------------- 风格库 ----------------
    def refresh_styles(self):
        tag = self.tag_var.get()
        kw = self.search.get().strip()
        rows = [s for s in self.styles if tag == "全部" or s["tag"] == tag]
        if kw:
            rows = [s for s in rows if kw.lower() in s["name"].lower()]
        self.style_list.delete(0, "end")
        for s in rows:
            self.style_list.insert("end", s["name"])
        self._visible_styles = rows
        self.style_count.configure(text="共 %d 个" % len(rows))
        self.current_style = None
        self._show_preview(None)
        self.update_style_state()

    def on_style_select(self):
        sel = self.style_list.curselection()
        if not sel:
            return
        self.current_style = self._visible_styles[sel[0]]
        self._show_preview(self.current_style)
        self.update_style_state()
        self._auto_reassemble()

    def _auto_reassemble(self):
        """选择/清除风格后，剧集模板与角色资产模式若勾选了「跟随左区风格库」，
        立即用当前表单自动重新组装，提示词随之完整切换为所选风格（所见即所得，
        无需再手动点组装；普通模式不受影响）。"""
        mode = self.mode.get()
        try:
            if mode == "drama" and self.follow_style.get():
                self.assemble_drama()
            elif mode == "char" and self.follow_char.get():
                self.assemble_character()
        except Exception as exc:
            self.log_write("[提示] 自动重新组装失败：%s\n" % exc)

    def _on_layout_change(self, source=None):
        """切换展板版式：同步索引与两个面板的下拉，并立即自动重新组装。"""
        if source is not None:
            self.layout_cb_index.set(source.current())
        idx = self.layout_cb_index.get()
        try:
            self.layout_cb.current(idx)
        except tk.TclError:
            pass
        try:
            self.layout_char_cb.current(idx)
        except tk.TclError:
            pass
        self._auto_reassemble()

    def _show_preview(self, style):
        self.style_preview.configure(state="normal")
        self.style_preview.delete("1.0", "end")
        if style:
            remark = style["remark"] or "（该风格无提示词内容）"
            self.style_preview.insert("1.0", remark[:160] + ("…" if len(remark) > 160 else ""))
        else:
            self.style_preview.insert("1.0", "点击选择风格后，这里显示风格提示词预览。")
        self.style_preview.configure(state="disabled")

    def clear_style(self):
        self.current_style = None
        self.style_list.selection_clear(0, "end")
        self._show_preview(None)
        self.update_style_state()
        self._auto_reassemble()

    def clear_prompt(self):
        """一键清空提示词框，方便直接粘贴下一条提示词。

        只清提示词文本，不动风格选择与「套用风格库前缀」勾选——
        下一张图是否套风格由用户自行决定。
        """
        self.prompt.delete("1.0", "end")
        self.status.configure(
            text="提示词已清空，可直接粘贴下一条；风格设置保持不变",
            foreground="#8a7a62")

    def update_style_state(self):
        if self.current_style and self.use_style.get():
            mode = self.mode.get() if hasattr(self, "mode") else "normal"
            if mode in ("drama", "char"):
                tip = "组装时自动注入提示词最前方（选择风格即自动重新组装）"
            else:
                tip = "生图时自动加为前缀"
            self.style_state.configure(
                text="（套用风格：%s，%s）" % (self.current_style["name"], tip),
                foreground="#0a7d32")
        elif self.current_style:
            self.style_state.configure(text="（已选风格 %s，但未启用前缀）" % self.current_style["name"],
                                       foreground="#a15c00")
        else:
            self.style_state.configure(text="（未选风格，直接使用下方提示词）", foreground="#8a7a62")

    def _final_prompt(self, raw: str) -> str:
        s = raw.strip()
        if s.startswith("风格定义【"):
            # 组装时已注入完整风格定义块，不再重复拼接前缀
            return s
        if self.current_style and self.use_style.get():
            prefix = (self.current_style["remark"] or "").strip()
            if prefix:
                name = (self.current_style["name"] or "").strip() or "未命名"
                name = name.replace("【", "").replace("】", "")
                return "风格定义【%s】：\n%s\n\n%s" % (name, prefix, s)
        return s

    # ---------------- 提示词预设 ----------------
    def refresh_presets(self, select=None):
        names = [p["name"] for p in load_prompts()]
        self.preset["values"] = names
        if select and select in names:
            self.preset.set(select)
        elif self.preset.get() not in names:
            self.preset.set("")

    def load_preset(self):
        name = self.preset.get()
        if not name:
            messagebox.showinfo("提示", "请先在下拉框选择一个预设")
            return
        for p in load_prompts():
            if p["name"] == name:
                self.prompt.delete("1.0", "end")
                self.prompt.insert("1.0", p["text"])
                return

    def save_preset(self):
        text = self.prompt.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("提示", "提示词为空，无法保存")
            return
        name = simpledialog.askstring("存为预设", "预设名称：", parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()
        items = load_prompts()
        for p in items:
            if p["name"] == name:
                p["text"] = text
                break
        else:
            items.append({"name": name, "text": text})
        save_prompts(items)
        self.refresh_presets(select=name)

    def del_preset(self):
        name = self.preset.get()
        if not name:
            messagebox.showinfo("提示", "请先在下拉框选择要删除的预设")
            return
        if not messagebox.askyesno("删除预设", "确定删除预设「%s」？" % name):
            return
        save_prompts([p for p in load_prompts() if p["name"] != name])
        self.refresh_presets()

    # ---------------- 剧集模板 ----------------
    def _drama_kind_key(self):
        lbl = self.drama_kind.get()
        for k in db.TPL_ORDER:
            if db.TPL[k]["label"] == lbl:
                return k
        return "character"

    def _on_drama_kind_picked(self, _event=None):
        """用户手动选模板：重建表单并自动锁定，识别填表不再跳到别的模板。"""
        self.rebuild_drama_form()
        self._kind_user_picked = True
        self.auto_switch_kind.set(False)
        self.log_write("[模板] 已手动选择「%s」，识别填表将锁定此模板"
                       "（如需自动判定切换，请勾选「识别后自动切换模板」）\n" %
                       self.drama_kind.get())

    def rebuild_drama_form(self):
        """按所选模板类型重建表单字段。"""
        tpl = db.TPL[self._drama_kind_key()]
        for w in self.dform_grid.winfo_children():
            w.destroy()
        self.dfields = {}
        for i, (fkey, label, default) in enumerate(tpl["fields"]):
            r_, c_ = divmod(i, 2)
            ttk.Label(self.dform_grid, text=label, style="Panel.TLabel").grid(
                row=r_, column=c_ * 2, sticky="e", padx=(0, 4), pady=2)
            e = ttk.Entry(self.dform_grid, width=(46 if len(default) > 24 else 22))
            e.insert(0, default)
            e.grid(row=r_, column=c_ * 2 + 1, sticky="w", pady=2)
            self.dfields[fkey] = e
        self.realism_cb.configure(state=("normal" if tpl.get("realism") else "disabled"))
        # 资产提取三套模板使用专属质感段，「十要素保底」勾选无效 → 禁用
        self.shibao_cb.configure(state=("disabled" if tpl.get("asset") else "normal"))
        # 展板版式仅人物模板可用：其他类型回退标准展板并禁用下拉
        is_char = self._drama_kind_key() == "character"
        if not is_char:
            self.layout_cb_index.set(0)
            self.layout_cb.current(0)
            self.layout_char_cb.current(0)
        self.layout_cb.configure(state=("readonly" if is_char else "disabled"))
        self.drama_layout_label.configure(
            text="" if is_char else "（展板版式仅「人物设定」模板可选）")
        for c_ in (1, 3):
            self.dform_grid.columnconfigure(c_, weight=1)
        self.drama_stat.configure(text="")

    def _style_block(self) -> str:
        """当前启用风格的完整定义块；组装时注入提示词最前方，切换风格
        重新组装即完整替换为所选风格的内容（所见即所得）。"""
        if self.current_style and self.use_style.get():
            remark = (self.current_style["remark"] or "").strip()
            if remark:
                name = (self.current_style["name"] or "").strip() or "未命名"
                name = name.replace("【", "").replace("】", "")  # 风格名自带【分类】前缀，剥掉防嵌套
                return "风格定义【%s】：\n%s\n\n" % (name, remark)
        return ""

    def _follow_name(self, want: bool) -> str:
        """勾选「跟随左区风格库」时取当前风格名；未选风格则记日志并降级。"""
        if not want:
            return None
        if self.current_style and self.use_style.get() and \
                (self.current_style["remark"] or "").strip():
            return (self.current_style["name"] or "").strip() or None
        self.log_write("[提示] 勾选了「跟随左区风格库」，但左区未选择风格"
                       "（或未启用前缀/风格无内容），本次按模板内置风格组装\n")
        return None

    def assemble_drama(self):
        key = self._drama_kind_key()
        form = {k: w.get().strip() for k, w in self.dfields.items()}
        follow = self._follow_name(bool(self.follow_style.get()))
        lkey = self._layout_key_for(key)
        res = db.assemble(key, form, shibao=bool(self.shibao.get()),
                          realism=bool(self.realism.get()), follow_style=follow,
                          layout_key=lkey)
        text = self._style_block() + res["positive"] if follow else res["positive"]
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", text)
        self.ratio.set(res.get("ratio") or "16:9")
        self.drama_stat.configure(text="%d 字（预算 4000）｜图片命名：%s" % (
            len(text), res["name"] or "未填名称，将用时间戳"))
        ltxt = ("，展板版式「%s」" % self.layout_cb_text()) if lkey not in ("standard", None) else ""
        self.log_write("[剧集模板] %s 已组装：%s（画幅 %s，命名 %s%s%s）\n" % (
            db.TPL[key]["label"], res["name"] or "未命名", res.get("ratio") or "16:9",
            res["name"] or "时间戳",
            "，风格跟随「%s」" % follow if follow else "", ltxt))

    def _layout_cb_text(self):
        """展板版式下拉当前显示文本（取「：」前的版式名）。"""
        v = (self.layout_cb.get() or "").strip()
        return v.split("：", 1)[0] if v else "标准展板"

    def _layout_key_for(self, kind_key):
        """当前展板版式 key；仅剧集人物模板与角色资产模式适用。"""
        if self.mode.get() == "drama" and kind_key != "character":
            return "standard"
        vals, _labels = ltm.choices()
        idx = self.layout_cb_index.get()
        return vals[idx] if 0 <= idx < len(vals) else "standard"

    def paste_extract_drama(self):
        """读取剪贴板中的元素描述，自动判定模板类别并填写剧集模板表单。"""
        try:
            text = (self.root.clipboard_get() or "").strip()
        except tk.TclError:
            text = ""
        if not text:
            messagebox.showinfo(
                "智能识别",
                "剪贴板没有文本。\n\n请先复制一段元素描述（人物/场景/道具/神兽/"
                "群像均可），例如：\n火尖枪，赤黑细长枪身覆盖盘龙纹，三棱枪锋锐利"
                "修长，鎏金箍衔接暗红枪缨\n\n然后点「粘贴识别填表」。")
            return
        locked = not bool(self.auto_switch_kind.get())
        cur_key = self._drama_kind_key()
        res = de.extract(text, kind_override=(cur_key if locked else None))
        if not res["matched"]:
            messagebox.showwarning(
                "智能识别",
                "没有从描述中识别出可填写的字段。\n\n描述示例：\n"
                "火尖枪，赤黑细长枪身覆盖盘龙纹，三棱枪锋锐利修长，"
                "鎏金箍衔接暗红枪缨")
            return
        # 锁定模式：保持当前模板；自动模式：切到识别出的模板
        if not locked:
            self.drama_kind.set(db.TPL[res["kind"]]["label"])
        self.rebuild_drama_form()
        # 识别填表 = 全新表单：先清空模板默认值，再填识别结果（未识别字段留空，
        # 避免上一个角色的默认描述残留混入）
        for w in self.dfields.values():
            w.delete(0, "end")
        # 只填识别到的字段
        for k, v in res["matched"]:
            w = self.dfields.get(k)
            if w:
                w.delete(0, "end")
                w.insert(0, v)
        if res["kind"] == "character" and not any(
                k == "身份标签" and ("男" in v or "女" in v)
                for k, v in res["matched"]):
            self.log_write("[识别] ⚠ 未识别到性别：建议在「身份标签」中注明"
                           "（如：太虚宗主亲传弟子·女），避免出图性别不明\n")
        self.assemble_drama()
        detected_label = db.TPL[res["detected_kind"]]["label"]
        head = "[识别] 判定模板：%s（描述 %d 字）" % (detected_label, res["text_len"])
        if locked:
            if res["detected_kind"] != cur_key:
                head += "，但已锁定「%s」→ 按当前模板填表（勾选「识别后自动切换模板」可跳转）" % res["kind_label"]
            else:
                head += "（已锁定当前模板）"
        else:
            head += "，已切换"
        lines = [head + "，填入 %d 个字段：" % len(res["matched"])]
        for k, v in res["matched"]:
            v_show = v if len(v) <= 50 else v[:50] + "…"
            lines.append("        %s：%s" % (k, v_show))
        self.log_write("\n".join(lines) + "\n")
        self.status.configure(
            text="识别完成：判定「%s」%s，填入 %d 个字段，可微调后重新组装" % (
                detected_label, "（已锁定当前模板）" if locked else "（已切换）",
                len(res["matched"])),
            foreground="#0a7d32")

    def paste_extract_asset(self):
        """⚡ 资产提取：读取剪贴板简短资产描述，自动选资产模板并扩写填表。

        与「粘贴识别填表」的区别：后者按已选/判定的剧集模板填表；本按钮
        专为道具资产设计——判定资产类别（剑/刀/枪/扇/铃/袋/环轮…）→
        自动选资产模板（设定板/三视图展示板/单体渲染/系统光幕设定板）→
        描述中提取不到的栏目按类别知识库补齐（结构分解部件、细节特写、
        意境诗句、默认材质、光幕文字），组装即可出图。
        模板判定规则：下拉框已选定资产提取模板时**沿用所选**（描述里的
        版式词不再改判）；未选资产模板时按描述词自动判定——含「光幕/
        系统面板/全息界面」→ 系统光幕设定板，含「三视图/展示板/色卡」→
        三视图展示板，含「单体/渲染/黑底」→ 单体渲染，否则默认道具设定板。"""
        try:
            text = (self.root.clipboard_get() or "").strip()
        except tk.TclError:
            text = ""
        if not text:
            messagebox.showinfo(
                "资产提取",
                "剪贴板没有文本。\n\n请先复制一段简短资产描述，例如：\n"
                "一把冰霜长剑，剑身泛着幽蓝寒光，镶嵌冰晶宝石\n\n"
                "然后点「⚡ 资产提取」。\n\n"
                "下拉框已选定资产提取模板时，按所选模板提取；\n"
                "未选资产模板时按描述自动判定——描述中带上「光幕」「三视图"
                "展示板」「单体渲染」等词可指定版式，不带则默认道具设定板。")
            return
        # 已手动选定资产提取模板：沿用所选，描述版式词不再改判
        cur_key = self._drama_kind_key()
        locked = cur_key in ("propsheet", "asset3view", "heroprop", "syslight")
        res = ae.extract_asset(text, template_override=cur_key if locked
                               else None)
        # 资产提取是明确意图：无论是否锁定模板，都切换到判定的资产模板
        if self.mode.get() != "drama":
            self.mode.set("drama")
            self.switch_mode()
        self.drama_kind.set(db.TPL[res["template"]]["label"])
        self.rebuild_drama_form()
        # 全新表单：清空默认值后只填提取结果
        for w in self.dfields.values():
            w.delete(0, "end")
        for k, v in res["matched"]:
            w = self.dfields.get(k)
            if w:
                w.delete(0, "end")
                w.insert(0, v)
        self.assemble_drama()
        lines = ["[资产提取] 模板：%s%s｜资产类别：%s（描述 %d 字）" % (
            res["tpl_label"], "（沿用所选）" if res.get("override") else "",
            res["asset_kind"], res["text_len"])]
        if res.get("auto_named"):
            lines.append("        ⚠ 描述里没有资产名，已自动命名为「%s」，"
                         "可修改后重新组装" % res["fields"].get("资产名", ""))
        lines.append("        已填入 %d 个字段并组装（画幅 %s）：" % (
            len(res["matched"]), self.ratio.get()))
        for k, v in res["matched"]:
            v_show = v if len(v) <= 50 else v[:50] + "…"
            lines.append("        %s：%s" % (k, v_show))
        self.log_write("\n".join(lines) + "\n")
        self.status.configure(
            text="资产提取完成：%s｜填入 %d 个字段，可微调后重新组装" % (
                res["tpl_label"], len(res["matched"])),
            foreground="#0a7d32")

    def _current_name(self) -> str:
        """当前模式的图片命名：剧集模板/角色资产取表单名称，普通模式取命名框。"""
        mode = self.mode.get()
        if mode == "drama":
            w = self.dfields.get(db.TPL[self._drama_kind_key()]["name_key"])
            return w.get().strip() if w else ""
        if mode == "char":
            return self.fields["name"].get().strip()
        return self.name_entry.get().strip()

    # ---------------- 角色资产 ----------------
    def _collect_form(self):
        return {k: w.get().strip() for k, w in self.fields.items()}

    def _fill_form(self, data: dict):
        for k, w in self.fields.items():
            v = str(data.get(k) or "")
            if isinstance(w, ttk.Combobox):
                if v in (w["values"] or ()):
                    w.set(v)
            else:
                w.delete(0, "end")
                if v:
                    w.insert(0, v)

    def _clear_form(self):
        """清空角色表单（下拉框恢复默认值）。"""
        for k, w in self.fields.items():
            if isinstance(w, ttk.Combobox):
                w.set({"style": "电影感3D", "intensity": "鲜明"}.get(k, ""))
            else:
                w.delete(0, "end")

    def paste_extract(self):
        """读取剪贴板中的人物描述，智能识别并自动填写角色表单。"""
        try:
            text = (self.root.clipboard_get() or "").strip()
        except tk.TclError:
            text = ""
        if not text:
            messagebox.showinfo(
                "智能识别",
                "剪贴板没有文本。\n\n请先复制一段人物描述，例如：\n"
                "苏映雪，24岁女剑客，黑色高马尾，月白色劲装，左腰挂长剑，"
                "气质冷静，2D动画风格\n\n然后点「粘贴识别填表」。")
            return
        if len(text) > 2000:
            text = text[:2000]
        res = se.extract_character(text)
        if not res["fields"]:
            messagebox.showwarning(
                "智能识别",
                "没有从描述中识别出可填写的字段。\n\n描述示例：\n"
                "苏映雪，24岁女剑客，黑色高马尾，月白色劲装，左腰挂长剑，"
                "气质冷静，2D动画风格")
            return
        self._clear_form()
        self._fill_form(res["fields"])
        if not res["fields"].get("gender"):
            self.log_write("[识别] ⚠ 未识别到性别：描述里似乎没有男女信息，"
                           "建议在「性别」框手动选择，避免出图性别不明\n")
        lines = ["[识别] 从剪贴板识别出 %d 个字段（描述 %d 字）：" % (
            len(res["matched"]), res["text_len"])]
        for k, v in res["matched"]:
            v_show = v if len(v) <= 50 else v[:50] + "…"
            lines.append("        %s：%s" % (se.FIELD_LABELS.get(k, k), v_show))
        self.log_write("\n".join(lines) + "\n")
        self.assemble_character()
        self.status.configure(
            text="识别完成：填入 %d 个字段并已组装提示词，可微调后点「开始生成」" % len(res["matched"]),
            foreground="#0a7d32")

    def assemble_character(self):
        form = self._collect_form()
        follow = self._follow_name(bool(self.follow_char.get()))
        lkey = self._layout_key_for("character")
        result = cb.build_character_prompt(form, follow_style=follow, layout_key=lkey)
        text = self._style_block() + result["positive"] if follow else result["positive"]
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", text)
        _lv, _ll = ltm.choices()
        # 版式建议画幅：竖版全息设定板 → 9:16，其余 16:9
        lkey_val = _lv[self.layout_cb_index.get()] if 0 <= self.layout_cb_index.get() < len(_lv) else "standard"
        self.ratio.set("9:16" if lkey_val == "vertical_sheet" else "16:9")
        note = "" if not result["over_limit"] else "  ⚠ 超出 4000 字符预算"
        self.char_stat.configure(text="正向 %d 字 + 负面 %d 字 = %d%s" % (
            len(result["positive"]), len(result["negative"]),
            result["char_count"], note))
        ltxt = ("，展板版式「%s」" % self._layout_cb_text()) if lkey not in ("standard", None) else ""
        self.log_write("[角色] 已组装提示词：%s（画幅 %s%s%s）\n" % (
            form.get("name") or "未命名角色", self.ratio.get(),
            "，风格跟随「%s」" % follow if follow else "", ltxt))

    # ---------------- 日志 / 队列 ----------------
    def log_write(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _poll(self):
        try:
            while True:
                tag, payload = self.q.get_nowait()
                if tag == "done":
                    self.running = False
                    self.go.configure(state="normal")
                    self.status.configure(text="就绪", foreground="#8a7a62")
                    self.progress.set_target(1.0, running=False, force=True)
                    self.root.after(2500, self.progress.reset)
                    self.phase_info = None
                elif tag == "phase":
                    self.phase_info = (payload, time.time())
                    self.progress.set_target(self._progress_target())
                elif tag == "popup":
                    level, title, msg = payload
                    if level == "warning":
                        messagebox.showwarning(title, msg, parent=self.root)
                    else:
                        messagebox.showinfo(title, msg, parent=self.root)
                elif tag == "line":
                    self.log_write(payload)
                elif tag == "file":
                    if payload not in self.files:
                        self.files.insert(0, payload)
                        self.listbox.insert(0, payload)
                elif tag == "refresh_accounts":
                    self.refresh_accounts()
        except queue.Empty:
            pass
        if self.running and self.phase_info:
            self.progress.set_target(self._progress_target())
        self.root.after(120, self._poll)

    def _progress_target(self):
        """按阶段与时间估算总进度：提交 8% → 生成中 67% → 下载/变清晰 25%。"""
        if not self.phase_info:
            return 0.0
        (i, total, phase) = self.phase_info[0]
        since = time.time() - self.phase_info[1]
        base = (i - 1) / total
        unit = 1.0 / total
        if phase == "submit":
            t = min(since / 8.0, 1.0) * 0.08
        elif phase == "gen":
            t = 0.08 + min(since / 150.0, 1.0) * 0.67
        elif phase == "download":
            t = 0.75 + min(since / 15.0, 1.0) * 0.25
        else:
            t = 1.0
        return min(0.999, base + t * unit) if phase != "done" else 1.0

    # ---------------- 账号池 ----------------
    def _account_list(self):
        names = [a.get("name", "") for a in wg.load_accounts() if a.get("name")]
        return ["默认"] + [n for n in names if n != "默认"]

    def refresh_accounts(self):
        cur = self.account_cb.get()
        values = self._account_list()
        self.account_cb["values"] = values
        if cur in values:
            self.account_cb.set(cur)
        else:
            self.account_cb.set(values[0] if values else "默认")

    def _next_account(self, tried):
        """按列表顺序返回第一个未试过的账号；全部试过返回 None。"""
        for name in self._account_list():
            if name not in tried:
                return name
        return None

    def add_account(self):
        name = simpledialog.askstring("添加账号", "输入账号备注名（如：小号1）：", parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in self._account_list():
            messagebox.showinfo("提示", "该账号名已存在")
            return
        fresh = messagebox.askyesno(
            "登录方式", "「%s」用哪种方式登录？\n\n"
            "是 → 扫码登录一个【新的】豆包账号（推荐做账号池用）\n"
            "否 → 搬运当前工作台登录态（与默认账号相同）" % name)
        self.log_write("[账号] 正在为「%s」打开登录窗口（%s）…\n" % (
            name, "扫码登录新账号" if fresh else "搬运工作台登录态"))
        self.log_write("[账号] 登录完成后窗口可关闭，账号会自动登记。\n")
        threading.Thread(target=self._add_account_worker, args=(name, fresh), daemon=True).start()

    def _add_account_worker(self, name, fresh=False):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        cmd = worker_cmd(["login", "--account", name])
        if fresh:
            cmd.append("--fresh")
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    self.q.put(("line", line + "\n"))
            proc.wait()
        except Exception as exc:
            self.q.put(("line", "[账号] 添加失败：%s\n" % exc))
        self.q.put(("refresh_accounts", None))

    def del_account(self):
        name = self.account_cb.get()
        if name in ("", "默认"):
            messagebox.showinfo("提示", "「默认」账号不可删除")
            return
        if not messagebox.askyesno(
                "确认", "从账号池移除「%s」？\n（仅移出列表，登录数据目录 accounts\\%s 保留）" % (name, name)):
            return
        wg.save_accounts([a for a in wg.load_accounts() if a.get("name") != name])
        self.refresh_accounts()
        self.log_write("[账号] 已移除「%s」（登录数据保留在 accounts\\%s）\n" % (name, name))

    def check_account(self):
        name = self.account_cb.get() or "默认"
        self.log_write("[账号] 检查「%s」登录态…\n" % name)
        threading.Thread(target=self._check_account_worker, args=(name,), daemon=True).start()

    def _check_account_worker(self, name):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        cmd = worker_cmd(["cookieinfo", "--account", ("" if name == "默认" else name)])
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    self.q.put(("line", line + "\n"))
            code = proc.wait()
            self.q.put(("line", "[账号] 「%s」%s\n" % (name, "登录正常" if code == 0 else "未登录（code %s）" % code)))
        except Exception as exc:
            self.q.put(("line", "[账号] 检查失败：%s\n" % exc))

    # ---------------- 生成 ----------------
    def start(self):
        if self.running:
            return
        text = self.prompt.get("1.0", "end").strip()
        if not text:
            messagebox.showwarning("提示", "请先输入提示词")
            return
        if self.current_style and self.use_style.get():
            if not (self.current_style["remark"] or "").strip():
                messagebox.showwarning("提示",
                                       "风格「%s」没有提示词内容，将不加前缀。" % self.current_style["name"])
        if self.batch.get():
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            if not lines:
                messagebox.showwarning("提示", "批量模式下请每行输入一条提示词")
                return
            name_base = self._current_name()
            tasks = [{"prompt": self._final_prompt(l), "stem": "%02d" % (i + 1),
                      "name": ("%s-%02d" % (name_base, i + 1)) if name_base else None}
                     for i, l in enumerate(lines)]
        else:
            try:
                count = max(1, min(4, int(float(self.count.get()))))
            except Exception:
                count = 1
            final = self._final_prompt(text)
            name_base = self._current_name()
            tasks = [{"prompt": final,
                      "stem": ("%02d" % (i + 1)) if count > 1 else None,
                      "name": (("%s-%02d" % (name_base, i + 1)) if count > 1 else name_base)
                      if name_base else None}
                     for i in range(count)]
        opts = {"tasks": tasks, "ratio": self.ratio.get(),
                "enhance": bool(self.enhance.get()), "transparent": bool(self.transparent.get()),
                "account": self.account_cb.get() or "默认",
                "auto_switch": bool(self.auto_switch.get()),
                "silent": bool(self.silent.get())}
        self.running = True
        self.go.configure(state="disabled")
        style_note = ("风格：" + self.current_style["name"]) if (self.current_style and self.use_style.get()) else "无风格前缀"
        self.status.configure(text="生成中…（%s）" % style_note, foreground="#a15c00")
        self.q.put(("line", "[风格] %s | 画幅 %s | 变清晰 %s | 任务数 %d | 命名 %s | 账号 %s | %s\n" % (
            style_note, opts["ratio"], "开" if opts["enhance"] else "关", len(tasks),
            name_base or "时间戳", opts["account"],
            "后台静默" if opts["silent"] else "前台窗口")))
        self.q.put(("line", "[保存位置] %s\n" % self.output_dir))
        threading.Thread(target=self._worker, args=(opts,), daemon=True).start()

    def _run_generate(self, task, opts, account, ti=1, total=1):
        """跑单次 generate 子进程。返回 (exit_code, result_json, error_kind)。"""
        self.q.put(("phase", (ti, total, "submit")))
        cmd = worker_cmd(["--output", str(self.output_dir),
                          "generate", "--prompt", task["prompt"], "--ratio", opts["ratio"],
                          "--account", ("" if account == "默认" else account)])
        if opts.get("silent"):
            cmd.append("--headless")
        if opts["enhance"]:
            cmd.append("--enhance")
        if opts["transparent"]:
            cmd.append("--transparent")
        if task.get("stem"):
            cmd += ["--stem", task["stem"]]
        if task.get("name"):
            cmd += ["--name", task["name"]]
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        result, error_kind = None, ""
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line.startswith("RESULT_JSON: "):
                    try:
                        result = json.loads(line[len("RESULT_JSON: "):])
                    except Exception:
                        result = None
                    continue
                if line.startswith("ERROR_KIND: "):
                    error_kind = line[len("ERROR_KIND: "):].strip()
                    continue
                if "正在提交" in line:
                    self.q.put(("phase", (ti, total, "submit")))
                elif "已受理" in line:
                    self.q.put(("phase", (ti, total, "gen")))
                elif line.startswith("[result]"):
                    self.q.put(("phase", (ti, total, "download")))
                if line:
                    self.q.put(("line", line + "\n"))
            code = proc.wait()
        except Exception as exc:
            self.q.put(("line", "[异常] %s\n" % exc))
            code = -1
        if result:
            for f in result.get("files", []):
                self.q.put(("file", f))
        if not error_kind:
            error_kind = (result or {}).get("error_kind") or ""
        return code, result, error_kind

    def _worker(self, opts):
        total = len(opts["tasks"])
        ok_n = fail_n = 0
        for i, task in enumerate(opts["tasks"], 1):
            head = task["prompt"][:30] + ("…" if len(task["prompt"]) > 30 else "")
            self.q.put(("line", "\n===== 任务 %d/%d：%s\n" % (i, total, head)))
            account = opts["account"]
            tried = []
            while True:
                tried.append(account)
                code, result, error_kind = self._run_generate(task, opts, account, i, total)
                if code == 0 and result and result.get("ok"):
                    ok_n += 1
                    self.q.put(("line", "[完成] 任务 %d/%d 成功（账号 %s），共 %d 个文件\n" % (
                        i, total, account, len(result.get("files", [])))))
                    break
                err = (result or {}).get("error", "") or ""
                if error_kind == "quota" and opts.get("auto_switch"):
                    nxt = self._next_account(tried)
                    if nxt:
                        self.q.put(("line", "[账号] 「%s」免费额度疑似用尽（%s），自动切换 → 「%s」\n" % (
                            account, (err[:90] or "额度错误"), nxt)))
                        account = nxt
                        continue
                fail_n += 1
                if error_kind == "not_logged_in":
                    self.q.put(("line", "[账号] 「%s」未登录：请先在账号池添加并登录该账号\n" % account))
                self.q.put(("line", "[失败] 任务 %d/%d 未成功（退出码 %s，详见上方日志）\n" % (i, total, code)))
                break
        self.q.put(("phase", (total, total, "done")))
        if fail_n == 0:
            self.q.put(("popup", ("info", "生成完成",
                                  "全部 %d 个任务成功，图片已保存到 results 文件夹。" % ok_n)))
        elif ok_n == 0:
            self.q.put(("popup", ("warning", "生成失败",
                                  "全部任务未成功，请查看日志区的错误信息。")))
        else:
            self.q.put(("popup", ("warning", "生成完成（部分失败）",
                                  "成功 %d 个，失败 %d 个，详情见日志。" % (ok_n, fail_n))))
        self.q.put(("done", None))

    # ---------------- 工具 ----------------
    def apply_output_dir(self):
        """输入框回车/失焦生效：校验目录并写入 config.json。"""
        raw = self.output_entry.get().strip()
        new = resolve_output_dir(raw)
        if raw and '"' not in raw and "'" not in raw and new == RESULTS and Path(raw).name not in ("results", "Results"):
            messagebox.showwarning("保存位置", "目录不存在或不是文件夹：\n%s\n已恢复默认位置。" % raw,
                                   parent=self.root)
        changed = new != self.output_dir
        self.output_dir = new
        self.output_entry.delete(0, "end")
        self.output_entry.insert(0, str(new))
        cfg = load_config()
        cfg["output_dir"] = "" if new == RESULTS else str(new)
        save_config(cfg)
        if changed:
            self.log_write("[设置] 图片保存位置：%s\n" % new)

    def choose_output_dir(self):
        d = filedialog.askdirectory(title="选择图片保存位置", initialdir=str(self.output_dir))
        if not d:
            return
        self.output_entry.delete(0, "end")
        self.output_entry.insert(0, d)
        self.apply_output_dir()

    def open_folder(self):
        self.output_dir.mkdir(parents=True, exist_ok=True)
        _open_in_system(self.output_dir)

    def open_selected(self):
        sel = self.listbox.curselection()
        if sel:
            _open_in_system(self.files[sel[0]])
        elif self.files:
            _open_in_system(self.files[0])


def launch_app(root):
    """登录通过后创建主界面并显示。"""
    App(root)
    root.deiconify()
    root.lift()
    root.focus_force()


def main():
    # 无控制台运行（pythonw / 打包 --windowed）时 sys.stdout 可能为 None，
    # 兜底指向 devnull，避免任何 print 直接崩掉。
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    # 打包模式：exe 被 GUI 以 --worker 拉起时，直接跑 webgen 子进程逻辑，
    # 绝不启动 GUI（否则会递归弹出新窗口）。
    if "--worker" in sys.argv:
        sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a != "--worker"]
        try:
            wg.main()
        except SystemExit as exc:
            raise
        return
    # 打包用 --console 保证 worker 的 stdout 管道可用；GUI 启动后隐藏自身黑框。
    if "--selftest" not in sys.argv:
        try:
            _k = ctypes.windll.kernel32
            _hwnd = _k.GetConsoleWindow()
            if _hwnd:
                ctypes.windll.user32.ShowWindow(_hwnd, 0)  # SW_HIDE
        except Exception:
            pass
    if "--selftest" in sys.argv:
        ensure_styles_file()
        root = tk.Tk()
        app = App(root)
        # 密令编解码：往返一致、空值/坏值安全（纯函数，不碰用户配置）
        for _s in ("123456", " mushroom ", "蘑菇密令"):
            assert _passcode_decode(_passcode_encode(_s)) == _s
        assert _passcode_encode("") == "" and _passcode_decode("") == ""
        assert _passcode_decode("not-base64!!!") == ""
        # 保存位置：默认 results，空/非法路径回落，存在目录可用
        assert app.output_dir == resolve_output_dir(load_config().get("output_dir"))
        assert resolve_output_dir("") == RESULTS
        assert resolve_output_dir("Z:/不存在的目录_xyz") == RESULTS
        assert resolve_output_dir(str(RESULTS)) == RESULTS.resolve()
        assert app.output_entry.get() == str(app.output_dir)
        assert len(app.styles) == 275, "style count=%d" % len(app.styles)
        assert sum(1 for s in app.styles if s["tag"] == "场景风格") == 24
        assert sum(1 for s in app.styles if s["tag"] == "道具风格") == 18
        assert sum(1 for s in app.styles if s["tag"] == "艺术风格") == 36
        app.tag_var.set("华丽幻想")
        app.refresh_styles()
        assert app.style_list.size() == 3, "华丽幻想 count=%d" % app.style_list.size()
        app.tag_var.set("华丽幻想3D")
        app.refresh_styles()
        assert app.style_list.size() == 4, "华丽幻想3D count=%d" % app.style_list.size()
        app.tag_var.set("华丽幻想仿真人")
        app.refresh_styles()
        assert app.style_list.size() == 2, "华丽幻想仿真人 count=%d" % app.style_list.size()
        assert app.tag_var.set("真人") or True
        app.tag_var.set("真人")
        app.refresh_styles()
        assert app.style_list.size() == 61
        # 账号池断言
        assert app.account_cb.get() == "默认", app.account_cb.get()
        assert app._account_list()[0] == "默认"
        wg.register_account("自检号")
        try:
            assert app._account_list() == ["默认", "自检号"], app._account_list()
            assert app._next_account(["默认"]) == "自检号"
            assert app._next_account(["默认", "自检号"]) is None
            assert app._next_account([]) == "默认"
        finally:
            wg.save_accounts([a for a in wg.load_accounts() if a.get("name") != "自检号"])
        app.refresh_accounts()
        assert app.account_cb.get() == "默认"
        # 静默执行与进度条断言
        assert app.silent.get() is True
        assert hasattr(app, "progress") and hasattr(app, "phase_info")
        app.progress.set_target(0.5)
        app.phase_info = ((1, 2, "gen"), time.time() - 30)
        tgt = app._progress_target()
        assert 0.0 < tgt < 0.999, tgt
        app.phase_info = ((2, 2, "done"), time.time())
        assert app._progress_target() == 1.0
        app.progress.update_idletasks()
        app.progress.redraw()
        assert int(app.progress.winfo_height()) > 0
        # 进度单调不减：阶段重置/账号轮转的估算回落不倒退；force 才允许跳变
        app.progress.reset()
        app.progress.set_target(0.8)
        app.progress.set_target(0.3)          # 模拟轮转重试估算回落
        assert app.progress.target == 0.8, app.progress.target
        app.progress.set_target(1.0, running=False, force=True)
        assert app.progress.target == 1.0
        # 运行中虚推进：估算卡住也保持缓慢前进
        app.progress.reset()
        app.progress.set_target(0.5, running=True)
        t0 = app.progress.target
        app.progress._loop()                  # 一次 tick 应产生虚推进
        assert app.progress.target > t0, (t0, app.progress.target)
        # 角色资产模式断言
        app.mode.set("char")
        app.switch_mode()
        app._fill_form({"name": "测试角色", "gender": "女", "age": "25岁",
                        "occupation": "剑客", "hair": "黑长直", "style": "2D动画"})
        app.assemble_character()
        text = app.prompt.get("1.0", "end").strip()
        assert "四种视图" in text and "测试角色" in text and "2D动画" in text
        assert app.ratio.get() == "16:9"
        # 性别识别增强：代词「她/他」与修仙称呼
        assert se.extract_character("苏映雪，太虚宗大师姐，一袭月白劲装")["fields"]["gender"] == "女"
        assert se.extract_character("她是青云宗弟子，眉眼清冷")["fields"]["gender"] == "女"
        assert se.extract_character("林师兄，钢制盔甲，身材魁梧")["fields"]["gender"] == "男"
        # 角色资产跟随左区风格库（完整风格定义块注入 + 内置画风替换 + 浅灰展板底色）
        app.current_style = {"name": "测试风格", "remark": "梦幻童话柔光测试内容"}
        app.use_style.set(True)
        app.follow_char.set(True)
        app.assemble_character()
        ctext = app.prompt.get("1.0", "end").strip()
        assert ctext.startswith("风格定义【测试风格】："), ctext[:40]
        assert "梦幻童话柔光测试内容" in ctext and "写实摄影感" not in ctext
        assert "浅灰色纯色棚拍展板底色" in ctext
        # 生成时不再重复拼风格前缀
        assert app._final_prompt(ctext) == ctext
        app.follow_char.set(False)
        app.assemble_character()
        nptext = app.prompt.get("1.0", "end")
        assert "浅灰背景" in nptext and not nptext.strip().startswith("风格定义")
        # 智能识别断言
        r = se.extract_character("苏映雪，24岁女剑客，黑色高马尾，月白色劲装，"
                                 "左腰挂长剑，右腕缠绷带，气质冷静，2D动画风格")
        f = r["fields"]
        assert f["name"] == "苏映雪" and f["age"] == "24岁" and f["gender"] == "女"
        assert f["occupation"] == "剑客" and f["style"] == "2D动画"
        assert "劲装" in f["outfit"] and "绷带" in f["accessories"]
        assert "马尾" in f["hair"] and f["color"] == "月白"
        assert f.get("extra", "") == "", f.get("extra")
        # 粘贴识别端到端（剪贴板 → 填表 → 组装）
        root.clipboard_clear()
        root.clipboard_append("名叫白玖的16岁少女刺客，银白色长发扎成双马尾，"
                              "紫眸，穿黑色紧身短打，腰间挂着匕首，气质高冷，"
                              "定格动画风格")
        app.paste_extract()
        ff = app._collect_form()
        assert ff["name"] == "白玖" and ff["age"] == "16岁", ff
        assert ff["gender"] == "女" and ff["occupation"] == "刺客"
        assert ff["style"] == "手工定格" and "匕首" in ff["accessories"]
        assert "四种视图" in app.prompt.get("1.0", "end")
        # 剧集模板：十二套组装断言（含场景多机位设定板 + 三套资产提取模板）
        for kind in db.TPL_ORDER:
            f = {k: v for k, _l, v in db.TPL[kind]["fields"]}
            r = db.assemble(kind, f)
            assert "【" not in r["positive"], kind
            assert r["name"], kind
            assert "画面避免" in r["positive"] and r["name"] in r["positive"]
        # 剧集模板：模式切换 + 组装 + 命名
        app.mode.set("drama")
        app.switch_mode()
        assert app.dform_grid.winfo_children()
        assert len(app.dfields) >= 8
        app.dfields["角色名"].delete(0, "end")
        app.dfields["角色名"].insert(0, "张三")
        app.assemble_drama()
        ptext = app.prompt.get("1.0", "end").strip()
        assert "张三" in ptext and "画面避免" in ptext and "中式" in ptext
        assert app.ratio.get() == "16:9"
        assert app._current_name() == "张三"
        # 性别填空：组装进提示词；留空时不残留占位符（上方无【断言已覆盖）
        app.dfields["性别"].delete(0, "end")
        app.dfields["性别"].insert(0, "女")
        app.assemble_drama()
        assert "，女，" in app.prompt.get("1.0", "end")
        app.dfields["性别"].delete(0, "end")
        app.drama_kind.set(db.TPL["prop"]["label"])
        app.rebuild_drama_form()
        assert "道具名" in app.dfields
        # 剧集模板：内景四宫格断言
        app.drama_kind.set(db.TPL["interior"]["label"])
        app.rebuild_drama_form()
        app.assemble_drama()
        ptext = app.prompt.get("1.0", "end").strip()
        assert "四宫格" in ptext and "多机位" in ptext and "五行超长横向" not in ptext
        # 场景多机位设定板：1主图+8视角，识别可自动判定
        app.drama_kind.set(db.TPL["scenesheet"]["label"])
        app.rebuild_drama_form()
        app.assemble_drama()
        ptext = app.prompt.get("1.0", "end").strip()
        assert "多机位场景设计参考板" in ptext and "3行×3列九宫格" in ptext
        assert "02正面入口" in ptext and "空间结构分析图" in ptext
        assert "虚幻引擎级实时光线追踪" in ptext and "材质带时间痕迹" not in ptext
        rs = de.extract("天宫仙境·凌霄殿，多机位场景设计参考图，云海之上中轴对称"
                        "仙宫主殿，汉白玉长阶，飞瀑祥云，金色晨光体积光")
        assert rs["kind"] == "scenesheet", rs["kind"]
        # 场景设计说明板（含殿/堂内景词）不应被误判为内景
        rs2 = de.extract("写实CG堂场景设计说明板，云海仙宫主殿，汉白玉长阶，"
                         "中轴对称，金色晨光体积光，多机位九宫格视角")
        assert rs2["kind"] == "scenesheet", rs2["kind"]
        # 锁定模板：已选场景板 + 粘贴内景风格描述 → 不跳转，仍按场景板填表
        app._on_drama_kind_picked()
        assert app._drama_kind_key() == "scenesheet" and not app.auto_switch_kind.get()
        root.clipboard_clear()
        root.clipboard_append("写实的殿内大堂，梁柱雕窗，暖光，九宫格多机位场景设计说明板")
        app.paste_extract_drama()
        assert app._drama_kind_key() == "scenesheet", app._drama_kind_key()
        assert "九宫格" in app.prompt.get("1.0", "end")
        # 恢复自动切换模式供后续道具识别断言
        app.auto_switch_kind.set(True)
        # 剧集模板：粘贴识别端到端（道具描述 → 自动切 prop → 填表 → 组装）
        root.clipboard_clear()
        root.clipboard_append("火尖枪，赤黑细长枪身覆盖盘龙纹与灼热熔岩裂纹，"
                              "三棱枪锋锐利修长，鎏金箍衔接暗红枪缨")
        app.paste_extract_drama()
        assert app._drama_kind_key() == "prop"
        assert app.dfields["道具名"].get() == "火尖枪"
        assert "四宫格" in app.prompt.get("1.0", "end")
        # ⚡ 资产提取：短描述 → 自动切资产模板 + 扩写填表 + 组装（默认设定板）
        root.clipboard_clear()
        root.clipboard_append("一把冰霜长剑，剑身泛着幽蓝寒光，镶嵌冰晶宝石")
        app.paste_extract_asset()
        assert app.mode.get() == "drama"
        assert app._drama_kind_key() == "propsheet", app._drama_kind_key()
        ff = {k: w.get().strip() for k, w in app.dfields.items()}
        assert ff["资产名"] == "冰霜长剑", ff
        assert ff["资产类型"] == "长剑神兵", ff
        assert "寒光凝霜" in ff["意境诗句"], ff
        assert "结构分解图" in app.prompt.get("1.0", "end")
        assert "FRONT VIEW" in app.prompt.get("1.0", "end")
        assert "神兵资产渲染精度" in app.prompt.get("1.0", "end")
        # 资产板不套人物保底段（东方脸型/旧化描述会破坏崭新神兵质感）
        assert "东方脸型" not in app.prompt.get("1.0", "end")
        assert "剥落彩绘" not in app.prompt.get("1.0", "end")
        assert app.ratio.get() == "3:4", app.ratio.get()
        # 资产提取：三视图板 / 单体渲染按版式词自动选板 + 名称剥离版式词
        assert ae.extract_asset("乾坤袋三视图展示板，含色卡")["template"] == "asset3view"
        assert ae.extract_asset("凤凰太刀单体渲染，纯黑背景")["template"] == "heroprop"
        rhero = ae.extract_asset("凤凰太刀单体渲染，青铜鎏金羽纹护手，玄蓝刃身，纯黑背景")
        assert rhero["fields"]["资产名"] == "凤凰太刀", rhero["fields"]
        assert rhero["fields"]["背景处理"] == "纯黑背景", rhero["fields"]
        assert "三视图展示板" not in rhero["fields"]["资产名"]
        # ⚡ 资产提取：系统光幕 → 自动选光幕设定板 + 光幕文字/尺寸提取
        # （先切回非资产模板，模拟「未手选资产模板」状态，此时按描述自动判定）
        app.drama_kind.set(db.TPL["character"]["label"])
        root.clipboard_clear()
        root.clipboard_append("金色道纹玉简光幕：正面悬浮发光卷轴光幕，"
                              "显示「功德+100，修为提升！」，鎏金道纹与"
                              "八卦纹，金色流光粒子环绕")
        app.paste_extract_asset()
        assert app._drama_kind_key() == "syslight", app._drama_kind_key()
        fs = {k: w.get().strip() for k, w in app.dfields.items()}
        assert fs["资产名"] == "金色道纹玉简光幕", fs
        assert fs["光幕文字"] == "功德+100，修为提升！", fs
        assert "比例关系示意" in app.prompt.get("1.0", "end")
        assert "全息光效资产渲染精度" in app.prompt.get("1.0", "end")
        assert app.ratio.get() == "16:9", app.ratio.get()
        # 已手动选定资产模板：提取沿用所选，不再自动跳回默认道具设定板
        app.drama_kind.set(db.TPL["syslight"]["label"])
        root.clipboard_clear()
        root.clipboard_append("幽冥摄魂铃，青铜铃体，幽光环绕")  # 无版式词
        app.paste_extract_asset()
        assert app._drama_kind_key() == "syslight", app._drama_kind_key()
        # 手选优先级高于描述版式词（选了单体渲染就不因「光幕」改判光幕板）
        app.drama_kind.set(db.TPL["heroprop"]["label"])
        root.clipboard_clear()
        root.clipboard_append("金色道纹玉简光幕：正面悬浮发光卷轴光幕，"
                              "鎏金道纹与八卦纹")
        app.paste_extract_asset()
        assert app._drama_kind_key() == "heroprop", app._drama_kind_key()
        # 未选资产模板（默认人物设定）：恢复按描述自动判定
        app.drama_kind.set(db.TPL["character"]["label"])
        root.clipboard_clear()
        root.clipboard_append("金色道纹玉简光幕：正面悬浮发光卷轴光幕")
        app.paste_extract_asset()
        assert app._drama_kind_key() == "syslight", app._drama_kind_key()
        # 品牌标题：无「豆包」字样，画坊名 + 版本号
        assert "豆包" not in app.root.title(), app.root.title()
        assert ("采蘑菇小女孩的画坊" in app.root.title()
                and APP_VERSION in app.root.title()), app.root.title()
        # 剧集模板：人物描述识别
        r = de.extract("白爷，昆仑谋士，182cm，清瘦修长，冷白面容轮廓锋利，"
                       "深静锐利眼神，墨色交领广袖长袍缀暗金古字")
        assert r["kind"] == "character" and r["fields"]["角色名"] == "白爷"
        assert r["fields"]["具体cm"] == "182cm" and r["fields"]["主色"] == "墨色"
        assert r["fields"]["纹饰描述"] == "暗金古字"
        # 竖线表格识别：名称不再吞整行，性别独立成字段
        r2 = de.extract("名称：林七七｜性别：女｜年龄：18岁｜身份：太虚剑宗外门弟子"
                        "（功德入体突破炼气期）｜脸型与骨相轮廓：冷白皮精致鹅蛋脸")
        assert r2["fields"]["角色名"] == "林七七", r2["fields"]
        assert r2["fields"]["性别"] == "女", r2["fields"]
        assert "18岁" in r2["fields"].get("身份标签", ""), r2["fields"].get("身份标签")
        # 剧集模板：藏经阁主持场景（识别填表清空默认值 + 新字段分流）
        root.clipboard_clear()
        root.clipboard_append("首次登场：藏经阁主持，金丹巅峰，白面无须，"
                              "一身洗得发白儒衫，一副和蔼可亲模样，目光温吞，"
                              "实则伪装沉稳的凶手，本名陈墨，袖中可藏淬毒细针。")
        app.paste_extract_drama()
        assert app._drama_kind_key() == "character"
        ff = {k: w.get().strip() for k, w in app.dfields.items()}
        assert ff["角色名"] == "陈墨", ff
        assert ff["身份标签"] == "藏经阁主持·金丹巅峰", ff["身份标签"]
        assert "白面无须" in ff["面容肤色"], ff["面容肤色"]
        assert "目光温吞" in ff["眼神气质"] or "和蔼" in ff["眼神气质"]
        assert ff["服装类型"] == "洗得发白儒衫", ff["服装类型"]
        assert "伪装" not in ff["服装类型"]
        assert ff["主色"] == "白"
        assert "淬毒细针" in ff["附加特征"], ff["附加特征"]
        assert "首次登场" not in ff["服装结构描述"]
        assert "昆仑谋士" not in ff["身份标签"]
        app.assemble_drama()
        assert "淬毒细针" in app.prompt.get("1.0", "end")
        # 剧集模板：跟随左区风格库（完整风格定义块注入 + 内置真人风格段替换）
        app.tag_var.set("真人")
        app.refresh_styles()
        app.style_list.selection_set(0)
        app.on_style_select()
        assert app.current_style is not None
        # 选择风格即自动重新组装（提示词立即切换为所选风格，无需手动点组装）
        assert app.prompt.get("1.0", "end").strip().startswith("风格定义【")
        # 清除风格 → 自动组装回内置风格
        app.clear_style()
        assert not app.prompt.get("1.0", "end").strip().startswith("风格定义【")
        app.style_list.selection_clear(0, "end")
        app.style_list.selection_set(0)
        app.on_style_select()
        old_remark = app.current_style["remark"]
        app.follow_style.set(True)
        app.assemble_drama()
        ptext = app.prompt.get("1.0", "end").strip()
        assert ptext.startswith("风格定义【") and old_remark in ptext
        assert "完全遵循本提示词最前方" in ptext
        assert "电影写实超高模真人CG" not in ptext
        assert app.current_style["name"].replace("【", "").replace("】", "") in ptext
        # 人物设定图统一浅灰棚拍背景（不让位给风格场景）
        assert "浅灰色纯色棚拍背景" in ptext and "灰色渐变背景" not in ptext
        # 切换其他风格重新组装 → 风格前缀完整替换（标记行含唯一风格名）
        if len(app._visible_styles) > 1:
            old_name = app.current_style["name"]
            app.style_list.selection_clear(0, "end")
            app.style_list.selection_set(1)
            app.on_style_select()
            app.assemble_drama()
            ptext2 = app.prompt.get("1.0", "end").strip()
            new_name = app.current_style["name"].replace("【", "").replace("】", "")
            assert ptext2.startswith("风格定义【")
            assert ("风格定义【%s】" % new_name) in ptext2
            assert ("风格定义【%s】" % old_name.replace("【", "").replace("】", "")) not in ptext2
        # 道具图同样统一浅灰背景；神兽类背景仍跟随风格
        rprop = db.assemble("prop", {k: v for k, _l, v in db.TPL["prop"]["fields"]},
                            follow_style="任意风格")
        assert "浅灰色纯色棚拍背景" in rprop["positive"]
        rbeast = db.assemble("beast", {k: v for k, _l, v in db.TPL["beast"]["fields"]},
                             follow_style="任意风格")
        assert "背景色调遵循提示词最前方风格定义" in rbeast["positive"]
        assert "浅灰背景" not in db.NEG_CHAR and "单调纯色背景" not in db.NEG_PROP
        # 「背景环境」字段显式指定时优先于浅灰展板
        fbg = {k: v for k, _l, v in db.TPL["character"]["fields"]}
        fbg["背景环境"] = "晨光竹林，真实摄影景深虚化"
        rbg = db.assemble("character", fbg)
        assert "晨光竹林" in rbg["positive"] and "灰色渐变背景" not in rbg["positive"]
        # 题材体系：默认东方神话；跟随风格且留空时自动跟随风格；显式填写优先
        rtheme = db.assemble("character", {k: v for k, _l, v in db.TPL["character"]["fields"]})
        assert "题材：东方神话" in rtheme["positive"]
        rtheme2 = db.assemble("character",
                              {k: v for k, _l, v in db.TPL["character"]["fields"]},
                              follow_style="任意风格")
        assert "题材：东方神话" in rtheme2["positive"]  # 推导不出时回落默认
        assert "遵循提示词最前方" not in rtheme2["positive"]
        assert "题材：赛博科幻" in db.assemble(
            "character", {k: v for k, _l, v in db.TPL["character"]["fields"]},
            follow_style="【场景风格】赛博朋克雨夜都市风")["positive"]
        assert "题材：东方水墨国风" in db.assemble(
            "character", {k: v for k, _l, v in db.TPL["character"]["fields"]},
            follow_style="【艺术风格】水墨国风")["positive"]
        ftheme = {k: v for k, _l, v in db.TPL["character"]["fields"]}
        ftheme["题材体系"] = "西方奇幻"
        rtheme3 = db.assemble("character", ftheme, follow_style="任意风格")
        assert "题材：西方奇幻" in rtheme3["positive"]
        # 风格库已剥离角色绑定段（人物造型/服装与材质等），只留纯风格描述
        assert all("人物造型：" not in s["remark"] and "服装与材质：" not in s["remark"]
                   and "时代与造型：" not in s["remark"] and "场景与光效：" not in s["remark"]
                   for s in load_styles())
        # 展板版式库：五种可选排版（剧集人物模板 + 角色资产模式通用）
        assert len(ltm.LAYOUTS) == 5
        # 所有展板版式 + 标准展板：三视图面部留白统一生效（特写区保留五官）
        for k in ltm.LAYOUT_ORDER:
            rk = db.assemble("character", {k2: v for k2, _l, v in db.TPL["character"]["fields"]},
                             layout_key=k)
            assert "三视图面部留白规则" in rk["positive"], k
            assert "不受此规则约束" in rk["positive"], k
        rstd = db.assemble("character", {k: v for k, _l, v in db.TPL["character"]["fields"]})
        assert "三视图面部留白规则" in rstd["positive"]
        cbstd = cb.build_character_prompt({"name": "白爷", "gender": "男", "occupation": "谋士"})
        assert "三视图面部留白规则" in cbstd["positive"] and not cbstd["over_limit"]
        # 专业角色设定板：面部留白规则/三近景完整五官/色卡声纹三模块
        rpro = db.assemble("character", {k: v for k, _l, v in db.TPL["character"]["fields"]},
                           layout_key="pro_sheet")
        assert "三视图面部留白规则" in rpro["positive"]
        assert "必须正常显示完整五官" in rpro["positive"]
        assert "色彩风格区" in rpro["positive"] and "声纹" in rpro["positive"]
        assert "身高182cm" in rpro["positive"] and "42" not in rpro["ratio"]
        # 版式下负面词背景禁令移除（背景由版式规范主导）
        assert "纯白背景" not in rpro["positive"] and "深灰背景" not in rpro["positive"]
        # 极简建模参考板：纯白底+无名称标注行（show_name=False）
        rmin = db.assemble("character", {k: v for k, _l, v in db.TPL["character"]["fields"]},
                           layout_key="minimal_ref")
        assert "纯白背景" in rmin["positive"]
        assert "画面左上角显示名字" not in rmin["positive"]
        assert "六张人物头部角度图" in rmin["positive"]
        # 竖版全息设定板：9:16 画幅
        rver = db.assemble("character", {k: v for k, _l, v in db.TPL["character"]["fields"]},
                           layout_key="vertical_sheet")
        assert "9:16竖版" in rver["positive"] and rver["ratio"] == "9:16"
        # 版式仅对人物模板生效：道具模板忽略 layout_key
        rprop2 = db.assemble("prop", {k: v for k, _l, v in db.TPL["prop"]["fields"]},
                             layout_key="pro_sheet")
        assert "三视图面部留白规则" not in rprop2["positive"] and rprop2["ratio"] == "16:9"
        # GUI 下拉切换版式 → 自动重组 + 画幅联动
        app.mode.set("drama"); app.switch_mode()
        app.layout_char_cb.current(1)   # 与剧集下拉同步的索引走 _on_layout_change
        app._on_layout_change(app.layout_char_cb)
        assert app.layout_cb.current() == 1
        assert "专业影视级角色资产设定板" in app.prompt.get("1.0", "end")
        app.layout_cb.current(5)        # 竖版全息设定板（standard=0 + 5 版式）
        app._on_layout_change(app.layout_cb)
        assert app.layout_char_cb.current() == 5
        assert "9:16竖版" in app.prompt.get("1.0", "end")
        assert app.ratio.get() == "9:16"
        app.layout_cb.current(0)
        app._on_layout_change(app.layout_cb)
        assert app.ratio.get() == "16:9"
        # 角色资产模式版式：段1整体替换为版式构图段
        app.mode.set("char"); app.switch_mode()
        app.layout_char_cb.current(1)
        app._on_layout_change(app.layout_char_cb)
        app.assemble_character()
        assert "专业角色设定板" in app.prompt.get("1.0", "end") or "构图标签" in app.prompt.get("1.0", "end")
        app.layout_char_cb.current(0)
        app._on_layout_change(app.layout_char_cb)
        app.assemble_character()
        assert "左侧依次排列正面" in app.prompt.get("1.0", "end")  # 内置四视图布局恢复
        # 群像关系板：第十二套模板（多人同框关系资产）；资产提取四套已入库
        assert "relation" in db.TPL_ORDER and len(db.TPL_ORDER) == 13
        assert {"propsheet", "asset3view", "heroprop", "syslight"} <= set(db.TPL_ORDER)
        rsys = db.assemble("syslight",
                           {k: v for k, _l, v in db.TPL["syslight"]["fields"]})
        assert "比例关系示意" in rsys["positive"]
        assert "功德+100，修为提升！" in rsys["positive"]
        assert "全息光效资产渲染精度" in rsys["positive"]
        assert "神兵资产渲染精度" not in rsys["positive"]
        assert rsys["ratio"] == "16:9"
        rrel = db.assemble("relation",
                           {k: v for k, _l, v in db.TPL["relation"]["fields"]})
        assert "群像关系板" in rrel["positive"]
        assert "辅区一侧竖排2位角色独立正脸特写小格" in rrel["positive"]
        assert "硬性前置" in rrel["positive"] and "同一主光" in rrel["positive"]
        assert "角色A：" in rrel["positive"] and "角色C" not in rrel["positive"]
        frel = {k: v for k, _l, v in db.TPL["relation"]["fields"]}
        frel["角色C完整描述"] = "60岁观感、男，身高约175cm，灰白长须，着灰青色道袍"
        rrel2 = db.assemble("relation", frel)
        assert "辅区一侧竖排3位角色" in rrel2["positive"] and "角色C：" in rrel2["positive"]
        rrel3 = db.assemble("relation", frel, follow_style="任意风格")
        assert "浅灰色纯色棚拍展板背景" in rrel3["positive"]  # 关系板背景不让位
        # 关系板识别：判定 + 角色ABCD/站位/身高差/视线分段落位
        rrele = de.extract(
            "群像关系板，三人对峙：站位：甲居中靠前，乙在甲右后方半步；"
            "身高差：甲≈182cm＞乙≈168cm＞丙≈175cm；"
            "甲35岁观感男，身高约182cm，墨黑长发束玉冠，着墨色交领长袍；"
            "乙22岁观感女，身高约168cm，乌黑长发披肩，着月白色襦裙；"
            "丙60岁观感男，身高约175cm，灰白长须，着灰青色道袍；"
            "视线：甲乙对视，甲右手虚搭乙肩")
        assert rrele["kind"] == "relation"
        mf = dict(rrele["matched"])
        assert mf.get("群像名") == "三人对峙"
        assert mf.get("站位描述") == "甲居中靠前，乙在甲右后方半步"
        assert "甲≈182cm" in mf.get("身高差锁", "")
        assert "角色A完整描述" in mf and "角色C完整描述" in mf
        # 普通模式命名框
        app.mode.set("normal")
        app.switch_mode()
        app.name_entry.delete(0, "end")
        app.name_entry.insert(0, "李四")
        assert app._current_name() == "李四"
        # 一键清空：只清提示词文本，不动风格选择与勾选
        before_use, before_style = app.use_style.get(), app.current_style
        app.prompt.delete("1.0", "end")
        app.prompt.insert("1.0", "待清空的提示词")
        app.clear_prompt()
        assert app.prompt.get("1.0", "end").strip() == ""
        assert app.use_style.get() == before_use and app.current_style == before_style
        root.after(1500, root.destroy)
        root.mainloop()
        print("SELFTEST_OK")
        return
    ensure_styles_file()
    root = tk.Tk()
    root.withdraw()                      # 主窗先隐藏，动画+登录完成后再显示

    def enter_login():
        """按配置状态分流：开发者初始化 / 客户激活 / 日常登录。"""
        if lm.needs_owner_init():
            OwnerInitWindow(root, on_success=lambda: launch_app(root))
        elif lm.needs_client_activate():
            ClientActivateWindow(root, on_success=lambda: launch_app(root))
        else:
            LoginWindow(root, on_success=lambda: launch_app(root))

    Splash(root, on_done=enter_login)
    root.mainloop()


if __name__ == "__main__":
    main()
