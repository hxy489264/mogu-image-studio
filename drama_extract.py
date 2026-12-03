# -*- coding: utf-8 -*-
"""剧集模板描述智能识别器：判断模板类别并填充对应表单字段。

用法：
    import drama_extract as de
    res = de.extract("火尖枪，赤黑细长枪身覆盖盘龙纹，三棱枪锋锐利修长")
    res["kind"]     # "prop"（自动判为道具设定）
    res["fields"]   # {"道具名": "火尖枪", "道具类型": "长枪法宝", ...}
    res["matched"]  # [(字段key, 值), ...] 按 drama_builder 表单顺序

类别判定：显式类型词（内景/道具/神兽/群像…）> 特征词计分 > 人物兜底。
字段填充：「标签：值」行解析 → 名称提取（复用 smart_extract）→ 特征词典
  → 剩余片段归主描述字段。识别不到的字段由 GUI 保留模板默认值。

直接运行本文件可查看内置样例的识别效果：
    python drama_extract.py
"""
import re

import drama_builder as db
import smart_extract as se

# ---------------- 词典 ----------------

COLOR_EXTRA = ["赤黑", "熔金", "暗金", "古铜", "苍黑", "冰蓝", "玄青", "鸦青",
               "黛蓝", "黛绿", "胭脂", "绛红", "朱红", "丹红", "紫金", "金红"]
ALL_COLORS = se.COLORS_2 + COLOR_EXTRA + se.COLORS_1

LIGHT_WORDS = ["体积光", "天光", "逆光", "背光", "侧光", "顶光", "烛光", "灯火",
               "月光", "晨光", "阳光", "余晖", "霞光", "星光", "冷光", "暖光",
               "光束", "光影", "光线", "余光", "寒光", "辉光", "圣光", "透光",
               "光源", "光晕", "主光", "轮廓光", "点光"]

MAT_WORDS = ["青铜", "黄铜", "紫铜", "白玉", "和田玉", "玉石", "翡翠", "玛瑙",
             "琉璃", "陶瓷", "陶土", "生铁", "精钢", "玄铁", "寒铁", "乌金",
             "鎏金", "金丝", "银丝", "铜饰", "铜铃", "绸缎", "丝绸", "锦缎",
             "纱布", "皮革", "兽皮", "鳞片", "甲壳", "角质", "漆器", "木纹",
             "石材", "岩石", "冰晶", "水晶", "珍珠", "丝织", "刺绣", "锻铁",
             "山岩", "霜层", "湿鳞", "胶质", "暗鳞", "甲板", "云母", "大理石",
             "原木", "竹编", "纸窗", "灰尘", "金刚石",
             "仙绸", "云锦", "织锦", "纱", "绢", "缂丝", "贝母", "珊瑚",
             "琥珀", "黑曜石", "曜石", "晶石", "玉髓", "象牙", "玳瑁"]

FX_WORDS = ["内发光", "发光", "流光", "符文亮起", "符文", "熔岩裂纹", "寒冰裂纹",
            "雷电", "电弧", "火焰", "烈焰", "雾气", "云雾", "烟", "光晕", "粒子",
            "冰霜", "霜雪", "霜", "灼热", "能量纹路", "寒气", "灵气", "煞气",
            "瘴气", "毒雾", "黑气", "金光", "幽光", "辉光", "闪烁", "旋转"]

PATTERN_WORDS = ["盘龙纹", "龙纹", "凤纹", "云纹", "雷纹", "饕餮纹", "兽面纹",
                 "回纹", "云雷纹", "缠枝纹", "莲瓣纹", "古字", "符文", "篆文",
                 "铭文", "花纹", "纹样", "图腾",
                 "雕纹", "浮雕", "錾刻", "羽纹", "鳞纹", "星轨纹", "祥云纹",
                 "夔龙纹", "宝相花", "卷草纹", "璎珞纹",
                 "道纹", "八卦纹", "符篆", "云篆"]

STRUCT_WORDS = ["枪锋", "剑刃", "刀刃", "斧刃", "枪头", "剑尖", "锋芒", "刃口",
                "枪杆", "剑柄", "刀柄", "握柄", "枪缨", "剑格", "护手", "镜面",
                "钟体", "鼎足", "盖钮", "枪身", "剑身", "刀身"]

OBJ_WORDS = ["桌案", "书案", "供桌", "雕窗", "窗格", "窗", "大门", "门", "梁柱",
             "柱", "房梁", "横梁", "帘", "地毯", "毯", "灯", "烛台", "香炉",
             "屏风", "书架", "书卷", "古籍", "蒲团", "石像", "雕像", "塑像",
             "壁画", "铜铃", "铃", "鼎", "炉", "桌椅", "椅", "榻", "柜", "架",
             "台阶", "石阶", "栏杆", "匾额", "灯笼", "瓷瓶", "花瓶", "盆栽",
             "古琴", "琴", "棋盘", "床", "帐", "水井", "井", "石碑", "碑",
             "铜像", "兵器架", "沙盘", "舆图", "丹炉", "药柜", "算盘", "铜镜",
             "蒲扇", "茶具", "茶", "酒", "碗", "盘", "筷", "石狮子", "铜鹤"]

DYN_WORDS = ["叶影", "云雾", "雾浪", "雾", "烟", "风", "水波", "波纹", "尘埃",
             "雨", "雪", "流水", "滴", "涟漪", "气流", "尘", "落叶", "飘动"]

