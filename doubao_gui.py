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
            「跟随左区风格库」：勾选后组装结果与左区风格定义合并使用；
            模板内置「画面风格/题材」段已剔除，画风全部交给风格定义块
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
import hashlib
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


# ---- 在线补丁引导（必须先于本地模块导入执行）--------------------------
def _apply_patch_bootstrap():
    """数据目录 patches/ 优先于打包内置代码（在线打补丁的加载端）。

    - patches/ 插到 sys.path 最前：补丁版 webgen/db/app_paths 等模块
      优先于内置版（配合 updater.py 的「检查更新」按钮使用）。
    - patches/doubao_gui.py 存在时直接以补丁版主程序执行，内置版只当
      引导壳；sys._STUDIO_PATCH_APPLIED 防止补丁版再次递归替换。
    - 补丁版主程序启动即崩 → 记录错误并自动回滚（删除补丁主程序），
      下次启动回退内置版，保证客户永远不会被坏补丁锁死。
    """
    try:
        import sys as _sys
        if _sys.platform == "darwin" and getattr(_sys, "frozen", False):
            pdir = Path.home() / "Library" / "Application Support" \
                / "生图工坊" / "patches"
        else:
            import app_paths
            pdir = Path(app_paths.data_dir()) / "patches"
        if not pdir.is_dir():
            return
        s = str(pdir)
        if s in _sys.path:
            _sys.path.remove(s)
        _sys.path.insert(0, s)
        # 已导入的内置 app_paths 作废：补丁目录里的同名模块（如有）顶上
        _sys.modules.pop("app_paths", None)
        main_py = pdir / "doubao_gui.py"
        if main_py.is_file() and \
                not getattr(_sys, "_STUDIO_PATCH_APPLIED", False):
            _sys._STUDIO_PATCH_APPLIED = True
            try:
                src = main_py.read_text(encoding="utf-8")
                g = {"__name__": "__main__", "__file__": str(main_py)}
                exec(compile(src, str(main_py), "exec"), g)
                raise SystemExit(0)
            except SystemExit:
                raise
            except Exception:
                try:
                    import traceback
                    (pdir / "_patch_main_error.txt").write_text(
                        traceback.format_exc(), encoding="utf-8")
                    main_py.unlink()
                except Exception:
                    pass
    except SystemExit:
        raise
    except Exception:
        pass  # 补丁引导任何异常都回退内置版，不影响正常启动


_apply_patch_bootstrap()

# 版本号：显示在窗口标题与顶部横幅（发版时同步更新）
APP_VERSION = "v1.0.2"

import app_paths
import asset_extract as ae
import character_builder as cb
import drama_builder as db
import drama_extract as de
import layout_templates as ltm
import license_manager as lm
import smart_extract as se
import ai_extract as ax
import webgen as wg
import updater
import mj_prompts as mjp
import mj_style_lib as msl

# 英文风格提取用的伪板块 key（走同一条 AI 常驻线程/登录态链路）
STYLE_GROUP = "__style__"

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
# 风格库两级分类：大类 = 名称前缀【】，小类 = 主题语义分组
# （例：真人大类 → 都市 / 校园 / 古代宫廷 / 玄幻修仙 / 悬疑灵异 / 科幻末世…）
STYLE_BIGS = ["真人", "2D漫剧", "3D漫剧", "华丽幻想",
              "艺术风格", "场景风格", "道具风格", "MJ风格"]

# 61 个共通主题 → 语义小类（真人/2D漫剧/3D漫剧 三大类的主题完全相同）
_THEME_GROUP = {}
for _n in ("都市生活电影风 豪门轻奢甜宠风 职场商战冷峻风 娱乐圈时尚风 "
           "都市逆袭爽感风 都市神医鉴宝风 都市硬派动作风 家庭生活写实风 "
           "先婚后爱温柔风 女性成长冷暖风 萌宝亲子治愈风").split():
    _THEME_GROUP[_n] = "都市"
for _n in ("清透校园青春风 大学校园文艺风 校园轻喜剧风 校园悬疑异能风").split():
    _THEME_GROUP[_n] = "校园"
for _n in ("田园生活治愈风 乡村创业现实风 乡村民俗纪实风").split():
    _THEME_GROUP[_n] = "乡村田园"
for _n in ("清雅古偶甜宠风 宫廷浓颜爱情风 宅院细腻情感风 江湖唯美爱情风 "
           "宫廷宅斗暗金风 世家宅斗雅冷风 朝堂历史厚重风 乱世战争史诗风 "
           "古代市井经营风 古装探案悬疑风").split():
    _THEME_GROUP[_n] = "古代宫廷"
for _n in ("写实硬派武侠风 水墨诗意武侠风").split():
    _THEME_GROUP[_n] = "武侠"
for _n in ("玄幻热血三维风 修仙清冷仙气风 暗黑修仙魔道风 东方神话重彩风").split():
    _THEME_GROUP[_n] = "玄幻修仙"
for _n in ("都市异能觉醒风 民俗灵异悬疑风 规则怪谈冷调风 中式诡异美学风").split():
    _THEME_GROUP[_n] = "悬疑灵异"
for _n in ("末世废土求生风 未来科幻机甲风").split():
    _THEME_GROUP[_n] = "科幻末世"
_THEME_GROUP["年代重生烟火风"] = "年代"
for _n in ("韩国·都市浪漫韩剧风 韩国·财阀职场冷奢风 韩国·都市犯罪悬疑风 "
           "日本·清透青春日漫风 日本·生活治愈日剧风 日本·热血战斗番风 "
           "美国·商业电影都市风 美国·合家欢卡通电影风 美国·超级英雄漫画电影风 "
           "西班牙·都市浓彩情感风 西班牙·都市悬疑惊悚风 西班牙·地中海暖阳田园风 "
           "法国·都市文艺电影风 法国·手绘童话田园风 "
           "英国·年代庄园典雅风 英国·冷峻侦探悬疑风 "
           "意大利·暖色生活电影风 意大利·时装都市优雅风 "
           "泰国·明亮青春校园风 泰国·热带民俗悬疑风").split():
    _THEME_GROUP[_n] = "海外剧"

# 小类展示顺序（大类内全部出现的组都会列出，缺省排最后）
_SMALL_ORDER = ["全部", "都市", "校园", "乡村田园", "古代宫廷", "武侠", "玄幻修仙",
                "悬疑灵异", "科幻末世", "年代", "海外剧", "其他",
                "人物", "场景", "道具"]

# 早期无前缀的 5 个风格 → 归入对应大类/小类
_NO_PREFIX_MAP = {
    "真人古代风格": ("真人", "古代宫廷"),
    "现代真人风格": ("真人", "都市"),
    "国漫仙侠漫剧3D风格": ("3D漫剧", "玄幻修仙"),
    "国漫都市漫剧3D风格": ("3D漫剧", "都市"),
    "国漫仙侠漫剧2D风格": ("2D漫剧", "玄幻修仙"),
}
# 华丽幻想的三个变体前缀统一归入「华丽幻想」大类
_PREFIX_ALIAS = {"华丽幻想3D": "华丽幻想", "华丽幻想仿真人": "华丽幻想"}


def style_category(name):
    """风格名 → (大类, 小类)。MJ 风格条目形如【MJ风格·人物】中文简介。"""
    m = re.match(r"【([^】]+)】(.+)", name)
    if not m:
        return _NO_PREFIX_MAP.get(name, ("其他", "全部"))
    big, rest = m.group(1), m.group(2)
    if big.startswith("MJ风格·"):
        return "MJ风格", big.split("·", 1)[1]
    big = _PREFIX_ALIAS.get(big, big)
    if big in ("真人", "2D漫剧", "3D漫剧"):
        return big, _THEME_GROUP.get(rest, "其他")
    return big, "全部"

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
    # MJ 纯风格并入左区风格册：单一数据源 mj_style_lib.MJ_BOOK，
    # 中文简介做列表名、英文风格词做注入内容，与其他风格完全同款交互。
    for _ms in msl.book_style_items():
        out.append({"id": _ms["id"], "name": _ms["name"],
                    "tag": _ms["tag"], "remark": _ms["remark"],
                    "note": _ms["note"]})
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
        """加载水彩小女孩精灵 + 林间小路轨道背景；文件缺失或
        Pillow/tk 桥不可用则简笔画兜底。"""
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
        # 轨道背景（林间小路横条，来自参考视频同款水彩场景）
        self._track_raw = None
        self._track_tk = None
        self._track_size = None
        try:
            from PIL import Image
            self._track_raw = Image.open(
                RES / "assets" / "progress_track.png").convert("RGB")
        except Exception:
            pass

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
        if self._track_raw is not None:
            # 水彩林间小路轨道背景（按当前尺寸缓存重采样）
            if self._track_tk is None or self._track_size != (w, h):
                try:
                    from PIL import Image, ImageTk
                    im = self._track_raw.resize((w, h), Image.LANCZOS)
                    self._track_tk = ImageTk.PhotoImage(im)
                    self._track_size = (w, h)
                except Exception:
                    self._track_tk = None
            if self._track_tk is not None:
                self.create_image(0, 0, image=self._track_tk, anchor="nw")
        if self._track_tk is None:
            # 兜底：矢量草地背景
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


# ---------------- 生图引擎设置 ----------------

# 引擎配置存 config.json；Key 用与密令相同的混淆存储（防肩窥，非加密）
# 每个引擎一套独立键（eng_<engine>_*），互不覆盖——用户实测 Agnes 与自定义
# 共用 agnes_* 时会互相冲掉配置。豆包无 API 配置，仅 agnes/custom 有。
ENGINE_LABELS = [("doubao", "豆包画布 · Seedream（扫码登录，免费额度）"),
                 ("agnes", "Agnes AI API（Key 计费，免登录）"),
                 ("custom", "自定义模型（OpenAI 兼容 API，填任意接口）")]
AGNES_SIZE_TIERS = ["1K", "2K", "3K", "4K"]
# 走 Agnes 同一套 OpenAI 兼容 /images/generations 协议的引擎
API_ENGINES = ("agnes", "custom")
ENGINE_KEYS = ("doubao", "agnes", "custom")
# 各 API 引擎的「自动完善」默认值：用户只填 Key 即可，地址/模型/档位自动带出
ENGINE_DEFAULTS = {
    "agnes": {"base_url": "https://apihub.agnes-ai.com/v1",
              "model": "agnes-image-2.1-flash", "size": "2K"},
    "custom": {"base_url": "https://api.openai.com/v1",
               "model": "gpt-image-1", "size": "2K"},
}


def _engine_key(engine: str, field: str) -> str:
    """独立配置键名：eng_<engine>_<field>。"""
    return "eng_%s_%s" % (engine, field)


def normalize_api_base(url: str) -> str:
    """自动完善 API 地址：去掉末尾的 /images/generations 等端点后缀。

    工具会自己补 /images/generations，用户填完整端点时精简成 /v1，
    避免配置存着冗余路径（拼两次会 404）。
    """
    u = (url or "").strip().rstrip("/")
    for suffix in ("/images/generations", "/images/edits", "/images"):
        if u.endswith(suffix):
            u = u[:-len(suffix)].rstrip("/")
            break
    return u


def load_engine_cfg(engine: str = None) -> dict:
    """读取某引擎配置；engine=None 读当前选中引擎，缺省回落豆包。

    独立键优先；没有独立键时，agnes/custom 迁移旧版 agnes_* 键（向后兼容
    升级用户——旧版两引擎共用一套键，无法区分本意，故两者都继承旧值），
    其余用 ENGINE_DEFAULTS 自动完善。
    """
    cfg = load_config()
    if engine is None:
        engine = str(cfg.get("engine") or "doubao").strip().lower()
    engine = str(engine or "doubao").strip().lower()
    if engine not in ENGINE_KEYS:
        engine = "doubao"
    defaults = ENGINE_DEFAULTS.get(engine, {})
    # 旧版 agnes_* 键迁移：agnes/custom 的独立键里「没有任何实质内容」时，
    # 若旧 agnes_* 有值则继承（旧版两引擎共用一套键，无法判断本意，都继承）。
    # 注意：不能只判断「eng_* 键是否存在」——键存在但值为空（如默认占位）时
    # 仍应迁移，否则升级用户打开设置看到的是空框，自己填过的东西像丢了。
    _own = lambda f: str(cfg.get(_engine_key(engine, f)) or "").strip()
    _old = lambda f: str(cfg.get("agnes_" + f) or "").strip()
    legacy = (engine in API_ENGINES
              and not any(_own(f) for f in ("api_key", "base_url", "model"))
              and any(_old(f) for f in ("api_key", "base_url", "model")))

    def _get(field, default=""):
        v = str(_own(field) or "")
        if not v and legacy:
            v = _old(field)
        if not v.strip():
            v = default
        return v

    return {
        "engine": engine,
        "api_key": _passcode_decode(str(_get("api_key", "") or "")),
        "base_url": normalize_api_base(str(_get("base_url", defaults.get("base_url", "")) or ""))
                    or defaults.get("base_url", ""),
        "model": str(_get("model", defaults.get("model", "")) or "").strip()
                 or defaults.get("model", ""),
        "size": str(((_old("size") if legacy and _old("size") else "")
                     or _get("size", defaults.get("size", "2K"))) or "2K").strip().upper(),
    }


def save_engine_cfg(ec: dict, set_current: bool = True):
    """把某引擎配置写到它自己的独立键，不动其他引擎。

    set_current=False 时只写配置键、不改全局 engine 选中项（供弹窗切换
    引擎时暂存用，避免把「当前引擎」偷偷改成刚切走的那个）。
    """
    cfg = load_config()
    engine = str(ec.get("engine") or "doubao").strip().lower()
    if engine not in ENGINE_KEYS:
        engine = "doubao"
    if set_current:
        cfg["engine"] = engine
    cfg[_engine_key(engine, "api_key")] = _passcode_encode(ec.get("api_key") or "")
    cfg[_engine_key(engine, "base_url")] = (ec.get("base_url") or "").strip()
    cfg[_engine_key(engine, "model")] = (ec.get("model") or "").strip()
    cfg[_engine_key(engine, "size")] = (ec.get("size") or "2K").strip().upper()
    save_config(cfg)


