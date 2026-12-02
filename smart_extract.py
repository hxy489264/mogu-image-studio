# -*- coding: utf-8 -*-
"""角色描述智能识别器：把一段自然语言人物描述解析为角色表单字段。

用法：
    import smart_extract as se
    res = se.extract_character("苏映雪，24岁女剑客，黑色高马尾，月白色劲装，"
                               "左腰挂长剑，气质冷静，2D动画风格")
    res["fields"]   # {"name": "苏映雪", "age": "24岁", "gender": "女", ...}
    res["matched"]  # [(key, value), ...] 按识别顺序

识别策略（纯本地词典 + 正则，无需联网、无需 API 密钥）：
  全文正则：年龄段 / 性别 / 身份职业 / 画风 / 人名 / 服装主色兜底
  分句片段：发型发色 / 面部特征 / 表情气质 / 配饰道具 / 服装 / 体型
  兜底：未归类但有实义内容的片段 → 补充要求(extra)

直接运行本文件可查看内置样例的识别效果：
    python smart_extract.py
"""
import re

# ---------------- 词典 ----------------

FEMALE_WORDS = ["女性", "女子", "少女", "女孩", "姑娘", "小姐", "娘子", "夫人",
                "少妇", "御姐", "萝莉", "女士", "大妈", "阿姨", "奶奶", "外婆",
                "姐姐", "妹妹", "女王", "公主", "王妃", "女郎", "女生", "妹子",
                "丫头", "丫鬟", "侍女", "师姐", "师妹", "姑妈", "姑姑", "婶婶",
                "嫂子", "大娘", "婆婆", "妈妈", "母亲", "妻子", "老婆", "女侠",
                "尼姑", "道姑", "寡妇", "大姐", "姐", "女"]
MALE_WORDS = ["男性", "男子", "少年", "男孩", "小伙子", "大叔", "叔叔", "大爷",
              "爷爷", "先生", "公子", "少爷", "哥哥", "弟弟", "国王", "王子",
              "男生", "汉子", "老汉", "老头", "伯伯", "舅舅", "师兄", "师弟",
              "公公", "爸爸", "父亲", "丈夫", "夫君", "老公", "相公", "和尚",
              "太监", "大哥", "兄", "男", "无须", "美髯", "络腮胡"]
# 代词兜底：她→女 / 他→男（「其他」「其它」「吉他」等排除）她在前优先女
PRONOUN_FEMALE = "她"
PRONOUN_MALE = "他"
PRONOUN_MALE_EXCLUDE = ("其", "吉")

OCCUPATION_WORDS = [
    "炼金术师", "炼丹师", "魔法师", "召唤师", "占卜师", "预言家", "驯兽师",
    "弓箭手", "程序员", "工程师", "设计师", "漫画家", "插画师", "律师", "警察",
    "侦探", "记者", "作家", "画家", "歌手", "演员", "主播", "主持人", "模特",
    "白领", "职员", "秘书", "经理", "科学家", "研究员", "分析师", "顾问",
    "经纪人", "摄影师", "导演", "编剧", "飞行员", "司机", "快递员", "外卖员",
    "医生", "护士", "教师", "老师", "学生", "剑客", "武士", "刺客", "法师",
    "巫师", "道士", "道长", "僧人", "和尚", "尼姑", "书生", "将军", "元帅",
    "侍卫", "护卫", "侠客", "侠女", "仙人", "仙子", "修士", "弟子", "掌门",
    "长老", "皇帝", "皇后", "王爷", "贵妃", "娘娘", "宫女", "太监", "宰相",
    "主持", "方丈", "禅师", "观主", "阁主", "殿主", "堂主", "岛主", "门主",
    "庄主", "城主", "院主", "教主", "盟主", "侯爷", "都统", "提督", "东家",
    "剑修", "刀修", "符修", "丹修", "体修", "师姐", "师兄", "师妹", "师弟",
    "宗主", "少主", "圣女", "神女", "魔尊", "妖王", "护法", "尊者",
    "大臣", "官员", "捕快", "仵作", "商人", "掌柜", "伙计", "大夫", "郎中",
    "药师", "琴师", "乐师", "舞者", "舞姬", "歌女", "花魁", "艺人", "戏子",
    "侠盗", "小偷", "盗贼", "猎人", "渔夫", "渔民", "农夫", "农妇", "铁匠",
    "木匠", "裁缝", "绣娘", "厨师", "店小二", "镖师", "镖头", "土匪", "山贼",
    "士兵", "队长", "统领", "教头", "师父", "师傅", "徒弟", "骑士", "游侠",
    "浪人", "忍者", "神官", "祭司", "船长", "水手", "海盗", "教授", "博士",
    "学者", "冒险家", "旅行家",
]