AMBIENT_WORDS = ["寒气", "雾气", "火焰", "风沙", "沙尘", "尘暴", "灵气", "煞气",
                 "瘴气", "毒雾", "黑气", "低温", "热浪", "湿气", "水汽", "云层"]

SIZE_WORDS = ["山岳", "巨躯", "庞然", "巍峨", "高耸", "山峰般", "遮天蔽日",
              "庞大", "巨大", "宏伟", "压顶", "如山", "体量", "巨大化"]

HEAD_WORDS = ["龙首", "兽首", "头颅", "角冠", "眼眸", "双目", "面部", "獠牙",
              "利齿", "尖喙", "头冠", "额角", "巨口"]

SPECIES_WORDS = ["海妖", "妖兽", "妖怪", "小妖", "魔物", "魔族", "鬼卒", "鬼兵",
                 "妖兵", "虾兵", "蟹将", "水鬼", "河童", "骷髅", "僵尸", "傀儡",
                 "兽人", "妖狼", "蝠妖", "狐妖", "蛇妖", "树妖", "石妖", "山精",
                 "水怪", "龙族", "羽人", "鲛人", "夜叉", "罗刹", "修罗", "鬼",
                 "妖", "魔", "兽", "兵", "卒"]

MIXED_SPECIES = ["章鱼", "海蛇", "巨鲸", "鲸", "鲨", "水母", "海鳄", "鳄",
                 "巨龟", "海蜥", "蜥蜴", "夜叉", "蛟", "虾", "蟹", "鳗",
                 "鲛人", "海怪", "触手", "九头蛇", "海马", "海星", "梭鱼",
                 "灯笼鱼", "八爪", "触腕", "章鱼巨妖", "蛇群", "巨鳄"]

# ---------------- 类别判定 ----------------

# 显式类型词：整词命中即判类（可能多类同时命中，再计分裁决）
EXPLICIT_RULES = [
    ("relation", ["群像关系板", "关系板", "关系资产", "多人同框", "群像关系"]),
    ("mixed", ["异种群像", "混合物种", "多物种", "各物种", "混合群像"]),
    ("herd", ["同种群像", "单一物种", "杂兵群", "小妖群", "兵群", "杂兵",
              "群体设定", "群像设定"]),
    ("beast", ["神兽", "巨兽", "瑞兽", "上古凶兽", "妖兽设定"]),
    ("prop", ["道具", "法宝", "兵器", "法器", "武器", "神兵"]),
    ("scenesheet", ["多机位", "场景设定板", "场景设计参考图", "九宫格视角",
                    "1主图", "八视角", "场景设计板", "场景设计说明板",
                    "场景说明板", "场景设计", "场景资产", "CG场景", "场景概念图"]),
    ("interior", ["内景", "室内", "殿内", "屋内", "房内", "内堂"]),
    ("exterior", ["外景", "室外", "自然环境", "环境设定", "外景环境"]),
    ("character", ["人物", "角色"]),
]

KIND_FEATURES = {
    "character": (se.FEMALE_WORDS + se.MALE_WORDS + se.OCCUPATION_WORDS
                  + se.HAIR_WORDS + se.OUTFIT_WORDS + se.BODY_WORDS
                  + se.EXPRESS_ADJ + ["老者", "老人", "道人", "童子", "小孩",
                                      "孩子", "小童", "丫头", "书童"]),
    "prop": ["剑", "刀", "枪", "戟", "斧", "锤", "鞭", "锏", "弓", "弩", "盾",
             "幡", "镜", "铃", "鼎", "炉", "扇", "印", "杵", "珠", "葫芦",
             "匕首", "法杖", "权杖", "令牌", "玉玺", "宝塔", "法钟", "利刃",
             "兵刃", "锋", "刃", "枪身", "剑身", "枪缨"],
    "beast": ["龙", "凤", "凰", "麒麟", "貔貅", "白泽", "饕餮", "穷奇", "梼杌",
              "应龙", "蛟", "鲲", "鹏", "玄武", "朱雀", "白虎", "青龙", "九尾",
              "狐", "蛇", "狮", "虎", "狼", "牛", "龟", "鹿", "鹤", "猿",
              "鳞片", "甲壳", "兽瞳", "巨躯", "獠牙", "利爪", "利齿", "尖喙",
              "鳞甲", "角冠"],
    "interior": ["殿", "堂", "楼阁", "阁", "厅", "室", "房", "庙", "祠", "观",
                 "洞府", "坊", "铺", "客栈", "寝宫", "大殿", "禅房", "藏经阁",
                 "丹房", "书房", "密室", "地宫", "桌案", "雕窗", "梁柱", "烛台",
                 "屏风", "香炉", "蒲团", "书架", "石像", "壁画", "匾额", "台阶"],
    "exterior": ["云海", "瀑布", "沙漠", "荒原", "荒漠", "雪原", "草原", "冰原",
                 "峡谷", "悬崖", "山峦", "秘境", "旷野", "岛屿", "海岛", "星空",
                 "天穹", "湖泊", "河流", "森林", "大海", "高空", "天地", "山河",
                 "大地", "荒野", "沼泽", "火山", "洞窟", "海面", "航道",
                 "山", "海", "林", "湖", "河", "江", "谷", "崖", "岛"],
    "herd": ["一群", "成群", "群体", "群像", "大军", "军团", "军队", "杂兵",
             "族人", "一族", "蜂拥", "成群结队", "兵群", "众妖", "众鬼"],
    "mixed": MIXED_SPECIES + ["物种", "多种", "混合", "妖兽群"],
    "relation": ["站位", "身高差", "接触点", "前后层次", "同框", "对视",
                 "搭肩", "合影", "递物"],
    "scenesheet": ["场景名", "多机位", "主视角", "全景", "俯瞰", "中轴",
                   "云海", "瀑布", "殿", "台基", "飞檐", "色卡", "色彩体系",
                   "光影氛围", "空间结构", "场景关键词", "建筑群"],
}