class MJPromptLibrary(tk.Toplevel):
    """🎬 MJ 风格册：像「风格收集册」那样按 人物 / 场景 / 道具 分类浏览纯风格词。

    单一数据源 = mj_style_lib.MJ_BOOK（人物/场景/道具 → 风格子类 → 纯英文风格词），
    与左区通用风格库彻底分离。选中条目 → 「写入①风格栏」→ 走「🔗 合并 → 提示词」
    链路进生图（不再覆盖提示词框），可叠加③栏资产一起合并。
    """

    def __init__(self, master, on_insert):
        super().__init__(master)
        self.title("🎬 MJ 风格册 · 人物 / 场景 / 道具（写入①栏 → 合并出图）")
        self.geometry("960x640")
        self.resizable(True, True)
        self.transient(master)
        self.grab_set()
        self._on_insert = on_insert
        self.configure(bg="#f6efdf")

        root = tk.Frame(self, bg="#f6efdf", padx=14, pady=12)
        root.pack(fill="both", expand=True)

        # 顶部说明
        tk.Label(root, text="选中风格 → 写入①栏 → 点主界面「🔗 合并 → 提示词」即可与资产一起生图；"
                 "只含风格描写，可套任意人物 / 场景 / 道具。",
                 font=(_UI_FONT, 9), fg="#6e5338", bg="#f6efdf",
                 wraplength=900, justify="left").pack(anchor="w", pady=(0, 8))

        # 中部：人物 / 场景 / 道具 三个标签页，各自 子类筛选 + 搜索 + 列表 + 预览
        self.nb = ttk.Notebook(root)
        self.nb.pack(fill="both", expand=True)
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self._refresh_list(_all=False))
        self._tabs = {}
        self._all_cats = msl.book_cats()
        self._sub_cbs = {}
        for cat in self._all_cats:
            page = tk.Frame(self.nb, bg="#f6efdf", padx=6, pady=6)
            subs = ["全部"] + msl.book_subcats(cat)
            n = len(msl.book_flat(cat))
            self.nb.add(page, text=" %s（%d）" % (cat, n))

            # 子类 + 搜索行
            filt = tk.Frame(page, bg="#f6efdf")
            filt.pack(fill="x", pady=(0, 5))
            tk.Label(filt, text="风格子类", font=(_UI_FONT, 9, "bold"),
                     fg="#6e5338", bg="#f6efdf").pack(side="left")
            scb = ttk.Combobox(filt, values=subs, state="readonly",
                               width=11, font=(_UI_FONT, 9))
            scb.current(0)
            scb.pack(side="left", padx=(6, 12))
            scb.bind("<<ComboboxSelected>>", lambda _e, c=cat: self._refresh_list(cat=c))
            self._sub_cbs[cat] = scb
            tk.Label(filt, text="搜索", font=(_UI_FONT, 9),
                     fg="#6e5338", bg="#f6efdf").pack(side="left")
            se = tk.Entry(filt, width=20, font=(_UI_FONT, 9),
                          relief="flat", bg="#fffef9", fg="#55432e",
                          highlightthickness=1, highlightbackground="#dccbaa")
            se.pack(side="left", padx=(6, 0))
            se.bind("<KeyRelease>", lambda _e, c=cat: self._refresh_list(cat=c))
            if not hasattr(self, "_searches"):
                self._searches = {}
            self._searches[cat] = se

            lstf = tk.Frame(page, bg="#f6efdf")
            lstf.pack(side="left", fill="y", padx=(0, 8))
            tk.Label(lstf, text="风格条目", font=(_UI_FONT, 9, "bold"),
                     fg="#6e5338", bg="#f6efdf").pack(anchor="w")
            lb = tk.Listbox(lstf, width=42, font=(_UI_FONT, 9),
                            bg="#fffef9", fg="#55432e", relief="flat",
                            highlightthickness=1, highlightbackground="#dccbaa",
                            selectbackground="#c9d9a8")
            lb.pack(side="left", fill="y")
            sb = ttk.Scrollbar(lstf, orient="vertical", command=lb.yview)
            sb.pack(side="left", fill="y")
            lb.configure(yscrollcommand=sb.set)
            lb.bind("<<ListboxSelect>>", lambda _e, c=cat: self._on_select(c))
            prevf = tk.Frame(page, bg="#f6efdf")
            prevf.pack(side="left", fill="both", expand=True)
            tk.Label(prevf, text="预览（纯英文风格词，写入①栏后可套任意主体）",
                     font=(_UI_FONT, 9, "bold"), fg="#6e5338", bg="#f6efdf").pack(anchor="w")
            pv = scrolledtext.ScrolledText(
                prevf, wrap="word", font=(_UI_FONT, 9), bg="#fffef9", fg="#55432e",
                relief="flat", highlightthickness=1, highlightbackground="#dccbaa",
                padx=8, pady=6)
            pv.pack(fill="both", expand=True)
            pv.configure(state="disabled")
            self._tabs[cat] = {"lb": lb, "pv": pv}

        # 底部：操作按钮
        bot = tk.Frame(root, bg="#f6efdf")
        bot.pack(fill="x", pady=(10, 0))
        tk.Button(bot, text="✅ 写入①风格栏（可合并）", font=(_UI_FONT, 10),
                  bg="#6f9455", fg="white", relief="flat", padx=14, pady=5,
                  command=self._insert).pack(side="left")
        tk.Button(bot, text="📋 复制", font=(_UI_FONT, 10),
                  bg="#efe4c9", fg="#55432e", relief="flat", padx=14, pady=5,
                  command=self._copy).pack(side="left", padx=(8, 0))
        tk.Button(bot, text="关闭", font=(_UI_FONT, 10),
                  bg="#efe4c9", fg="#55432e", relief="flat", padx=14, pady=5,
                  command=self.destroy).pack(side="right")
        self.cnt = tk.Label(bot, text="", font=(_UI_FONT, 8),
                            fg="#8a7a62", bg="#f6efdf")
        self.cnt.pack(side="left", padx=(14, 0))

        self._visible = {c: [] for c in self._all_cats}
        self._refresh_list(_all=True)

    def _active_cat(self):
        idx = self.nb.index("current")
        return self._all_cats[idx] if 0 <= idx < len(self._all_cats) else self._all_cats[0]

    def _items_for(self, cat):
        sub = self._sub_cbs[cat].get()
        return [(e["name"], e["remark"])
                for e in msl.book_entries(cat, sub)]

    def _refresh_list(self, _all=False, cat=None):
        cats = self._all_cats if _all else ([cat] if cat else [self._active_cat()])
        for c in cats:
            kw = self._searches[c].get().strip().lower()
            items = self._items_for(c)
            if kw:
                items = [(n, t) for n, t in items if kw in n.lower() or kw in t.lower()]
            self._visible[c] = items
            lb = self._tabs[c]["lb"]
            lb.delete(0, "end")
            for n, _t in items:
                lb.insert("end", n)
        active = self._active_cat()
        self.cnt.configure(text="%s：共 %d 条" % (active, len(self._visible.get(active, []))))
        self._show(active, None)

    def _on_select(self, cat):
        sel = self._tabs[cat]["lb"].curselection()
        vis = self._visible.get(cat, [])
        self._show(cat, vis[sel[0]] if sel and sel[0] < len(vis) else None)

    def _show(self, cat, item):
        pv = self._tabs[cat]["pv"]
        pv.configure(state="normal")
        pv.delete("1.0", "end")
        if item:
            pv.insert("1.0", item[1])
        pv.configure(state="disabled")

    def _current_text(self):
        cat = self._active_cat()
        sel = self._tabs[cat]["lb"].curselection()
        vis = self._visible.get(cat, [])
        return vis[sel[0]][1] if sel and sel[0] < len(vis) else ""

    def _insert(self):
        text = self._current_text()
        if not text:
            messagebox.showinfo("提示", "请先选一条风格条目。", parent=self)
            return
        self._on_insert(text)
        self.destroy()

    def _copy(self):
        text = self._current_text()
        if not text:
            messagebox.showinfo("提示", "请先选一条风格条目。", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_tip = None
        messagebox.showinfo("已复制", "已复制到剪贴板。", parent=self)


class EngineSettingsDialog(tk.Toplevel):
    """⚙ 模型设置：选择生图引擎、配置 Agnes API Key/模型/档位。"""

    def __init__(self, master, on_saved):
        super().__init__(master)
        self.title("⚙ 模型设置")
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()
        self._on_saved = on_saved
        # 三引擎配置各存一份到内存：下拉切换时暂存当前、载入目标，互不覆盖。
        # 保存时只把当前引擎写盘（其他引擎此前已各自保存过）。
        self._engine_cache = {k: load_engine_cfg(k) for k in ENGINE_KEYS}
        _cur = load_engine_cfg()["engine"]
        ec = self._engine_cache[_cur]
        # 记录「当前输入框显示的是哪个引擎」—— ComboboxSelected 触发时下拉
        # 已切到新引擎，必须用这个旧值去暂存/写盘，否则会把旧内容存进新引擎
        # 槽、覆盖掉新引擎自己的配置（表现为「切到 Agnes 后三个框全空」）。
        self._shown_engine = _cur
        self.configure(bg="#f6efdf")
        box = tk.Frame(self, bg="#f6efdf", padx=18, pady=14)
        box.pack(fill="both", expand=True)

        def _label(text):
            tk.Label(box, text=text, font=(_UI_FONT, 9, "bold"),
                     fg="#6e5338", bg="#f6efdf").pack(anchor="w", pady=(10, 2))

        _label("生图引擎")
        self.engine_cb = ttk.Combobox(
            box, values=[lbl for _k, lbl in ENGINE_LABELS],
            state="readonly", width=46, font=(_UI_FONT, 9))
        self.engine_cb.current(next(
            (i for i, (k, _l) in enumerate(ENGINE_LABELS) if k == ec["engine"]), 0))
        self.engine_cb.pack(fill="x")
        self.engine_cb.bind("<<ComboboxSelected>>",
                             lambda _e: self._on_engine_changed())

        # —— 引擎说明区：随所选引擎切换文案（Agnes / 自定义 各自不同）——
        self._hint_api = tk.Label(
            box, font=(_UI_FONT, 8), fg="#8a7a62", bg="#f6efdf",
            wraplength=400, justify="left")
        self._hint_api.pack(anchor="w", pady=(12, 0))
        self._hint_url = tk.Label(
            box, text="", font=(_UI_FONT, 8), fg="#8a7a62", bg="#f6efdf",
            wraplength=400, justify="left")
        self._hint_url.pack(anchor="w")
        self._refresh_engine_hint()

        _label("API Key")
        self.key_e = tk.Entry(box, show="*", width=46, font=(_UI_FONT, 10),
                              relief="flat", bg="#fffef9", fg="#55432e",
                              highlightthickness=1, highlightbackground="#dccbaa")
        self.key_e.insert(0, ec["api_key"])
        self.key_e.pack(fill="x", ipady=4)
        _label("API 地址")
        self.url_e = tk.Entry(box, width=46, font=(_UI_FONT, 10),
                              relief="flat", bg="#fffef9", fg="#55432e",
                              highlightthickness=1, highlightbackground="#dccbaa")
        self.url_e.insert(0, ec["base_url"])
        self.url_e.pack(fill="x", ipady=4)
        _label("模型 ID")
        self.model_e = tk.Entry(box, width=46, font=(_UI_FONT, 10),
                                relief="flat", bg="#fffef9", fg="#55432e",
                                highlightthickness=1, highlightbackground="#dccbaa")
        self.model_e.insert(0, ec["model"])
        self.model_e.pack(fill="x", ipady=4)
        _label("输出档位")
        self.size_cb = ttk.Combobox(box, values=AGNES_SIZE_TIERS,
                                    state="readonly", width=8, font=(_UI_FONT, 9))
        self.size_cb.set(ec["size"] if ec["size"] in AGNES_SIZE_TIERS else "2K")
        self.size_cb.pack(anchor="w")

        self.msg = tk.Label(box, text="", font=(_UI_FONT, 9), fg="#c9524f",
                            bg="#f6efdf", anchor="w", wraplength=400)
        self.msg.pack(fill="x", pady=(10, 0))
        row = tk.Frame(box, bg="#f6efdf")
        row.pack(fill="x", pady=(14, 0))
        tk.Button(row, text="保存", command=self._save,
                  bg="#6f9455", fg="white", activebackground="#4f7040",
                  activeforeground="white", relief="flat",
                  font=(_UI_FONT, 10, "bold"), padx=16, pady=5).pack(side="left")
        tk.Button(row, text="取消", command=self.destroy,
                  bg="#faf6e8", fg="#6e5338", activebackground="#f0e6cd",
                  activeforeground="#6e5338", relief="flat",
                  font=(_UI_FONT, 10), padx=14, pady=5).pack(side="left", padx=(8, 0))
        self.bind("<Escape>", lambda _e: self.destroy())

    def _selected_engine(self) -> str:
        return ENGINE_LABELS[self.engine_cb.current()][0]

    def _stash_current(self, engine=None):
        """把当前输入框内容暂存到「指定引擎」的内存槽。

        engine=None 时暂存到当前下拉选中项；切换引擎时必须显式传「切换前
        的引擎」，因为 ComboboxSelected 触发时下拉已变成目标引擎，此时用
        _selected_engine() 会把旧输入框内容错存进目标引擎、覆盖其配置。
        """
        eng = engine or self._selected_engine()
        self._engine_cache[eng] = {
            "engine": eng,
            "api_key": self.key_e.get().strip(),
            "base_url": normalize_api_base(self.url_e.get()),
            "model": self.model_e.get().strip(),
            "size": self.size_cb.get(),
        }

    def _load_engine_fields(self, ec):
        """把某引擎的配置载入输入框。"""
        self.key_e.delete(0, "end")
        self.key_e.insert(0, ec.get("api_key") or "")
        self.url_e.delete(0, "end")
        self.url_e.insert(0, ec.get("base_url") or "")
        self.model_e.delete(0, "end")
        self.model_e.insert(0, ec.get("model") or "")
        self.size_cb.set(ec.get("size") if ec.get("size") in AGNES_SIZE_TIERS else "2K")

    def _on_engine_changed(self):
        """切换生图引擎：暂存「切换前引擎」的输入并写盘 → 载入目标引擎配置。

        切走即写盘：即使用户不点「保存」直接关窗，刚编辑过的引擎配置也
        不会丢（三个引擎各自独立落键）。

        关键：ComboboxSelected 事件触发时下拉 current() 已是「新引擎」，
        必须用 _shown_engine（切换前显示的引擎）去 stash/写盘；用
        _selected_engine() 会把旧输入框内容错存进新引擎并覆盖，导致切到
        Agnes/custom 时三个框全空。
        """
        prev = self._shown_engine
        self._stash_current(prev)                       # 旧内容存回旧引擎槽
        save_engine_cfg(self._engine_cache[prev], set_current=False)
        eng = self._selected_engine()                   # 目标引擎
        self._shown_engine = eng
        self._load_engine_fields(self._engine_cache[eng])
        self.msg.configure(text="")
        self._refresh_engine_hint()

    def _refresh_engine_hint(self):
        """按当前引擎刷新「API 地址 / API 区块」两处说明文案。"""
        eng = self._selected_engine()
        if eng == "custom":
            self._hint_api.configure(text=(
                "—— 自定义模型：填任意「OpenAI 兼容」图像接口的地址、Key 与模型 ID，"
                "工具会走 /images/generations 协议直连（无需豆包/浏览器）。"
                "地址/模型/档位已自动带默认值，改 Key 即可用——"))
            self._hint_url.configure(text=(
                "地址填到 /v1 即可（工具自动补 /images/generations，填了完整端点"
                "会自动去掉）。例：https://api.openai.com/v1、"
                "https://dashscope.aliyuncs.com/compatible-mode/v1"
                "（模型 ID 如 qwen-image、gpt-image-1）"))
        elif eng == "agnes":
            self._hint_api.configure(text=(
                "—— Agnes AI API（platform.agnes-ai.com 注册获取 Key，邮箱即可不绑卡）——"))
            self._hint_url.configure(text=(
                "国际站默认，中国站改为 https://api.agnes-ai.cn/v1"
                "（填到 /v1 即可，不要带 /images/generations）"))
        else:
            self._hint_api.configure(text=(
                "—— 豆包画布 · Seedream：扫码登录免费额度，无需填 Key/地址/模型 ——"))
            self._hint_url.configure(text="")

    def _save(self):
        engine = self._selected_engine()
        self._stash_current(self._shown_engine)   # 当前输入落回它实际显示的引擎槽
        ec = dict(self._engine_cache[engine])
        # 自定义模型必须三件齐全（地址/Key/模型名），Agnes 只强校验 Key
        if engine in API_ENGINES and not ec["api_key"]:
            self.msg.configure(
                text="所选引擎必须填写 API Key"
                    + ("（自定义接口请在上方填好 地址 + Key + 模型 ID）"
                       if engine == "custom"
                       else "（platform.agnes-ai.com 注册获取）"))
            return
        if engine == "custom" and not ec["base_url"]:
            self.msg.configure(text="自定义模型必须填写 API 地址（OpenAI 兼容接口）")
            return
        if engine == "custom" and not ec["model"]:
            self.msg.configure(text="自定义模型必须填写模型 ID")
            return
        # 三个引擎各自写自己的独立键——在弹窗里切过并编辑的引擎都不丢
        for k in ENGINE_KEYS:
            save_engine_cfg(self._engine_cache[k], set_current=False)
        save_engine_cfg(ec, set_current=True)   # 最后把选中引擎校正为当前
        self.destroy()
        if self._on_saved:
            self._on_saved(engine)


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
        self.selftest_mode = "--selftest" in sys.argv   # 自测模式：不弹交互窗
        root.title("采蘑菇小女孩的画坊 " + APP_VERSION)
        root.geometry("1280x920")
        root.minsize(1120, 800)
        # 新启动图标：任务栏用 ico，标题栏/其他平台用 PNG
        try:
            ico = app_paths.resource("assets/app_icon.ico")
            if ico.exists() and sys.platform == "win32":
                root.iconbitmap(str(ico))
            png = app_paths.resource("assets/app_icon.png")
            if png.exists():
                self._icon_photo = tk.PhotoImage(file=str(png))
                root.iconphoto(True, self._icon_photo)
        except Exception:
            pass
        self.q = queue.Queue()
        self._ai_busy_groups = set()   # 正在识别的板块（各板块按钮互不干涉）
        self._ai_busy_ts = {}          # group -> 进入 busy 的时间戳（僵尸自愈用）
        self._ai_cancel_set = set()    # 用户请求取消识别的板块
        self._ai_last_job = {}         # group -> 最近一次识别任务参数（「🔄 重取」复用）
        self._ai_busy_stale = 300      # busy 超过 5 分钟视为僵尸（识别正常 10~40s）
        self._gen_proc = None          # 当前生图子进程（⏹ 取消用）
        self._cancel_gen = False       # 用户请求取消生图
        self._last_gen = None          # (会话ID, 画布ID, 命名) 最近一次生成（🔄 重新获取用）
        # AI 常驻识别线程：playwright 对象绑定创建线程，所有 AI 浏览器操作
        # 都在 _ai_loop 里执行；浏览器常驻，每个对话账号只开一次、登录一次
        self._ai_q = queue.Queue()
        self._ai_thread = threading.Thread(target=self._ai_loop, daemon=True)
        self._ai_thread.start()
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
        # 按钮：扁平奶油底 + 细木边 + 明显悬停反馈，去掉老式凸起边框
        st.configure("TButton", background="#f3ead4", foreground=self.INK,
                     bordercolor="#cbb894", darkcolor="#e2d5b6",
                     lightcolor="#fbf6e8", relief="flat", borderwidth=1,
                     focalthickness=0, padding=(13, 6),
                     font=(_UI_FONT, 9))
        st.map("TButton", background=[("pressed", "#dfd0ad"),
                                      ("active", "#fbf2dc")],
               bordercolor=[("active", self.WOOD)],
               foreground=[("disabled", "#b0a48c")])
        # 次要按钮：更轻的木色，用于「清空/移除」这类低风险操作
        st.configure("Soft.TButton", background="#faf4e6",
                     foreground=self.WOOD_DK, bordercolor="#d8c8a8",
                     relief="flat", borderwidth=1, padding=(10, 5),
                     font=(_UI_FONT, 9))
        st.map("Soft.TButton", background=[("pressed", "#e9dcc0"),
                                           ("active", "#fffaf0")],
               foreground=[("disabled", "#b0a48c")])
        # 主按钮：蘑菇红，加大内边距与字重，像童话绘本里的糖果按钮
        st.configure("Accent.TButton", background=self.RED,
                     foreground="#fffdf8", font=(_UI_FONT, 10, "bold"),
                     bordercolor="#8f302d", darkcolor="#8f302d",
                     lightcolor=self.RED_HV, relief="flat", borderwidth=1,
                     padding=(18, 8))
        st.map("Accent.TButton", background=[("pressed", "#8f302d"),
                                             ("active", self.RED_HV),
                                             ("disabled", "#d9b3b1")],
               bordercolor=[("active", "#7d2825")],
               foreground=[("disabled", "#f7e4e3")])
        # 次主按钮：森林绿，和红色主按钮形成明确层级
        st.configure("Green.TButton", background=self.GREEN,
                     foreground="#fffdf8", font=(_UI_FONT, 9, "bold"),
                     bordercolor="#5e7d4b", darkcolor="#5e7d4b",
                     lightcolor="#9dc084", relief="flat", borderwidth=1,
                     padding=(15, 7))
        st.map("Green.TButton", background=[("pressed", self.GREEN_DK),
                                            ("active", "#88ad70"),
                                            ("disabled", "#b7c9a4")],
               bordercolor=[("active", "#526d42")],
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
        # AI 补全字段：淡紫底 + 紫字，和普通规则识别字段一眼区分
        st.configure("AI.TEntry", fieldbackground="#efe6f5",
                     foreground="#6b3fa0", insertcolor="#6b3fa0",
                     bordercolor="#b79ad4", lightcolor="#efe6f5",
                     darkcolor="#b79ad4")
        st.map("AI.TEntry", lightcolor=[("focus", "#9b6fc7")])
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
        # 左区上下严格对半分：上=风格收集册，下=工作日志（uniform 保证等分）
        left.grid_rowconfigure(0, weight=1, uniform="leftsplit")
        left.grid_rowconfigure(1, weight=1, uniform="leftsplit")
        left.grid_columnconfigure(0, weight=1)

        # —— 风格收集册 ——
        style_box = ttk.LabelFrame(left, text=" 🎨 风格收集册（选中即套用画风） ")
        style_box.grid(row=0, column=0, sticky="nsew", pady=(0, 3))
        # 两级分类导航：大类 → 小类（替代原「全部+标签」单选堆）
        cats = ttk.Frame(style_box, style="Panel.TFrame")
        cats.pack(fill="x", padx=6, pady=(6, 2))
        self.big_var = tk.StringVar(value="真人")
        self.small_var = tk.StringVar(value="全部")
        ttk.Label(cats, text="大类", style="Panel.TLabel").pack(side="left")
        big_cb = ttk.Combobox(cats, textvariable=self.big_var, width=9,
                              values=STYLE_BIGS, state="readonly")
        big_cb.pack(side="left", padx=(4, 12))
        ttk.Label(cats, text="小类", style="Panel.TLabel").pack(side="left")
        self.small_cb = ttk.Combobox(cats, textvariable=self.small_var, width=9,
                                     values=["全部"], state="readonly")
        self.small_cb.pack(side="left", padx=(4, 0))
        big_cb.bind("<<ComboboxSelected>>", self._on_big_change)
        self.small_cb.bind("<<ComboboxSelected>>",
                           lambda _e: self.refresh_styles())
        srow = ttk.Frame(style_box, style="Panel.TFrame")
        srow.pack(fill="x", padx=6, pady=(2, 4))
        ttk.Label(srow, text="搜索", style="Panel.TLabel").pack(side="left")
        self.search = tk.StringVar()
        ent = ttk.Entry(srow, textvariable=self.search, width=20)
        ent.pack(side="left", fill="x", expand=True, padx=(4, 0))
        ent.bind("<KeyRelease>", lambda _e: self.refresh_styles())
        self.style_list = tk.Listbox(
            style_box, width=32, height=15, exportselection=False,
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

        # —— 工作日志：左区下半部分（与风格册等高对半分） ——
        logbox = ttk.LabelFrame(left, text=" 🌱 工作日志 ")
        logbox.grid(row=1, column=0, sticky="nsew", pady=(3, 0))
        self.log = scrolledtext.ScrolledText(logbox, height=7, state="disabled",
                                             font=("Consolas", 9), wrap="word",
                                             background=self.BG_PAPER,
                                             foreground="#6b5a44",
                                             relief="flat",
                                             highlightthickness=0)
        self.log.pack(fill="both", expand=True, padx=2, pady=2)

        # ===== 右侧：功能区 =====
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True)

        # 采到的图列表（置顶：生成结果第一时间可见）
        lst = ttk.LabelFrame(right, text=" 🖼️ 采到的图（双击打开） ")
        lst.pack(fill="x", padx=12, pady=(8, 2))
        self.listbox = tk.Listbox(lst, height=3, font=(_UI_FONT, 9),
                                  relief="flat", background=self.BG_INPUT,
                                  foreground=self.INK,
                                  selectbackground=self.GREEN_LT,
                                  selectforeground=self.GREEN_DK,
                                  highlightthickness=1,
                                  highlightbackground=self.BORDER,
                                  highlightcolor=self.GREEN, activestyle="none")
        self.listbox.pack(fill="x", padx=2, pady=2)
        self.listbox.bind("<Double-Button-1>", lambda _e: self.open_selected())

        # 模式已精简（2026-12 用户要求）：只保留「剧集资产」——
        # 普通生图与角色资产（设定图四视图）功能整体取消，
        # 预设行/批量模式/角色表单一并移除。变量兼容保留供旧逻辑引用。
        self.mode = tk.StringVar(value="drama")
        self.batch = tk.BooleanVar(value=False)
        _lvals, _llabels = ltm.choices()
        self.layout_cb_index = tk.IntVar(value=0)

        # 剧集资产面板（唯一模式）：人物/场景/道具三板块，
        # 每板块独立描述 + 模板 + 智能识别；识别结果组装进③资产提示词栏。
        # 填空表单已整体剔除（2026-12 用户要求）：字段由 AI 智能识别直接回填。
        self.drama_frame = ttk.LabelFrame(right, text=" 📖 剧集资产（人物 / 场景 / 道具 · AI 智能识别 → 合并 → 生图） ")
        krow = ttk.Frame(self.drama_frame, style="Panel.TFrame")
        krow.pack(fill="x", padx=6, pady=(4, 2))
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
        ttk.Label(krow, text="展板版式：", style="Panel.TLabel").pack(side="left", padx=(10, 0))
        self.layout_cb = ttk.Combobox(krow, width=26, state="readonly", values=_llabels)
        self.layout_cb.current(0)
        self.layout_cb.pack(side="left", padx=(2, 0))
        self.layout_cb.bind("<<ComboboxSelected>>",
                            lambda _e: self._on_layout_change(self.layout_cb))
        # 版式锁定：勾选后下拉不可改、识别/切模板都不重置，值持久化。
        # 用户实测：给第一个角色选了「特写三视图板」，识别第二个角色后
        # 版式被改动、出了另一种展板结构——锁定后固定用选定版式。
        self.layout_lock = tk.BooleanVar(value=False)
        self.layout_lock_cb = ttk.Checkbutton(
            krow, text="🔒 锁定版式", style="Panel.TCheckbutton",
            variable=self.layout_lock, command=self._on_layout_lock_change)
        self.layout_lock_cb.pack(side="left", padx=(6, 0))
        self.drama_layout_label = ttk.Label(krow, text="", style="Panel.Soft.TLabel")
        self.drama_layout_label.pack(side="left", padx=(4, 0))
        self._soft("描述粘进板块 → 点该板块「🤖 智能识别」→ 自动写入③栏 → 点「🔗 合并」→ 生图。",
                   self.drama_frame, panel=True).pack(anchor="w", padx=8, pady=(2, 0))

        # 三板块：人物 / 场景 / 道具。模板类别由板块决定（描述是道具就按道具
        # 模板提取，不再受全局下拉影响——修复「输入道具却给人物提示词」）。
        self.ASSET_GROUPS = [
            ("人物", "👤", ["character", "beast", "herd", "mixed", "relation"]),
            ("场景", "🏔", ["scenesheet", "interior", "exterior"]),
            ("道具", "🏺", ["propsheet", "prop", "asset3view", "heroprop", "syslight"]),
        ]
        self.box_widgets = {}    # group -> {"tpl","btn","stat","src"}
        self.box_fields = {}     # group -> {字段名: 值}（AI 识别回填，替代填空表单）
        self.box_outputs = {}    # group -> 组装后的资产提示词（③栏分段来源）
        self._last_kind = None   # 最近一次组装的模板 kind（取图片命名用）
        for gname, gicon, kinds in self.ASSET_GROUPS:
            gbox = ttk.Frame(self.drama_frame, style="Panel.TFrame")
            gbox.pack(fill="x", padx=6, pady=(3, 0))
            grow = ttk.Frame(gbox, style="Panel.TFrame")
            grow.pack(fill="x")
            ttk.Label(grow, text="%s %s" % (gicon, gname), style="Panel.TLabel").pack(side="left")
            tpl_cb = ttk.Combobox(grow, width=28, state="readonly",
                                  values=[db.TPL[k]["label"] for k in kinds])
            tpl_cb.current(0)
            tpl_cb.pack(side="left", padx=(10, 6))
            btn = ttk.Button(grow, text="🤖 智能识别", style="Accent.TButton",
                             command=lambda g=gname: self.ai_smart_extract(g))
            btn.pack(side="left")
            clr = ttk.Button(grow, text="🗑 清除", width=7,
                             command=lambda g=gname: self.clear_box(g))
            clr.pack(side="left", padx=(6, 0))
            stop = ttk.Button(grow, text="⏹ 取消", width=6, state="disabled",
                              command=lambda g=gname: self.ai_cancel(g))
            stop.pack(side="left", padx=(4, 0))
            regrab = ttk.Button(grow, text="🔄 重取", width=7,
                                command=lambda g=gname: self.ai_regrab(g))
            regrab.pack(side="left", padx=(4, 0))
            stat = ttk.Label(grow, text="", style="Panel.Soft.TLabel")
            stat.pack(side="left", padx=(8, 0))
            txt = tk.Text(gbox, height=3, font=(_UI_FONT, 9), wrap="word",
                          background=self.BG_INPUT, foreground=self.INK,
                          highlightthickness=1, highlightbackground=self.BORDER,
                          relief="flat")
            txt.pack(fill="x", padx=(26, 0), pady=(1, 0))
            # 命名框：AI 识别后自动填入名称；可手改，改完回车立即重新组装。
            # 名称既决定图片文件名，也会被画进图里当标题——防 AI 编造名字
            # （如描述"林七七"被识别成"沈青霜"）的最后一道人工关卡。
            nrow = ttk.Frame(gbox, style="Panel.TFrame")
            nrow.pack(fill="x", padx=(26, 0), pady=(1, 0))
            ttk.Label(nrow, text="命名：", style="Panel.TLabel").pack(side="left")
            name_e = ttk.Entry(nrow, width=22)
            name_e.pack(side="left")
            self._soft("AI 识别后自动填入，可手改，改完按回车立即重新组装"
                       "（决定图片文件名与图内标题）", nrow, panel=True).pack(
                side="left", padx=(8, 0))
            name_e.bind("<Return>", lambda _e, g=gname: self._reassemble_box(g))
            name_e.bind("<FocusOut>", lambda _e, g=gname: self._reassemble_box(g))
            self.box_widgets[gname] = {"tpl": tpl_cb, "btn": btn, "clr": clr,
                                       "stop": stop, "re": regrab,
                                       "stat": stat, "src": txt, "name": name_e}
            tpl_cb.bind("<<ComboboxSelected>>",
                        lambda _e, g=gname: self._on_box_tpl_change(g))
        self._update_group_states()

        # 🤖 会话行（单账号模式）：一个账号登录一次，浏览器常驻在线，
        # 识别与生图共用同一个在线浏览器；账号池与后台模式已取消
        airow = ttk.Frame(self.drama_frame, style="Panel.TFrame")
        airow.pack(fill="x", padx=6, pady=(2, 3))
        # 兼容保留（不再展示）：旧逻辑引用这两个控件
        self.ai_account_cb = ttk.Combobox(airow, width=12, state="readonly",
                                          values=["跟随账号池"])
        self.ai_account_cb.current(0)
        self.ai_shared = tk.BooleanVar(value=True)
        # 后台模式已取消：headless 下豆包会吞回车（指令发不出），可见浏览器更稳
        self.ai_headless = tk.BooleanVar(value=False)
        ttk.Label(airow, text="会话", style="Panel.TLabel").pack(side="left", padx=(26, 6))
        # 手动会话登录：打开工具后点一下，弹浏览器扫码，登录态长期复用
        ttk.Button(airow, text="🔑 会话登录", width=11,
                   command=self.session_login).pack(side="left")
        # 恢复网页对话：旧浏览器卡死/识别卡住时用——强关旧窗口+清 CDP 端口，
        # 全新开一个干净窗口重新扫码（不复用坏窗口）。
        ttk.Button(airow, text="🔄 恢复网页", width=11,
                   command=self.reset_web_session).pack(side="left", padx=(6, 0))
        self._soft("登录一次长期复用：识别与生图共用同一个在线浏览器，"
                   "额度用完/网页卡死分别点「会话登录」「恢复网页」",
                   airow, panel=True).pack(side="left", padx=(10, 0))

        # 🧩 合成区：① 风格提示词 ＋ ③ 资产提示词（各板块识别结果自动分段写入）
        segbox = ttk.LabelFrame(self.drama_frame,
                                text=" 🧩 合成（① 风格 ＋ ③ 资产提示词 → 合并 → 生图） ",
                                style="Panel.TFrame")
        segbox.pack(fill="both", expand=True, padx=6, pady=(2, 4))
        self.seg_use = {}

        def _seg_row(label, key, default_on, tip, height):
            row = ttk.Frame(segbox, style="Panel.TFrame")
            row.pack(fill="x", padx=4, pady=(3, 0))
            var = tk.BooleanVar(value=default_on)
            ttk.Checkbutton(row, text=label, variable=var,
                            style="Panel.TCheckbutton").pack(side="left")
            self._soft(tip, row, panel=True).pack(side="left", padx=(8, 0))
            txt = tk.Text(segbox, height=height, font=(_UI_FONT, 9), wrap="word",
                          background=self.BG_INPUT, foreground=self.INK,
                          highlightthickness=1, highlightbackground=self.BORDER,
                          relief="flat")
            txt.pack(fill="both", expand=True, padx=4, pady=(1, 0))
            self.seg_use[key] = var
            return txt

        self.seg_style = _seg_row("① 风格提示词", "style", True,
                                  "点左区风格后自动填入，可手改", 3)
        # 🤖 英文风格提取：粘贴任意描述 → 豆包只回「英文风格 + 分类」→ 写入①栏
        # 只保留风格描写，不含具体人物/场景内容；复用登录态免费识别链路。
        srow = ttk.Frame(segbox, style="Panel.TFrame")
        srow.pack(fill="x", padx=4, pady=(3, 0))
        self._soft("🤖 英文风格提取：", srow, panel=True).pack(side="left")
        self.style_src = tk.Text(srow, height=2, font=(_UI_FONT, 9), wrap="word",
                                 background=self.BG_INPUT, foreground=self.INK,
                                 highlightthickness=1, highlightbackground=self.BORDER,
                                 relief="flat")
        self.style_src.pack(side="left", fill="x", expand=True, padx=(4, 4))
        self.style_ai_btn = ttk.Button(srow, text="🤖 提取英文风格",
                                       style="Soft.TButton",
                                       command=self.ai_extract_style)
        self.style_ai_btn.pack(side="left")
        self.style_ai_stop = ttk.Button(srow, text="⏹", width=3,
                                        style="Soft.TButton", state="disabled",
                                        command=lambda: self.ai_cancel(STYLE_GROUP))
        self.style_ai_stop.pack(side="left", padx=(2, 0))
        self.style_ai_re = ttk.Button(srow, text="🔄", width=3,
                                      style="Soft.TButton", state="disabled",
                                      command=lambda: self.ai_regrab(STYLE_GROUP))
        self.style_ai_re.pack(side="left", padx=(2, 0))
        self.style_ai_stat = ttk.Label(srow, text="", style="Panel.Soft.TLabel")
        self.style_ai_stat.pack(side="left", padx=(6, 0))
        # 伪板块：复用 busy/cancel/regrab/AI 线程那条链路所需的统一控件键。
        # name 用一个隐藏 Entry 占位——seg_clear / _reset_asset_output 会遍历
        # box_widgets 对 name 做 delete，给它独立控件避免清掉风格源输入。
        self._style_name_stub = ttk.Entry(srow, width=1)
        self._style_name_stub.pack_forget()
        self.box_widgets[STYLE_GROUP] = {
            "btn": self.style_ai_btn, "stop": self.style_ai_stop,
            "re": self.style_ai_re, "stat": self.style_ai_stat,
            "src": self.style_src, "tpl": None, "name": self._style_name_stub}
        self.seg_asset = _seg_row("③ 资产提示词", "asset", True,
                                  "每次识别自动清空旧内容，只回填最新一轮识别结果，可手改", 6)
        mrow = ttk.Frame(segbox, style="Panel.TFrame")
        mrow.pack(fill="x", padx=4, pady=(3, 0))
        ttk.Button(mrow, text="🔗 合并 → 提示词", style="Accent.TButton",
                   command=self.seg_merge).pack(side="left")
        ttk.Button(mrow, text="清空全部", style="Soft.TButton",
                   command=self.seg_clear).pack(side="right")
        # 按模板默认值直接组装（不依赖网页智能识别）：点按钮即把该板块
        # 当前模板的成品提示词写进③栏，最后仍点「🔗 合并 → 提示词」统合并。
        # 智能识别不可用时，这是完全本地的出图捷径。
        drow = ttk.Frame(segbox, style="Panel.TFrame")
        drow.pack(fill="x", padx=4, pady=(2, 0))
        ttk.Label(drow, text="模板直出：", style="Panel.Soft.TLabel").pack(side="left")
        for _g in ("人物", "场景", "道具"):
            ttk.Button(drow, text="%s模板合并" % _g, style="Soft.TButton",
                       command=lambda gg=_g: self.assemble_default(gg)).pack(
                           side="left", padx=(4, 0))
        self._soft("识别 = 全新一轮：点击板块「🤖 智能识别」时自动清空③栏旧内容，"
                   "新结果回填后点「🔗 合并 → 提示词」→「开始生成」。"
                   "图片按识别出的资产名自动命名（同名自动加序号）。"
                   "「模板直出」无需识别，按模板默认值写入③栏。",
                   segbox, panel=True).pack(anchor="w", padx=6, pady=(0, 3))

        # 提示词
        top = ttk.Frame(right)
        top.pack(fill="x", padx=12, pady=(6, 2))
        trow = ttk.Frame(top)
        trow.pack(fill="x")
        ttk.Label(trow, text="✨ 提示词：").pack(side="left")
        ttk.Button(trow, text="🗑 一键清空", style="Soft.TButton",
                   command=self.clear_prompt).pack(side="left", padx=(8, 0))
        ttk.Button(trow, text="🎬 MJ风格", style="Soft.TButton",
                   command=self.open_mj_library).pack(side="left", padx=(8, 0))
        self.style_state = ttk.Label(trow, text="（未选风格，直接使用下方提示词）",
                                     foreground=self.INK_SOFT)
        self.style_state.pack(side="left", padx=(8, 0))
        # 「套用风格库前缀」勾选随普通生图取消；风格注入统一走①栏风格定义
        self.use_style = tk.BooleanVar(value=True)
        self.prompt = tk.Text(top, height=5, wrap="word", font=(_UI_FONT, 10),
                              background=self.BG_INPUT, foreground=self.INK,
                              insertbackground=self.WOOD_DK, relief="flat",
                              highlightthickness=1, highlightbackground=self.BORDER,
                              highlightcolor=self.GREEN, padx=6, pady=4)
        self.prompt.pack(fill="x")
        self.prompt.insert("1.0", "（板块「🤖 智能识别」→「🔗 合并」后，此处为最终生图提示词，可手动微调）")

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

        # 账号池已取消（单账号模式）：控件对象保留仅供旧逻辑引用，不再展示
        self.account_cb = ttk.Combobox(settings, width=14, state="readonly")
        self.auto_switch = tk.BooleanVar(value=False)   # 额度自动切换已取消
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
        self.btn_engine = ttk.Button(outrow, text="⚙ 模型设置", width=11,
                                     command=self.open_engine_settings)
        self.btn_engine.pack(side="left", padx=(8, 0))
        self.btn_patch = ttk.Button(outrow, text="🩹 检查更新", width=11,
                                    command=self.check_patch_update)
        self.btn_patch.pack(side="left", padx=(8, 0))
        self._refresh_engine_button()

        # 按钮行
        btns = ttk.Frame(right)
        btns.pack(fill="x", padx=12, pady=(6, 2))
        self.go = ttk.Button(btns, text="🍄 开始生成", style="Accent.TButton",
                             command=self.start)
        self.go.pack(side="left")
        self.btn_cancel = ttk.Button(btns, text="⏹ 取消", state="disabled",
                                     command=self.cancel_gen)
        self.btn_cancel.pack(side="left", padx=(8, 0))
        self.btn_refetch = ttk.Button(btns, text="🔄 重新获取", state="disabled",
                                      command=self.refetch_gen)
        self.btn_refetch.pack(side="left", padx=(8, 0))
        # 后台静默已取消：生图直接复用在线浏览器（可见窗口）
        self.silent = tk.BooleanVar(value=False)
        ttk.Button(btns, text="打开保存位置", command=self.open_folder).pack(side="right")
        ttk.Button(btns, text="打开选中图片", command=self.open_selected).pack(side="right", padx=(0, 8))
        self.status = ttk.Label(btns, text="就绪", foreground=self.GREEN_DK)
        self.status.pack(side="left", padx=(14, 0))

        # 采蘑菇小姑娘进度条：右栏常驻（原工作日志位置），
        # 点击「开始生成」即开始行走
        self.progress = MushroomProgress(right, height=92)
        self.progress.pack(fill="x", padx=12, pady=(2, 2))
        self.phase_info = None          # ((i, total, phase), 开始时间)

        # 右区空白处背景：远山小路加蘑菇，铺满进度条下方剩余空间
        self._art_img = None
        try:
            img = tk.PhotoImage(file=str(RES / "bg_banner.png"))
            factor = max(1, img.width() // 1000, img.height() // 300)
            if factor > 1:
                img = img.subsample(factor, factor)
            self._art_img = img
            art = tk.Label(right, image=img, bg=self.BG_PAPER)
            art.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        except Exception:
            art = tk.Frame(right, bg=self.BG_PAPER)
            art.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        # 剧集资产是唯一模式：面板默认展开（插在提示词区之前）
        self.drama_frame.pack(fill="x", padx=12, pady=(6, 0),
                              before=self.prompt.master)
        self.log_write("[模式] 剧集资产（人物/场景/道具三板块）\n")
        # 初始填充风格小类选项 + 风格列表（依赖 search/style_list/style_state）
        self._on_big_change()
        # 恢复持久化的展板版式与锁定状态（最后一步，避免被前面的状态刷新覆盖）
        self._restore_layout_pref()

    # ---------------- 模式切换 ----------------
    def switch_mode(self):
        """模式已精简为唯一「剧集资产」；保留方法兼容旧调用/自检。"""
        self.mode.set("drama")
        self.log_write("[模式] 剧集资产（人物/场景/道具三板块）\n")

    # ---------------- 风格库 ----------------
    def _on_big_change(self, _e=None):
        """大类切换 → 联动小类下拉可选项。"""
        big = self.big_var.get()
        groups = {style_category(s["name"])[1] for s in self.styles
                  if style_category(s["name"])[0] == big}
        vals = [g for g in _SMALL_ORDER if g == "全部" or g in groups]
        for g in sorted(groups):
            if g not in vals:
                vals.append(g)
        self.small_cb.configure(values=vals)
        if self.small_var.get() not in vals:
            self.small_var.set("全部")
        self.refresh_styles()

    def refresh_styles(self):
        big, small = self.big_var.get(), self.small_var.get()
        kw = self.search.get().strip()
        rows = []
        for s in self.styles:
            b, sm = style_category(s["name"])
            if b != big or (small != "全部" and sm != small):
                continue
            rows.append(s)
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
        """选择/清除风格后的联动。

        剧集模板（三栏合成）模式：只把风格定义刷新进①风格栏，**不自动
        组装**——表单值不再被自动塞进③栏/最终提示词，组装只由
        「② 组装模板提示词」或「🔗 合并 → 提示词」按钮触发。"""
        try:
            if self.follow_style.get():
                self.seg_set_style()
                name = (self.current_style or {}).get("name") or ""
                if name:
                    self.status.configure(
                        text="已选风格「%s」→ 已写入①栏；要点「🔗 合并 → 提示词」"
                             "或「② 组装模板提示词」才会生效到出图" % name,
                        foreground="#0a7d32")
        except Exception as exc:
            self.log_write("[提示] 风格联动失败：%s\n" % exc)

    def _layout_locked(self):
        """展板版式是否已锁定（锁定后不随角色/识别/切模板被改）。"""
        return bool(getattr(self, "layout_lock", None) and self.layout_lock.get())

    def _save_layout_pref(self):
        """持久化版式索引 + 锁定状态到 config.json（重启后恢复）。"""
        try:
            cfg = load_config()
            cfg["layout_index"] = int(self.layout_cb_index.get())
            cfg["layout_lock"] = self._layout_locked()
            save_config(cfg)
        except Exception:
            pass

    def _on_layout_lock_change(self):
        """勾选/取消「🔒 锁定版式」：锁定时记下当前版式，解锁时恢复可选。"""
        locked = self._layout_locked()
        if locked:
            self._save_layout_pref()
            self.log_write("[版式] 🔒 已锁定为「%s」——后续识别任意角色/切模板"
                           "都不会再改版式；取消勾选可解锁\n" % self._layout_cb_text())
            self.status.configure(text="🔒 展板版式已锁定：%s" % self._layout_cb_text(),
                                  foreground="#0a7d32")
        else:
            self._save_layout_pref()
            self.log_write("[版式] 已解锁，可重新选择展板版式\n")
        # 同步下拉可用态：锁定时不可手动改；人物模板才可选
        is_char = self._box_kind("人物") == "character"
        try:
            self.layout_cb.configure(
                state=("disabled" if locked else ("readonly" if is_char else "disabled")))
        except Exception:
            pass

    def _restore_layout_pref(self):
        """启动时恢复持久化的版式索引与锁定状态（在 build 完成后调用）。"""
        try:
            cfg = load_config()
            idx = int(cfg.get("layout_index") or 0)
            n = len(ltm.choices()[0])
            idx = max(0, min(n - 1, idx))
            self.layout_cb_index.set(idx)
            self.layout_cb.current(idx)
            lock = bool(cfg.get("layout_lock", False))
            self.layout_lock.set(lock)
            is_char = self._box_kind("人物") == "character"
            self.layout_cb.configure(
                state=("disabled" if lock else ("readonly" if is_char else "disabled")))
            if lock:
                self.log_write("[版式] 已恢复锁定的展板版式「%s」\n" % self._layout_cb_text())
        except Exception:
            pass

    def _on_layout_change(self, source=None):
        """切换展板版式：同步索引与两个面板的下拉。

        剧集模式（三栏合成）不自动组装——版式在点「② 组装模板提示词」时
        生效（画幅随组装更新）；角色资产模式保留自动重组。"""
        if self._layout_locked():
            # 版式已锁定：忽略任何切换请求，把下拉拉回锁定值
            try:
                self.layout_cb.current(self.layout_cb_index.get())
            except Exception:
                pass
            return
        if source is not None:
            self.layout_cb_index.set(source.current())
        self._save_layout_pref()   # 记住用户选的版式，重启/识别第二个角色都跟随
        idx = self.layout_cb_index.get()
        try:
            self.layout_cb.current(idx)
        except tk.TclError:
            pass
        if getattr(self, "layout_char_cb", None) is not None:
            try:
                self.layout_char_cb.current(idx)
            except tk.TclError:
                pass
        if self.mode.get() == "drama":
            self.status.configure(
                text="展板版式已切换为「%s」，人物板块已按新版式重新组装，"
                     "点「🔗 合并 → 提示词」生效" % self._layout_cb_text(),
                foreground="#0a7d32")
            # 「② 组装模板提示词」按钮已移除，切版式必须就地重组，
            # 否则合并后提示词不会跟随版式（用户实测反馈）。
            if getattr(self, "box_fields", None) and \
                    "人物" in self.box_fields and \
                    "人物" in getattr(self, "box_widgets", {}):
                self._reassemble_box("人物")
        self._auto_reassemble()
        # 用户要求（2026-12-06）：切换展板版式后，提示词自动重拼并写回合并
        # 提示词框——无需再点「🔗 合并 → 提示词」。③栏已按新版式重组，
        # 这里静默把①③栏合并刷新进 prompt（空栏不动、不弹窗）。
        self._auto_merge_to_prompt()

    def _show_preview(self, style):
        self.style_preview.configure(state="normal")
        self.style_preview.delete("1.0", "end")
        if style:
            remark = style["remark"] or "（该风格无提示词内容）"
            note = (style.get("note") or "").strip()
            if note:
                self.style_preview.insert(
                    "1.0", "中文简介：%s\n\n英文风格词（注入①栏）：\n%s"
                    % (note, remark[:160] + ("…" if len(remark) > 160 else "")))
            else:
                self.style_preview.insert(
                    "1.0", remark[:160] + ("…" if len(remark) > 160 else ""))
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

    def open_mj_library(self):
        """🎬 MJ风格：一键定位到左区风格册的「MJ风格」大类，交互与其他风格完全一致。"""
        try:
            self.big_var.set("MJ风格")
            self.small_var.set("全部")
            self.search.set("")
            self._on_big_change()
            self.status.configure(
                text="已切到左区「MJ风格」：人物/场景/道具，点选即写入①栏，再点「🔗 合并 → 提示词」出图",
                foreground="#0a7d32")
        except Exception as e:
            self.log_write("[MJ风格] 定位失败：%s\n" % e)
            messagebox.showerror("MJ风格", "定位失败：%s" % e)

    def _mj_apply_style(self, text):
        """MJ 风格册选中条目 → 写入①风格栏（不碰提示词框），走「🔗 合并 → 提示词」
        链路与③栏资产一起进生图；勾选状态自动打开。"""
        if not hasattr(self, "seg_style"):
            return
        self.seg_style.delete("1.0", "end")
        self.seg_style.insert("1.0", text)
        self.seg_use["style"].set(True)
        self.status.configure(
            text="已从 MJ 风格册写入①栏，点「🔗 合并 → 提示词」即可与资产一起出图",
            foreground="#0a7d32")
        self.log_write("[MJ风格册] 已写入①风格栏（%d 字），待合并出图\n" % len(text))

    def update_style_state(self):
        if self.current_style and self.use_style.get():
            mode = self.mode.get() if hasattr(self, "mode") else "normal"
            if mode in ("drama", "char"):
                tip = "组装时自动注入提示词最前方（板块组装时生效）"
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

    # ---------------- 提示词预设（UI 已随普通生图取消，方法保留空实现） ----------------
    def refresh_presets(self, select=None):
        pass

    def load_preset(self):
        messagebox.showinfo("提示", "预设功能已随普通生图模式取消。")

    def save_preset(self):
        messagebox.showinfo("提示", "预设功能已随普通生图模式取消。")

    def del_preset(self):
        messagebox.showinfo("提示", "预设功能已随普通生图模式取消。")

    # ---------------- 剧集模板 ----------------
    # ---------------- 三板块：模板选择 / 字段 / 组装 ----------------
    def _box_kind(self, group):
        """板块当前模板 kind（按板块内下拉）。"""
        lbl = self.box_widgets[group]["tpl"].get()
        kinds = dict((g, ks) for g, _i, ks in self.ASSET_GROUPS)[group]
        for k in kinds:
            if db.TPL[k]["label"] == lbl:
                return k
        return kinds[0]

    def _group_of_kind(self, kind):
        """kind 属于哪个板块。"""
        for g, _i, ks in self.ASSET_GROUPS:
            if kind in ks:
                return g
        return "道具"

    def _on_box_tpl_change(self, group):
        """板块内切换模板：联动展板版式可用性；该板块已组装过（有缓存
        字段）时立即用新模板重新组装③栏，并**自动把合并结果写回提示词框**
        （用户要求 2026-12-06：切换模板时提示词依然自动改变到合并提示词框，
        不必再点「🔗 合并 → 提示词」）。"""
        self._update_group_states()
        self.log_write("[板块] 「%s」模板已切换为「%s」\n" % (
            group, self.box_widgets[group]["tpl"].get()))
        if group in self.box_fields:
            self._reassemble_box(group)
            self._auto_merge_to_prompt()
        else:
            self.log_write("[提示] 该板块尚未组装/识别，切换模板即生效\n")

    def _update_group_states(self):
        """按人物板块当前模板更新展板版式可用性（版式仅人物模板可用）。

        版式锁定后：绝不改索引（不随角色/识别/切模板被重置），下拉保持
        禁用。未锁定时：仅当人物模板非 character 才回落标准展板——但
        用户手动选过版式（索引非 0）时也保留，避免识别第二个角色时
        把选好的版式悄悄改掉。"""
        is_char = self._box_kind("人物") == "character"
        locked = self._layout_locked()
        if not locked and not is_char and self.layout_cb_index.get() == 0:
            self.layout_cb_index.set(0)
            self.layout_cb.current(0)
        if locked:
            state = "disabled"
        else:
            state = "readonly" if is_char else "disabled"
        try:
            self.layout_cb.configure(state=state)
        except Exception:
            pass
        self.drama_layout_label.configure(
            text=("🔒 已锁定" if locked else
                  ("" if is_char else "（展板版式仅「人物设定」模板可选）")))

    def _collect_field_specs(self, kind):
        """板块模板的字段 spec：[(key,label,default),...]。

        「题材体系」不在 AI 提取范围（组装器内部自动取值，跟随风格 →
        默认东方神话）。
        """
        tpl = db.TPL[kind]
        return [(k, lab, d) for k, lab, d in tpl["fields"] if k != "题材体系"]

    def assemble_box(self, kind, fields, group=None):
        """用板块字段组装资产提示词。

        「命名」框有内容时覆盖名称字段（用户手改优先于 AI 识别值）。
        结果只写入③栏对应【板块】分段与各板块状态（**不**直接改最终
        提示词框）——最终提示词只由「🔗 合并 → 提示词」按钮生成，
        彻底杜绝「识别结果自动窜进提示词」。
        返回 db.assemble 结果 dict。
        """
        if group is None:
            group = self._group_of_kind(kind)
        fields = dict(fields or {})
        wname = self.box_widgets.get(group, {}).get("name")
        override = (wname.get().strip() if wname is not None else "")
        # 命名框有值 → 手改优先覆盖名称字段；命名框为空 → **不覆盖**，
        # 保留缓存里 AI 识别的名称（否则一次版式切换重组就会把识别到的
        # 名称抹掉，之后命名永远显示「未命名」，正文也随残缺字段漂移）
        if override:
            fields[db.TPL[kind]["name_key"]] = override
        if group in self.box_widgets:
            self.box_fields[group] = fields   # 缓存与命名覆盖保持一致
        follow = self._follow_name(bool(self.follow_style.get()))
        lkey = self._layout_key_for(kind)
        res = db.assemble(kind, dict(fields or {}), shibao=bool(self.shibao.get()),
                          realism=bool(self.realism.get()), follow_style=follow,
                          layout_key=lkey)
        self.box_outputs[group] = res["positive"]
        self._last_kind = kind
        self._render_seg_asset()
        self.seg_set_style()
        self.ratio.set(res.get("ratio") or "16:9")
        self.box_widgets[group]["stat"].configure(
            text="✓ 已组装 %d 字｜命名 %s" % (len(res["positive"]),
                                              res["name"] or "未命名"))
        self.log_write("[剧集资产] 「%s」板块（%s）已组装：命名 %s，画幅 %s%s\n" % (
            group, db.TPL[kind]["label"], res["name"] or "未命名",
            res.get("ratio") or "16:9",
            "，风格跟随「%s」" % follow if follow else ""))
        return res

    def _reassemble_box(self, group):
        """「命名」框回车/失焦后：用板块缓存字段 + 新命名重新组装该板块。"""
        if group not in self.box_fields:
            return
        wname = self.box_widgets.get(group, {}).get("name")
        if wname is None:
            return
        kind = self._box_kind(group)
        self.assemble_box(kind, self.box_fields[group], group=group)
        self.log_write("[命名] 「%s」板块已按命名「%s」重新组装，"
                       "请点「🔗 合并 → 提示词」更新最终提示词\n" % (
                           group, wname.get().strip() or "未命名"))

    def assemble_default(self, group):
        """「模板直出」：按该板块当前模板的**默认值**组装成品提示词，
        写进③栏【板块】分段（不依赖网页智能识别、不占额度、纯本地）。

        智能识别不可用（网页卡死/未登录/风控）时，这是完整的出图捷径：
        点人物/场景/道具任一按钮 → 该板块模板默认字段组装 → 写入③栏；
        可继续点其他板块；最后点「🔗 合并 → 提示词」统一合并出图。
        命名框为空时自动填入模板默认名（方便后续改名/出图命名）。"""
        if group not in self.box_widgets:
            return
        kind = self._box_kind(group)
        fields = {k: d for k, _lab, d in db.TPL[kind]["fields"]}
        res = self.assemble_box(kind, fields, group=group)
        wname = self.box_widgets[group].get("name")
        if wname is not None and not wname.get().strip():
            try:
                wname.delete(0, "end")
                wname.insert(0, res.get("name") or "")
            except Exception:
                pass
        self.log_write("[模板直出] 「%s」板块按模板「%s」默认值组装进③栏"
                       "（%d 字，命名 %s）——无需智能识别，点其他板块继续，"
                       "最后点「🔗 合并 → 提示词」出图\n" % (
                           group, db.TPL[kind]["label"], len(res["positive"]),
                           res.get("name") or "未命名"))
        self.status.configure(
            text="「%s」模板提示词已写入③栏，可继续点其他模板，"
                 "最后点「🔗 合并 → 提示词」" % group, foreground="#0a7d32")

    def clear_box(self, group):
        """🗑 独立清除某板块：描述框、命名、识别字段与③栏分段一并清空，
        方便直接粘贴下一条内容；不影响其他板块与最终提示词。"""
        w = self.box_widgets.get(group)
        if w is None:
            return
        w["src"].delete("1.0", "end")
        w["name"].delete(0, "end")
        w["stat"].configure(text="")
        self.box_fields.pop(group, None)
        self.box_outputs.pop(group, None)
        if self._last_kind and self._group_of_kind(self._last_kind) == group:
            self._last_kind = None
        self._render_seg_asset()
        self.log_write("[清除] 「%s」板块已清空（描述/命名/识别结果），"
                       "可粘贴下一条内容；其他板块不受影响\n" % group)

    def _render_seg_asset(self):
        """把各板块组装结果按【板块】分段渲染进③栏（空板块跳过）。"""
        if not hasattr(self, "seg_asset"):
            return
        parts = []
        for gname, _icon, _ks in self.ASSET_GROUPS:
            t = (self.box_outputs.get(gname) or "").strip()
            if t:
                parts.append("【%s】\n%s" % (gname, t))
        self.seg_asset.delete("1.0", "end")
        if parts:
            self.seg_asset.insert("1.0", "\n\n".join(parts))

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

    # ---------------- 🤖 智能体精准识别（复用豆包登录态） ----------------
    def _ai_mark_busy(self, group):
        """登记某板块进入 busy（记录时间戳，供僵尸自愈判定）。"""
        self._ai_busy_groups.add(group)
        self._ai_busy_ts[group] = time.time()

    def _ai_mark_idle(self, group):
        """清某板块 busy 忙态。"""
        self._ai_busy_groups.discard(group)
        self._ai_busy_ts.pop(group, None)

    def _ai_cleanup_zombie(self, group, queue_items=None):
        """清理僵尸 busy：任务线程没真正投递/异常死掉/工具曾强关时，
        busy 会被遗留——此后智能识别、重取全被「已在识别中」误挡，永远
        不执行。这里判定两类僵尸并解锁，返回是否清掉了某板块的僵尸。
          ① 该 group 在 busy 但距进入已超 _ai_busy_stale（正常识别 10~40s，
             绝不超 5 分钟）；
          ② 该 group 在 busy 但 _ai_q 里已没有它排队的任务（任务线程早死，
             不会再来 ai_done 触发 discard）。
        queue_items：可选，传入则用它当「队列快照」判定（自测注入用）；
        不传则读真实 _ai_q。"""
        now = time.time()
        cleaned = False
        busy = set(self._ai_busy_groups)
        for g in busy:
            ts = self._ai_busy_ts.get(g, 0)
            stale_time = (now - ts > self._ai_busy_stale) if ts else True
            # 队列里是否还有该 group 的排队任务（正常识别线程一定投过队）
            items = queue_items
            if items is None:
                try:
                    items = list(self._ai_q.queue)
                except Exception:
                    items = None
            if items is None:
                q_has = True   # 读队列异常时保守：不误清
            else:
                q_has = False
                for item in items:
                    if isinstance(item, tuple) and len(item) > 4 and \
                            item[4] == g and item[0] not in \
                            ("__release__", "__prewarm__"):
                        q_has = True
                        break
            if stale_time or not q_has:
                self._ai_mark_idle(g)
                cleaned = True
                self.log_write("[智能识别] ⚠ 检测到「%s」板块忙态僵尸"
                               "（任务线程未投递/异常退出），已自动解锁\n" % g)
        return cleaned

    def ai_smart_extract(self, group):
        """🤖 板块智能识别入口：让豆包智能体按该板块模板提取字段。

        流程：读**本板块**描述框 → 构造提取指令（附本板块模板的成品
        提示词作参考文风）→ 投递到 AI 常驻线程（复用登录态，免费）→
        回主线程把字段写进板块缓存并组装进③栏。
        各板块按钮互不干涉：只禁用本板块按钮，其他板块可继续点击排队；
        只发送本板块描述框内容（不再回落剪贴板，杜绝发错内容）。
        """
        box = self.box_widgets.get(group)
        if box is None:
            return
        # 入口先清僵尸 busy：任务线程早死/工具曾强关导致忙态遗留时，
        # 否则会永远卡在「已在识别中」不执行——这是用户实测卡死的根因。
        self._ai_cleanup_zombie(group)
        if group in self._ai_busy_groups:
            self.log_write("[智能识别] 「%s」板块已在识别中，请稍候…\n" % group)
            return
        shared = bool(getattr(self, "ai_shared", None) and self.ai_shared.get())
        if shared and getattr(self, "running", False):
            messagebox.showwarning(
                "智能识别",
                "正在生图：共用账号模式下，识别与生图用的是同一个账号登录态，"
                "不能同时进行。\n\n请等生成完成后再点「🤖 智能识别」"
                "（或取消勾选「与生图共用账号」改用独立对话账号）。",
                parent=self.root)
            return
        text = box["src"].get("1.0", "end").strip()
        if not text:
            messagebox.showinfo(
                "智能识别",
                "「%s」板块描述框是空的。\n\n请先把描述粘贴进该板块描述框"
                "（只识别本板块框里的内容），例如：\n黑漆漆盘面法器，盘面刻有"
                "古篆纹路，盘面原有微光\n\n然后点该板块的「🤖 智能识别」。" % group,
                parent=self.root)
            return
        # AI 对话账号：跟随账号池 或 用户在「对话账号」下拉指定的账号
        ai_sel = self.ai_account_cb.get() if hasattr(self, "ai_account_cb") else ""
        pool_name = self.account_cb.get() or "默认"
        chosen = pool_name if ai_sel in ("", "跟随账号池") else ai_sel
        account = "" if chosen == "默认" else chosen
        kind = self._box_kind(group)
        specs = self._collect_field_specs(kind)
        # min_fields 必须在下面 _ai_last_job 记录前算好——曾因赋值被挪到
        # 函数末尾，导致 ai_smart_extract 一进来就在 _ai_last_job 处抛
        # UnboundLocalError，任务没投递、busy 却已加上，表现为「僵尸解锁」
        # 反复刷屏但智能识别完全不执行。
        min_fields = max(1, min(3, len(specs) // 3))
        tpl_label = db.TPL[kind]["label"]
        # 套入资产提取提示词：把该板块模板按默认值组装出的成品发给豆包作
        # 参考，AI 填的值能直接对齐模板文风
        example = ""
        try:
            base = {k: d for k, _l, d in db.TPL[kind]["fields"]}
            ex_res = db.assemble(kind, base,
                                 shibao=bool(self.shibao.get()),
                                 realism=bool(self.realism.get()),
                                 follow_style=None,
                                 layout_key=self._layout_key_for(kind))
            example = ex_res.get("positive") or ""
        except Exception:
            example = ""
        prompt = ax.build_prompt(text, specs, tpl_label, example=example)
        queued = bool(self._ai_busy_groups)   # 其他板块正在识别 → 本板块排队
        self._ai_mark_busy(group)
        self._ai_cancel_set.discard(group)
        self._ai_last_job[group] = {
            "prompt": prompt, "specs": list(specs), "min_fields": min_fields,
            "account": account, "src": text,
            "headless": bool(self.ai_headless.get()), "shared": shared}
        try:
            box["btn"].configure(state="disabled")   # 只禁用本板块按钮
            box["stop"].configure(state="normal")
            box["re"].configure(state="disabled")
        except Exception:
            pass
        if queued:
            box["stat"].configure(text="排队中…（前一板块识别完成后自动开始）")
            self.status.configure(
                text="🤖 「%s」已排队（%s·%s）…" % (group, group, tpl_label),
                foreground="#6b3fa0")
        else:
            box["stat"].configure(text="识别中…（约 10~40 秒）")
            self.status.configure(
                text="🤖 豆包智能识别中（%s·%s）…复用登录态，约 10~40 秒" % (
                    group, tpl_label), foreground="#6b3fa0")
        self.log_write("\n[智能识别] 「%s」板块 → 模板「%s」（账号 %s，%d 字描述，"
                       "%d 个字段%s）%s，等待豆包回复…\n" % (
                           group, tpl_label, account or "默认", len(text),
                           len(specs),
                           "，展板版式「%s」" % self._layout_cb_text()
                           if kind == "character" else "",
                           "，已排队" if queued else ""))
        # 识别 = 全新一轮：点击时清空上一轮产物（③栏/板块缓存/命名框），
        # 等新识别结果回填——旧资产不再和新资产串在同一张图里
        self._reset_asset_output(group)
        threading.Thread(target=self._ai_extract_worker,
                         args=(prompt, specs, min_fields, account, group, text,
                               bool(self.ai_headless.get()), shared),
                         daemon=True).start()

    def ai_extract_style(self):
        """🤖 英文风格提取：把粘贴的描述发给豆包，只回「英文风格 + 分类」。

        与板块资产识别走同一条登录态链路（免费）；结果只保留风格描写，
        写入①风格提示词栏，不含任何具体人物/场景内容。
        """
        group = STYLE_GROUP
        self._ai_cleanup_zombie(group)
        if group in self._ai_busy_groups:
            self.log_write("[风格提取] 英文风格识别进行中，请稍候…\n")
            return
        shared = bool(getattr(self, "ai_shared", None) and self.ai_shared.get())
        if shared and getattr(self, "running", False):
            messagebox.showwarning(
                "英文风格提取",
                "正在生图：共用账号模式下识别与生图不能同时进行。\n"
                "请等生成完成，或取消勾选「与生图共用账号」。", parent=self.root)
            return
        text = self.style_src.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo(
                "英文风格提取",
                "请先在上方「🤖 英文风格提取」输入框粘贴一段描述"
                "（人物/场景/道具/参考图文字均可）。\n\n"
                "豆包会只抽取其中的视觉风格，回你一段英文风格词 + 分类，"
                "不含具体人物或场景描写。", parent=self.root)
            return
        pool_name = self.account_cb.get() or "默认"
        ai_sel = self.ai_account_cb.get() if hasattr(self, "ai_account_cb") else ""
        chosen = pool_name if ai_sel in ("", "跟随账号池") else ai_sel
        account = "" if chosen == "默认" else chosen
        specs = ax.STYLE_SPECS
        min_fields = 1
        try:
            catalog = msl.catalog_text()
        except Exception:
            catalog = ""
        prompt = ax.build_style_prompt(text, catalog=catalog)
        queued = bool(self._ai_busy_groups)
        self._ai_mark_busy(group)
        self._ai_cancel_set.discard(group)
        self._ai_last_job[group] = {
            "prompt": prompt, "specs": list(specs), "min_fields": min_fields,
            "account": account, "src": text,
            "headless": bool(self.ai_headless.get()), "shared": shared}
        try:
            self.style_ai_btn.configure(state="disabled")
            self.style_ai_stop.configure(state="normal")
            self.style_ai_re.configure(state="disabled")
        except Exception:
            pass
        self.style_ai_stat.configure(text="排队中…" if queued else "识别中…")
        self.status.configure(
            text="🤖 豆包英文风格提取中（只回风格+分类）…", foreground="#6b3fa0")
        self.log_write("\n[风格提取] 已投递（账号 %s，%d 字描述%s）：只回英文风格+分类，"
                       "不含主体/场景…\n" % (
                           account or "默认", len(text), "，已排队" if queued else ""))
        threading.Thread(target=self._ai_extract_worker,
                         args=(prompt, specs, min_fields, account, group, text,
                               bool(self.ai_headless.get()), shared),
                         daemon=True).start()

    def ai_cancel(self, group, _q_items=None):
        """⏹ 取消该板块识别：中断正在进行的抓取，或让排队任务直接跳过。

        _q_items：可选的队列快照（自测注入用）；生产调用不传，
        _ai_cleanup_zombie 会读真实 _ai_q。"""
        box = self.box_widgets.get(group)
        if box is None:
            return
        # 先解锁僵尸忙态（任务线程早死/工具曾强关遗留）——若该板块在 busy
        # 但队列里已无它排队的任务，_ai_cleanup_zombie 会直接清掉，
        # 此时取消按钮点击即完成解锁，无需再等 ai_done。
        self._ai_cleanup_zombie(group, queue_items=_q_items)
        if group not in self._ai_busy_groups:
            # 僵尸已被清掉 / 本就无任务：按钮复位即可
            try:
                box["btn"].configure(state="normal")
                box["stop"].configure(state="disabled")
                box["re"].configure(state="normal")
                box["stat"].configure(text="")
            except Exception:
                pass
            self.log_write("[智能识别] 「%s」板块无进行中的识别（忙态已解锁）。\n" % group)
            return
        self._ai_cancel_set.add(group)
        try:
            box["stat"].configure(text="取消中…")
        except Exception:
            pass
        self.log_write("[智能识别] 「%s」板块：已请求取消，正在中断当前识别…\n" % group)
        self.status.configure(text="🤖 正在取消「%s」的识别…" % group,
                              foreground="#8a7a62")

    def ai_regrab(self, group):
        """🔄 重取：不重发指令，直接抓取豆包上一条回复并解析回填。

        适用：指令已发出但回复卡住/解析失败/上次取消——豆包其实已经
        生成过回复，重发指令既浪费又可能连发，直接抓即可。
        """
        box = self.box_widgets.get(group)
        if box is None:
            return
        self._ai_cleanup_zombie(group)   # 重取前同样先解锁僵尸忙态
        if group in self._ai_busy_groups:
            self.log_write("[智能识别] 「%s」板块正在识别中，无需重取。\n" % group)
            return
        job = self._ai_last_job.get(group)
        if not job:
            messagebox.showinfo(
                "重新获取",
                "「%s」板块还没有识别记录。\n\n先用「🤖 智能识别」发送一次指令；"
                "之后若回复一直卡住/解析失败/被取消，点「🔄 重取」即可直接"
                "抓取豆包已生成的回复（不重发指令、不重复消耗）。" % group,
                parent=self.root)
            return
        shared = bool(getattr(self, "ai_shared", None) and self.ai_shared.get())
        if shared and getattr(self, "running", False):
            messagebox.showwarning(
                "重新获取",
                "正在生图：共用账号模式下不能同时识别。\n\n请等生成完成后再试。",
                parent=self.root)
            return
        self._ai_mark_busy(group)
        self._ai_cancel_set.discard(group)
        try:
            box["btn"].configure(state="disabled")
            box["stop"].configure(state="normal")
            box["re"].configure(state="disabled")
        except Exception:
            pass
        box["stat"].configure(text="重新获取中…（不重发指令）")
        self.status.configure(text="🤖 正在重新获取「%s」的回复…" % group,
                              foreground="#6b3fa0")
        self.log_write("\n[智能识别] 「%s」板块 → 🔄 重新获取：不重发指令，"
                       "直接抓取上一条回复…\n" % group)
        threading.Thread(target=self._ai_extract_worker,
                         args=(job["prompt"], job["specs"], job["min_fields"],
                               job["account"], group, job["src"],
                               job["headless"], job["shared"], True),
                         daemon=True).start()

    def _ai_profile(self, account, shared=False):
        """AI 识别用的浏览器 profile。

        shared=True（推荐）：直接用账号池账号的 profile——与画布/生图同一
        份登录态，不存在复制 Cookie，登录状态天然一致。
        shared=False：独立 profile（base+"-ai"），与生图互不干扰，可并行。
        """
        base = wg.account_dir(account)
        return base if shared else base.parent / (base.name + "-ai")

    def _ai_extract_worker(self, prompt, specs, min_fields, account, group,
                           src, headless, shared, regrab=False):
        """把识别任务提交给 AI 常驻线程（playwright 对象绑定创建线程，
        不能在其他线程调用，故不再走子进程、直接投递到 _ai_loop）。
        src：描述原文，用于完成后校验 AI 返回的名称是否逐字来自原文。
        headless：后台无窗口模式（仅在扫码登录时临时切可见窗口）。
        shared：与生图共用账号 profile。
        regrab：True=重新获取模式（不重发指令，只抓上一条回复）。"""
        self._ensure_ai_thread()   # AI 常驻线程死了就自动重启，接着消费队列
        self._ai_q.put((prompt, list(specs), min_fields, account, group,
                        src, headless, shared, regrab))

    def _ensure_ai_thread(self):
        """投递识别任务前检查 AI 常驻线程是否存活；崩了立即重启。

        _ai_loop 里的浏览器状态（pw/ctx）是线程局部变量，重启新线程会
        重建它们（等于重开浏览器/重新扫码），这正是「恢复识别能力」的
        效果。Queue 线程安全，重启后新线程接着消费堆在队列里的任务。
        这是「完全没有反应」的最终保险：哪怕 _ai_loop 因未捕获异常终止，
        下一次点智能识别也会自动把它拉活，任务不会永久卡死。"""
        th = getattr(self, "_ai_thread", None)
        if th is not None and th.is_alive():
            return
        self.log_write("[AI] 检测到识别线程已停止，自动重启以恢复智能识别…\n")
        self._ai_thread = threading.Thread(target=self._ai_loop, daemon=True)
        self._ai_thread.start()

    def _ai_loop(self):
        """AI 常驻线程：浏览器每账号只开一次、登录一次，之后所有识别复用
        同一活动页面。默认后台无窗口模式（headless）运行，不弹浏览器；
        仅在未登录需要扫码时临时切可见窗口，扫码成功后自动转回后台。
        各板块任务按提交顺序串行执行；异常（浏览器崩溃/超时等）自动重试
        一次（重开浏览器），仍失败才上报并附带异常详情。"""
        pw = ctx = None
        cur_account = None
        cur_headless = None
        cur_shared = None
        cur_reused = False   # 当前浏览器是否为 CDP 接入的在线浏览器

        def _drop_browser():
            nonlocal pw, ctx, cur_account, cur_headless, cur_shared, cur_reused
            try:
                if pw is not None:
                    # 接入的在线浏览器归原持有者（登录进程）管理，
                    # 只断开自己的 CDP 连接，绝不能把窗口关掉
                    if not cur_reused:
                        ctx.close()
                    pw.stop()
            except Exception:
                pass
            ctx = pw = None
            cur_account = None
            cur_headless = None
            cur_shared = None
            cur_reused = False

        def _launch(headless, acc, shd):
            nonlocal pw, ctx, cur_account, cur_headless, cur_shared, cur_reused
            _drop_browser()
            log("[AI] 启动 AI 识别引擎（%s，账号 %s%s）…" % (
                "后台无窗口" if headless else "可见浏览器", acc or "默认",
                "，与生图共用登录态" if shd else "，独立对话登录态"))
            # 优先接入已在线的浏览器（会话登录保活的那个窗口）；
            # 不在线才新开。识别直接跑在用户登录的同一个窗口里。
            pw, ctx, cur_reused = wg.acquire_browser(
                headless=headless, profile=self._ai_profile(acc, shd))
            if cur_reused:
                log("[AI] ✓ 已接入在线浏览器，识别直接复用这个窗口")
            cur_account = acc
            cur_headless = headless
            cur_shared = shd

        while True:
            job = self._ai_q.get()
            if job is None:
                break
            if job[0] == "__release__":
                # 生图前的释放请求：优雅关闭常驻浏览器，解除账号 profile
                # 目录锁（否则生图子进程 launch 同一 profile 会报
                # 「已在另一个浏览器会话中打开」）。下次识别会自动重开。
                _drop_browser()
                try:
                    job[1].set()
                except Exception:
                    pass
                continue
            if job[0] == "__prewarm__":
                # 会话登录完成：把常驻浏览器开起来并打开豆包页面，
                # 保持在线——识别/生图直接复用这个窗口，不用再扫码。
                # 登录窗口的浏览器进程可能还没完全释放 profile 目录锁，
                # 最多重试 3 次（每次失败丢弃实例等 2 秒再开）。
                ok_pw, last_err = False, ""
                for _i in range(3):
                    try:
                        if ctx is None or cur_account != job[2] or \
                                cur_headless is None or cur_headless:
                            _launch(False, job[2], True)
                        wg.goto_chat(wg.ensure_page(ctx), log=log)
                        ok_pw = True
                        break
                    except Exception as exc:
                        last_err = str(exc)[:120]
                        _drop_browser()
                        time.sleep(2)
                if ok_pw:
                    log("[登录] 浏览器已保持在线——识别/生图将直接复用"
                        "这个窗口")
                else:
                    log("[登录] ✗ 浏览器预热失败（下次点「智能识别」会"
                        "自动重开）：%s" % last_err)
                try:
                    job[1].set()
                except Exception:
                    pass
                continue
            try:
                prompt, specs, min_fields, account, group, src, headless, shared, regrab = job

                def log(s):
                    self.q.put(("line", str(s).rstrip("\n") + "\n"))

                # 排队期间被用户取消的任务：直接跳过，不再启动
                if group in self._ai_cancel_set:
                    self._ai_cancel_set.discard(group)
                    log("[智能识别] 「%s」板块的识别任务已在开始前取消。" % group)
                    self.q.put(("ai_done", ({}, "cancelled", "", 1, account,
                                            group, src)))
                    continue

                def _cancelled():
                    return group in self._ai_cancel_set

                got, err_kind, raw, code = {}, "", "", 0
                last_exc = ""
                scanned_visible = False   # 本次识别是否靠可见窗口扫码救回
                captcha_solved = False    # 本次识别是否靠可见窗口完成人机验证
                attempts = 0
                while attempts < 2:
                    attempts += 1
                    try:
                        if ctx is None or cur_account != account or \
                                cur_headless != headless or cur_shared != shared:
                            _launch(headless, account, shared)
                        parsed, text, err = wg.run_ai_extract(
                            ctx, prompt, specs, timeout=120, min_fields=min_fields,
                            account=account, log=log, headless=cur_headless,
                            cancel_check=_cancelled, regrab=regrab)
                        if err == "captcha" and cur_headless:
                            # 后台模式看不到豆包的人机验证弹层（点选图片+拖拽）
                            # → 切出可见窗口重试；可见模式下 run_ai_extract 会
                            # 就地等待用户完成点选
                            log("[AI] 豆包触发了人机验证（后台模式看不见弹层）"
                                "→ 切出可见浏览器窗口…")
                            _launch(False, account, shared)
                            captcha_solved = True
                            log("[AI] 请在浏览器窗口里：点选符合描述的图片 → "
                                "拖到下方 → 点「提交」（最长等 3 分钟）…")
                            parsed, text, err = wg.run_ai_extract(
                                ctx, prompt, specs, timeout=120,
                                min_fields=min_fields, account=account,
                                log=log, headless=False,
                                cancel_check=_cancelled, regrab=regrab)
                        if err == "not_logged_in":
                            # 登录恢复唯一通道：弹出可见窗口扫码（手动登录）。
                            # 借登录态/导入画布曾能骗过页面检测，但死会话会让
                            # 发送静默失败（回车发不出、输入框残留），反而更难
                            # 排查——回归最直白的方式：未登录就扫码。
                            _drop_browser()
                            log("[AI] 账号「%s」登录态失效 → 弹出浏览器窗口，"
                                "请扫码登录（扫码后需在手机上点「确认」，"
                                "最长等 5 分钟）…" % (account or "默认"))
                            _launch(False, account, shared)
                            try:
                                ok = wg.wait_login_scan(ctx, seconds=300, log=log)
                            except Exception:
                                ok = False   # 扫码窗口被关闭等：不算异常
                            if ok:
                                scanned_visible = True
                                parsed, text, err = wg.run_ai_extract(
                                    ctx, prompt, specs, timeout=120,
                                    min_fields=min_fields, account=account,
                                    log=log, headless=False)
                            else:
                                err = "login_scan_timeout"
                        if err == "cancelled":
                            # 用户取消：立即收尾，不走任何重试/扫码分支
                            got, raw, err_kind = parsed, text, err
                            code = 1
                            break
                        if err == "send_failed":
                            if attempts < 2:
                                # 指令没发出去（输入框残留）：页面状态可疑，
                                # 直接重开一轮再发（重试轮会重新 goto 聊天页）
                                log("[AI] 指令未发送成功，自动重试一次…")
                                continue
                            # 重试仍发不出去：多半是「会话半死」——页面看着
                            # 已登录但服务端会话已作废，回车发不出。清 Cookie
                            # 强制出现登录墙，弹窗重新扫码。
                            log("[AI] 重试仍发送失败 → 登录会话可能已失效，"
                                "弹出浏览器窗口重新扫码…")
                            _drop_browser()
                            _launch(False, account, shared)
                            try:
                                ok = wg.force_relogin_scan(ctx, seconds=300, log=log)
                            except Exception:
                                ok = False
                            if ok:
                                scanned_visible = True
                                parsed, text, err = wg.run_ai_extract(
                                    ctx, prompt, specs, timeout=120,
                                    min_fields=min_fields, account=account,
                                    log=log, headless=False)
                            else:
                                err = "login_scan_timeout"
                        got, raw, err_kind = parsed, text, err
                        code = 0 if not err else 1
                        break
                    except Exception as exc:
                        last_exc = "%s: %s" % (type(exc).__name__, exc)
                        log("[智能识别] 异常（第 %d 次尝试）：%s" % (attempts, last_exc))
                        # 常驻浏览器可能已损坏：丢弃实例；自动重试一次
                        _drop_browser()
                        if attempts >= 2:
                            err_kind, raw, code = "exception", last_exc, -1
                if got and (scanned_visible or captcha_solved) and headless:
                    # 靠可见窗口救回（扫码/人机验证）+ 成功，但本次本应后台模式：
                    # 说明无窗口环境容易触发豆包风控 → 自动改回可见浏览器模式
                    self.q.put(("line", "[AI] 后台无窗口模式容易触发豆包风控"
                                "（人机验证/会话失效），已自动改回可见浏览器模式——"
                                "下次识别直接用刚才的窗口，更稳定。\n"))
                    self.q.put(("ai_pref", False))
                self.q.put(("ai_done", (got, err_kind, raw, code, account, group, src)))
                # 单账号模式：识别浏览器保持在线，生图子进程直接 CDP 复用
                # 同一个浏览器（同登录态、零目录锁冲突），直到工具退出才关。
            except Exception as exc:
                # 单任务处理崩了不能让整个 AI 常驻线程死掉：否则后续所有
                # 「智能识别/重取」任务堆在队列里没人消费，按钮永远没反应。
                # 兜底：记日志 + 丢弃浏览器 + 走 ai_done 通道复位该板块 busy。
                self.log_write("[AI] 识别任务异常终止（线程仍存活）：%s\n" % exc)
                try:
                    _drop_browser()
                except Exception:
                    pass
                # 安全取变量（若异常发生在解包前，用空值兜底）
                _acc = locals().get('account', '')
                _grp = locals().get('group', '')
                _src = locals().get('src', '')
                try:
                    self.q.put(("ai_done", ({}, "exception", str(exc), -1,
                                _acc, _grp, _src)))
                except Exception:
                    pass

    def _apply_style_fields(self, got, err_kind, raw, code, account, group, src=""):
        """主线程：英文风格提取结果 → 写入①风格栏（只风格，不含主体）。"""
        self._ai_mark_idle(group)
        try:
            self.style_ai_btn.configure(state="normal")
            self.style_ai_stop.configure(state="disabled")
            self.style_ai_re.configure(state="normal")
        except Exception:
            pass
        if not got:
            if err_kind == "cancelled":
                self.style_ai_stat.configure(text="已取消")
                self.status.configure(text="英文风格提取已取消", foreground="#8a7a62")
                self.log_write("[风格提取] 已取消。若豆包已回复，点「🔄」直接抓取。\n")
                return
            tips = {
                "not_logged_in": "账号登录态已失效，请在弹出的浏览器窗口扫码登录后再试。",
                "login_scan_timeout": "扫码登录超时，请再点一次重试。",
                "captcha": "豆包弹出人机验证，请在浏览器窗口完成验证后重试。",
                "send_failed": "指令发送失败（登录会话可能失效），请再点一次重试。",
                "login_recovered": "登录态已恢复，请再点一次重试。",
                "no_input": "没找到豆包输入框，界面可能改版（把日志发开发者）。",
                "timeout": "等待豆包回复超时，请重试或检查网络。",
                "parse_empty": "没能从豆包回复里解析出风格。原文已存 ai_last_reply.txt，"
                               "发给开发者可定位。",
                "empty_fields": "豆包返回了空模板——通常是页面未登录或描述没送达，请重试。",
                "exception": "识别过程出错（浏览器/网络，已自动重试仍失败）。",
            }
            msg = tips.get(err_kind, "未识别到有效风格，请确认账号已登录、豆包能对话。")
            if err_kind == "exception" and (raw or "").strip():
                msg += "\n\n异常详情：\n" + str(raw).strip()[:300]
            self.style_ai_stat.configure(text="✗ 失败，可重试")
            self.status.configure(text="英文风格提取失败", foreground="#b06a2c")
            self.log_write("[风格提取] 失败（%s）：%s\n" % (err_kind or "unknown", msg))
            if not getattr(self, "selftest_mode", False):
                messagebox.showwarning("英文风格提取", msg, parent=self.root)
            return

        cat = str(got.get("分类") or "").strip()
        style = str(got.get("英文风格") or "").strip()
        if not style:
            self.style_ai_stat.configure(text="✗ 未解析到风格")
            self.log_write("[风格提取] 回复里没有英文风格字段，原文存 ai_last_reply.txt。\n")
            return
        # 写入①风格提示词栏（覆盖旧内容，风格可随时手改）；只英文风格词
        self.seg_style.delete("1.0", "end")
        self.seg_style.insert("1.0", style)
        self.seg_use["style"].set(True)
        self.style_ai_stat.configure(text="✓ 已写入①栏")
        self.status.configure(
            text="🤖 英文风格已提取（%s）→ 已写入①栏，点「🔗 合并 → 提示词」出图"
                 % (cat or "未分类"), foreground="#6b3fa0")
        self.log_write("\n[风格提取] 完成：分类「%s」｜英文风格 %d 字 → 已写入①栏\n"
                       "        %s\n" % (cat or "未分类", len(style), style[:200]))
        for key, val in got.items():
            self.log_write("        %s：%s\n" % (key, str(val)[:120]))
        if not getattr(self, "selftest_mode", False):
            messagebox.showinfo(
                "英文风格提取完成",
                "分类：%s\n\n英文风格（已写入①风格栏）：\n%s\n\n"
                "只含风格描写，可直接套用任意主体；点「🔗 合并 → 提示词」出图。" % (
                    cat or "未分类", style[:400]), parent=self.root)

    def _apply_ai_fields(self, got, err_kind, raw, code, account, group, src=""):
        """主线程：把 AI 字段写进板块缓存并组装进③栏；失败给出明确提示。"""
        self._ai_mark_idle(group)
        box = self.box_widgets.get(group)
        try:
            box["btn"].configure(state="normal")   # 只恢复本板块按钮
            box["stop"].configure(state="disabled")
            box["re"].configure(state="normal")    # 有识别记录后「重取」可用
        except Exception:
            pass
        if not got:
            if err_kind == "cancelled":
                if box is not None:
                    box["stat"].configure(text="已取消（可点「🔄 重取」直接抓回复）")
                self.status.configure(text="智能识别已取消", foreground="#8a7a62")
                self.log_write("[智能识别] 「%s」板块识别已取消。"
                               "若指令已发出且豆包已开始回复，点「🔄 重取」"
                               "可直接抓取，不重发指令。\n" % group)
                return
            tips = {
                "not_logged_in": "账号「%s」登录态已失效。\n工具已自动弹出浏览器窗口让你扫码；"
                                 "若当时没扫，请再点一次「🤖 智能识别」——"
                                 "会重新弹窗扫码（手机上需点「确认」），"
                                 "登录一次长期复用。" % (account or "默认"),
                "login_scan_timeout": "扫码登录超时（5 分钟内未完成，或扫码后没在"
                                      "手机上点「确认」）。\n请再点一次「🤖 智能识别」"
                                      "重试。",
                "captcha": "豆包弹出了人机验证（点选图片），且 3 分钟内未完成。\n"
                           "请再点一次「🤖 智能识别」——会自动切出可见浏览器窗口，"
                           "在窗口里：点选符合描述的图片 → 拖到下方 → 点「提交」，"
                           "识别会自动继续。",
                "empty_fields": "豆包返回了字段全空的模板——通常是页面未登录或描述没送达。\n"
                                "请重试一次，若仍出现请把项目目录的 ai_last_reply.txt 发给开发者。",
                "send_failed": "指令始终发送不出去（输入框有残留）——通常是登录会话"
                               "已失效（页面看着已登录，服务端不认）。\n"
                               "工具已自动弹出浏览器窗口让你重新扫码；若当时没扫，"
                               "请再点一次「🤖 智能识别」即可。",
                "login_recovered": "登录态已失效，但工具已自动恢复登录。\n请再点一次「🤖 智能识别」即可正常识别。",
                "no_input": "没找到豆包聊天输入框，界面可能改版了（把日志发我，我适配）。",
                "timeout": "等待豆包回复超时，请重试或检查网络。",
                "parse_empty": "豆包回复里没能解析出字段。\n完整回复原文已保存到项目目录的 "
                               "ai_last_reply.txt，\n把该文件发给开发者即可定位回复格式问题。",
                "exception": "识别过程出错（浏览器异常或网络中断，已自动重试仍失败）。",
            }
            msg = tips.get(err_kind, "未识别到有效字段。请确认：①账号已登录 ②豆包网页能正常对话。")
            if err_kind == "exception" and (raw or "").strip():
                msg += "\n\n异常详情：\n" + str(raw).strip()[:300]
            self.log_write("[智能识别] 失败（%s）：%s\n" % (err_kind or "unknown", msg))
            if box is not None:
                box["stat"].configure(text="✗ 识别失败，可重试（不影响其他板块）")
            self.status.configure(text="智能识别未成功（保留原有内容）", foreground="#b06a2c")
            messagebox.showwarning("智能识别", msg, parent=self.root)
            return

        # 字段写入板块缓存（AI 给了值就覆盖），组装进③栏对应【板块】分段
        kind = self._box_kind(group)
        fields = dict(self.box_fields.get(group) or {})
        fields.update({k: str(v).strip() for k, v in got.items() if str(v).strip()})
        nk = db.TPL[kind]["name_key"]
        name_val = (fields.get(nk) or "").strip()
        src_s = (src or "").strip()
        wname = self.box_widgets.get(group, {}).get("name")
        if name_val:
            # 名称校验：AI 返回的名称必须能在描述原文中找到（防编造，
            # 此前"林七七"被识别成"沈青霜"导致图片标题与文件名全错）
            if src_s and name_val not in src_s:
                self.log_write(
                    "[智能识别] ⚠ 名称「%s」未在描述原文中出现——可能被 AI 改写。"
                    "已填入「命名」框，请核对：直接改成描述里的原名后按回车，"
                    "再点「🔗 合并 → 提示词」\n" % name_val)
            elif not src_s:
                self.log_write("[智能识别] 名称「%s」无法与描述比对（描述未回传）\n"
                               % name_val)
            # AI 名称同步进命名框（可手改，回车重新组装）
            if wname is not None:
                wname.delete(0, "end")
                wname.insert(0, name_val)
        else:
            # AI 没认出名称：保留命名框现值（可能是用户手改的），但明确提示
            if wname is not None and not wname.get().strip():
                self.log_write("[智能识别] ⚠ 未识别到名称字段「%s」：图片将按时间戳"
                               "命名，可在「命名」框手填后按回车重新组装\n" % nk)
        self.box_fields[group] = fields
        res = self.assemble_box(kind, fields, group=group)
        q = ax.check_fields(got, self._collect_field_specs(kind))
        self.log_write(
            "\n[智能识别] 完成：「%s」板块 %d 个字段回填（存疑 %d 项%s），"
            "已组装进③栏【%s】段\n" % (
                group, len(got), len(q["suspicious"]),
                "：" + "、".join(q["suspicious"]) if q["suspicious"] else "", group))
        for key, val in got.items():
            v_show = val if len(val) <= 46 else val[:46] + "…"
            self.log_write("        %s：%s%s\n" % (
                key, v_show, "  ⚠存疑" if key in q["suspicious"] else ""))
        if box is not None:
            box["stat"].configure(text="✓ %d 字段（存疑 %d）｜命名 %s" % (
                len(got), len(q["suspicious"]), res["name"] or "未命名"))
        self.status.configure(
            text="🤖 智能识别完成：「%s」板块 %d 字段已写入③栏【%s】段，"
                 "点「🔗 合并 → 提示词」后出图" % (group, len(got), group),
            foreground="#6b3fa0")
        # 完成弹窗通知（后台模式下用户看不到浏览器动作，必须显式告知）
        if not getattr(self, "selftest_mode", False):
            notes = ["全部字段无存疑"]
            if q["suspicious"]:
                notes = ["⚠ 存疑 %d 项：%s" % (
                    len(q["suspicious"]), "、".join(q["suspicious"]))]
            if name_val and src_s and name_val not in src_s:
                notes.append("⚠ 名称「%s」可能被 AI 改写，"
                             "请在「命名」框核对后按回车重新组装" % name_val)
            elif not name_val:
                notes.append("⚠ 未识别到名称：图片将按时间戳命名，"
                             "可在「命名」框手填后按回车重新组装")
            messagebox.showinfo(
                "智能识别完成",
                "「%s」板块识别完成：%d 个字段已写入③栏【%s】段。\n"
                "命名：%s\n\n%s\n\n下一步：点「🔗 合并 → 提示词」→ 开始生成。" % (
                    group, len(got), group, name_val or "未命名（时间戳）",
                    "\n".join(notes)),
                parent=self.root)

    # ---------------- 🧩 合成区 ----------------
    def _seg_text(self, which: str) -> str:
        w = {"style": "seg_style", "asset": "seg_asset"}.get(which)
        t = getattr(self, w, None) if w else None
        return t.get("1.0", "end").strip() if t is not None else ""

    def seg_set_style(self):
        """左区风格启用/切换后，把风格定义块自动填进①栏（覆盖旧内容）；
        清除风格时同步清空①栏。"""
        block = self._style_block().strip()
        if not hasattr(self, "seg_style"):
            return
        self.seg_style.delete("1.0", "end")
        if block:
            self.seg_style.insert("1.0", block)
            self.seg_use["style"].set(True)

    def _merge_segments_silent(self):
        """把当前①③栏按勾选静默合并写回提示词框（不弹窗、不写日志）。

        供「切换模板/展板版式后自动刷新提示词框」复用：③栏已被重组到最新
        版式/模板，这里只需把①风格 + ③资产按勾选合并写回 prompt。
        返回是否真的写入了内容（空栏全未勾/为空时返回 False，不弹窗）。
        """
        parts = []
        if self.seg_use["style"].get() and self._seg_text("style"):
            parts.append(self._seg_text("style"))
        if self.seg_use["asset"].get() and self._seg_text("asset"):
            parts.append(self._seg_text("asset"))
        if not parts:
            return False
        merged = "\n\n".join(parts)
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", merged)
        self.status.configure(
            text="切换模板/版式，已自动更新提示词（共 %d 字），点「开始生成」出图" % len(merged),
            foreground="#0a7d32")
        return True

    def _auto_merge_to_prompt(self):
        """切换模板/展板版式后：自动把重组好的①③栏合并写回提示词框。

        复用「🔗 合并 → 提示词」的兜底重组 + 合并逻辑，但**静默**——不弹窗、
        不写日志，仅当①③栏有内容时刷新提示词框。这就是用户要的「切换模板
        时提示词依然自动改变到合并提示词框」：不需要先点智能识别，只要板块
        已组装过（③栏有缓存），切模板/版式即自动重拼并写回。"""
        if self.seg_merge_rebuild():
            self._merge_segments_silent()

    def seg_merge_rebuild(self):
        """合并前的兜底重组：③栏停留旧版式文本时按当前版式/模板重拼。

        人物板块组装后若切过展板版式，③栏可能还留着旧版式的正文；这里
        先按当前版式重组人物板块，保证合并出去的一定是当前版式的提示词。
        只在「人物板块 + 当前版式非标准 + ③栏正文与当前版式组装结果不同」
        时触发——这是版式切换已知会改正文的唯一路径；风格头/模板切换由
        各自事件处理，不在此重复。返回是否真的重组过任板块（无板块缓存
        时返回 False，调用方可据此决定是否写回提示词框）。"""
        rebuilt = False
        for g in list(self.box_widgets.keys()):
            if g not in self.box_fields:
                continue
            kind_g = self._box_kind(g)
            if kind_g != "character":
                continue
            cur_key = self._layout_key_for(kind_g)
            out = (self.box_outputs.get(g) or "").strip()
            if not out:
                self.assemble_box(kind_g, self.box_fields[g], group=g)
                rebuilt = True
                continue
            if cur_key == "standard":
                continue
            probe = db.assemble(kind_g, self.box_fields[g],
                                shibao=bool(self.shibao.get()),
                                realism=bool(self.realism.get()),
                                layout_key=cur_key)
            if (probe.get("positive") or "").strip() != out:
                self.assemble_box(kind_g, self.box_fields[g], group=g)
                rebuilt = True
        return rebuilt

    def seg_merge(self):
        """按勾选合并①③栏（未勾/空栏跳过）→ 写入提示词框。

        ③栏永远只有最新一轮识别的内容（点击板块「🤖 智能识别」时自动
        清空旧内容），合并 = ①风格块在前 + ③资产提示词 → 提示词框。
        合并前对已识别板块做一次兜底重组（模板/版式/风格任一变化后，
        ③栏可能停留旧文本）——保证合并出去的一定是当前版式的提示词。
        """
        self.seg_merge_rebuild()
        parts = []
        if self.seg_use["style"].get() and self._seg_text("style"):
            parts.append(self._seg_text("style"))
        if self.seg_use["asset"].get() and self._seg_text("asset"):
            parts.append(self._seg_text("asset"))
        if not parts:
            messagebox.showinfo(
                "合成",
                "勾选的栏都是空的。\n\n先在板块描述框粘贴描述并点该板块的"
                "「🤖 智能识别」，结果会自动写入③栏，再回来合并。",
                parent=self.root)
            return
        merged = "\n\n".join(parts)
        segs = []
        for g, _i, _ks in self.ASSET_GROUPS:
            t = (self.box_outputs.get(g) or "").strip()
            if t:
                segs.append("%s %d字" % (g, len(t)))
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", merged)
        self.log_write("[合成] 已合并 %d 栏（共 %d 字%s）→ 提示词，点「开始生成」出图\n" % (
            len(parts), len(merged),
            "；" + "、".join(segs) if segs else ""))
        self.status.configure(text="已合并 %d 栏到提示词，点「开始生成」出图" % len(parts),
                              foreground="#0a7d32")

    def _reset_asset_output(self, group):
        """点击板块「🤖 智能识别」时：清空上一轮识别产物，等待新结果回填。

        用户要求（2026-12-03）：识别 = 全新一轮——③栏旧内容、各板块缓存
        字段、命名框全部清掉，避免旧资产残留在③栏/新识别的字段里串图。
        板块描述框保留（用户可能重复使用同一描述）。
        """
        if getattr(self, "seg_asset", None) is not None:
            self.seg_asset.delete("1.0", "end")
        self.box_fields = {}
        self.box_outputs = {}
        self._last_kind = None
        for g, wgt in self.box_widgets.items():
            wgt["name"].delete(0, "end")
            wgt["stat"].configure(
                text="排队识别中…" if g == group else "")
        self.log_write("[③栏] 已清空上一轮识别内容，等待「%s」板块新结果回填…\n"
                       % group)

    def seg_clear(self):
        """清空合成区与各板块内容（含描述框）。"""
        for name in ("seg_style", "seg_asset"):
            t = getattr(self, name, None)
            if t is not None:
                t.delete("1.0", "end")
        for wgt in self.box_widgets.values():
            wgt["src"].delete("1.0", "end")
            wgt["stat"].configure(text="")
            wgt["name"].delete(0, "end")
        self.box_fields = {}
        self.box_outputs = {}

    def _current_name(self) -> str:
        """当前图片命名：剧集模式取最近组装板块的名称字段。"""
        kind = self._last_kind or self._box_kind("人物")
        key = db.TPL[kind]["name_key"]
        f = self.box_fields.get(self._group_of_kind(kind)) or {}
        return (f.get(key) or "").strip()

    # ---------------- 角色资产（已取消，方法保留空实现兼容旧引用） ----------------
    def _collect_form(self):
        return {}

    def _fill_form(self, data: dict):
        pass

    def _clear_form(self):
        pass

    def paste_extract(self):
        """角色资产功能已取消：粘贴识别填表不再可用。"""
        messagebox.showinfo("提示", "角色资产功能已取消。\n请使用剧集资产三板块的"
                            "「🤖 智能识别」。")

    def assemble_character(self):
        """角色资产功能已取消。"""
        return None

    # ---------------- 日志 / 队列 ----------------
    def log_write(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")
        # 同步落盘：出问题时有完整日志可查（gui_log.txt），不再靠截图
        fp = getattr(self, "_log_fp", None)
        if fp is None:
            try:
                fp = self._log_fp = open(
                    HERE / "gui_log.txt", "a", encoding="utf-8", buffering=1)
            except Exception:
                fp = self._log_fp = False
        if fp:
            try:
                fp.write(text)
            except Exception:
                pass

    def _poll(self):
        if not getattr(self, "_patch_checked", False):
            self._patch_checked = True
            self.root.after(5000, self._patch_startup_check)  # 启动后静默检查一次
        try:
            while True:
                tag, payload = self.q.get_nowait()
                if tag == "done":
                    self.running = False
                    self.go.configure(state="normal")
                    try:
                        self.btn_cancel.configure(state="disabled")
                        self.btn_refetch.configure(
                            state="normal" if self._last_gen else "disabled")
                    except Exception:
                        pass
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
                elif tag == "patch_ui_reset":
                    try:
                        self.btn_patch.configure(state="normal")
                    except Exception:
                        pass
                elif tag == "patch_hint":
                    try:
                        self.status.configure(
                            text="有新补丁：点「🩹 检查更新」安装",
                            foreground="#b06a2c")
                    except Exception:
                        pass
                elif tag == "patch_restart":
                    if messagebox.askyesno(
                            "补丁已就绪",
                            "补丁已下载完成，重启工具后生效。\n\n现在就重启吗？",
                            parent=self.root):
                        try:
                            os.execv(sys.executable,
                                     [sys.executable] + sys.argv)
                        except Exception as exc:
                            messagebox.showwarning(
                                "重启失败",
                                "自动重启失败（%s）。\n请手动关闭工具后重新打开。"
                                % exc, parent=self.root)
                elif tag == "ai_done":
                    if len(payload) >= 6 and payload[5] == STYLE_GROUP:
                        self._apply_style_fields(*payload)
                    else:
                        self._apply_ai_fields(*payload)
                elif tag == "ai_pref":
                    # AI 线程请求改后台模式开关（主线程执行，tk 变量安全）
                    try:
                        self.ai_headless.set(bool(payload))
                    except Exception:
                        pass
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
        # 同步 AI 对话账号下拉（保留用户已选的指定账号）
        if hasattr(self, "ai_account_cb"):
            ai_cur = self.ai_account_cb.get()
            ai_vals = ["跟随账号池"] + values
            self.ai_account_cb["values"] = ai_vals
            if ai_cur in ai_vals:
                self.ai_account_cb.set(ai_cur)
            else:
                self.ai_account_cb.current(0)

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

    def relogin_account(self):
        """重新登录账号池中选中的账号（Cookie 失效/过期时用）。"""
        name = self.account_cb.get().strip()
        if not name:
            messagebox.showinfo("重新登录", "请先在账号池下拉框选择要重新登录的账号。")
            return
        fresh = messagebox.askyesno(
            "重新登录「%s」" % name,
            "用哪种方式重新登录？\n\n"
            "是 → 打开浏览器扫码登录（工作台登录态失效时选这个，最稳）\n"
            "否 → 先尝试搬运工作台登录态，失败再扫码")
        self.log_write("[账号] 正在为「%s」重新打开登录窗口（%s）…\n" % (
            name, "扫码登录" if fresh else "先搬运后扫码"))
        self.log_write("[账号] 登录完成后窗口可关闭。\n")
        threading.Thread(target=self._add_account_worker,
                         args=(name, fresh), daemon=True).start()

    def _add_account_worker(self, name, fresh=False):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        # 「默认」账号对应 webgen 的缺省 profile，不传 --account
        login_args = ["login"] if name == "默认" else ["login", "--account", name]
        cmd = worker_cmd(login_args)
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
    # ---------------- 生图引擎设置 ----------------
    def _engine(self) -> str:
        return load_engine_cfg()["engine"]

    def _refresh_engine_button(self):
        eng = self._engine()
        short = {"doubao": "豆包", "agnes": "Agnes", "custom": "自定义模型"}.get(eng, eng)
        try:
            self.btn_engine.configure(text="⚙ 模型设置（%s）" % short)
        except Exception:
            pass

    # ---- 在线补丁 ------------------------------------------------------
    def check_patch_update(self):
        """🩹 检查更新：后台线程拉补丁清单并应用，完成后提示重启。"""
        self.btn_patch.configure(state="disabled")
        self.status.configure(text="正在检查更新…", foreground="#8a7a62")
        threading.Thread(target=self._patch_apply_bg, daemon=True).start()

    def _patch_apply_bg(self):
        def log(s):
            self.q.put(("line", s + "\n"))
        log("[补丁] 正在连接补丁服务器…")
        status, msg = updater.check_and_apply(log=log)
        if status == "applied":
            self.q.put(("line", "[补丁] %s\n" % msg))
            self.q.put(("patch_restart", None))
        else:
            self.q.put(("popup", ("info", "检查更新", msg)))
            self.q.put(("line", "[补丁] %s\n" % msg))
        self.q.put(("patch_ui_reset", None))

    def _patch_startup_check(self):
        """启动 5 秒后轻量检查一次（只看版本号，不打扰用户）。"""
        threading.Thread(target=self._patch_startup_bg, daemon=True).start()

    def _patch_startup_bg(self):
        r = None
        try:
            r = updater.check_only()
        except Exception:
            r = None
        if r and r[0]:
            self.q.put(("line",
                        "[补丁] 检测到新补丁（版本 %d）：%s\n"
                        "点「🩹 检查更新」一键安装，无须重新下载安装包。\n"
                        % (r[1], r[2] or "")))
            self.q.put(("patch_hint", None))

    def open_engine_settings(self):
        EngineSettingsDialog(self.root, on_saved=lambda _eng: (
            self._refresh_engine_button(),
            self.log_write("[设置] 生图引擎已切换为「%s」\n" % {
                "doubao": "豆包画布", "agnes": "Agnes AI API",
                "custom": "自定义模型"}.get(_eng, _eng))))

    def start(self):
        if self.running:
            return
        # 单账号常驻浏览器：识别浏览器在线时，生图子进程通过 CDP 直接
        # 复用同一个浏览器（同登录态、零目录锁冲突），无需先关闭它。
        # 仅当识别任务进行中才互斥（同一个浏览器不能同时干两件事）。
        if (getattr(self, "ai_shared", None) and self.ai_shared.get()
                and self._ai_busy_groups):
            messagebox.showwarning(
                "提示",
                "智能识别进行中：识别与生图用的是同一个浏览器，"
                "不能同时进行。\n\n请等识别完成后再点「开始生成」。",
                parent=self.root)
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
        engine = self._engine()
        agnes_cfg = load_engine_cfg()
        if engine in API_ENGINES and not agnes_cfg["api_key"]:
            _tip = ("自定义模型" if engine == "custom"
                    else "Agnes AI") + " 引擎未配置 API Key。"
            _extra = ("\n\n点「⚙ 模型设置」填写 地址 + Key + 模型 ID。"
                      if engine == "custom"
                      else "\n\n点「⚙ 模型设置」填写 Key（platform.agnes-ai.com 注册获取）。")
            messagebox.showwarning("模型设置", _tip + _extra, parent=self.root)
            return
        opts = {"tasks": tasks, "ratio": self.ratio.get(),
                "enhance": bool(self.enhance.get()), "transparent": bool(self.transparent.get()),
                "engine": engine,
                "account": self.account_cb.get() or "默认",
                "auto_switch": bool(self.auto_switch.get()),
                "silent": bool(self.silent.get())}
        if engine in API_ENGINES and (opts["enhance"] or opts["transparent"]):
            opts["enhance"] = opts["transparent"] = False
            self.log_write("[设置] %s 引擎暂不支持「变清晰/透明背景」，本次已自动忽略\n"
                           % ("自定义模型" if engine == "custom" else "Agnes"))
        self.running = True
        self._cancel_gen = False
        self.go.configure(state="disabled")
        try:
            self.btn_cancel.configure(state="normal")
            self.btn_refetch.configure(state="disabled")
        except Exception:
            pass
        style_note = ("风格：" + self.current_style["name"]) if (self.current_style and self.use_style.get()) else "无风格前缀"
        eng_note = {"doubao": "豆包画布", "agnes": "Agnes AI",
                    "custom": "自定义模型"}.get(engine, engine)
        self.status.configure(text="生成中…（%s）" % style_note, foreground="#a15c00")
        self.q.put(("line", "[引擎] %s | %s | 画幅 %s | 变清晰 %s | 任务数 %d | 命名 %s | %s\n" % (
            eng_note, style_note, opts["ratio"], "开" if opts["enhance"] else "关", len(tasks),
            name_base or "时间戳",
            "后台静默" if opts["silent"] else "前台窗口")))
        self.q.put(("line", "[保存位置] %s\n" % self.output_dir))
        threading.Thread(target=self._worker, args=(opts,), daemon=True).start()

    def _run_generate(self, task, opts, account, ti=1, total=1):
        """跑单次 generate 子进程。返回 (exit_code, result_json, error_kind)。"""
        self.q.put(("phase", (ti, total, "submit")))
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        if opts.get("engine") in API_ENGINES:
            # Agnes / 自定义模型 都走 OpenAI 兼容 API 直连：不需要豆包浏览器
            # 与登录态，Key/地址/模型经环境变量传给 worker（agnes 子命令）
            ec = load_engine_cfg()
            cmd = worker_cmd(["--output", str(self.output_dir),
                              "agnes", "--prompt", task["prompt"],
                              "--ratio", opts["ratio"]])
            if task.get("stem"):
                cmd += ["--stem", task["stem"]]
            if task.get("name"):
                cmd += ["--name", task["name"]]
            env.update(AGNES_API_KEY=ec["api_key"],
                       AGNES_BASE_URL=ec["base_url"],
                       AGNES_MODEL=ec["model"],
                       AGNES_SIZE=ec["size"])
        else:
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
        result, error_kind = None, ""
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            self._gen_proc = proc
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
                    # 记下会话/画布 ID：卡死后「🔄 重新获取」凭它去画布
                    # 免费找回已生成的图
                    m = re.search(r"会话=(\S+)\s+画布=(\S+)", line)
                    if m:
                        self._last_gen = (m.group(1), m.group(2),
                                          task.get("name") or task.get("stem") or "")
                elif line.startswith("[result]"):
                    self.q.put(("phase", (ti, total, "download")))
                if line:
                    self.q.put(("line", line + "\n"))
            code = proc.wait()
            self._gen_proc = None
        except Exception as exc:
            self.q.put(("line", "[异常] %s\n" % exc))
            code = -1
            self._gen_proc = None
        if result:
            for f in result.get("files", []):
                self.q.put(("file", f))
        if not error_kind:
            error_kind = (result or {}).get("error_kind") or ""
        return code, result, error_kind

    def session_login(self):
        """手动会话登录：弹浏览器扫码，登录态存进账号数据目录长期复用。

        共用账号模式用账号池选中的账号；独立对话模式优先用「对话账号」
        下拉里指定的账号（跟随账号池则仍用账号池账号）。
        """
        name = self.account_cb.get().strip() or "默认"
        if not (getattr(self, "ai_shared", None) and self.ai_shared.get()):
            ai = self.ai_account_cb.get()
            if ai and ai != "跟随账号池":
                name = ai
        self.log_write("[登录] 手动会话登录「%s」：请在弹出的浏览器里扫码"
                       "（手机上点「确认」）。登录成功后浏览器保持在线，"
                       "智能识别/生图直接复用这个窗口。\n" % name)
        threading.Thread(target=self._session_login_worker,
                         args=(name,), daemon=True).start()

    def reset_web_session(self):
        """🔄 恢复网页对话：网页卡死/识别卡在僵尸忙态时的干净重建入口。

        与「会话登录」的区别：会话登录会 CDP 复用当前在线窗口——如果那
        个窗口已卡死（页面状态坏/CDP 半死），登录/识别都在坏窗口上做，
        照样卡。这里走 webgen login --reset：强关旧浏览器进程 + 清 CDP
        端口记录，全新开一个干净窗口重新扫码。同时清掉 AI 识别线程的旧
        浏览器引用，避免它继续连着已死的窗口。
        """
        if not messagebox.askyesno(
                "恢复网页对话",
                "这会：\n"
                "① 关闭本工具打开的旧浏览器窗口（不会碰你自己开的浏览器）\n"
                "② 清除旧连接记录，弹一个干净窗口重新扫码登录\n"
                "③ 重置卡住的识别状态\n\n"
                "确定恢复吗？", parent=self.root):
            return
        # 清掉各板块僵尸忙态，避免恢复后仍卡「已在识别中」
        for g in list(self._ai_busy_groups):
            self._ai_mark_idle(g)
        self._ai_cancel_set.clear()
        for g, w in self.box_widgets.items():
            try:
                w["btn"].configure(state="normal")
                w["stop"].configure(state="disabled")
                w["stat"].configure(text="")
            except Exception:
                pass
        # 通知 AI 线程丢弃旧浏览器连接（best effort，线程死了也无妨）
        try:
            self._ai_q.put(("__release__", threading.Event()))
        except Exception:
            pass
        name = self.account_cb.get().strip() or "默认"
        self.log_write("[恢复] 正在关闭旧浏览器并全新打开登录窗口（账号 %s），"
                       "请在弹窗里扫码（手机上点「确认」）…\n" % name)
        self.status.configure(text="🔄 正在恢复网页对话…（弹窗扫码）",
                              foreground="#6b3fa0")
        threading.Thread(target=self._reset_web_worker, args=(name,),
                         daemon=True).start()

    def _reset_web_worker(self, name):
        """后台跑 webgen login --reset --fresh：强关旧窗口 + 全新扫码。"""
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        login_args = ["login", "--reset", "--fresh"]
        if name != "默认":
            login_args += ["--account", name]
        cmd = worker_cmd(login_args)
        ok = False
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    self.q.put(("line", line + "\n"))
                if "登录成功" in line or "已登录（登录态有效）" in line:
                    ok = True
                    break
        except Exception as exc:
            self.q.put(("line", "[恢复] 打开登录窗口失败：%s\n" % exc))
        if ok:
            self._drain_login_stdout(proc)
            self.q.put(("line", "[恢复] ✓ 网页对话已恢复（全新窗口，扫码登录成功）。"
                                "现在可点「🤖 智能识别」或「模板直出」。\n"))
            self.q.put(("refresh_accounts", None))
        else:
            self.q.put(("line", "[恢复] ✗ 未完成（超时或窗口被关闭），可重试。\n"))

    def _drain_login_stdout(self, proc):
        """持续排空登录保活进程的输出管道（读到登录成功标志后调用）。

        保活进程会一直运行（维持浏览器在线），输出没人读会把管道
        塞满导致进程卡死；后台线程持续排空，消息继续进日志面板。
        """
        def _run():
            try:
                for line in proc.stdout:
                    line = line.rstrip("\n")
                    if line:
                        self.q.put(("line", line + "\n"))
            except Exception:
                pass
        threading.Thread(target=_run, daemon=True).start()

    def _session_login_worker(self, name):
        """手动会话登录：弹浏览器扫码。登录成功后该浏览器保持在线
        （登录进程保活），识别/生图通过 CDP 直接复用这个窗口。"""
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        login_args = ["login"] if name == "默认" else ["login", "--account", name]
        cmd = worker_cmd(login_args)
        ok = False
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    self.q.put(("line", line + "\n"))
                # 登录成功标志出现即算完成：进程继续保活浏览器，
                # 不等它退出（它要一直活着维持窗口在线）
                if "登录成功" in line or "已登录（登录态有效）" in line:
                    ok = True
                    break
        except Exception as exc:
            self.q.put(("line", "[登录] 打开登录窗口失败：%s\n" % exc))
        if ok:
            self._drain_login_stdout(proc)
            self.q.put(("line", "[登录] 「%s」✓ 登录成功，浏览器保持在线——"
                        "直接点「🤖 智能识别」即可\n" % name))
            self.q.put(("refresh_accounts", None))
        else:
            self.q.put(("line", "[登录] 「%s」✗ 登录未完成"
                        "（超时或窗口被关闭）\n" % name))

    def _login_account_blocking(self, name):
        """生图报未登录时的自动恢复：打开登录窗口扫码。

        读到「登录成功」标志即返回 True（登录进程继续保活浏览器，
        生图重试通过 CDP 直接复用这个在线窗口）；超时/失败返回 False
        并清理残留进程。cmd_login 自带 5 分钟扫码超时。
        """
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        login_args = ["login"] if name == "默认" else ["login", "--account", name]
        cmd = worker_cmd(login_args)
        ok, rc = False, None
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line:
                    self.q.put(("line", line + "\n"))
                if "登录成功" in line or "已登录（登录态有效）" in line:
                    ok = True
                    break   # 进程继续保活浏览器
            rc = proc.poll()
        except Exception as exc:
            self.q.put(("line", "[账号] 打开登录窗口失败：%s\n" % exc))
            return False
        if ok:
            self._drain_login_stdout(proc)
            return True
        # 失败/超时：清掉登录进程与残留浏览器，避免占着账号目录
        try:
            if rc is None:
                proc.kill()
        except Exception:
            pass
        try:
            wg._kill_stale_profile_browsers(wg.account_dir(name))
        except Exception:
            pass
        return False

    def cancel_gen(self):
        """⏹ 取消生图：终止当前子进程并跳过剩余任务。

        注意：已提交给豆包的任务在云端画布会继续完成（额度已消耗），
        点「🔄 重新获取」可把已生成的图免费找回。
        """
        if not self.running:
            return
        self._cancel_gen = True
        proc = self._gen_proc
        self.q.put(("line", "[取消] 正在取消当前任务…\n"))
        self.status.configure(text="取消中…", foreground="#a03030")
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass

    def refetch_gen(self):
        """🔄 重新获取：从云端画布抓回已生成但没下载下来的图片（不消耗额度）。"""
        if getattr(self, "running", False):
            messagebox.showinfo("重新获取", "正在生成中。请先「⏹ 取消」或等待完成。",
                                parent=self.root)
            return
        if not self._last_gen:
            messagebox.showinfo(
                "重新获取",
                "还没有生成记录。\n\n点「开始生成」后若卡在生成阶段，"
                "「🔄 重新获取」可凭当次任务的画布 ID 把已生成的图直接抓回来"
                "（不重新生成、不消耗额度）。",
                parent=self.root)
            return
        cid, ws, name = self._last_gen
        threading.Thread(target=self._refetch_worker, args=(cid, ws, name),
                         daemon=True).start()

    def _refetch_worker(self, cid, ws, name):
        """后台跑 refetch 子进程：读画布节点 → 下载最新已完成图片。"""
        self.q.put(("line", "\n[重新获取] 从画布抓取已生成的图片"
                    "（不重新生成、不消耗额度）…\n"))
        cmd = worker_cmd(["--output", str(self.output_dir),
                          "refetch", "--conversation", str(cid),
                          "--workspace", str(ws)])
        if name:
            cmd += ["--name", name]
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        res = None
        try:
            proc = subprocess.Popen(cmd, creationflags=POPEN_FLAGS,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1, env=env, cwd=str(HERE))
            for line in proc.stdout:
                line = line.rstrip("\n")
                if line.startswith("RESULT_JSON: "):
                    try:
                        res = json.loads(line[len("RESULT_JSON: "):])
                    except Exception:
                        res = None
                    continue
                if line:
                    self.q.put(("line", line + "\n"))
            proc.wait()
        except Exception as exc:
            self.q.put(("line", "[重新获取] 异常：%s\n" % exc))
            return
        if res and res.get("files"):
            for f in res["files"]:
                self.q.put(("file", f))
            self.q.put(("line", "[重新获取] ✓ 已下载 %d 张图片到保存位置\n"
                        % len(res["files"])))
            self.status.configure(text="重新获取完成：已下载 %d 张图"
                                  % len(res["files"]), foreground=self.GREEN_DK)
        elif res:
            self.q.put(("line", "[重新获取] ✗ %s\n"
                        % (res.get("error") or "画布里没有可抓取的图片")))
            self.status.configure(text="重新获取未成功，详见日志",
                                  foreground="#b06a2c")

    def _worker(self, opts):
        total = len(opts["tasks"])
        ok_n = fail_n = quota_n = 0
        login_tried = set()   # 每个账号只自动弹登录窗重试一次，防死循环
        for i, task in enumerate(opts["tasks"], 1):
            if self._cancel_gen:
                self.q.put(("line", "[取消] 剩余 %d 个任务已跳过。\n" % (total - i + 1)))
                break
            head = task["prompt"][:30] + ("…" if len(task["prompt"]) > 30 else "")
            self.q.put(("line", "\n===== 任务 %d/%d：%s\n" % (i, total, head)))
            account = opts["account"]
            tried = []
            while True:
                tried.append(account)
                code, result, error_kind = self._run_generate(task, opts, account, i, total)
                if self._cancel_gen:
                    self.q.put(("line", "[取消] 任务 %d/%d 已取消。已提交给豆包的"
                                "任务可能在云端画布已完成，点「🔄 重新获取」"
                                "可免费找回图片。\n" % (i, total)))
                    break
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
                if error_kind == "not_logged_in" and account not in login_tried:
                    login_tried.add(account)
                    self.q.put(("line", "[账号] 「%s」未登录 → 自动打开登录窗口，"
                                "请扫码登录（最长等 5 分钟，手机上需点「确认」）…\n" % account))
                    if self._login_account_blocking(account):
                        continue   # 登录成功，同一账号重试生图
                    self.q.put(("line", "[账号] 「%s」登录未完成/超时，任务终止。\n" % account))
                fail_n += 1
                if error_kind == "quota":
                    quota_n += 1
                    self.q.put(("line", "[额度] 「%s」免费生图额度已用尽（豆包平台限制，"
                                "非工具故障）：升级豆包标准套餐 / 等额度刷新"
                                "（通常次日）/ 换一个有额度的账号后重试。\n" % account))
                elif error_kind == "not_logged_in":
                    self.q.put(("line", "[账号] 「%s」未登录：请点「重新登录」扫码后重试，"
                                "或换一个账号\n" % account))
                elif error_kind == "no_key":
                    self.q.put(("line", "[设置] API 引擎未配置 Key："
                                "点「⚙ 模型设置」填写 地址 + Key + 模型 ID 后重试\n"))
                elif error_kind == "auth":
                    self.q.put(("line", "[设置] API Key 无效或已过期（401/403）："
                                "到对应平台控制台重新生成 Key，"
                                "点「⚙ 模型设置」更新\n"))
                self.q.put(("line", "[失败] 任务 %d/%d 未成功（退出码 %s，详见上方日志）\n" % (i, total, code)))
                break
        self.q.put(("phase", (total, total, "done")))
        if self._cancel_gen:
            self.q.put(("line", "[取消] 生成已全部停止。若图片其实已生成，"
                        "点「🔄 重新获取」可从画布免费找回。\n"))
        elif fail_n == 0:
            self.q.put(("popup", ("info", "生成完成",
                                  "全部 %d 个任务成功，图片已保存到 results 文件夹。" % ok_n)))
        elif ok_n == 0:
            if quota_n == fail_n:
                self.q.put(("popup", ("warning", "生成失败：免费额度用尽",
                              "所有尝试过的账号免费生图额度都已用尽"
                              "（豆包平台限制，非工具故障）。\n\n可以：\n"
                              "① 升级豆包标准套餐继续用\n"
                              "② 等额度刷新（通常次日恢复）\n"
                              "③ 换一个有额度的账号再点「开始生成」")))
            else:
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


def _diag_log_path():
    """打包模式下的启动诊断日志路径（写用户数据目录，可读可写）。"""
    try:
        if app_paths.is_frozen():
            return app_paths.data_dir() / "startup.log"
    except Exception:
        pass
    return None


def _diag_write(msg):
    """追加一行诊断日志；任何失败都静默，绝不影响主程序。"""
    try:
        p = _diag_log_path()
        if p:
            with open(p, "a", encoding="utf-8") as f:
                f.write(str(msg) + "\n")
    except Exception:
        pass


def _diag_excepthook(etype, value, tb):
    """未捕获异常兜底：写日志 + 弹窗（windowed 模式下唯一可见的错误提示）。"""
    import traceback
    text = "".join(traceback.format_exception(etype, value, tb))
    _diag_write("=== 未捕获异常 %s ===\n%s" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    try:
        messagebox.showerror(
            "启动失败",
            "程序遇到错误：\n%s\n\n完整日志：%s" % (value, _diag_log_path()))
    except Exception:
        pass


def main():
    # 诊断：打包模式下记录启动过程与未捕获异常，客户闪退也能回传日志定位。
    sys.excepthook = _diag_excepthook
    _diag_write("=== 启动 v%s %s frozen=%s ===" % (
        APP_VERSION, time.strftime("%Y-%m-%d %H:%M:%S"), app_paths.is_frozen()))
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
        # 自测模式屏蔽所有交互弹窗（seg_merge 空段提示等），避免卡住断言流程
        messagebox.showinfo = lambda *a, **k: None
        messagebox.showwarning = lambda *a, **k: None
        messagebox.showerror = lambda *a, **k: None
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
        # 275 原始风格 + 465 条 MJ 纯风格（并入左区「MJ风格」大类）
        assert len(app.styles) == 740, "style count=%d" % len(app.styles)
        assert sum(1 for s in app.styles
                   if style_category(s["name"])[0] == "场景风格") == 24
        assert sum(1 for s in app.styles
                   if style_category(s["name"])[0] == "道具风格") == 18
        assert sum(1 for s in app.styles
                   if style_category(s["name"])[0] == "艺术风格") == 36
        # 两级分类：大类→小类（华丽幻想 3 变体前缀合并为 9 个）
        app.big_var.set("华丽幻想")
        app._on_big_change()
        assert app.style_list.size() == 9, "华丽幻想 count=%d" % app.style_list.size()
        # MJ 纯风格已并入左区「MJ风格」大类（中文简介 + 英文注入）
        assert "MJ风格" in STYLE_BIGS
        # 真人 61 + 古代/现代无前缀归入 2 = 63
        app.big_var.set("真人")
        app._on_big_change()
        assert app.style_list.size() == 63, "真人 count=%d" % app.style_list.size()
        app.small_var.set("玄幻修仙")
        app.refresh_styles()
        assert app.style_list.size() == 4, "真人·玄幻修仙 count=%d" % app.style_list.size()
        app.small_var.set("科幻末世")
        app.refresh_styles()
        assert app.style_list.size() == 2, "真人·科幻末世 count=%d" % app.style_list.size()
        app.small_var.set("海外剧")
        app.refresh_styles()
        assert app.style_list.size() == 20, "真人·海外剧 count=%d" % app.style_list.size()
        app.small_var.set("古代宫廷")
        app.refresh_styles()
        assert app.style_list.size() == 11, "真人·古代宫廷 count=%d" % app.style_list.size()
        app.small_var.set("全部")
        app.refresh_styles()
        assert app.style_list.size() == 63  # 真人 61 + 无前缀归入 2
        # 账号池断言
        assert app.account_cb.get() == "默认", app.account_cb.get()
        assert app._account_list()[0] == "默认"
        before_accounts = app._account_list()
        wg.register_account("自检号")
        try:
            after_accounts = app._account_list()
            assert "自检号" in after_accounts, after_accounts
            assert len(after_accounts) == len(before_accounts) + 1, (
                before_accounts, after_accounts)
            first = app._next_account(["默认"])
            assert first in after_accounts and first != "默认", first
            assert app._next_account(after_accounts) is None
            assert app._next_account([]) == after_accounts[0]
        finally:
            wg.save_accounts([a for a in wg.load_accounts()
                              if a.get("name") != "自检号"])
        app.refresh_accounts()
        assert app.account_cb.get() == "默认"
        # 静默执行与进度条断言
        assert app.silent.get() is False   # 后台静默已取消：生图复用在线浏览器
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
        # 模式已精简：普通生图/角色资产取消，永远处于剧集资产模式
        app.mode.set("char")
        app.switch_mode()
        assert app.mode.get() == "drama"
        assert not hasattr(app, "char_frame") and not hasattr(app, "fields")
        assert not hasattr(app, "prow") and not hasattr(app, "batch_cb")
        # 性别识别增强：代词「她/他」与修仙称呼（规则引擎保留回归）
        assert se.extract_character("苏映雪，太虚宗大师姐，一袭月白劲装")["fields"]["gender"] == "女"
        assert se.extract_character("她是青云宗弟子，眉眼清冷")["fields"]["gender"] == "女"
        assert se.extract_character("林师兄，钢制盔甲，身材魁梧")["fields"]["gender"] == "男"
        # 风格前缀注入逻辑（_final_prompt）保留回归
        app.current_style = {"name": "测试风格", "remark": "梦幻童话柔光测试内容"}
        app.use_style.set(True)
        assert app._final_prompt("风格定义【测试风格】：\n内容") == "风格定义【测试风格】：\n内容"
        injected = app._final_prompt("一只猫")
        assert injected.startswith("风格定义【测试风格】："), injected[:40]
        assert "梦幻童话柔光测试内容" in injected and "一只猫" in injected
        # 智能识别断言
        r = se.extract_character("苏映雪，24岁女剑客，黑色高马尾，月白色劲装，"
                                 "左腰挂长剑，右腕缠绷带，气质冷静，2D动画风格")
        f = r["fields"]
        assert f["name"] == "苏映雪" and f["age"] == "24岁" and f["gender"] == "女"
        assert f["occupation"] == "剑客" and f["style"] == "2D动画"
        assert "劲装" in f["outfit"] and "绷带" in f["accessories"]
        assert "马尾" in f["hair"] and f["color"] == "月白"
        assert f.get("extra", "") == "", f.get("extra")
        # 剧集模板：十二套组装断言（含场景多机位设定板 + 三套资产提取模板）
        for kind in db.TPL_ORDER:
            f = {k: v for k, _l, v in db.TPL[kind]["fields"]}
            r = db.assemble(kind, f)
            assert "【" not in r["positive"], kind
            assert r["name"], kind
            assert "画面避免" in r["positive"] and r["name"] in r["positive"]
        # 剧集资产：模式切换 + 三板块 UI 断言
        app.mode.set("drama")
        app.switch_mode()
        assert set(app.box_widgets) == {"人物", "场景", "道具", STYLE_GROUP}
        assert app._box_kind("人物") == "character"
        assert app._box_kind("场景") == "scenesheet"
        assert app._box_kind("道具") == "propsheet"
        # 填空表单已整体剔除：不存在 dfields/dform_grid/「粘贴识别填表」
        assert not hasattr(app, "dfields") and not hasattr(app, "dform_grid")
        assert not hasattr(app, "paste_extract_drama")
        assert not hasattr(app, "paste_extract_asset")
        # 板块组装（模拟 AI 回填字段）：人物板块
        fchar = {k: v for k, _l, v in db.TPL["character"]["fields"]}
        fchar["角色名"] = "张三"
        fchar["性别"] = "女"
        app.box_fields["人物"] = dict(fchar)
        res_c = app.assemble_box("character", fchar, group="人物")
        atext = app.seg_asset.get("1.0", "end").strip()
        assert atext.startswith("【人物】") and "张三" in atext and "画面避免" in atext
        assert "中式" in atext
        assert app.ratio.get() == "16:9"
        assert app._current_name() == "张三"
        # 性别留空不残留占位符
        fchar2 = {k: v for k, _l, v in db.TPL["character"]["fields"]}
        fchar2["角色名"] = "张三"
        app.box_fields["人物"] = dict(fchar2)
        app.assemble_box("character", fchar2, group="人物")
        assert "，女，" not in app.seg_asset.get("1.0", "end")
        # 场景板块：内景/多机位设定板组装（模板细节断言针对场景段自身）
        fsc = {k: v for k, _l, v in db.TPL["scenesheet"]["fields"]}
        app.box_fields["场景"] = dict(fsc)
        res_sc = app.assemble_box("scenesheet", fsc, group="场景")
        sctext = res_sc["positive"]
        assert "多机位场景设计参考板" in sctext and "3行×3列九宫格" in sctext
        assert "02正面入口" in sctext and "空间结构分析图" in sctext
        assert "虚幻引擎级实时光线追踪" in sctext and "材质带时间痕迹" not in sctext
        atext = app.seg_asset.get("1.0", "end")
        assert atext.strip().startswith("【人物】") and "【场景】" in atext  # 分段渲染
        # 道具板块（用户实测问题：描述是道具 → 按道具模板提取，不窜成人物）
        fpr = {k: v for k, _l, v in db.TPL["propsheet"]["fields"]}
        fpr["资产名"] = "冰霜长剑"
        fpr["资产类型"] = "长剑神兵"
        fpr["意境诗句"] = "寒光凝霜"
        app.box_fields["道具"] = dict(fpr)
        res_p = app.assemble_box("propsheet", fpr, group="道具")
        prtext = res_p["positive"]
        assert "结构分解图" in prtext and "FRONT VIEW" in prtext
        assert "神兵资产渲染精度" in prtext
        # 资产板不套人物保底段（东方脸型/旧化描述会破坏崭新神兵质感）
        assert "东方脸型" not in prtext
        assert "剥落彩绘" not in prtext
        atext = app.seg_asset.get("1.0", "end")
        assert "【道具】" in atext
        assert app._current_name() == "冰霜长剑"  # 最近组装板块的名称字段
        # 用户实测回归：板块切模板/人物切展板版式后必须就地重组，
        # 否则「合并后提示词不跟随模板/版式」
        app.box_widgets["场景"]["tpl"].set(db.TPL["interior"]["label"])
        app._on_box_tpl_change("场景")
        itext = app.box_outputs.get("场景", "")
        assert itext and itext != res_sc["positive"]  # 新模板文本已就位
        assert "张三" not in itext  # 不窜板块
        app.box_widgets["人物"]["tpl"].set(db.TPL["character"]["label"])
        app.layout_cb_index.set(len(ltm.choices()[0]) - 1)  # 末位版式
        app._on_layout_change()
        ctext2 = app.box_outputs.get("人物", "")
        assert ctext2 and ctext2 != res_c["positive"]  # 版式生效，文本有变
        # 恢复标准展板，避免影响后续依赖标准版式文案的断言
        app.layout_cb_index.set(0)
        app._on_layout_change()
        # 版式锁定回归：锁定后切模板/切人物模板不改版式，切版式请求被忽略，
        # 且偏好写入配置。用 try/finally 还原真实配置，避免污染用户设置。
        _layout_cfg_backup = {k: load_config().get(k)
                              for k in ("layout_index", "layout_lock")}
        try:
            app.layout_cb_index.set(2)   # 特写三视图板
            app.layout_lock.set(True)
            app._on_layout_lock_change()
            assert app._layout_locked()
            assert app.layout_cb_index.get() == 2
            # 切到非人物模板：锁定时不重置版式
            app.box_widgets["人物"]["tpl"].set(db.TPL["interior"]["label"])
            app._update_group_states()
            assert app.layout_cb_index.get() == 2, "锁定后版式被切模板重置"
            # 强行切版式请求被忽略
            app._on_layout_change()
            assert app.layout_cb_index.get() == 2, "锁定后版式被切换"
            cfg = load_config()
            assert cfg.get("layout_index") == 2 and cfg.get("layout_lock") is True
            # 解锁恢复
            app.layout_lock.set(False)
            app._on_layout_lock_change()
            assert not app._layout_locked()
        finally:
            _cfg = load_config()
            for k, v in _layout_cfg_backup.items():
                if v is None:
                    _cfg.pop(k, None)
                else:
                    _cfg[k] = v
            save_config(_cfg)
            app.box_widgets["人物"]["tpl"].set(db.TPL["character"]["label"])
            app.layout_cb_index.set(0)
            app._on_layout_change()
        # 清除按钮：独立清空单板块（描述/命名/字段/③栏分段），其他板块不动
        app.clear_box("场景")
        assert "场景" not in app.box_outputs and "场景" not in app.box_fields
        satext = app.seg_asset.get("1.0", "end")
        assert "【场景】" not in satext and "【人物】" in satext
        assert app.box_widgets["场景"]["src"].get("1.0", "end").strip() == ""
        assert app.box_widgets["场景"]["name"].get() == ""
        # 取消/重取（识别）与取消/重新获取（生图）：按钮齐备、状态机正确
        for g in ("人物", "场景", "道具"):
            assert "stop" in app.box_widgets[g] and "re" in app.box_widgets[g]
        assert callable(app.ai_cancel) and callable(app.ai_regrab)
        assert callable(app.cancel_gen) and callable(app.refetch_gen)
        app._ai_last_job["场景"] = {"prompt": "p", "specs": [], "min_fields": 1,
                                    "account": "", "src": "s",
                                    "headless": False, "shared": True}
        # 正常在识别中：登记 busy 时间戳 + 取消走 cancel_set 路径。
        # 用注入队列快照判定「有排队任务」，避免自测里 _ai_loop 线程抢走
        # 真实 _ai_q 的任务导致误判僵尸。
        app._ai_mark_busy("场景")
        app.ai_cancel("场景", _q_items=[("p", [], 1, "", "场景", "s",
                                          False, True, False)])
        assert "场景" in app._ai_cancel_set
        app._ai_mark_idle("场景")
        app._apply_ai_fields({}, "cancelled", "", 1, "", "场景", "s")
        assert "场景" not in app._ai_busy_groups   # 取消后忙态已复位
        # 僵尸自愈回归：模拟「道具」板块忙态遗留但队列里无它的任务
        # （线程早死/工具强关场景）→ _ai_cleanup_zombie 应自动解锁
        app._ai_mark_busy("道具")
        assert "道具" in app._ai_busy_groups          # 当前仍标 busy
        assert app._ai_cleanup_zombie("道具", queue_items=[])  # 队列无任务→清理
        assert "道具" not in app._ai_busy_groups       # 已解锁
        assert "道具" not in app._ai_busy_ts
        # 引擎设置：三引擎配置独立存取（互不覆盖）+ 按钮文案 + 自动完善
        _eng_cfg_backup = dict(load_config())
        try:
            save_engine_cfg({"engine": "agnes", "api_key": "sk-test-123",
                             "base_url": "https://api.agnes-ai.cn/v1",
                             "model": "agnes-image-2.0-flash", "size": "4K"})
            ec = load_engine_cfg()
            assert ec["engine"] == "agnes" and ec["api_key"] == "sk-test-123"
            assert ec["base_url"] == "https://api.agnes-ai.cn/v1"
            assert ec["model"] == "agnes-image-2.0-flash" and ec["size"] == "4K"
            app._refresh_engine_button()
            assert "（Agnes）" in app.btn_engine.cget("text")
            # 自定义模型：custom 引擎存取往返 + 按钮文案 + API_ENGINES 归属
            save_engine_cfg({"engine": "custom", "api_key": "sk-custom-xyz",
                             "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                             "model": "qwen-image", "size": "2K"})
            ec = load_engine_cfg()
            assert ec["engine"] == "custom" and ec["api_key"] == "sk-custom-xyz"
            assert ec["model"] == "qwen-image"
            app._refresh_engine_button()
            assert "（自定义模型）" in app.btn_engine.cget("text")
            assert "custom" in API_ENGINES and "agnes" in API_ENGINES
            # 独立性核心回归：写 custom 后，agnes 的配置仍在、没被覆盖
            ec_ag = load_engine_cfg("agnes")
            assert ec_ag["api_key"] == "sk-test-123" and ec_ag["size"] == "4K", \
                "切到 custom 后 agnes 配置被覆盖"
            ec_cu = load_engine_cfg("custom")
            assert ec_cu["api_key"] == "sk-custom-xyz"
            # 显式读某引擎不受当前选中引擎影响
            save_engine_cfg({"engine": "agnes", "api_key": "sk-ag-2",
                             "base_url": "https://apihub.agnes-ai.com/v1",
                             "model": "agnes-image-2.1-flash", "size": "2K"})
            assert load_engine_cfg("custom")["api_key"] == "sk-custom-xyz"
            # 自动完善：地址填完整端点自动精简成 /v1
            assert normalize_api_base(
                "https://api.lk888.ai/v1/images/generations") == \
                "https://api.lk888.ai/v1"
            assert normalize_api_base("https://api.agnes-ai.cn/v1/") == \
                "https://api.agnes-ai.cn/v1"
            # 独立键名隔离
            assert _engine_key("agnes", "api_key") == "eng_agnes_api_key"
            assert _engine_key("custom", "api_key") == "eng_custom_api_key"
            # 旧键迁移：清掉独立键、注入旧 agnes_*，agnes/custom 都继承旧值
            _mig = load_config()
            for k in list(_mig):
                if k.startswith("eng_"):
                    _mig.pop(k, None)
            _mig["agnes_base_url"] = "https://legacy.example/v1"
            _mig["agnes_model"] = "legacy-model"
            save_config(_mig)
            assert load_engine_cfg("agnes")["model"] == "legacy-model"
            assert load_engine_cfg("custom")["model"] == "legacy-model"
        finally:
            save_config(_eng_cfg_backup)   # 全量还原真实配置（含所有引擎键）
        assert app._engine() in ("doubao", "agnes", "custom")
        assert callable(wg.cmd_agnes) and callable(EngineSettingsDialog)
        # Agnes/自定义端点拼接：填到 /v1 或填完整端点都不重复追加
        # （用户实测填完整端点导致 /images/generations/images/generations → 404）
        assert wg.agnes_endpoint_url("https://api.agnes-ai.cn/v1") == \
            "https://api.agnes-ai.cn/v1/images/generations"
        assert wg.agnes_endpoint_url("https://api.agnes-ai.cn/v1/") == \
            "https://api.agnes-ai.cn/v1/images/generations"
        assert wg.agnes_endpoint_url(
            "https://host/v1/images/generations") == \
            "https://host/v1/images/generations"
        # 恢复网页对话：reset 入口 + webgen login --reset 参数在位
        assert callable(app.reset_web_session) and callable(app._reset_web_worker)
        assert "--reset" in open(wg.__file__, encoding="utf-8").read()
        # 在线补丁系统：模块入口在位 + 引导函数存在 + 补丁目录可定位 +
        # apply_manifest 落盘/校验/版本号写入（离线模拟，不联网）
        assert callable(app.check_patch_update) and callable(app._patch_apply_bg)
        assert "_apply_patch_bootstrap" in open(
            __file__, encoding="utf-8").read()
        assert callable(updater.check_only) and callable(updater.check_and_apply)
        import tempfile
        with tempfile.TemporaryDirectory() as _td:
            _pd = Path(_td)
            _fake = {"patch_version": 7, "notes": "t",
                     "files": {"webgen.py": hashlib.sha256(b"x").hexdigest()}}
            # fetch 注入：离线验证落盘/校验/版本号逻辑，不访问网络
            updater.apply_manifest(_fake, _pd, log=lambda s: None,
                                   fetch=lambda name: b"x")
            assert (_pd / "webgen.py").read_bytes() == b"x"
            assert (_pd / "version.txt").read_text() == "7"
            assert updater.local_version(_pd) == 7
            # sha 不符必须拒绝（防下载不完整）
            _bad = {"patch_version": 8, "files":
                    {"webgen.py": "0" * 64}}
            try:
                updater.apply_manifest(_bad, _pd, log=lambda s: None,
                                       fetch=lambda name: b"y")
                raise AssertionError("坏 sha 未被拦截")
            except ValueError:
                pass
        # send_failed 修复：发送确认改为查 send_message 消息气泡 DOM
        assert "send_message" in open(wg.__file__, encoding="utf-8").read()
        # MJ 纯风格：并入左区风格册（人物/场景/道具），中文名显示 + 英文注入
        assert msl.book_cats() == ["人物", "场景", "道具"]
        assert all(len(msl.book_flat(c)) >= 100 for c in msl.book_cats())
        assert all(len(msl.book_subcats(c)) >= 8 for c in msl.book_cats())
        assert callable(app.open_mj_library)
        assert "MJ风格" in STYLE_BIGS
        _mj_rows = [s for s in app.styles if s["id"].startswith("mjb-")]
        assert len(_mj_rows) == len(msl.book_style_items()) == 465
        assert all(style_category(s["name"])[0] == "MJ风格" for s in _mj_rows)
        assert all("【MJ风格·" in s["name"] and re.search(r"[\u4e00-\u9fff]", s["name"])
                   for s in _mj_rows)
        assert all(re.search(r"[a-zA-Z]", s["remark"]) for s in _mj_rows)
        assert not [s for s in app.styles if s["id"].startswith("local-mj")]
        # 风格册条目只含纯风格词，不含具体人物/场景主体词
        _book_bad = re.compile(r"\b(woman|man|girl|boy|person|people|character|"
                               r"temple|palace|courtyard|forest|mountain|river)\b", re.I)
        assert not [e for e in msl.book_flat() if _book_bad.search(e["name"])]
        # 左区交互：大类→小类选中→写入①栏参与合并（与其他风格同款链路），不碰提示词框
        app.big_var.set("MJ风格"); app._on_big_change()
        assert app.style_list.size() == 465
        app.small_var.set("人物"); app.refresh_styles()
        assert app.style_list.size() == 152
        app.follow_style.set(True)
        app.style_list.selection_clear(0, "end")
        app.style_list.selection_set(0)
        app.seg_style.delete("1.0", "end")
        app.prompt.delete("1.0", "end")
        app.on_style_select()
        assert msl.book_flat("人物")[0]["remark"] in app.seg_style.get("1.0", "end")
        assert app.prompt.get("1.0", "end").strip() == ""
        assert app.seg_use["style"].get()
        # 工具栏按钮：一键定位左区 MJ 大类
        app.small_var.set("全部"); app.refresh_styles()
        app.big_var.set("真人"); app._on_big_change()
        app.open_mj_library()
        assert app.big_var.get() == "MJ风格" and app.style_list.size() == 465
        app.big_var.set("真人"); app._on_big_change()
        # 纯风格库 + 英文风格智能识别：数据/提示词/解析/入口全在位
        assert len(msl.STYLE_LIB) == 12 and len(msl.flat_list()) >= 150
        assert all(len(v) >= 10 for v in msl.STYLE_LIB.values())
        assert len(msl.STYLE_RECIPES) >= 8 and len(msl.EXTRACT_TPL) >= 3
        # 纯风格条目不得含具体人物/场景主体词（词边界精确匹配，不误伤
        # manga/romantic/human 等词内子串与 street photography 这类风格名）
        _bad = re.compile(r"\b(woman|man|girl|boy|person|people|character|"
                          r"temple|palace|courtyard|forest|mountain|river)\b", re.I)
        assert not [e for e in msl.flat_list() if _bad.search(e["name"])]
        assert callable(app.ai_extract_style) and callable(app._apply_style_fields)
        assert STYLE_GROUP in app.box_widgets
        assert "src" in app.box_widgets[STYLE_GROUP] and \
            app.box_widgets[STYLE_GROUP]["src"] is app.style_src
        _sp = ax.build_style_prompt("暖色逆光的古装女子", catalog=msl.catalog_text())
        assert "英文风格" in _sp and "绝对禁止" in _sp
        _style_got = ax.parse_style_reply(
            '{"分类":"光影","英文风格":"golden hour lighting, rim lighting"}')
        app.seg_style.delete("1.0", "end")
        app._apply_style_fields(_style_got, "", "", 0, "", STYLE_GROUP, "")
        assert "golden hour" in app.seg_style.get("1.0", "end")
        assert STYLE_GROUP not in app._ai_busy_groups
        # 合并兜底重组：人物板块 ③栏停留旧版式（standard）文本 + 当前选特写
        # 版式 → seg_merge 触发前自动按当前版式重组；③栏已是当前版式则不动
        app.layout_cb_index.set(0)
        app._on_layout_change()
        st = db.assemble("character", app.box_fields["人物"], layout_key="standard")
        app.box_outputs["人物"] = st["positive"]
        app.layout_cb_index.set(2)      # closeup_sheet（0=standard 1=pro 2=closeup）
        app._on_layout_change()
        assert app.box_outputs["人物"] != st["positive"]  # 版式切换已就地重组
        # ③栏 = 当前版式正文（自检命名框为空 → show_name=False 的版式
        # 删除「画面左上角显示名字」行，纯字段组装结果）
        out1 = app.box_outputs["人物"]
        assert "官方AAA游戏角色设定板" in out1        # closeup 版式正文已进③栏
        assert "画面左上角显示名字" not in out1       # closeup show_name=False
        assert "16:9横向宽画幅" not in out1          # standard 正文已被替换
        app.layout_cb_index.set(0)
        app._on_layout_change()
        app._last_gen = ("conv-1", "cws_1", "测试命名")
        rs = de.extract("天宫仙境·凌霄殿，多机位场景设计参考图，云海之上中轴对称"
                        "仙宫主殿，汉白玉长阶，飞瀑祥云，金色晨光体积光")
        assert rs["kind"] == "scenesheet", rs["kind"]
        # 场景设计说明板（含殿/堂内景词）不应被误判为内景
        rs2 = de.extract("写实CG堂场景设计说明板，云海仙宫主殿，汉白玉长阶，"
                         "中轴对称，金色晨光体积光，多机位九宫格视角")
        assert rs2["kind"] == "scenesheet", rs2["kind"]
        # 资产提取规则引擎（模块级）：三视图板 / 单体渲染按版式词自动选板
        assert ae.extract_asset("乾坤袋三视图展示板，含色卡")["template"] == "asset3view"
        assert ae.extract_asset("凤凰太刀单体渲染，纯黑背景")["template"] == "heroprop"
        rhero = ae.extract_asset("凤凰太刀单体渲染，青铜鎏金羽纹护手，玄蓝刃身，纯黑背景")
        assert rhero["fields"]["资产名"] == "凤凰太刀", rhero["fields"]
        assert rhero["fields"]["背景处理"] == "纯黑背景", rhero["fields"]
        assert "三视图展示板" not in rhero["fields"]["资产名"]
        # 品牌标题：无「豆包」字样，画坊名 + 版本号
        assert "豆包" not in app.root.title(), app.root.title()
        assert ("采蘑菇小女孩的画坊" in app.root.title()
                and APP_VERSION in app.root.title()), app.root.title()
        # 剧集模板：人物描述识别（规则引擎模块级，保留回归）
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
        # 人物板块字段合并：AI 只回了部分字段，未识别字段不残留旧值/占位符
        app.box_fields["人物"] = {"角色名": "陈墨"}
        res_cm = app.assemble_box("character", app.box_fields["人物"], group="人物")
        assert "陈墨" in res_cm["positive"] and "淬毒细针" not in res_cm["positive"]
        assert "【" not in res_cm["positive"]
        # 剧集资产：选择风格只刷新①风格栏，不自动组装（识别结果只进③栏，
        # 最终提示词只由「🔗 合并」按钮生成，杜绝自动窜进提示词）
        app.big_var.set("真人")
        app.small_var.set("全部")
        app.refresh_styles()
        before_prompt = app.prompt.get("1.0", "end")
        app.follow_style.set(True)
        app.style_list.selection_set(0)
        app.on_style_select()
        assert app.current_style is not None
        # 提示词未被自动改动；①栏已写入所选风格定义
        assert app.prompt.get("1.0", "end") == before_prompt
        assert app.seg_style.get("1.0", "end").strip().startswith("风格定义【")
        # 清除风格 → ①栏同步清空，提示词仍不受影响
        app.clear_style()
        assert app.seg_style.get("1.0", "end").strip() == ""
        assert app.prompt.get("1.0", "end") == before_prompt
        app.style_list.selection_clear(0, "end")
        app.style_list.selection_set(0)
        app.on_style_select()
        old_remark = app.current_style["remark"]
        app.follow_style.set(True)
        app.assemble_box("character", fchar2, group="人物")
        atext = app.seg_asset.get("1.0", "end")
        # ③栏只含资产提示词（风格内容在①栏）；模板内置「画面风格/题材」段
        # 已剔除（与风格定义撞车），也不再有「遵循风格定义」元指令行
        assert not atext.startswith("风格定义【")
        assert "完全遵循本提示词最前方" not in atext
        assert "电影写实超高模真人CG" not in atext
        assert "\n画面风格：" not in atext and "\n题材：" not in atext
        # 人物设定图统一浅灰棚拍背景（不让位给风格场景）
        assert "浅灰色纯色棚拍背景" in atext and "灰色渐变背景" not in atext
        # 合并：① 风格块在前 + ③ 资产提示词 → 最终提示词
        app.seg_merge()
        ptext = app.prompt.get("1.0", "end").strip()
        assert ptext.startswith("风格定义【") and old_remark in ptext
        assert app.current_style["name"].replace("【", "").replace("】", "") in ptext
        # 切换其他风格重新组装 → 风格前缀完整替换（标记行含唯一风格名）
        if len(app._visible_styles) > 1:
            old_name = app.current_style["name"]
            app.style_list.selection_clear(0, "end")
            app.style_list.selection_set(1)
            app.on_style_select()
            app.assemble_box("character", fchar2, group="人物")
            app.seg_merge()
            ptext2 = app.prompt.get("1.0", "end").strip()
            new_name = app.current_style["name"].replace("【", "").replace("】", "")
            assert ptext2.startswith("风格定义【")
            assert ("风格定义【%s】" % new_name) in ptext2
            assert ("风格定义【%s】" % old_name.replace("【", "").replace("】", "")) not in ptext2
        # 模板直出：按模板默认值写入③栏（不依赖智能识别/忙态）
        app.clear_box("人物")
        app.clear_box("场景")
        app.clear_box("道具")
        for g in ("人物", "场景", "道具"):
            app.assemble_default(g)
            assert g in app.box_outputs and len(app.box_outputs[g]) > 20
            assert "【%s】" % g in app.seg_asset.get("1.0", "end")
        # 模板直出不应碰识别忙态（完全绕开网页识别）
        assert not app._ai_busy_groups
        app.seg_merge()
        assert "【人物】" in app.prompt.get("1.0", "end")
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
        # 题材体系：「题材：」行已从组装结果剔除（防与风格定义撞车）；
        # 题材仍由风格名自动推导，供场景世界观等内部引用
        rtheme = db.assemble("character", {k: v for k, _l, v in db.TPL["character"]["fields"]})
        assert "\n题材：" not in ("\n" + rtheme["positive"])
        assert "\n画面风格：" not in ("\n" + rtheme["positive"])
        # 场景板同样剔除「画面风格/题材」行；题材仍由风格名自动推导（内部用）
        rtheme2 = db.assemble("scenesheet",
                              {k: v for k, _l, v in db.TPL["scenesheet"]["fields"]},
                              follow_style="【场景风格】赛博朋克雨夜都市风")
        assert "\n题材：" not in ("\n" + rtheme2["positive"])
        assert "\n画面风格：" not in ("\n" + rtheme2["positive"])
        assert db._theme_from_style("【场景风格】赛博朋克雨夜都市风") == "赛博科幻"
        assert db._theme_from_style("【艺术风格】水墨国风") == "东方水墨国风"
        assert db._theme_from_style("任意风格") == ""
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
        # GUI 下拉切换版式：剧集模式不自动组装，组装后生效（画幅联动）
        app.mode.set("drama"); app.switch_mode()
        app.layout_cb.current(1)
        app._on_layout_change(app.layout_cb)
        assert app.layout_cb.current() == 1
        rl = app.assemble_box("character", fchar2, group="人物")
        assert "专业影视级角色资产设定板" in rl["positive"]
        app.layout_cb.current(5)        # 竖版全息设定板（standard=0 + 5 版式）
        app._on_layout_change(app.layout_cb)
        rl5 = app.assemble_box("character", fchar2, group="人物")
        assert "9:16竖版" in rl5["positive"] and rl5["ratio"] == "9:16"
        app.layout_cb.current(0)
        app._on_layout_change(app.layout_cb)
        rl0 = app.assemble_box("character", fchar2, group="人物")
        assert rl0["ratio"] == "16:9"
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
        # 普通生图命名框已取消：命名统一走板块「命名」框
        assert not hasattr(app, "name_entry")
        # 一键清空：只清提示词文本，不动风格选择与勾选
        before_use, before_style = app.use_style.get(), app.current_style
        app.prompt.delete("1.0", "end")
        app.prompt.insert("1.0", "待清空的提示词")
        app.clear_prompt()
        assert app.prompt.get("1.0", "end").strip() == ""
        assert app.use_style.get() == before_use and app.current_style == before_style
        # 题材体系字段已剔除：AI 提取范围不含该字段，
        # 组装时由组装器内部自动取值（题材行仍有内容，不出现空占位符）
        app.mode.set("drama")
        app.switch_mode()
        specs_char = app._collect_field_specs("character")
        assert all(k != "题材体系" for k, _l, _d in specs_char)
        assembled = db.assemble("character", {"角色名": "测试"})
        # 「画面风格 / 题材」两行已整体剔除（画风交给①栏风格定义，防止撞车）
        assert "【题材体系】" not in assembled["positive"]
        assert "题材：" not in assembled["positive"], assembled["positive"][:300]
        assert "画面风格：" not in assembled["positive"]
        # 合成：①③按勾选顺序合并（板块描述不参与合并）
        app.seg_style.delete("1.0", "end")
        app.seg_style.insert("1.0", "AAA")
        app.seg_asset.delete("1.0", "end")
        app.seg_asset.insert("1.0", "BBB")
        app.seg_merge()
        assert app.prompt.get("1.0", "end").strip() == "AAA\n\nBBB", \
            app.prompt.get("1.0", "end")
        # 🤖 智能识别：AI 解析纯逻辑 + 板块字段回填组装（不联网）
        assert ax._selftest()
        app._apply_ai_fields({"资产名": "霜寒剑", "资产类型": "长剑神兵"},
                             "", "", 0, "", "道具", "一把霜寒剑，剑身泛着幽蓝寒光")
        assert app.box_fields["道具"]["资产名"] == "霜寒剑"
        # 名称来自描述原文 → 自动写入「命名」框
        assert app.box_widgets["道具"]["name"].get() == "霜寒剑"
        assert "霜寒剑" in app.seg_asset.get("1.0", "end")
        assert "【道具】" in app.seg_asset.get("1.0", "end")
        assert app._current_name() == "霜寒剑"
        # 识别 = 全新一轮：点击智能识别时自动清空上一轮产物（用户要求取消
        # 分段勾选合并，改为点击识别即清空③栏等待新内容回填）
        app.seg_asset.delete("1.0", "end")
        app.seg_asset.insert("1.0", "【人物】\n上一轮旧内容")
        app.box_fields["人物"] = {"角色名": "旧角色"}
        app.box_outputs["人物"] = "旧组装结果"
        app._reset_asset_output("场景")
        assert app.seg_asset.get("1.0", "end").strip() == ""
        assert not app.box_fields and not app.box_outputs
        assert app.box_widgets["人物"]["name"].get() == ""
        assert app._last_kind is None
        # 名称铁律：AI 返回的名称不在描述原文中 → 记录编造警告（不崩溃）
        app._apply_ai_fields({"资产名": "沈青霜", "资产类型": "长剑神兵"},
                             "", "", 0, "", "道具", "一把林家古剑，寒光凛冽")
        assert app.box_widgets["道具"]["name"].get() == "沈青霜"
        # 命名框手改 + 回车重新组装 → 命名与③栏同步更新
        app.box_widgets["道具"]["name"].delete(0, "end")
        app.box_widgets["道具"]["name"].insert(0, "林七七之剑")
        app._reassemble_box("道具")
        assert app._current_name() == "林七七之剑"
        assert "林七七之剑" in app.seg_asset.get("1.0", "end")
        # 恢复：命名框改回识别值
        app.box_widgets["道具"]["name"].delete(0, "end")
        app.box_widgets["道具"]["name"].insert(0, "霜寒剑")
        app._reassemble_box("道具")
        assert app._current_name() == "霜寒剑"
        assert not app._ai_busy_groups   # 各板块按钮互不干涉（按板块记录忙态）
        # 清空全部：①③与板块缓存、命名框同步清空
        app.seg_clear()
        assert app.seg_asset.get("1.0", "end").strip() == ""
        assert not app.box_fields and not app.box_outputs
        assert app.box_widgets["道具"]["name"].get() == ""
        # 智能识别入口不崩溃回归：曾因 _ai_last_job 里引用 min_fields，而
        # min_fields 赋值被放在函数末尾 → UnboundLocalError 一进来就崩，
        # busy 已登记但任务没投递，表现为「僵尸解锁刷屏但完全不执行」。
        # 这里真调 ai_smart_extract 走到 _ai_last_job 写入处（旧代码必崩），
        # 临时替换 worker 线程体避免真去连浏览器。
        _orig_worker = app._ai_extract_worker
        app._ai_extract_worker = lambda *a, **k: None
        try:
            app.box_widgets["人物"]["src"].delete("1.0", "end")
            app.box_widgets["人物"]["src"].insert("1.0", "黑发男子，黑色西装")
            app._ai_busy_groups.discard("人物")
            app.ai_smart_extract("人物")
            assert "人物" in app._ai_last_job, "_ai_last_job 未写入（入口崩溃）"
            assert isinstance(app._ai_last_job["人物"]["min_fields"], int) and \
                app._ai_last_job["人物"]["min_fields"] >= 1, "min_fields 非法"
            assert "人物" in app._ai_busy_groups, "busy 未登记"
        finally:
            app._ai_extract_worker = _orig_worker
            app._ai_mark_idle("人物")
            app._ai_cancel_set.discard("人物")
        # 引擎切换回归：从豆包切到 Agnes，Agnes 自己的配置不能被豆包的空
        # 输入框覆盖（ComboboxSelected 时下拉已是新引擎，必须用 _shown_engine
        # 暂存旧引擎）。真构造弹窗、真触发切换，断言 agnes 槽的 Key 不丢。
        _dlg_cfg_backup = dict(load_config())
        try:
            _probe_key = "sk-agnes-probe-9988"
            save_engine_cfg({"engine": "agnes", "api_key": _probe_key,
                             "base_url": "https://agnes.example/v1",
                             "model": "probe-model", "size": "4K"})
            save_engine_cfg({"engine": "doubao", "api_key": "", "base_url": "",
                             "model": "", "size": "2K"}, set_current=False)
            _dlg = EngineSettingsDialog(root, on_saved=None)
            _dlg.withdraw()
            assert _dlg._engine_cache["agnes"]["api_key"] == _probe_key, \
                "弹窗初始化未读到 agnes 独立配置"
            # 模拟：当前显示豆包（空框）→ 下拉切到 agnes 索引 → 触发切换
            _dlg.engine_cb.current(1)   # ENGINE_LABELS[1] = agnes
            _dlg._on_engine_changed()
            assert _dlg._engine_cache["agnes"]["api_key"] == _probe_key, \
                "切到 Agnes 后其 Key 被豆包空输入覆盖（切换暂存引擎用错）"
            assert _dlg.key_e.get().strip() == _probe_key, \
                "切到 Agnes 后输入框没载回它自己的 Key"
            _dlg.destroy()
        finally:
            save_config(_dlg_cfg_backup)   # 全量还原真实配置
        root.after(1500, root.destroy)
        root.mainloop()
        print("SELFTEST_OK")
        return
    _diag_write("步骤1: ensure_styles_file")
    ensure_styles_file()
    _diag_write("步骤2: 创建 Tk root")
    root = tk.Tk()
    # Tk 回调里的异常被 Tk 自己吞掉，不走 sys.excepthook——显式接管，
    # 否则 Splash 动画/登录回调一崩就是「图标跳一下就没了」且无任何提示。
    root.report_callback_exception = _diag_excepthook
    root.withdraw()                      # 主窗先隐藏，动画+登录完成后再显示

    def enter_login():
        """按配置状态分流：开发者初始化 / 客户激活 / 日常登录。"""
        _diag_write("步骤3: enter_login")
        try:
            if lm.needs_owner_init():
                OwnerInitWindow(root, on_success=lambda: launch_app(root))
            elif lm.needs_client_activate():
                ClientActivateWindow(root, on_success=lambda: launch_app(root))
            else:
                LoginWindow(root, on_success=lambda: launch_app(root))
        except Exception:
            _diag_excepthook(*sys.exc_info())
            raise

    try:
        _diag_write("步骤4: 启动 Splash")
        Splash(root, on_done=enter_login)
        _diag_write("步骤5: mainloop")
        root.mainloop()
    except Exception:
        _diag_excepthook(*sys.exc_info())
        raise


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        # 连 main() 都没进去就崩（如模块导入期），此时 excepthook 尚未安装
        import traceback
        _text = "".join(traceback.format_exc())
        try:
            _p = app_paths.data_dir() / "startup.log"
            with open(_p, "a", encoding="utf-8") as _f:
                _f.write("=== 顶层崩溃 %s ===\n%s" % (time.strftime("%Y-%m-%d %H:%M:%S"), _text))
        except Exception:
            pass
        try:
            messagebox.showerror("启动失败", str(_text)[-800:])
        except Exception:
            pass
        raise