HAIR_WORDS = [
    "长发", "短发", "中长发", "双马尾", "高马尾", "低马尾", "马尾", "丸子头",
    "双丸子", "发髻", "卷发", "波浪发", "大波浪", "直发", "披肩发", "波波头",
    "齐耳短发", "寸头", "辫子", "麻花辫", "双辫", "羊角辫", "编发", "碎发",
    "刘海", "头发", "发丝", "发色", "发型", "白发", "银发", "金发", "黑发",
    "棕发", "红发", "蓝发", "紫发", "灰发", "挑染", "光头",
]

FACE_WORDS = [
    "眉毛", "眉", "眼眸", "眸", "眼睛", "眼瞳", "瞳", "眼", "脸", "面容",
    "容貌", "长相", "泪痣", "痣", "疤痕", "伤疤", "疤", "酒窝", "雀斑",
    "皱纹", "嘴唇", "唇", "虎牙", "睫毛", "丹凤眼", "桃花眼", "杏眼",
    "眯眯眼", "腮", "颧骨", "额头", "络腮胡", "山羊胡", "八字胡", "胡须",
    "胡子", "面部", "白面", "面白", "无须", "有须", "短须", "白皙", "黝黑",
    "白净", "清秀", "俊朗", "俊美", "苍白", "红润",
]

EXPRESS_TRIGGERS = ["表情", "神态", "气质", "气场", "神情", "眼神", "情绪", "目光", "眸光"]
EXPRESS_ADJ = [
    "冷静", "温柔", "冷酷", "可爱", "英气", "妩媚", "威严", "高贵", "亲切",
    "忧郁", "活泼", "清冷", "呆萌", "严肃", "慈祥", "凶狠", "颓废", "自信",
    "淡然", "沉稳", "灵动", "俏皮", "阳光", "高冷", "傲娇", "慵懒", "飒爽",
    "干练", "斯文", "儒雅", "痞气", "腹黑", "坚毅", "锐利", "优雅", "天真",
    "乖巧", "稳重", "慈爱", "疲惫", "警惕", "温吞", "和蔼", "和善", "淡漠",
    "阴鸷", "阴冷", "凶戾", "狂傲", "凌厉", "玩味", "平和", "温润", "深沉",
    "凛然", "肃然",
]

BODY_WORDS = [
    "身材高挑", "身材娇小", "身材修长", "身材魁梧", "身材高大",
    "高挑", "娇小", "高大", "魁梧", "瘦削", "苗条", "纤细", "清瘦",
    "丰满", "微胖", "壮实", "健美", "修长", "矮小", "肥胖", "瘦弱", "匀称",
    "强壮", "身材", "体格", "肌肉",
]

OUTFIT_WORDS = [
    "劲装", "长裙", "短裙", "百褶裙", "连衣裙", "旗袍", "汉服", "襦裙",
    "袄裙", "曲裾", "直裾", "长袍", "道袍", "和服", "浴衣", "铠甲", "盔甲",
    "甲胄", "战甲", "软甲", "皮甲", "布衣", "短打", "武袍", "长衫", "马褂",
    "唐装", "中山装", "西装", "礼服", "制服", "校服", "工装", "运动服",
    "卫衣", "外套", "大衣", "风衣", "夹克", "衬衫", "毛衣", "针织衫", "背心",
    "肚兜", "纱裙", "洛丽塔", "婚纱", "嫁衣", "牛仔裤", "长裤", "短裤",
    "阔腿裤", "紧身裤", "超短裙", "裙", "袍", "衫", "裤", "披风", "斗篷",
    "围巾", "披肩", "兜帽", "面纱", "头纱", "束腰", "护臂", "绑腿", "靴子",
    "皮靴", "长靴", "短靴", "马靴", "围裙", "鞋", "袜", "服装",
]