# 同分时的优先顺序
KIND_PRIORITY = ["relation", "scenesheet", "character", "prop", "beast",
                 "mixed", "herd", "interior", "exterior"]


def detect_kind(t: str) -> str:
    """判定描述属于哪套模板。"""
    hits = []
    for key, words in EXPLICIT_RULES:
        if any(w in t for w in words):
            hits.append(key)
    char_score = sum(1 for w in set(KIND_FEATURES["character"]) if w in t)

    # 场景板「整板标题」类强词优先：这类词只会出现在多机位场景设定板里，
    # 不会被内景的「殿/堂/厅」等普通空间词带偏。
    SS_STRONG = ("场景多机位", "多机位场景", "多机位设计", "场景设计说明板",
                 "场景设计参考图", "场景设定板", "九宫格视角", "1主图",
                 "八视角", "主视角全景", "场景多机位设定板")
    ss_score = sum(1 for w in SS_STRONG if w in t)
    if ss_score >= 2 or any(w in t for w in ("场景多机位设定板", "多机位设计参考图", "场景设计说明板")):
        return "scenesheet"

    if len(hits) == 1 and hits[0] != "character":
        ts = sum(1 for w in set(KIND_FEATURES[hits[0]]) if w in t)
        # 人物特征很强而显式类特征极弱 → 仍判人物（如人物描述里提了一句法宝）
        if char_score >= 3 and ts <= 1:
            return "character"
        return hits[0]

    scores = {}
    for key, words in KIND_FEATURES.items():
        s = sum(1 for w in set(words) if w in t)
        if s:
            scores[key] = s
    if hits:
        cand = {k: v for k, v in scores.items() if k in hits}
        pool = cand if cand else {k: 0 for k in hits}
    else:
        pool = scores
    if pool:
        best = max(pool.values())
        tops = [k for k, v in pool.items() if v == best]
        return min(tops, key=KIND_PRIORITY.index)
    return "character"


# ---------------- 「标签：值」解析 ----------------

LABEL_SYNONYMS = {
    "角色名": "name", "场景名": "name", "道具名": "name", "神兽名": "name",
    "群像名": "name", "名称": "name", "名字": "name", "姓名": "name",
    "类型": "type", "场景类型": "type", "道具类型": "type", "神兽类型": "type",
    "群体类型": "type", "群像类型": "type", "物种": "species",
    "描述": "desc", "核心描述": "desc", "核心空间描述": "desc",
    "核心形态描述": "desc", "核心": "desc", "内容": "desc", "介绍": "desc",
    "光线": "light", "光照": "light", "光效": "light",
    "色系": "color", "配色": "color", "主色": "color", "配色方案": "color",
    "主色调": "color", "点缀色": "accent",
    "材质": "mat", "材质列表": "mat",
    "细节": "detail", "细节元素": "detail", "细节元素列表": "detail",
    "特效": "fx", "特殊效果": "fx", "特殊视觉效果": "fx",
    "锚点": "anchor", "核心物件": "anchor", "空间锚点": "anchor",
    "身高": "height", "体量": "size", "氛围": "ambient", "环境氛围": "ambient",
    "纹饰": "pattern", "纹样": "pattern", "透视": "persp", "空间透视": "persp",
    "题材": "theme", "题材体系": "theme", "世界观": "theme", "背景设定": "theme",
    "时代背景": "theme", "故事背景": "theme",
}


def _parse_labels(text: str):
    """逐行解析「标签：值」；返回 (labels, 剩余文本, 判定用文本)。

    判定用文本 = 去掉「标签：」前缀但保留值（类别判定需要标签里的
    「宫殿大殿」等内容，但不能让「角色名」这种标签词本身参与判定）。

    兼容单行竖线表格：「名称：林七七｜性别：女｜年龄：18岁｜身份：…」。
    首段作为标签值；后续「子标签：值」若可映射则并入 labels（性别/年龄等
    常规字段），其余子段（脸型/眉眼/发型/身材/服装等外貌描述）回收到剩余
    文本中参与特征识别，避免整行被单个标签吞掉导致其余字段全部丢失。
    """
    labels, rest, stripped = {}, [], []

    def _put(key, val):
        if key and val and key not in labels:
            labels[key] = val

    for line in text.split("\n"):
        m = re.match(r"^([一-龥A-Za-z0-9]{1,8})\s*[:：]\s*(.+)$", line.strip())
        if not (m and m.group(1) in LABEL_SYNONYMS):
            rest.append(line)
            stripped.append(line)
            continue
        key = LABEL_SYNONYMS[m.group(1)]
        raw = m.group(2).strip()
        parts = [p.strip() for p in re.split(r"[｜|]", raw) if p.strip()]
        if len(parts) > 1:
            _put(key, parts[0])
            extra = []
            for p in parts[1:]:
                sm = re.match(r"^([一-龥A-Za-z0-9]{1,12})\s*[:：]\s*(.+)$", p)
                if sm:
                    skey = LABEL_SYNONYMS.get(sm.group(1))
                    if skey:
                        _put(skey, sm.group(2).strip())
                        continue
                    # 已知短字段同义词（性别/年龄/身份等）→ 保留原文给识别器
                extra.append(p)
            if extra:
                seg = "，".join(extra)
                rest.append(seg)
                stripped.append(seg)
        else:
            _put(key, raw)
            stripped.append(raw)
    return labels, "\n".join(rest), "\n".join(stripped)


