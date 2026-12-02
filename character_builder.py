# -*- coding: utf-8 -*-
"""角色资产提示词组装器（整合自 character-asset-prompts skill）。

依据 skill-docs/character-asset-prompts 的方法论，把角色表单字段组装为
结构化角色设定图提示词（默认 16:9 四视图：左侧三视图 + 右侧特写）：
  正向 = 布局段 + 身份服装段 + 画风照明段（examples.md 的三段结构）
  负面 = 内置设定图风险负面词（豆包直连不支持独立负面词，关键限制已并入正向）
  锁定卡 = 8-12 个视觉短语（output.md）
  字符预算：正向+负面 ≤ 4000（skill 全局约束 5）
"""
import json
from pathlib import Path

from layout_templates import LAYOUTS, FACE_BLANK_RULE

HERE = Path(__file__).resolve().parent
CHARACTERS_FILE = HERE / "characters.json"

GENDERS = ["女", "男", "其他", "不适用"]
STYLES = ["写实", "电影感3D", "手工定格", "2D动画", "自定义"]
INTENSITIES = ["克制", "鲜明", "高定实验"]

STYLE_TEXT = {
    "写实": "写实摄影感，真实肤质与面料纹理，光照反应自然，避免蜡像脸与塑料高光",
    "电影感3D": "电影感3D渲染，可信金属反光和布料垂坠，皮肤与毛发细节协调，避免塑料质感",
    "手工定格": "手工定格动画质感，黏土、布料与木料的手作体积，可见针脚、接缝与漆面",
    "2D动画": "2D动画风格，干净线稿与赛璐璐分层阴影，色块清晰，轮廓连贯",
}

INTENSITY_TEXT = {
    "克制": "设计克制，服装与配色朴素干净，避免过度装饰",
    "鲜明": "廓形清晰，色彩关系明确，含一到两个记忆点设计",
    "高定实验": "强化比例、解构与材质对比，局部点色，仍符合身份与时代",
}

# 内置负面词（供支持独立负面输入的平台使用；豆包直连仅用正向）
NEGATIVE_BASE = [
    "额外人物", "无关人物", "视图间身份变化", "视图间服装不一致",
    "视图重叠遮挡", "裁切头脚", "肢体错误", "手部畸形",
    "文字", "标签", "水印", "分割线", "装饰边框",
]

LAYOUT_TEMPLATE = (
    "一张横向角色设定图，同一位{who}的四种视图。左侧依次排列正面、角色自身左侧90度侧面、"
    "背面三个全身图，放松A姿势，同一尺度，脚底同一水平线，头顶与鞋底完整入画；"
    "右侧为放大的胸部以上3/4角度特写。各视图保持清晰间距，不互相遮挡。"
    + FACE_BLANK_RULE
)

CONSISTENCY_SENTENCE = ("除三视图面部留白外，所有视图保持同一脸部结构、年龄感、发型、"
                        "服装与配饰位置；右侧胸部以上特写必须正常显示完整清晰五官；"
                        "背面不回头，侧面不是3/4角度。")

LIGHT_SENTENCE = ("浅灰背景，均匀柔光，稳定白平衡，弱透视。"
                  "无文字、无标签、无水印，不出现无关人物，不裁切头脚。")


def _clean(s):
    return str(s or "").strip().rstrip("。，,；;")