ACC_WORDS = [
    "长剑", "短剑", "武士刀", "弯刀", "匕首", "飞镖", "剑", "刀", "弓",
    "箭袋", "箭", "弩", "长枪", "枪", "棍", "棒", "长鞭", "鞭子", "鞭",
    "锤", "斧", "盾牌", "盾", "折扇", "团扇", "扇子", "扇", "油纸伞", "雨伞",
    "伞", "玉佩", "吊坠", "挂坠", "项链", "耳环", "耳坠", "耳钉", "耳饰",
    "戒指", "手镯", "镯子", "手链", "脚链", "绷带", "护腕", "护手", "手套",
    "面具", "斗笠", "草帽", "帽子", "发簪", "簪子", "发钗", "钗", "步摇",
    "发带", "头饰", "花饰", "佛珠", "念珠", "法杖", "魔杖", "权杖", "书卷",
    "卷轴", "书本", "古籍", "双肩包", "背包", "包袱", "袋子", "腰包", "钱包",
    "怀表", "眼镜", "墨镜", "单片眼镜", "眼罩", "耳麦", "耳机", "鲜花",
    "花朵", "花环", "头花", "簪花", "烟斗", "酒壶", "葫芦", "令牌", "印章",
    "钥匙", "铃铛", "锁链", "铁链", "翅膀", "兽耳", "尾巴", "光环", "口罩",
    "配饰", "飞刀", "药篓", "竹篓", "背篓", "篮子", "箩筐", "拐杖",
]

COLORS_2 = [
    "月白", "银白", "雪白", "米白", "苍白", "乳白", "漆黑", "墨绿", "墨色",
    "玄色", "酒红", "绯红", "殷红", "猩红", "枣红", "砖红", "玫红", "粉红",
    "桃红", "藏蓝", "靛蓝", "宝蓝", "天蓝", "湖蓝", "深蓝", "淡蓝", "蔚蓝",
    "鹅黄", "明黄", "淡黄", "杏色", "金黄", "翠绿", "碧绿", "深绿", "浅绿",
    "豆绿", "青绿", "淡青", "深青", "青碧", "黛青", "淡紫", "深紫", "绛紫",
    "银灰", "烟灰", "深灰", "浅灰", "咖啡", "深棕", "浅棕", "栗色", "银色",
    "金色", "白色", "黑色", "红色", "蓝色", "绿色", "黄色", "灰色", "粉色",
    "紫色", "棕色", "褐色", "青色", "橙色", "橘色", "绯色", "藕荷",
]
COLORS_1 = ["白", "黑", "红", "蓝", "绿", "黄", "紫", "灰", "粉", "棕",
            "褐", "青", "银", "金", "橙", "橘", "玄", "墨", "绯"]

STYLE_RULES = [
    (["黏土", "粘土", "定格", "手作", "木偶", "剪纸", "羊毛毡", "布艺"], "手工定格"),
    (["3d", "三维", "cg", "c4d", "皮克斯", "立体", "渲染"], "电影感3D"),
    (["2d", "二次元", "动漫", "动画", "漫画", "赛璐璐", "卡通", "日系",
      "国漫", "插画", "手绘", "扁平"], "2D动画"),
    (["写实", "摄影", "照片感", "真实感", "真人感", "超写实"], "写实"),
]

STOP_NAMES = {"一个", "某个", "一位", "一名", "这个", "那个", "某人", "那人",
              "这里", "自己", "大家", "角色名", "名字", "姓名", "名称", "角色",
              "人物", "主角"}
EXTRA_STOP = re.compile(
    r"风格|画风|人物|角色|设定|形象|描述|以上|参考|感觉|职业|性别|年龄|"
    r"身份|背景|外貌|特征|武器|装备|介绍|资料")