# ---------------- 通用工具 ----------------

def _collect(text: str, words):
    """收集 text 中命中的词（长词优先、span 不重叠），按出现位置排序。"""
    spans = []
    for w in sorted(set(words), key=len, reverse=True):
        j = text.find(w)
        while j >= 0:
            if not any(j < e and j + len(w) > a for a, e, _wd in spans):
                spans.append((j, j + len(w), w))
            j = text.find(w, j + 1)
    spans.sort()
    return [w for _a, _b, w in spans]


def _hanzi_count(s: str) -> int:
    return len(re.findall(r"[一-龥]", s))


def _join(parts, sep="，"):
    seen, out = set(), []
    for p in parts:
        p = p.strip("的了与和及")
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return sep.join(out)


def _height_cm(t: str):
    m = re.search(r"(\d{2,3})\s*(?:cm|厘米)", t)
    if m:
        return m.group(1) + "cm"
    m = re.search(r"身高\s*([零一二两三四五六七八九十百]{1,6})\s*(?:cm|厘米)",
                  t)
    if m:
        n = se._cn2int(m.group(1))
        if n:
            return "%dcm" % n
    return None


def _height_m(t: str):
    m = re.search(r"(\d{1,3}(?:\.\d+)?)\s*m\b", t)
    if m:
        return m.group(1) + "m"
    m = re.search(r"身高\s*(\d{1,3}(?:\.\d+)?)\s*米", t)
    if m:
        return m.group(1) + "m"
    return None


def _extract_name(t: str, labels: dict):
    """名称：标签 → 「名叫X」→ 开头片段剔除法（2~9字）。"""
    if labels.get("name"):
        return labels["name"]
    m = se.NAME_RE.search(t)
    if m:
        cand = m.group(1).rstrip("的")
        if cand and cand not in se.STOP_NAMES and cand not in se.OCCUPATION_WORDS:
            return cand
    segs = [s for s in se.SEG_SPLIT.split(t) if s]
    if not segs:
        return None
    head = segs[0]
    rest = se._strip_hits(head, ["一位", "一名", "一个", "某个", "这位", "那个",
                                 "一把", "一件", "一头", "一只", "一座", "一片"])
    # 标签词（题材/场景/类型/风格/构图等）不是名称，不能当标题抽走
    LABEL_WORDS = {"题材", "场景", "类型", "风格", "构图", "内容", "描述", "说明",
                   "整体", "核心", "主体", "画面", "光影", "色彩", "材质", "细节",
                   "名称", "角色", "道具", "神兽", "群像", "设定", "参考", "前缀"}
    if rest in LABEL_WORDS or rest.rstrip("：:") in LABEL_WORDS:
        return None
    if re.fullmatch(r"[一-龥][一-龥·\-]{1,8}", rest) and "的" not in rest:
        return rest
    return None


# ---------------- 各类提取 ----------------

# 剧集人物补充职业/身份（smart_extract 词表之外）
SUPP_OCCS = ["谋士", "军师", "参将", "都尉", "校尉", "仙尊", "真君", "上仙",
             "天师", "真人", "散仙", "剑修", "丹修", "器修", "魔尊", "妖王",
             "山主", "楼主", "堡主", "庄主", "城主", "首领", "头领", "斥候",
             "锦衣卫", "钦差", "国师", "太师", "太子", "世子", "衙役", "捕头",
             "主持", "方丈", "禅师", "观主", "阁主", "殿主", "堂主", "岛主"]

# 场景/章节标记段（纯叙事前缀，不进任何字段）
SCENE_SEG_RE = re.compile(
    r"^(?:首次)?(?:登场|出场|亮相|登场于)$|"
    r"^第[0-9一二三四五六七八九十百千]+[集章话回幕场]$|^[上下]半场$")

# 随身暗器/隐藏特征（归入「附加特征」字段）
HIDDEN_MARKS = ["暗器", "淬毒", "毒针", "细针", "银针", "暗藏", "藏于", "藏有",
                "袖中", "怀中", "靴中", "袖里", "暗袋", "夹层", "袖箭",
                "匕首", "毒粉", "暗格"]


