# -*- coding: utf-8 -*-
"""AI 智能体精准识别（复用豆包网页登录态，零费用）。

设计原则：
  1. 规则引擎（asset_extract/drama_extract）先跑，AI 只补「没识别出 / 识别
     质量低」的字段——省额度、快、且规则能定的不受模型波动影响。
  2. 本模块只放**纯逻辑**：提示词构造、模型回复解析、字段映射、质量判定。
     浏览器收发在 webgen.py 的 cmd_aiextract 里（那里已有 launch_browser
     与登录态体系）。纯逻辑便于 --selftest 离线回归，不联网也能验。
  3. 解析极端容错：豆包可能回 ```json``` 围栏、可能带前后寒暄、可能键名
     用中文 label 而非 key、可能值里带引号——都要能捞出来。

主入口（供 webgen 调用）：
    prompt = ai_extract.build_prompt(text, field_specs, tpl_label)
    fields = ai_extract.parse_reply(reply, field_specs)   # {"资产名": "...", ...}
    quality = ai_extract.check_fields(fields, field_specs) # 质量判定

field_specs 格式：[(key, label, default), ...] 直接取自 db.TPL[kind]["fields"]。
"""
import json
import re

# ---------------- 提示词 ----------------

_SYSTEM_HEAD = (
    "你是「神魔修仙剧设定图」的资产信息提取助手。任务：把用户给的一段描述，"
    "拆成下面这些字段，输出严格 JSON。\n\n"
    "硬性规则：\n"
    "1. 只输出一个 JSON 对象，不要任何解释、寒暄、前后缀文字。\n"
    "2. JSON 的键必须严格用下面列出的字段名（等号左边），一个不多、一个不少。\n"
    "3. 每个值是一小段精炼中文（通常 4~40 字），只写描述里明确出现的信息；"
    "描述没提到就留空字符串 \"\"，禁止编造、禁止用默认值凑数。\n"
    "4. 别把版式词（设定板/三视图/展示板/单体渲染/正面/背面）写进内容字段。\n"
    "5. 颜色、材质、纹饰要具体（如「鎏金、通透蓝晶、星辉宝石」而非「一些金属」）。\n\n"
)


def build_prompt(text: str, field_specs, tpl_label: str = "",
                 example: str = "") -> str:
    """构造发给豆包的提取指令。field_specs=[(key,label,default),...]。

    example：当前模板按默认值组装出的成品提示词（可截断）。提供后让豆包
    参考成品格式与文风填字段，产出能与模板无缝拼装的值——即「先套入
    资产提取提示词」的工作方式。
    """
    lines = []
    for key, label, _default in field_specs:
        # 用「——」而非「:」分隔：避免提示词自身被误当成 JSON 抓回
        lines.append("  %s —— %s" % (key, label))
    head = _SYSTEM_HEAD
    # 名称类字段（角色名/资产名/道具名等）：必须逐字抄描述原文，禁止编造。
    # 此前豆包会自己起名（如把"林七七"写成"沈青霜"），导致图片内嵌标题
    # 和文件命名全错，这里加硬规则拦截。
    name_keys = [k for k, _l, _d in field_specs
                 if k.endswith("名") and 1 < len(k) <= 4]
    if name_keys:
        head += (
            "6. 【名称铁律】名称字段（%s）必须逐字取自描述原文：描述里的"
            "「名称：林七七」「林七七是…」「名叫白爷」等写法中的名字要原样"
            "抄出，一字不改、不增减字；描述里没有出现任何名字就留空 \"\"，"
            "严禁自己起名、改名或补一个听起来合适的名字。\n\n"
            % "、".join(name_keys))
    if tpl_label:
        head += "当前模板：%s\n\n" % tpl_label
    if str(example or "").strip():
        ex = str(example).strip()
        if len(ex) > 1200:
            ex = ex[:1200] + "……（后略）"
        head += ("参考成品（同模板此前组装出的完整提示词文风，字段值要能"
                 "自然融入这种句式）：\n\"\"\"\n%s\n\"\"\"\n\n" % ex)
    head += "要填的字段（键 —— 含义）：\n" + "\n".join(lines) + "\n\n"
    head += "用户描述：\n\"\"\"\n%s\n\"\"\"\n\n" % str(text or "").strip()
    head += ("现在输出 JSON（只输出 JSON 本身，不要 markdown 代码块标记以外的任何内容）：")
    return head


# ---------------- 纯英文风格提取（只回风格 + 分类，不含主体/场景） ----------------