NAME_RE = re.compile(
    r"(?:名字[是叫]|名叫|名为|叫作|叫做|本名|艺名|代号|名[:：]|叫)"
    r"([一-龥]{2,4})(?=[，,。；;、\s的]|$)")
SEG_SPLIT = re.compile(r"[，,。；;、\n！!？?：:]+")

# 修仙/武侠境界（金丹巅峰、元婴期、渡劫大圆满…）
REALM_RE = re.compile(
    r"(?:练气|筑基|金丹|元婴|化神|炼虚|合体|大乘|渡劫|真仙|金仙|太乙|"
    r"大罗|天人|宗师|武圣|先天)"
    r"(?:巅峰|大圆满|圆满|后期|中期|初期|[一二三四五六七八九十]+层|期)?")

# 「字段名：值」格式中的纯标签段（只消费、不取值）
LABEL_WORDS = {"发型", "发色", "头发", "服装", "衣服", "穿着", "配饰", "道具",
               "表情", "神态", "气质", "面部", "脸", "体型", "身材", "职业",
               "性别", "年龄", "身份", "画风", "风格", "装备", "武器", "特征",
               "外貌", "描述", "备注", "其他", "补充"}

# 窗口提取的向后边界：遇到这些「引导词/动作词」即停止扩展（防止吃到下一个特征）
VERB_BOUNDARY = ["身穿", "穿着", "身着", "披着", "外披", "戴着", "扎成",
                 "手持", "手拿", "拿着", "挂着", "背着", "围着", "挥舞",
                 "遮住", "挡住", "盖住", "别着", "藏着", "串着", "系着",
                 "手里", "腰间", "肩上", "头上", "脖上", "左手", "右手",
                 "左腰", "右腰", "左腕", "右腕", "左臂", "右臂", "袖中"]

FIELD_LABELS = {
    "name": "角色名称", "gender": "性别", "age": "年龄段",
    "occupation": "身份/职业", "physique": "体型", "hair": "发型发色",
    "face": "面部特征", "expression": "表情气质", "outfit": "服装描述",
    "color": "服装主色", "accessories": "配饰/道具", "style": "画风",
    "style_custom": "自定义画风", "intensity": "设计强度", "extra": "补充要求",
}


# ---------------- 工具函数 ----------------

_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNIT = {"十": 10, "百": 100}


def _cn2int(s: str):
    """中文数字转整数（支持 一~一百，如 二十四 → 24）。"""
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total = num = 0
    for ch in s:
        if ch in _CN_NUM:
            num = _CN_NUM[ch]
        elif ch in _CN_UNIT:
            total += (num or 1) * _CN_UNIT[ch]
            num = 0
    total += num
    return total or None


def _match_color(seg: str):
    """从片段中提取颜色词（长词优先、位置靠前优先）。"""
    best = None
    for c in COLORS_2:
        i = seg.find(c)
        if i >= 0 and (best is None or i < best[0] or
                       (i == best[0] and len(c) > len(best[1]))):
            best = (i, c)
    if best:
        return best[1]
    for c in COLORS_1:
        if c in seg:
            return c
    return None


def _strip_hits(seg: str, hits) -> str:
    rest = seg
    for h in sorted(set(hits), key=len, reverse=True):
        rest = rest.replace(h, "")
    return rest


def _hanzi_count(s: str) -> int:
    return len(re.findall(r"[一-龥]", s))


def _join(parts, sep="，"):
    seen, out = set(), []
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            out.append(p.strip("的了"))
    return sep.join(out)


# ---------------- 主入口 ----------------