def _map_character(t: str, labels: dict):
    """人物描述 → 剧集人物模板字段（复用 smart_extract 并映射）。"""
    res = se.extract_character(t)
    f = dict(res["fields"])
    fields = {}
    if labels.get("name"):
        fields["角色名"] = labels["name"]
    elif f.get("name"):
        fields["角色名"] = f["name"]
    if f.get("gender"):
        fields["性别"] = f["gender"]
    h = labels.get("height") or _height_cm(t)
    if h:
        fields["具体cm"] = h
    # 身份/职业：smart_extract 词表 + 剧集补充表（首命中）；性别走独立字段不重复拼
    occ = f.get("occupation")
    if not occ:
        w = _collect(t, se.OCCUPATION_WORDS + SUPP_OCCS)
        occ = w[0] if w else None
    if occ:
        prefix = ""
        if f.get("age"):
            prefix += f["age"]
        # 身份段窗口：含职业词的片段整段作为身份标签（保留「藏经阁」等门派/地点前缀）
        occ_seg = None
        for seg in _segment(t):
            if occ in seg and len(seg) <= 14 and not SCENE_SEG_RE.match(seg):
                occ_seg = seg
                break
        body = occ_seg or occ
        if f.get("realm"):
            body += "·" + f["realm"]
        fields["身份标签"] = prefix + body
    if f.get("physique"):
        fields["身形描述"] = f["physique"]
    face = _join([x for x in (f.get("face"), f.get("hair")) if x])
    if face:
        fields["面容肤色"] = face          # 模板无发型字段，并入面容段保留信息
    if f.get("expression"):
        fields["眼神气质"] = f["expression"]
    outfit = f.get("outfit")
    if outfit:
        # 量词前缀剥离 → 避免「白一身儒衫」式拼接；颜色前缀剥离 → 主色已单独提取
        outfit = re.sub(r"^(一身|一套|一件|一袭)", "", outfit)
        c = se._match_color(outfit)
        if c and outfit.startswith(c):
            outfit = outfit[len(c):].strip("的")
        m = re.match(r"(.+?)缀(.+)", outfit)
        if m:
            fields["服装类型"] = m.group(1)
            fields["纹饰描述"] = m.group(2)
        else:
            fields["服装类型"] = outfit
    if f.get("color") and "主色" not in fields:
        fields["主色"] = f["color"]
    # 补充要求（剔除已消费的职业词后分流：随身暗器 → 附加特征，其余 → 服装结构描述）
    occ_seg_used = occ_seg if occ else None
    hidden, extras = [], []
    for e in re.split(r"[；;]", f.get("extra", "")):
        e = e.strip()
        if not e or SCENE_SEG_RE.match(e):
            continue
        # 已被身份段/境界整段消费的片段不再重复
        if e == occ_seg_used or se.REALM_RE.fullmatch(e):
            continue
        e = se._strip_hits(e, [occ] if occ else [])
        if _hanzi_count(e) < 3:
            continue
        if any(w in e for w in HIDDEN_MARKS):
            hidden.append(e)
        else:
            extras.append(e)
    if hidden:
        fields["附加特征"] = _join(hidden, "；")
    if extras:
        fields["服装结构描述"] = _join(extras, "；")
    return fields


def _segment(t: str):
    segs = [s for s in se.SEG_SPLIT.split(t) if s]
    return segs


def _map_scenesheet(t: str, labels: dict):
    """场景描述/设定板文本 → 场景多机位设定板字段。"""
    fields = {}
    name = _extract_name(t, labels)
    if name:
        fields["场景名"] = name
    if labels.get("type"):
        fields["场景类型"] = labels["type"]
    if labels.get("color"):
        fields["色系"] = labels["color"]
    elif labels.get("desc"):
        colors = _collect(t, ALL_COLORS)
        if colors:
            fields["色系"] = _join(colors[:4])
    if labels.get("light"):
        fields["光影氛围"] = labels["light"]
    if labels.get("mat"):
        fields["细节元素列表"] = labels["mat"]
    if labels.get("detail"):
        fields["细节元素列表"] = labels["detail"]
    if labels.get("anchor"):
        fields["场景主体"] = labels["anchor"]
    if labels.get("desc"):
        fields["核心空间描述"] = labels["desc"]

    segs = [s for s in _segment(t) if s and not SCENE_SEG_RE.match(s)]
    if not fields.get("核心空间描述") and segs:
        # 最长且含场景特征词的片段作为核心空间描述
        scored = [(len(s), s) for s in segs
                  if any(w in s for w in KIND_FEATURES["exterior"] + KIND_FEATURES["interior"])]
        fields["核心空间描述"] = max(scored)[1] if scored else max(segs, key=len)[1]
    if not fields.get("场景主体"):
        for seg in segs:
            for w in ("宫殿", "仙宫", "大殿", "建筑群", "圣殿", "楼阁", "水乡", "古镇"):
                if w in seg:
                    fields["场景主体"] = seg[:24]
                    break
            if fields.get("场景主体"):
                break
    if not fields.get("场景类型"):
        for w in ("云端仙宫", "冰封圣殿", "山谷秘境", "水乡古镇", "山林竹海", "仙山楼阁"):
            if w in t:
                fields["场景类型"] = w
                break
    if not fields.get("场景整体基调"):
        tones = _collect(t, ["神圣", "威严", "祥和", "飘渺", "清冷", "肃杀",
                             "金碧辉煌", "恢弘", "宁静", "圣洁", "仙气"])
        if tones:
            fields["场景整体基调"] = _join(tones[:4])
    if not fields.get("核心元素"):
        els = _collect(t, ["云海", "瀑布", "玉阶", "仙鹤", "祥云", "金光",
                           "飞檐", "斗拱", "石桥", "竹林", "桃花", "红叶",
                           "河流", "倒影", "明月", "冰晶", "云雾"])
        if els:
            fields["核心元素"] = _join(els[:6])
    if not fields.get("光影氛围"):
        lights = _collect(t, ["晨光", "金色侧光", "逆光", "体积光", "散射",
                              "朝霞", "暮色", "冷光", "天光", "霞光"])
        if lights:
            fields["光影氛围"] = _join(lights)
    # 兼容粘贴旧版提示词：剥掉「遵循提示词最前方…题材体系」元指令垃圾前缀，
    # 避免它混进场景描述与命名（统一放末尾，覆盖所有字段填充分支）。
    META_PREFIX = re.compile(r"^遵循提示词最前方.{0,40}?题材体系")
    for k in ("核心空间描述", "场景名", "场景类型"):
        if k in fields:
            fields[k] = META_PREFIX.sub("", fields[k]).strip(" ：:，,。")
            if not fields[k]:
                del fields[k]
    return fields