# 发给豆包的字段：只要「分类」+「英文风格描写」，全部英文值（分类给中文类名便于归类展示）
STYLE_FIELDS = [
    ("分类", "风格大类（从给定目录选一个最贴切的中文类名）"),
    ("英文风格", "纯英文风格描写短语串，逗号分隔，只含风格维度词"),
]
STYLE_SPECS = [(k, lab, "") for k, lab in STYLE_FIELDS]

_STYLE_HEAD = (
    "你是视觉逆向工程师。任务：从用户描述里只抽取【可复用的视觉风格】，"
    "输出严格 JSON。\n\n"
    "硬性规则：\n"
    "1. 只输出一个 JSON 对象，键只有「分类」「英文风格」两个，不要解释寒暄。\n"
    "2.「分类」必须从下面的风格大类里选一个最贴切的中文类名。\n"
    "3.「英文风格」必须是英文风格词串（逗号分隔），只保留画风媒介、光影、"
    "色彩调色、镜头景别、构图、质感材质、氛围情绪、画质这八类风格词。\n"
    "4. 【绝对禁止】输出任何具体人物、角色、长相、服装、动作、场景、地点、"
    "建筑、物件、剧情描写——只写风格，不写主体。描述里出现主体词也要忽略掉。\n"
    "5. 风格词要具体可复现（如 golden hour lighting / teal and orange color "
    "grading / 85mm lens look / shallow depth of field），不要用 beautiful / "
    "nice / good 这类空泛形容词。\n"
    "6. 宁可少而准，不要堆砌互相冲突的风格词；同一维度只给一个主词。\n\n"
)


def build_style_prompt(text: str, catalog: str = "") -> str:
    """构造「纯英文风格 + 分类」提取指令。

    catalog：mj_style_lib.catalog_text() 给出的分类→英文示例词速查，
    提供后豆包能把描述里的风格映射到工具库里的标准英文词。
    """
    head = _STYLE_HEAD
    head += "风格大类目录：画风媒介 / 摄影电影 / 光影 / 色彩调色 / 镜头景别 / " \
            "构图 / 质感材质 / 氛围情绪 / 画质细节 / 东方国风 / 渲染技术 / 胶片相机\n\n"
    if str(catalog or "").strip():
        head += "英文风格词速查（优先从这些词里选）：\n%s\n\n" % catalog.strip()
    head += "用户描述：\n\"\"\"\n%s\n\"\"\"\n\n" % str(text or "").strip()
    head += ("现在输出 JSON（只输出 JSON 本身，不要 markdown 代码块标记以外的任何内容）：")
    return head


def parse_style_reply(reply: str) -> dict:
    """解析豆包回复 → {"分类": 中文类名, "英文风格": 英文词串}。"""
    got = parse_reply(reply, STYLE_SPECS)
    # 分类容错：把英文/别名归到标准中文大类
    cat = (got.get("分类") or "").strip()
    if cat:
        got["分类"] = norm_style_category(cat)
    return got


_STYLE_CAT_ALIAS = {
    "medium": "画风媒介", "art style": "画风媒介", "art": "画风媒介",
    "photography": "摄影电影", "cinematic": "摄影电影", "film": "摄影电影",
    "lighting": "光影", "light": "光影",
    "color": "色彩调色", "color grading": "色彩调色", "colour": "色彩调色",
    "camera": "镜头景别", "framing": "镜头景别", "composition": "构图",
    "texture": "质感材质", "material": "质感材质",
    "mood": "氛围情绪", "atmosphere": "氛围情绪", "emotion": "氛围情绪",
    "quality": "画质细节", "detail": "画质细节",
    "oriental": "东方国风", "chinese": "东方国风", "guofeng": "东方国风",
    "render": "渲染技术", "3d": "渲染技术",
    "film stock": "胶片相机", "camera gear": "胶片相机",
}
_STYLE_CATS = ["画风媒介", "摄影电影", "光影", "色彩调色", "镜头景别", "构图",
               "质感材质", "氛围情绪", "画质细节", "东方国风", "渲染技术", "胶片相机"]


def norm_style_category(cat: str) -> str:
    """分类值归一到标准中文大类；未知则原样保留。"""
    s = str(cat or "").strip()
    if s in _STYLE_CATS:
        return s
    low = s.lower().strip()
    if low in _STYLE_CAT_ALIAS:
        return _STYLE_CAT_ALIAS[low]
    for key, val in _STYLE_CAT_ALIAS.items():
        if key in low:
            return val
    return s