def extract_character(text: str) -> dict:
    """把一段人物描述解析为角色表单字段。

    返回 {"fields": {识别到的字段}, "matched": [(key, value)...],
          "text_len": 原文长度}
    """
    # 去掉空白但保留换行（换行是分隔符，避免多行「字段名：值」前后粘连）
    t = re.sub(r"[^\S\n]+", "", str(text or "")).strip()
    fields = {}
    hits_all = []          # 已被全文提取消费的子串（用于剔除）
    style_hit = None
    name_hit = None

    if not t:
        return {"fields": {}, "matched": [], "text_len": 0}

    # ---- 1. 年龄 ----
    age = None
    m = re.search(r"(\d{1,3})岁", t)
    if m:
        age = m.group(1) + "岁"
        hits_all.append(m.group(0))
    else:
        m = re.search(r"([零一二两三四五六七八九十百]{1,5})岁", t)
        if m:
            n = _cn2int(m.group(1))
            if n:
                age = "%d岁" % n
                hits_all.append(m.group(0))

    # ---- 2. 性别（标签式「性别：女/男」直取最优先；其次位置最早、最长命中；
    #          无名词时用代词「她/他」兜底）----
    gender = None
    best = None
    m = re.search(r"性别\s*[:：]\s*([男女])", t)
    if m:
        gender = m.group(1)
        hits_all.append("性别" + gender)
    for w in FEMALE_WORDS + MALE_WORDS:
        idx = t.find(w)
        if idx >= 0 and (best is None or idx < best[0] or
                         (idx == best[0] and len(w) > len(best[1]))):
            best = (idx, w)
    if gender is None and best:
        gender = "女" if best[1] in FEMALE_WORDS else "男"
        hits_all.append(best[1])
    if gender is None:
        # 代词兜底：「她」必为女；「他」需排除「其他/其它/吉他」
        f_idx = t.find(PRONOUN_FEMALE)
        m_idx = -1
        j = t.find(PRONOUN_MALE)
        while j >= 0:
            if j == 0 or t[j - 1] not in PRONOUN_MALE_EXCLUDE:
                m_idx = j
                break
            j = t.find(PRONOUN_MALE, j + 1)
        if f_idx >= 0 and (m_idx < 0 or f_idx < m_idx):
            gender = "女"
            hits_all.append(PRONOUN_FEMALE)
        elif m_idx >= 0:
            gender = "男"
            hits_all.append(PRONOUN_MALE)

    # ---- 3. 身份/职业（最长词典优先）----
    occupation = None
    for w in sorted(OCCUPATION_WORDS, key=len, reverse=True):
        if w in t:
            occupation = w
            hits_all.append(w)
            break

    # ---- 3b. 修为境界（金丹巅峰/元婴期…）----
    realm = None
    m = REALM_RE.search(t)
    if m:
        realm = m.group(0)
        hits_all.append(realm)

    # ---- 4. 画风 ----
    style = None
    tl = t.lower()
    for keys, val in STYLE_RULES:
        for k in keys:
            if k in tl:
                style = val
                style_hit = k
                break
        if style:
            break
    if style_hit:
        hits_all.append(style_hit)

    # ---- 5. 人名（显式触发词：「名叫白玖」等）----
    name = None
    m = NAME_RE.search(t)
    if m:
        cand = m.group(1).rstrip("的")
        while cand and cand[0] in "她他它你我":
            cand = cand[1:]
        if (cand and len(cand) >= 2 and cand not in STOP_NAMES
                and cand not in OCCUPATION_WORDS):
            name = cand
            name_hit = m.group(0)
            hits_all.append(name_hit)
            hits_all.append(cand)

    # ---- 6. 分句片段归类（记录命中位置，多类别片段按窗口提取）----
    segs = [s for s in SEG_SPLIT.split(t) if s]
    seg_kind = [set() for _ in segs]   # 每段命中的类别
    style_all = [k for keys, _ in STYLE_RULES for k in keys]
    seg_hits = [{} for _ in segs]      # key -> [(start, end), ...]

    def _longest_hit(probe, words):
        cand = [w for w in words if w in probe]
        return max(cand, key=len) if cand else None

    def grab(words, key, extra_masks=()):
        """按词典归类片段；probe 剔除已消费子串，防止跨词典误抓。"""
        masks = list(extra_masks) + hits_all + style_all
        for i, seg in enumerate(segs):
            probe = _strip_hits(seg, masks)
            hit = _longest_hit(probe, words)
            if not hit:
                continue
            spans = []
            for w in sorted(set(words), key=len, reverse=True):
                j = seg.find(w)
                while j >= 0:
                    if not any(j < e and j + len(w) > a for a, e in spans):
                        spans.append((j, j + len(w)))
                    j = seg.find(w, j + 1)
            seg_hits[i][key] = spans
            seg_kind[i].add(key)

    grab(HAIR_WORDS, "hair")
    grab(ACC_WORDS, "accessories")

    def _hit_words(key):
        return [segs[i][a:b] for i in range(len(segs))
                for (a, b) in seg_hits[i].get(key, [])]

    acc_w = _hit_words("accessories")
    grab(EXPRESS_TRIGGERS, "expression")
    expr_w = _hit_words("expression")
    grab(FACE_WORDS, "face", extra_masks=acc_w + expr_w)
    grab(OUTFIT_WORDS, "outfit", extra_masks=acc_w)
    grab(BODY_WORDS, "physique")

    # 气质形容词兜底（片段未被消费且含气质形容词）
    for i, seg in enumerate(segs):
        if seg_kind[i]:
            continue
        hit = _longest_hit(seg, EXPRESS_ADJ)
        if hit:
            st = seg.find(hit)
            seg_hits[i]["expression"] = [(st, st + len(hit))]
            seg_kind[i].add("expression")

    # 含「主色」的片段一律视为已消费（主色信息单独提取）
    for i, seg in enumerate(segs):
        if "主色" in seg:
            seg_kind[i].add("color")

    # ---- 7. 汇总命中位置 → 窗口提取 ----
    occupied = []   # 每段中所有词典命中的字符位置
    key_occ = []    # 每段中各类别自己的命中位置
    verb_occ = []   # 每段中动词边界位置
    color_occ = []  # 每段中颜色词位置（向后扩展时对发型/面部/表情是边界）
    for i, seg in enumerate(segs):
        occ, ko = set(), {}
        for key, spans in seg_hits[i].items():
            s2 = set()
            for a, b in spans:
                s2.update(range(a, b))
                occ.update(range(a, b))
            ko[key] = s2
        for w in style_all + list(hits_all) + VERB_BOUNDARY:
            for m2 in re.finditer(re.escape(w), seg, re.I):
                occ.update(range(m2.start(), m2.end()))
        verbs = set()
        for w in VERB_BOUNDARY:
            for m2 in re.finditer(re.escape(w), seg):
                verbs.update(range(m2.start(), m2.end()))
        colors = set()
        for w in COLORS_2:
            for m2 in re.finditer(re.escape(w), seg):
                colors.update(range(m2.start(), m2.end()))
        occupied.append(occ)
        key_occ.append(ko)
        verb_occ.append(verbs)
        color_occ.append(colors)

    def _windows(key):
        """收集某类字段值：单类别片段取整段，多类别片段按命中词窗口提取。"""
        vals = []
        soft_stop = key in ("hair", "face", "expression")
        for i, seg in enumerate(segs):
            spans = seg_hits[i].get(key)
            if not spans:
                continue
            words = [seg[a:b] for a, b in spans]
            # 纯标签段（如「发型：」「配饰：」）只消费不取值
            if seg in LABEL_WORDS:
                continue
            if len(seg_kind[i]) > 1:
                occ_other = occupied[i] - key_occ[i].get(key, set())
                stop = occ_other | verb_occ[i] | (color_occ[i] if soft_stop else set())
                for a, b in spans:
                    L, R, step = a, b, 0
                    while L - 1 >= 0 and (L - 1) not in occ_other and step < 6:
                        L -= 1
                        step += 1
                    step = 0
                    while (R < len(seg) and R not in stop and step < 6):
                        R += 1
                        step += 1
                    vals.append(seg[L:R])
            else:
                vals.append(seg)
        return vals

    hair_vals = _windows("hair")
    face_vals = _windows("face")
    expr_vals = _windows("expression")
    fit_vals = _windows("outfit")
    acc_vals = _windows("accessories")
    body_vals = [segs[i][a:b] for i in range(len(segs))
                 for (a, b) in seg_hits[i].get("physique", [])]

    # ---- 8. 服装主色：优先从服装片段提取 ----
    color = None
    for seg in fit_vals:
        c = _match_color(seg)
        if c:
            color = c
            break
    # 兜底：「主色调X / 主色为X」模式
    if not color:
        m = re.search(r"主色[调彩为是]?\s*[:：]?(.{1,6})", t)
        if m:
            color = _match_color(m.group(1))

    # ---- 9. 人名（开头片段剔除法）----
    if not name and segs:
        head = segs[0]
        rest = _strip_hits(head, hits_all + style_all)
        rest = re.sub(r"[\d零一二两三四五六七八九十百]+岁?", "", rest)
        rest = _strip_hits(rest, ["一位", "一名", "一个", "某个", "这位", "那个"])
        if (re.fullmatch(r"[一-龥]{2,4}", rest) and rest not in STOP_NAMES
                and rest not in OCCUPATION_WORDS and rest != gender
                and not any(ch in rest for ch in "的了是有在着很也")):
            name = rest
            name_hit = rest
            hits_all.append(name_hit)

    # ---- 10. 汇总各字段 ----
    if name:
        fields["name"] = name
    if gender:
        fields["gender"] = gender
    if age:
        fields["age"] = age
    if occupation:
        fields["occupation"] = occupation
    if realm:
        fields["realm"] = realm
    if body_vals:
        fields["physique"] = _join(body_vals)
    if hair_vals:
        fields["hair"] = _join(hair_vals)
    if face_vals:
        fields["face"] = _join(face_vals)
    if expr_vals:
        expr_vals = [re.sub(r"^(一副|一脸|一份|一种)", "", v) for v in expr_vals]
        fields["expression"] = _join(expr_vals)
    if fit_vals:
        fields["outfit"] = _join(fit_vals)
    if color:
        fields["color"] = color
    if acc_vals:
        fields["accessories"] = _join(acc_vals)
    if style:
        fields["style"] = style

    # ---- 11. 补充要求兜底 ----
    extra_segs = []
    for i, seg in enumerate(segs):
        if seg_kind[i]:
            continue
        rest = _strip_hits(seg, hits_all + style_all)
        rest = EXTRA_STOP.sub("", rest)
        rest = re.sub(r"[一个位名只她他它你]", "", rest)
        if _hanzi_count(rest) >= 2:
            extra_segs.append(seg)
    if extra_segs:
        fields["extra"] = _join(extra_segs, "；")

    matched = [(k, fields[k]) for k in fields]
    return {"fields": fields, "matched": matched, "text_len": len(t)}