def _extract_generic(t: str, kind: str, labels: dict):
    """内景/外景/道具/神兽/群像 的通用提取。

    策略：seg 类规则消费整段；words 类规则只收集词不消费段；
    最后未被消费且含 ≥2 汉字的片段并入主描述字段。
    """
    fields = {}
    name = _extract_name(t, labels)
    if name:
        fields[db.TPL[kind]["name_key"]] = name
    if kind in ("herd", "mixed") and name:
        fields.setdefault("群体名称", name)

    if labels.get("color"):
        fields["主色" if kind == "beast" else ("色系" if kind == "exterior"
                                              else "配色方案")] = labels["color"]
    if labels.get("light"):
        fields["光线描述"] = labels["light"]
    if labels.get("type"):
        tk = {"interior": "场景类型", "exterior": "场景类型", "prop": "道具类型",
              "beast": "神兽类型", "herd": "群体类型", "mixed": "群体类型"}[kind]
        fields[tk] = labels["type"]
    if labels.get("mat"):
        fields["材质列表"] = labels["mat"]
    if labels.get("fx"):
        fields["特殊视觉效果" if kind == "prop" else "环境氛围"] = labels["fx"]
    if labels.get("anchor"):
        fields["核心物件" if kind == "interior" else "场景主体"] = labels["anchor"]
    if labels.get("pattern"):
        fields["纹饰特写"] = labels["pattern"]
    if labels.get("detail"):
        fields["细节元素列表"] = labels["detail"]

    segs = _segment(t)
    consumed = set()     # 已被 seg 类规则消费的片段下标

    def _seg_of(words):
        """含词典词的片段（按出现顺序），命中片段整段消费。"""
        out = []
        for i, seg in enumerate(segs):
            if i in consumed:
                continue
            if any(w in seg for w in words):
                out.append(seg)
                consumed.add(i)
        return out

    def _first_seg(words):
        for i, seg in enumerate(segs):
            if i in consumed:
                continue
            for w in sorted(words, key=len, reverse=True):
                if w in seg:
                    consumed.add(i)
                    return seg
        return None

    def _words(words, limit=6):
        free = "，".join(s for i, s in enumerate(segs) if i not in consumed)
        return _collect(free, words)[:limit]

    # ---- 颜色（全文级，置前） ----
    colors = _collect(t, ALL_COLORS)
    if colors:
        if kind == "beast":
            fields.setdefault("主色", colors[0])
            if len(colors) > 1:
                fields.setdefault("点缀色", colors[1])
        elif kind == "exterior":
            fields.setdefault("色系", _join(colors[:3]))
        elif kind == "prop":
            fields.setdefault("配色方案", _join(colors[:3]))
        elif kind in ("herd", "mixed"):
            fields.setdefault("颜色与纹理特征" if kind == "mixed" else "主色",
                              colors[0])

    # ---- 按模板定制抓取 ----
    if kind == "interior":
        if "场景类型" not in fields:
            w = _collect(t, ["藏经阁", "洞府", "客栈", "寝宫", "大殿", "内堂",
                             "禅房", "丹房", "书房", "密室", "地宫", "楼阁",
                             "殿", "堂", "阁", "厅", "室", "庙", "祠", "观",
                             "坊", "铺"])
            if w:
                fields["场景类型"] = w[0]
        if "光线描述" not in fields:
            ss = _seg_of(LIGHT_WORDS)
            if ss:
                fields["光线描述"] = _join(ss)
        if "核心物件" not in fields:
            w = _words(OBJ_WORDS, 1)
            if w:
                fields["核心物件"] = w[0]
        if "细节元素列表" not in fields:
            w = _words(OBJ_WORDS)
            if w:
                fields["细节元素列表"] = _join(w)
        if "自然动态元素" not in fields:
            w = _words(DYN_WORDS, 2)
            if w:
                fields["自然动态元素"] = _join(w)
        if "材质列表" not in fields:
            w = _words(MAT_WORDS)
            if w:
                fields["材质列表"] = _join(w, "、")

    elif kind == "exterior":
        if "场景类型" not in fields:
            w = _collect(t, ["云海", "瀑布", "沙漠", "荒原", "荒漠", "雪原",
                             "草原", "冰原", "峡谷", "悬崖", "秘境", "旷野",
                             "星空", "天宫", "火山", "沼泽", "洞窟", "森林",
                             "湖泊", "河流", "大海", "山峦", "海岛",
                             "山", "海", "林", "湖", "河", "江", "谷", "崖",
                             "岛"])
            if w:
                fields["场景类型"] = w[0]
                fields.setdefault("场景主体", w[0])
        if "核心自然元素" not in fields:
            w = _collect(t, ["云", "雾", "光", "风", "雪", "雨", "雷电",
                             "沙", "水", "火", "冰", "大气", "潮", "浪"])
            if w:
                fields["核心自然元素"] = _join(w[:3], "、")
        if "空间透视" not in fields:
            w = _collect(t, ["高空透视", "深远", "广角", "俯视", "平视"])
            if w:
                fields["空间透视"] = w[0]
        if "光线描述" not in fields:
            ss = _seg_of(LIGHT_WORDS)
            if ss:
                fields["光线描述"] = _join(ss)
        if "材质列表" not in fields:
            w = _words(MAT_WORDS, 3)
            if w:
                fields["材质列表"] = _join(w, "、")

    elif kind == "prop":
        if "道具类型" not in fields:
            w = _collect(t, ["匕首", "长枪", "宝剑", "长剑", "大刀", "战斧",
                             "战锤", "长鞭", "法杖", "权杖", "令牌", "宝塔",
                             "宝镜", "法铃", "宝鼎", "丹炉", "宝扇", "宝印",
                             "金刚杵", "宝珠", "宝葫芦", "法钟", "盘龙枪",
                             "枪", "剑", "刀", "弓", "弩", "戟", "斧", "锤",
                             "鞭", "锏", "盾", "幡", "镜", "铃", "鼎", "炉",
                             "扇", "印", "杵", "珠", "葫芦"])
            if w:
                fields["道具类型"] = w[0] + ("法宝" if len(w[0]) <= 2 and
                                             not w[0].endswith(("剑", "刀", "斧",
                                                               "锤", "鞭", "锏",
                                                               "弓", "弩", "盾"))
                                             else "")
        if "特殊视觉效果" not in fields:
            ss = _seg_of(FX_WORDS)
            if ss:
                fields["特殊视觉效果"] = _join(ss)
        if "核心结构特写" not in fields:
            w = _words(STRUCT_WORDS, 1)
            if w:
                fields["核心结构特写"] = w[0]
        if "纹饰特写" not in fields:
            w = _words(PATTERN_WORDS, 1)
            if w:
                fields["纹饰特写"] = w[0]
        if "材质列表" not in fields:
            w = _words(MAT_WORDS)
            if w:
                fields["材质列表"] = _join(w, "、")

    elif kind == "beast":
        if "神兽类型" not in fields:
            w = _collect(t, ["龙龟", "麒麟", "貔貅", "白泽", "饕餮", "穷奇",
                             "梼杌", "应龙", "九尾狐", "玄武", "朱雀", "白虎",
                             "青龙", "凤凰", "蛟龙", "鲲鹏", "龙", "凤", "凰",
                             "蛟", "鲲", "鹏", "狐", "蛇", "狮", "虎", "狼",
                             "牛", "龟", "鹿", "鹤", "猿"])
            if w:
                fields["神兽类型"] = w[0]
        if "环境氛围" not in fields:
            w = _collect(t, AMBIENT_WORDS)
            if w:
                fields["环境氛围"] = _join(w[:2])
        if "体量感描述" not in fields:
            w = _words(SIZE_WORDS, 2)
            if w:
                fields["体量感描述"] = _join(w)
        if "近景特写" not in fields:
            w = _words(HEAD_WORDS, 2)
            if w:
                fields["近景特写"] = _join(w)
        if "材质列表" not in fields:
            w = _words(MAT_WORDS)
            if w:
                fields["材质列表"] = _join(w, "、")
        if "核心特征" not in fields:
            w = _words(FX_WORDS, 1)
            if w:
                fields["核心特征"] = w[0]
        if "具体m" not in fields:
            h = _height_m(t)
            if h:
                fields["具体m"] = h

    elif kind in ("herd", "mixed"):
        if "群体类型" not in fields:
            w = _collect(t, SPECIES_WORDS)
            if w:
                fields["群体类型"] = w[0]
                fields.setdefault("群像类型",
                                  w[0] + ("杂兵群" if kind == "herd" else "群像"))
        if kind == "mixed" and "物种列表" not in fields:
            w = _collect(t, MIXED_SPECIES, )
            if w:
                fields["物种列表"] = _join(w, "、")
        if "材质列表" not in fields:
            w = _words(MAT_WORDS, 3)
            if w:
                fields["材质列表"] = _join(w, "、")
        if "光线描述" not in fields:
            ss = _seg_of(LIGHT_WORDS)
            if ss:
                fields["光线描述"] = _join(ss)
        if "具体m" not in fields:
            h = _height_m(t)
            if h:
                fields["具体m"] = h

    # ---- 剩余片段 → 主描述字段 ----
    main_key = {"interior": "场景核心空间描述", "exterior": "场景核心空间描述",
                "prop": "核心形态描述", "beast": "神兽核心描述",
                "herd": "统一物种骨架描述", "mixed": "各物种特征描述"}[kind]
    if labels.get("desc"):
        fields[main_key] = labels["desc"]
    else:
        rest = [s for i, s in enumerate(segs) if i not in consumed
                and _hanzi_count(se._strip_hits(s, [name or ""])) >= 2
                and s != name]
        if rest:
            fields.setdefault(main_key, _join(rest, "；"))
    return fields