def build_character_prompt(f: dict, follow_style=None, layout_key=None):
    """组装正向提示词、负面词与角色锁定卡。

    f 字段：name/gender/age/occupation/physique/hair/face/expression/
            outfit/color/accessories/background/style/style_custom/
            intensity/extra
    follow_style：传入左区风格库名称时，内置画风照明段整体替换为遵循该风格
                  定义；角色设定图背景固定为统一浅灰色纯色棚拍展板底色
                  （不带入风格场景背景），表单「背景环境」填写时优先。
    layout_key：展板版式。standard/None=内置四视图布局（左三视图+右特写）；
      选择其他版式时段1布局整体替换为版式库定义（含背景规范与适配规则），
      段3的背景句同步让位给版式，不再写死浅灰棚拍。
    返回 {"positive", "negative", "lockcard", "char_count", "over_limit"}
    """
    name = _clean(f.get("name"))
    gender = _clean(f.get("gender"))
    age = _clean(f.get("age"))
    occupation = _clean(f.get("occupation"))

    # 身份描述：年龄段 + 性别 + 职业 + 名称（如 "38岁女性骑士林岚"）
    gtxt = (gender + "性") if gender in ("男", "女") else gender
    who = "".join([age, gtxt, occupation, name]).strip()
    if not who:
        who = "角色"

    # ---- 段1：布局 ----
    lt = LAYOUTS.get(layout_key) if (layout_key and layout_key != "standard") else None
    if lt is not None:
        p1 = lt["text"]({"name": name,
                         "background": _clean(f.get("background"))})
    else:
        p1 = LAYOUT_TEMPLATE.format(who=who)

    # ---- 段2：身份 + 服装 ----
    looks = [_clean(x) for x in (f.get("hair"), f.get("face"), f.get("expression")) if _clean(x)]
    outfit = _clean(f.get("outfit"))
    color = _clean(f.get("color"))
    accessories = _clean(f.get("accessories"))
    physique = _clean(f.get("physique"))

    s2 = []
    if looks:
        s2.append("，".join(looks) + "。")
    if physique:
        s2.append(physique + "。")
    if outfit:
        s2.append("穿" + outfit + ("，主色调为" + color if color else "") + "。")
    elif color:
        s2.append("服装主色调为" + color + "。")
    if accessories:
        s2.append(accessories + "。")
    s2.append(CONSISTENCY_SENTENCE)
    p2 = "".join(s2)

    # ---- 段3：画风 + 照明 ----
    style = _clean(f.get("style")) or "电影感3D"
    stext = _clean(f.get("style_custom")) if style == "自定义" else STYLE_TEXT.get(style, "")
    if not stext:
        stext = STYLE_TEXT["电影感3D"]
    intensity = _clean(f.get("intensity")) or "鲜明"
    itext = INTENSITY_TEXT.get(intensity, "")
    extra = _clean(f.get("extra"))
    bg = _clean(f.get("background"))
    if follow_style:
        if lt is not None:
            p3 = ("整体画风、材质质感、光线与色彩体系完全遵循本提示词最前方"
                  "「风格定义」块，所有视图质感一致，设定图信息完整清晰，"
                  "角色主体突出；背景环境与版式分区按版式规范呈现")
        else:
            p3 = ("整体画风、材质质感、光线与色彩体系完全遵循本提示词最前方"
                  "「风格定义」块，所有视图质感一致，设定图信息完整清晰，角色主体突出；"
                  "背景为统一浅灰色纯色棚拍展板底色（角色设定图专用底色，"
                  "不带入风格场景背景与环境景物）")
        if bg:
            p3 += "；背景环境：%s" % bg
        p3 += "。无水印，不出现无关人物，不裁切头脚。"
        if extra:
            p3 += extra + "。"
    else:
        if lt is not None:
            light = ("光线与背景按版式规范呈现，均匀柔光，稳定白平衡，弱透视。"
                     "无水印，不出现无关人物，不裁切头脚。")
        else:
            light = LIGHT_SENTENCE
            if bg:
                light = light.replace("浅灰背景", "背景环境：" + bg)
        p3 = stext + "。" + itext + "。" + light
        if extra:
            p3 += extra + "。"

    positive = "\n".join([p1, p2, p3])

    # ---- 负面词 ----
    negative = "、".join(NEGATIVE_BASE)

    # ---- 角色锁定卡（8-12 个视觉短语）----
    card_items = [x for x in (
        name or None,
        " ".join([age, gtxt]).strip() or None,
        occupation or None,
        physique or None,
        _clean(f.get("hair")) or None,
        _clean(f.get("face")) or None,
        outfit or None,
        ("主色：" + color) if color else None,
        accessories or None,
        style or None,
    ) if x]
    lockcard = "、".join(card_items)

    char_count = len(positive) + len(negative)
    return {"positive": positive, "negative": negative, "lockcard": lockcard,
            "char_count": char_count, "over_limit": char_count > 4000}


# ---------------- 角色档案（局部修改复用） ----------------

def load_characters():
    try:
        data = json.loads(CHARACTERS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [c for c in data if isinstance(c, dict) and str(c.get("name") or "").strip()]
    except Exception:
        pass
    return []


def save_characters(items):
    CHARACTERS_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


EMPTY_FORM = {k: "" for k in (
    "name", "gender", "age", "occupation", "physique", "hair", "face",
    "expression", "outfit", "color", "accessories", "background",
    "style", "style_custom", "intensity", "extra")}