# ---------------- 内置样例自测 ----------------

_SAMPLES = [
    "苏映雪，24岁女剑客，黑色高马尾，琥珀色眼眸，眉眼清冷，月白色劲装，"
    "外披淡青色披风，左腰挂长剑，右腕缠绷带，气质冷静，2D动画风格",
    "38岁男性骑士林岚，深棕色编发，左眉有一道愈合旧疤，身穿结构实用的钢制"
    "盔甲和酒红色披风，主色调酒红，表情沉静，写实风格",
    "名叫白玖的16岁少女刺客，银白色长发扎成双马尾，紫眸，身材娇小，"
    "穿黑色紧身短打，腰间挂着一把匕首和三枚飞镖，气质高冷，定格动画风格",
    "26岁女性程序员小林，黑色齐耳短发，戴黑框眼镜，穿白色衬衫和深蓝色"
    "牛仔裤，背灰色双肩包，气质干练",
    "一位高大的老铁匠，花白络腮胡，围着深灰色皮围裙，手里拿着铁锤，"
    "站在铁匠铺里",
]


def _demo():
    for s in _SAMPLES:
        res = extract_character(s)
        print("描述：%s" % s[:50])
        for k, v in res["matched"]:
            print("    %-8s = %s" % (FIELD_LABELS.get(k, k), v))
        print()


if __name__ == "__main__":
    _demo()