# ---------------- 主入口 ----------------

def _map_relation(t: str, labels: dict):
    """群像关系板描述 → 关系板表单字段。

    分段规则：开头「群像关系板，XX：」标题提取群像名；含「站位/前后排」
    → 站位描述（取「站位」词后内容）；含「身高差/≈」→ 身高差锁；
    含互动词（对视/搭肩/递物…）→ 视线与接触点；其余长段按序填角色 A-D。
    """
    fields = {}
    if labels.get("name"):
        fields["群像名"] = labels["name"]
    # 开头「群像关系板，XX：」标题 → 群像名（无标签名时），并从文本剥离
    m0 = re.match(r"^(?:群像关系板|关系板|多人同框)[，,]([^：:]{2,12})[:：]", t)
    if m0:
        if "群像名" not in fields:
            fields["群像名"] = m0.group(1)
        t = t[m0.end():]
    slots = []
    for seg in re.split(r"[。；;\n]", t):
        seg = seg.strip()
        if not seg:
            continue
        if "站位" in seg or "前后排" in seg:
            m = re.search(r"(?:站位|前后排)[:：]?", seg)
            fields.setdefault("站位描述", seg[m.end():].strip("，, "))
        elif "身高差" in seg or "≈" in seg:
            m = re.search(r"身高差[:：]?", seg)
            fields.setdefault("身高差锁",
                              (seg[m.end():] if m else seg).strip("，, "))
        elif any(w in seg for w in ("对视", "搭肩", "递物", "牵手", "揽",
                                    "扶", "接触")):
            m = re.search(r"(?:视线|接触点)[:：]?", seg)
            fields.setdefault("视线与接触点",
                              (seg[m.end():] if m else seg).strip("，, "))
        elif _hanzi_count(seg) >= 8 and not SCENE_SEG_RE.match(seg):
            slots.append(seg)
    for i, s in enumerate(slots[:4]):
        fields["角色%s完整描述" % "ABCD"[i]] = s
    return fields