# ---------------- 回复解析 ----------------

_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*([\s\S]*?)```")


def _strip_fence(s: str) -> str:
    """去掉 markdown 代码块围栏；多处围栏取最长的一段。"""
    blocks = _FENCE_RE.findall(s or "")
    if blocks:
        return max(blocks, key=len).strip()
    return (s or "").strip()


def _json_objects(text: str):
    """扫描文本里的所有完整 {...} 对象（括号配对，跳过字符串内的括号）。

    网页抓取场景 body 里会混历史消息和 UI 文字，/assets 需要逐个抠候选。
    """
    s = text or ""
    out, i, n = [], 0, len(s)
    while i < n:
        if s[i] != "{":
            i += 1
            continue
        depth, j, in_str, esc = 0, i, False, False
        while j < n:
            c = s[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            else:
                if c == '"':
                    in_str = True
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        out.append(s[i:j + 1])
                        i = j + 1
                        break
            j += 1
        else:
            i += 1
    return out


def _valid_key_map(field_specs):
    valid, alias = {}, {}
    for key, label, _d in (field_specs or []):
        valid[key] = key
        alias[key] = key
        if label:
            alias[str(label).strip()] = key
            clean = re.sub(r"[（(].*?[）)]", "", str(label)).strip()
            if clean:
                alias[clean] = key
    return valid, alias


def _dict_to_fields(data: dict, valid: dict, alias: dict) -> dict:
    out = {}
    for k, v in data.items():
        key = str(k).strip()
        if valid:
            key = valid.get(key) or alias.get(key)
            if not key:
                continue
        if isinstance(v, (list, tuple)):
            v = "、".join(str(x).strip() for x in v if str(x).strip())
        elif isinstance(v, dict):
            v = "、".join("%s%s" % (kk, vv) for kk, vv in v.items())
        val = str(v or "").strip()
        val = re.sub(r"^\s*[-*•]\s*", "", val)
        if val:
            out[key] = val
    return out


def is_empty_skeleton(reply: str, min_keys: int = 3) -> bool:
    """回复里是否有「字段齐全但值全空」的 JSON 骨架。

    这是页面未登录（Cookie 失效）或描述内容未随指令送达的典型症状：
    模型只会照抄字段清单输出空壳，填不出任何实际内容。
    """
    for raw in _json_objects(_strip_fence(reply) or (reply or "")):
        try:
            data = json.loads(raw)
        except Exception:
            continue
        if not isinstance(data, dict) or len(data) < min_keys:
            continue
        vals = [str(v).strip() for v in data.values()]
        if vals and not any(vals):
            return True
    return False


def parse_reply(reply: str, field_specs=None) -> dict:
    """从模型回复里解析出 {字段名: 值}。容错围栏/寒暄/中文键名/整页文本。

    返回 dict 只保留 field_specs 中出现的合法 key（若提供），值统一 str、去空白。
    """
    body = _strip_fence(reply)
    valid, alias = _valid_key_map(field_specs)

    candidates = []
    # 1) 去掉围栏后整段
    candidates.append(body)
    # 2) 所有完整 {...} 对象（含整页文本里的历史消息）
    candidates.extend(reversed(_json_objects(body)))
    # 3) 若外层还有围栏没剥净，再对围栏内容来一遍
    for block in _FENCE_RE.findall(reply or ""):
        candidates.append(block.strip())
        candidates.extend(reversed(_json_objects(block)))

    best, best_score = {}, (-1, -1)
    for raw in candidates:
        try:
            data = json.loads(raw)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        fields = _dict_to_fields(data, valid, alias)
        # 打分：命中合法字段数优先，其次字段总数（避免空 {} 或小对象胜出）
        score = (len(fields), len(data))
        if score[0] > 0 and score >= best_score:
            best, best_score = fields, score
        elif not valid and score >= best_score:
            best, best_score = fields, score
    return best


# 默认占位值/通用套话——命中这些说明模型在偷懒，质量判低
_PLACEHOLDER_RE = re.compile(
    r"^(无|暂无|未知|不确定|待定|略|N/?A|无描述|未提及|空|none|null|-)$", re.I)


def check_fields(fields: dict, field_specs) -> dict:
    """质量判定：返回统计信息，供 UI 展示「AI 补了几项 / 几项存疑」。"""
    total = len(field_specs) if field_specs else 0
    filled = 0
    suspicious = []
    for key, _label, _d in (field_specs or []):
        v = (fields.get(key) or "").strip()
        if not v:
            continue
        filled += 1
        if _PLACEHOLDER_RE.match(v) or len(v) < 2:
            suspicious.append(key)
    return {"total": total, "filled": filled, "suspicious": suspicious}


# ---------------- 自检（纯逻辑，不联网） ----------------

def _selftest():
    specs = [
        ("资产名", "资产名（图片命名）", "示例剑"),
        ("资产类型", "资产类型", "长剑神兵"),
        ("材质列表", "材质列表", "鎏金"),
        ("配色方案", "配色方案", "星蓝60%"),
    ]
    # 1) 提示词包含全部字段键
    p = build_prompt("一把冰霜长剑，寒光凛凛，镶嵌冰晶", specs, "道具设定板",
                     example="成品示例：玄铁剑身泛幽蓝寒光，冰晶宝石镶嵌……")
    assert all(("%s ——" % k) in p for k, _l, _d in specs), p
    assert "冰霜长剑" in p and "成品示例" in p
    # 提示词自身不能被当成 JSON 抓回
    assert parse_reply(p, specs) == {}, parse_reply(p, specs)

    # 1b) 空骨架识别：字段齐全但值全空 → 未登录/描述未送达的典型症状
    skel = '{"角色名":""," 性别 ":"","具体 cm":""," 身份标签 ":"","身形描述":""}'
    assert is_empty_skeleton(skel), skel
    assert not is_empty_skeleton(r1 if False else
                                 '{"资产名":"霜寒剑","资产类型":"长剑","材质列表":"玄铁"}')

    # 2) 纯 JSON
    r1 = '{"资产名":"霜寒剑","资产类型":"长剑神兵","材质列表":"玄铁、冰晶"}'
    f1 = parse_reply(r1, specs)
    assert f1 == {"资产名": "霜寒剑", "资产类型": "长剑神兵", "材质列表": "玄铁、冰晶"}, f1

    # 3) ```json 围栏 + 寒暄 + 末尾说明
    r2 = ('好的，提取结果如下：\n```json\n{"资产名": "幽蛊剑", "资产类型": "毒系神兵", '
          '"配色方案": ["幽绿60%", "墨黑30%", "银灰10%"]}\n```\n以上仅供参考。')
    f2 = parse_reply(r2, specs)
    assert f2["资产名"] == "幽蛊剑" and "幽绿" in f2["配色方案"], f2
    assert f2.get("材质列表") is None

    # 4) 中文 label 当键、占位值
    r3 = '{"资产名（图片命名）":"九曜天渊剑","资产类型":"长剑神兵","材质列表":"暂无","乱字段":"x"}'
    f3 = parse_reply(r3, specs)
    assert f3.get("资产名") == "九曜天渊剑", f3
    assert "乱字段" not in f3
    q3 = check_fields(f3, specs)
    assert "材质列表" in q3["suspicious"], q3

    # 5) 无 field_specs 时保留原键
    f4 = parse_reply('{"任意键": "值"}', None)
    assert f4 == {"任意键": "值"}, f4

    # 6) 垃圾回复
    assert parse_reply("抱歉我无法完成", specs) == {}

    # 7) 纯英文风格提取：提示词含风格词速查+绝对禁止主体规则
    sp = build_style_prompt("一位古装女子在庭院弹琴，暖色逆光，浅景深",
                            catalog="光影: golden hour lighting | rim lighting")
    assert "英文风格" in sp and "分类" in sp and "golden hour lighting" in sp
    assert "绝对禁止" in sp and "85mm" in sp
    # 解析：围栏 + 英文风格 + 分类（英文别名归一到中文大类）
    sr = parse_style_reply('```json\n{"分类":"Lighting","英文风格":"golden hour lighting, '
                           'rim lighting, shallow depth of field, 85mm lens look"}\n```')
    assert sr["分类"] == "光影" and "golden hour" in sr["英文风格"], sr
    sr2 = parse_style_reply('{"分类":"东方国风","英文风格":"Chinese ink wash painting, '
                            'xuan paper texture, negative space"}')
    assert sr2["分类"] == "东方国风" and "ink wash" in sr2["英文风格"], sr2
    # 分类容错
    assert norm_style_category("cinematic") == "摄影电影"
    assert norm_style_category("色彩调色") == "色彩调色"
    assert norm_style_category("xxx") == "xxx"

    return True


if __name__ == "__main__":
    _selftest()
    print("AI_EXTRACT_SELFTEST_OK")