def extract(text: str, kind_override: str = None) -> dict:
    """把一段元素描述解析为剧集模板字段。

    kind_override：指定按哪套模板映射字段（用于 GUI 锁定当前模板时），
      仍返回判定的原始类别到「detected_kind」，但字段与 kind 用指定值。
    返回 {"kind", "kind_label", "fields", "matched", "text_len"}
    """
    t = re.sub(r"[^\S\n]+", "", str(text or "")).strip()
    # 剥离「首次登场：」「第X集：」等叙事前缀（不是字段标签）
    t = re.sub(r"^(?:首次|初次)?(?:登场|出场|亮相)[:：]", "", t)
    t = re.sub(r"^第[0-9一二三四五六七八九十百千]+[集章话回幕场][:：]?", "", t)
    if not t:
        return {"kind": "character", "kind_label": db.TPL["character"]["label"],
                "fields": {}, "matched": [], "text_len": 0}
    if len(t) > 3000:
        t = t[:3000]
    labels, rest, probe = _parse_labels(t)
    detected = detect_kind(probe)
    kind = kind_override if kind_override in db.TPL else detected
    if kind == "character":
        fields = _map_character(rest, labels)
    elif kind == "relation":
        fields = _map_relation(rest, labels)
    elif kind == "scenesheet":
        fields = _map_scenesheet(rest, labels)
    else:
        fields = _extract_generic(rest, kind, labels)
    # 题材体系：显式「题材：」标签优先，否则从整段提示词识别，
    # 避免粘贴新提示词后该栏仍停留在上一次的内容。
    theme = (labels.get("theme") or "").strip() or db.detect_theme(t)
    if theme and any(k == "题材体系" for k, _l, _v in db.TPL[kind]["fields"]):
        fields["题材体系"] = theme
    order = [k for k, _l, _v in db.TPL[kind]["fields"]]
    matched = [(k, fields[k]) for k in order if k in fields and fields[k]]
    return {"kind": kind, "kind_label": db.TPL[kind]["label"],
            "fields": fields, "matched": matched, "text_len": len(t),
            "detected_kind": detected}


# ---------------- 内置样例自测 ----------------

_SAMPLES = [
    ("character", "白爷，昆仑谋士，182cm，清瘦修长，冷白面容轮廓锋利，"
                  "深静锐利眼神，墨色交领广袖长袍缀暗金古字"),
    ("interior", "照山楼内堂，中等尺度东方楼阁空间，桌案与雕窗相对形成明确"
                 "纵深轴线，冷云光穿过雕窗形成干净体积光，檐外叶影摇曳，"
                 "暗木与铜饰构成主体"),
    ("exterior", "西行云海，一条位于极高空的宏大航道，层叠云墙从近景向西方"
                 "天际延伸，赤金天光穿透厚重云层，雾浪翻涌"),
    ("prop", "火尖枪，赤黑细长枪身覆盖盘龙纹与灼热熔岩裂纹，三棱枪锋锐利"
             "修长，鎏金箍衔接暗红枪缨"),
    ("beast", "山岳龙龟-寒冰形态，身高180m的寒冰山岳龙龟，苍黑巨躯如移动"
              "山峰，龟甲由巨型山岩甲板层叠构成并覆盖霜雪，眼眸泛出冰蓝寒光"),
    ("herd", "残余海妖杂兵群，一群青灰色矮壮海妖，湿鳞覆盖背部与四肢，"
             "蹼爪、短角醒目，身高2.4m"),
    ("mixed", "怒海妖兽群像，章鱼巨妖、海蛇群、巨鲸兽与海夜叉混杂成群，"
              "暗鳞与胶质交错，兽瞳遍布"),
]


def _demo():
    for expect, s in _SAMPLES:
        res = extract(s)
        flag = "OK " if res["kind"] == expect else "FAIL(期望%s)" % expect
        print("[%s] %s → %s" % (flag, s[:24], res["kind_label"]))
        for k, v in res["matched"]:
            print("    %-14s = %s" % (k, v if len(v) <= 46 else v[:46] + "…"))
        print()


if __name__ == "__main__":
    _demo()
