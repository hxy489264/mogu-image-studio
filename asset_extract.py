# -*- coding: utf-8 -*-
"""资产提取智能引擎：一段简短描述 → 自动选资产模板 → 详细提取资产字段。

用法：
    import asset_extract as ae
    res = ae.extract_asset("一把冰霜长剑，剑身泛着幽蓝寒光，镶嵌冰晶宝石")
    res["template"]   # "propsheet"（自动选用「道具设定板」模板）
    res["fields"]     # {"资产名": "霜寒剑", "资产类型": "长剑神兵", ...}
    res["matched"]    # [(字段key, 值), ...] 按 drama_builder 表单顺序
    res["auto_named"] # True = 描述里没有名字，已按属性自动命名（建议核对）

四套资产模板（drama_builder.py）：
    propsheet  道具设定板（竖版3:4，五视图+结构分解图+细节展示+书法标题，
               参考天界神兵精装设定集版式）
    asset3view 资产三视图展示板（横版16:9，深色底三视图+细节条+色彩材质色卡）
    heroprop   道具单体渲染（纯黑底英雄图，戏剧布光，用于快速出主体图）
    syslight   系统光幕设定板（横版16:9，正面/侧面/背面三视图+发光文字+
               尺寸标注+纹饰/文字/光效/材质四细节格+比例关系示意，
               参考金色道纹玉简光幕设定板版式）

模板自动选择：描述含「光幕/系统面板/全息界面/光屏」→ syslight；
含「三视图/展示板/色卡」→ asset3view；
含「单体/渲染/海报/立绘/黑底」→ heroprop；含「设定板/设定集/图鉴/结构分解」
或默认 → propsheet（设定板信息最全，为默认资产提取版式）。
GUI 已在下拉框手动选定资产提取模板时，提取沿用所选模板、不再改判
（extract_asset 的 template_override 参数）。

资产类别判定：26 类器物词典（系统光幕/剑/刀/枪/戟/弓/扇/杖/铃/镜/灯/鼎炉/
印玺/宝珠/葫芦/伞/乐器/绫链/袋囊/环轮/首饰/面具/书卷/塔/幡/盾/锤/鞭），每类
内置结构分解部件表、细节特写表、默认材质——短描述提取不到的栏目按类别知识库
自动补齐，保证四套模板字段一次填满可直接组装出图。

直接运行本文件可查看内置样例的提取效果：
    python asset_extract.py
"""
import re

import drama_builder as db
import drama_extract as de
import smart_extract as se

# ---------------- 资产类别知识库 ----------------
# parts: 结构分解图部件（6~8 个）；details: 细节特写格（5 个，前4个供设定板用）
# materials: 描述未提材质时的默认材质；word: 自动命名的器物单字

ASSET_KINDS = {
    # 系统光幕放最前：与「卷轴」等同长词同时命中时光幕优先
    "lightcurtain": {
        "words": ["系统光幕", "金色光幕", "悬浮光幕", "光幕", "系统面板",
                  "全息面板", "全息界面", "悬浮界面", "系统界面", "光屏"],
        "label": "系统光幕特效", "word": "幕",
        "parts": ["光幕主体", "上下卷轴轴杆", "发光文字区", "道纹符纹层",
                  "边缘流光", "光粒尘埃", "底部光晕"],
        "details": ["纹饰特写", "文字特写", "光效特写", "材质特写", "比例关系示意"],
        "materials": ["半透明全息光效、鎏金道纹与流光粒子"],
    },
    "sword": {
        "words": ["软剑", "重剑", "长剑", "短剑", "宝剑", "双剑", "剑"],
        "label": "长剑神兵", "word": "剑",
        "parts": ["剑刃", "剑格护手", "剑身纹饰段", "剑柄缠绳", "剑首", "剑穗流苏", "剑鞘"],
        "details": ["剑身纹饰", "剑格核心宝石", "握柄纹理", "剑首结构", "剑鞘工艺"],
        "materials": ["锻造玄铁、鎏金与宝石镶嵌"],
    },
    "saber": {
        "words": ["弯刀", "宝刀", "长刀", "战刀", "短刀", "双刀", "刀"],
        "label": "长刀神兵", "word": "刀",
        "parts": ["刀刃", "刀背雕纹", "护手", "刀柄缠绳", "刀镡", "刀穗", "刀鞘"],
        "details": ["刀刃纹理", "刀背雕纹", "护手造型", "刀柄缠绳", "刀鞘工艺"],
        "materials": ["百炼钢、鎏金与鲨鱼皮缠柄"],
    },
    "spear": {
        "words": ["长枪", "火尖枪", "红缨枪", "长矛", "矛", "枪"],
        "label": "长枪法宝", "word": "枪",
        "parts": ["枪锋", "枪头雕饰", "护箍", "枪杆缠纹", "枪缨", "尾锥"],
        "details": ["枪锋细节", "枪头雕饰", "枪杆缠纹", "枪缨工艺", "护箍纹样"],
        "materials": ["锻造枪杆、鎏金护箍与丝缨"],
    },
    "halberd": {
        "words": ["长戟", "方天画戟", "戟"],
        "label": "长戟神兵", "word": "戟",
        "parts": ["主刃", "月牙刃", "戟杆", "护箍", "尾部装饰", "流苏"],
        "details": ["主刃纹理", "月牙刃雕刻", "戟杆纹饰", "护箍细节", "尾部装饰"],
        "materials": ["锻铁戟杆、鎏金刃身"],
    },
    "bow": {
        "words": ["长弓", "神弓", "弩", "弓"],
        "label": "神弓法器", "word": "弓",
        "parts": ["弓臂", "弓弦", "握柄", "核心宝石", "羽翎装饰", "弦端扣件"],
        "details": ["弓臂雕刻", "核心宝石", "弓弦连接", "羽翎材质", "握柄缠纹"],
        "materials": ["神木弓臂、鎏金缠纹与晶石"],
    },
    "fan": {
        "words": ["折扇", "团扇", "宝扇", "铁扇", "扇"],
        "label": "宝扇法器", "word": "扇",
        "parts": ["扇骨", "扇面", "扇轴", "扇缘镶边", "坠饰链", "流苏穗子"],
        "details": ["扇骨雕纹", "扇面材质", "中枢宝石", "流苏构造", "扇缘镶边"],
        "materials": ["金纹扇骨、半透明纱面与宝石扇轴"],
    },
    "staff": {
        "words": ["法杖", "权杖", "锡杖", "禅杖", "手杖", "杖"],
        "label": "法杖法器", "word": "杖",
        "parts": ["杖首", "杖身", "雕纹段", "宝石镶嵌", "握持段", "尾饰"],
        "details": ["杖首造型", "宝石镶嵌", "杖身雕纹", "握持段工艺", "尾饰坠件"],
        "materials": ["古木或玉石杖身、鎏金雕饰与宝石"],
    },
    "bell": {
        "words": ["铃铛", "法铃", "摄魂铃", "挂铃", "编钟", "钟", "铃"],
        "label": "法铃法器", "word": "铃",
        "parts": ["铃顶环", "钟体", "铃纹带", "铃舌", "悬挂链", "坠饰"],
        "details": ["铃顶环雕纹", "钟体纹饰", "铃舌造型", "悬挂链工艺", "坠饰细节"],
        "materials": ["古铜或鎏金铃体、玉石坠饰"],
    },
    "mirror": {
        "words": ["宝镜", "古镜", "铜镜", "照骨镜", "镜"],
        "label": "宝镜法器", "word": "镜",
        "parts": ["镜框", "镜面", "镜背纹饰", "提梁或握柄", "坠饰"],
        "details": ["镜面质感", "镜框雕纹", "镜背纹饰", "提梁工艺", "坠饰细节"],
        "materials": ["青铜镜框、打磨镜面与鎏金纹饰"],
    },
    "lamp": {
        "words": ["宫灯", "莲灯", "照夜灯", "灯"],
        "label": "宫灯法器", "word": "灯",
        "parts": ["灯罩", "灯架", "灯芯", "底座", "提梁", "坠饰"],
        "details": ["灯罩透光材质", "灯架雕纹", "灯芯灵光", "底座工艺", "坠饰细节"],
        "materials": ["琉璃灯罩、鎏金灯架与白玉底座"],
    },
    "cauldron": {
        "words": ["丹炉", "香炉", "宝鼎", "鼎", "炉"],
        "label": "鼎炉法器", "word": "鼎",
        "parts": ["鼎身", "鼎足", "双耳", "盖钮", "纹饰带", "炉口"],
        "details": ["鼎身纹饰", "鼎足兽首", "双耳造型", "盖钮雕纹", "炉口火光"],
        "materials": ["青铜鼎身、鎏金纹饰与兽首足"],
    },
    "seal": {
        "words": ["宝印", "玉玺", "镇岳印", "印"],
        "label": "宝印法器", "word": "印",
        "parts": ["印身", "印钮", "印面", "纹饰带", "底座"],
        "details": ["印钮造型", "印身纹饰", "印面铭文", "底座工艺", "材质细节"],
        "materials": ["整玉印身、鎏金纹饰"],
    },
    "orb": {
        "words": ["宝珠", "灵珠", "晶石", "夜明珠", "珠"],
        "label": "宝珠法器", "word": "珠",
        "parts": ["珠体", "内芯", "包裹纹饰", "悬浮环带", "底托"],
        "details": ["珠体通透质感", "内芯灵光", "包裹纹饰", "悬浮环带", "底托工艺"],
        "materials": ["半透明晶石、鎏金包裹纹饰"],
    },
    "gourd": {
        "words": ["宝葫芦", "葫芦", "玉壶", "净瓶", "宝瓶"],
        "label": "宝葫芦法器", "word": "葫",
        "parts": ["瓶身", "瓶口", "束腰纹饰", "塞盖", "系带", "坠饰"],
        "details": ["瓶身釉面", "束腰纹饰", "塞盖造型", "系带工艺", "坠饰细节"],
        "materials": ["玉质或鎏金瓶身、丝绦系带"],
    },
    "umbrella": {
        "words": ["油纸伞", "宝伞", "华盖", "伞"],
        "label": "宝伞法器", "word": "伞",
        "parts": ["伞面", "伞骨", "伞柄", "伞尖", "伞缘镶边", "流苏"],
        "details": ["伞面纹样", "伞骨结构", "伞柄雕饰", "伞缘镶边", "流苏坠饰"],
        "materials": ["半透伞面、竹木伞骨与鎏金伞柄"],
    },
    "instrument": {
        "words": ["琵琶", "箜篌", "古筝", "战鼓", "古琴", "琴", "洞箫", "玉箫",
                  "笛", "箫"],
        "label": "音律法器", "word": "琴",
        "parts": ["主体", "弦或音孔", "雕纹段", "缚弦或品", "尾端", "系带"],
        "details": ["主体材质纹理", "弦或音孔细节", "雕纹段工艺", "尾端造型", "系带坠饰"],
        "materials": ["古木或青玉主体、丝弦与鎏金配件"],
    },
    "ribbon": {
        "words": ["缚仙索", "锁链", "绫", "绸带", "长鞭", "软鞭", "鞭", "索",
                  "链刃"],
        "label": "奇门软兵", "word": "绫",
        "parts": ["主体缎带", "链环", "刃首", "扣件", "纹饰段", "坠饰"],
        "details": ["缎带材质", "链环工艺", "刃首造型", "纹饰段细节", "坠饰"],
        "materials": ["天蚕丝缎带、鎏金链环与玉扣"],
    },
    "pouch": {
        "words": ["乾坤袋", "储物袋", "锦囊", "荷包", "香囊", "袋", "囊",
                  "宝盒", "匣"],
        "label": "储物法宝", "word": "袋",
        "parts": ["袋身", "束口绳", "内衬", "扣结", "绣纹带", "坠饰"],
        "details": ["袋身织纹", "束口绳结", "内衬材质", "扣结工艺", "坠饰细节"],
        "materials": ["仙绸袋身、石青内衬与鎏金绳结"],
    },
    "ring": {
        "words": ["法轮", "金轮", "日轮", "环刃", "乾坤圈", "环"],
        "label": "环轮神兵", "word": "轮",
        "parts": ["外环刃", "内环", "核心晶核", "悬浮饰件", "链饰"],
        "details": ["外环刃口", "内环纹饰", "核心晶核", "悬浮饰件", "链饰细节"],
        "materials": ["鎏金环体、赤晶核心"],
    },
    "jewelry": {
        "words": ["发簪", "玉簪", "金钗", "凤冠", "项链", "耳坠", "手镯",
                  "玉佩", "戒指", "簪", "钗", "镯", "佩"],
        "label": "首饰法宝", "word": "簪",
        "parts": ["主体", "镶嵌宝石", "雕纹段", "坠链", "别扣"],
        "details": ["主体造型", "镶嵌宝石", "雕纹工艺", "坠链细节", "别扣结构"],
        "materials": ["鎏金或白玉主体、宝石镶嵌"],
    },
    "mask": {
        "words": ["面具", "鬼面", "面甲"],
        "label": "面具法器", "word": "面",
        "parts": ["面壳", "眼孔", "纹饰带", "系带", "坠饰"],
        "details": ["面壳材质", "眼孔造型", "纹饰带工艺", "系带细节", "坠饰"],
        "materials": ["鎏金或漆木面壳、彩绘纹饰"],
    },
    "scroll": {
        "words": ["经卷", "卷轴", "天书", "古籍", "书卷", "册页"],
        "label": "经卷法宝", "word": "卷",
        "parts": ["卷轴", "轴头", "封面", "封签", "绑带", "页缘金绘"],
        "details": ["封面材质", "封签题字", "轴头雕饰", "绑带工艺", "页缘金绘"],
        "materials": ["陈年宣纸、檀木卷轴与鎏金轴头"],
    },
    "tower": {
        "words": ["宝塔", "玲珑塔", "塔"],
        "label": "宝塔法器", "word": "塔",
        "parts": ["塔刹", "塔身层级", "塔檐", "基座", "悬铃", "镶嵌宝石"],
        "details": ["塔刹造型", "塔身纹饰", "塔檐细节", "基座工艺", "悬铃坠饰"],
        "materials": ["鎏金塔身、宝石镶嵌"],
    },
    "banner": {
        "words": ["招魂幡", "宝幡", "令旗", "幡", "旗"],
        "label": "宝幡法器", "word": "幡",
        "parts": ["幡面", "幡杆", "顶饰", "垂穗", "边饰"],
        "details": ["幡面符纹", "幡杆雕饰", "顶饰造型", "垂穗工艺", "边饰细节"],
        "materials": ["符纹幡布、青铜或鎏金幡杆"],
    },
    "shield": {
        "words": ["宝盾", "盾牌", "盾"],
        "label": "宝盾神兵", "word": "盾",
        "parts": ["盾面", "盾缘", "中心徽记", "铆钉", "握把"],
        "details": ["盾面浮雕", "盾缘包边", "中心徽记", "铆钉细节", "握把工艺"],
        "materials": ["锻铁盾面、鎏金徽记"],
    },
    "hammer": {
        "words": ["战锤", "巨锤", "锤"],
        "label": "战锤神兵", "word": "锤",
        "parts": ["锤头", "锤峰", "柄身", "护箍", "尾环"],
        "details": ["锤头纹饰", "锤峰刃口", "柄身缠纹", "护箍雕饰", "尾环坠饰"],
        "materials": ["锻铁锤头、鎏金纹饰"],
    },
}

# 描述里出现更具体的器物词时，类型用描述词（保留用户表达）
_SPECIFIC_TYPES = ["软剑", "重剑", "短剑", "弯刀", "战刀", "短刀", "双刀",
                   "长枪", "火尖枪", "红缨枪", "长矛", "长戟", "方天画戟",
                   "长弓", "神弓", "折扇", "团扇", "铁扇", "法杖", "权杖",
                   "禅杖", "锡杖", "摄魂铃", "编钟", "照骨镜", "宫灯", "莲灯",
                   "丹炉", "香炉", "宝鼎", "玉玺", "宝珠", "灵珠", "夜明珠",
                   "宝葫芦", "净瓶", "宝瓶", "油纸伞", "华盖", "古琴", "洞箫",
                   "玉箫", "琵琶", "箜篌", "古筝", "战鼓", "缚仙索", "锁链",
                   "长鞭", "软鞭", "链刃", "乾坤袋", "储物袋", "锦囊", "荷包",
                   "香囊", "宝盒", "法轮", "金轮", "日轮", "环刃", "乾坤圈",
                   "发簪", "玉簪", "金钗", "凤冠", "项链", "耳坠", "手镯",
                   "玉佩", "经卷", "卷轴", "天书", "古籍", "书卷", "玲珑塔",
                   "宝塔", "招魂幡", "宝幡", "令旗", "盾牌", "战锤", "巨锤",
                   "鬼面", "面具", "系统光幕", "全息面板", "光幕"]

# ---------------- 属性主题库 ----------------
# words: 主题识别词；fx: 特效描述；poem: 意境诗句（两条，设定板竖排文案）；
# names: 自动命名前缀；accent: 建议点缀色

THEME_FX = {
    "ice": {"words": ["冰", "霜", "寒", "雪", "凛冬", "玄冰"],
            "fx": "寒气缭绕、霜雪飘散与冰晶微光",
            "poem": ["寒光凝霜，冰魄无声", "霜华洗刃，凛冬随行"],
            "names": ["霜寒", "玄冰", "凛霜"], "accent": "冰蓝"},
    "fire": {"words": ["火", "焰", "烈焰", "赤炎", "焚", "灼热"],
             "fx": "焰光流转、火星飞散与灼热气浪",
             "poem": ["焚天赤焰，燎空而行", "焰舞九霄，炽阳临世"],
             "names": ["赤焰", "焚天", "流火"], "accent": "赤金"},
    "thunder": {"words": ["雷", "电", "雷霆", "紫电", "闪电"],
                "fx": "电弧缠绕、雷光迸射",
                "poem": ["紫电贯空，雷鸣九霄", "引雷为锋，震曜破云"],
                "names": ["紫雷", "引雷", "鸣霄"], "accent": "雷紫"},
    "wind": {"words": ["御风", "疾风", "狂风", "风刃", "清风", "风行"],
             "fx": "气流旋绕、风刃流转与飘带轻扬",
             "poem": ["御风而行，万籁随身", "风起云涌，锋芒不惊"],
             "names": ["御风", "听风", "逐云"], "accent": "青碧"},
    "light": {"words": ["圣光", "光明", "圣洁", "辉光", "金光", "流光",
                        "金光普照"],
              "fx": "柔光辉洒、光纹流转",
              "poem": ["圣光普照，破暗除尘", "辉光内蕴，万象皆明"],
              "names": ["曦光", "圣辉", "昭明"], "accent": "暖金"},
    "dark": {"words": ["幽冥", "暗黑", "摄魂", "幽魂", "魔", "邪"],
             "fx": "幽光环绕、暗雾流动",
             "poem": ["幽光引魄，暗影随行", "冥色四合，锋芒藏幽"],
             "names": ["幽冥", "玄夜", "噬魂"], "accent": "幽紫"},
    "water": {"words": ["水波", "流水", "海浪", "沧海", "怒海", "潮", "碧涛",
                        "沧澜"],
              "fx": "水波环绕、潮光流转",
              "poem": ["沧浪随行，潮生如律", "碧涛凝锋，静水深流"],
              "names": ["沧澜", "碧涛", "听潮"], "accent": "海蓝"},
    "star": {"words": ["星", "星辰", "星河", "星辉"],
             "fx": "星光流转、星屑环绕",
             "poem": ["星河为骨，日月为心", "星辉入器，曜芒不灭"],
             "names": ["星曜", "辰光", "星澜"], "accent": "星蓝"},
    "moon": {"words": ["月华", "月光", "明月", "弯月", "月轮", "月魄", "揽月"],
             "fx": "月华流泻、清辉环绕",
             "poem": ["月华凝辉，清影随行", "皎月临器，静照千里"],
             "names": ["月华", "映月", "揽月"], "accent": "月白"},
    "poison": {"words": ["毒", "瘴", "蛊"],
               "fx": "毒雾萦绕、幽绿光点",
               "poem": ["幽雾蚀骨，毒华内藏", "瘴色隐性，锋刃无声"],
               "names": ["幽蛊", "蚀心", "碧毒"], "accent": "幽绿"},
    "sound": {"words": ["音律", "音波", "清音", "琴音", "箫音", "余音"],
              "fx": "音波涟漪扩散、灵光音符浮沉",
              "poem": ["清音通玄，万籁归一", "一曲既出，音刃随身"],
              "names": ["清商", "流徵", "余音"], "accent": "黛青"},
    "wood": {"words": ["藤", "木", "竹", "莲", "花", "桃"],
             "fx": "藤蔓缠绕、花瓣飘散与叶影浮动",
             "poem": ["青藤绕刃，花雨随行", "木秀于林，生机内蕴"],
             "names": ["青藤", "落樱", "碧荷"], "accent": "桃粉"},
    "earth": {"words": ["山岳", "大地", "岩", "镇岳", "厚重"],
              "fx": "岩纹沉积、尘砂微扬",
              "poem": ["镇岳凝锋，厚土不移", "山岳随身，万钧之势"],
              "names": ["镇岳", "磐岩", "厚土"], "accent": "玄褐"},
}

# 无属性主题时的通用命名前缀与通用特效
GENERIC_NAMES = ["凌虚", "照影", "惊鸿", "流光", "听澜", "御灵", "浮翠", "寒潭"]
GENERIC_FX = "灵光沿器身缓缓流转"
GENERIC_POEM = ["器蕴灵光，锋不自鸣", "形随道合，万法归一"]


def detect_theme(t: str):
    """识别属性主题（长词优先，返回主题 key）。"""
    best, best_len = None, 0
    for key, cfg in THEME_FX.items():
        for w in cfg["words"]:
            if w in t and len(w) > best_len:
                best, best_len = key, len(w)
    return best


def detect_asset_kind(t: str):
    """判定资产类别（器物词长优先）。"""
    best, best_len = None, 0
    for key, cfg in ASSET_KINDS.items():
        for w in cfg["words"]:
            if w in t and len(w) > best_len:
                best, best_len = key, len(w)
    return best


# ---------------- 模板自动选择 ----------------

T0_WORDS = ["光幕", "系统面板", "全息面板", "全息界面", "悬浮界面", "系统界面",
            "光屏", "界面设定"]
T3_WORDS = ["三视图", "展示板", "色卡", "色彩与材质", "45度", "四十五度"]
T1_WORDS = ["设定板", "设定图", "设定集", "图鉴", "结构分解", "五视图",
            "多视角", "细节展示"]
T2_WORDS = ["单体", "渲染", "海报", "立绘", "纯黑背景", "黑底", "英雄图",
            "特写海报"]


def detect_template(t: str) -> str:
    """自动选择资产模板：系统光幕板 / 三视图板 / 单体渲染 / 设定板（默认）。"""
    if any(w in t for w in T0_WORDS):
        return "syslight"
    if any(w in t for w in T3_WORDS):
        return "asset3view"
    if any(w in t for w in T2_WORDS):
        return "heroprop"
    return "propsheet"


# ---------------- 名称 ----------------

def _auto_name(kind_key: str, theme_key, t: str) -> str:
    """描述无名称时按属性主题/颜色自动组合命名（如 冰霜长剑 → 霜寒剑）。"""
    word = ASSET_KINDS[kind_key]["word"]
    if theme_key:
        names = THEME_FX[theme_key]["names"]
        # 主题词本身可直接入名（如「月」+扇 → 月华扇 用 names[0]）
        return names[0] + word
    c = de._collect(t, de.ALL_COLORS)
    if c and len(c[0]) >= 2:
        return c[0][:2] + word
    return GENERIC_NAMES[0] + word


# ---------------- 主入口 ----------------

def extract_asset(text: str, template_override: str = None) -> dict:
    """一段简短资产描述 → 自动选模板 + 详细提取并补齐全部字段。

    template_override：用户已手动选定的资产模板 key（propsheet/asset3view/
    heroprop/syslight）。传入且合法时**沿用所选模板**，描述里的版式词不再
    改判——用户明确选了板式就是最终意图；未传或非法时按描述自动判定。

    返回 {"template", "tpl_label", "asset_kind", "fields", "matched",
          "text_len", "auto_named", "theme", "override"}
    """
    t = re.sub(r"[^\S\n]+", "", str(text or "")).strip()
    t = re.sub(r"^(?:首次|初次)?(?:登场|出场|亮相)[:：]", "", t)
    if len(t) > 2000:
        t = t[:2000]
    labels, rest, _probe = de._parse_labels(t)
    probe = rest if rest.strip() else t
    kind_key = detect_asset_kind(probe)
    if not kind_key:
        # 未识别出器物：回落剑类（资产提取最常见），名称字段仍可手改
        kind_key = "sword"
    kind = ASSET_KINDS[kind_key]
    override = (template_override if template_override in db.TPL
                and db.TPL[template_override].get("asset") else None)
    template = override or detect_template(probe)
    tpl = db.TPL[template]

    # 名称：先剥离版式强词（设定板/三视图展示板/单体渲染等），
    # 避免开头片段提取法把版式词吞进名字（如「乾坤袋三视图展示板」）。
    # 注意「光幕」不剥离——它是资产名的一部分（如「金色道纹玉简光幕」），
    # 只剥离「系统面板/全息界面」等纯版式词。
    name_probe = probe
    strip_words = set(T1_WORDS + T2_WORDS + T3_WORDS +
                      [w for w in T0_WORDS if w != "光幕"])
    for w in sorted(strip_words, key=len, reverse=True):
        name_probe = name_probe.replace(w, "，")
    name_probe = re.sub(r"中下部|右上角|竖版|横版|含色卡", "，", name_probe)
    name = de._extract_name(name_probe, labels)
    auto_named = False
    if not name:
        name = _auto_name(kind_key, detect_theme(name_probe), name_probe)
        auto_named = True

    # 主题 / 颜色 / 材质 / 特效 / 纹饰
    # 主题判定前先剥颜色词，避免「月白/海蓝/桃粉」等颜色误触发属性主题
    colors = de._collect(probe, de.ALL_COLORS)
    theme_probe = se._strip_hits(probe, colors) if colors else probe
    theme_key = detect_theme(theme_probe)
    mats = de._collect(probe, de.MAT_WORDS)
    fx_segs = de._collect(probe, de.FX_WORDS)
    patterns = de._collect(probe, de.PATTERN_WORDS)

    # 光幕文字（系统光幕模板专用）：引号内容 → 显示/字样前缀 →
    # 含「+数字」的整句 → 默认「功德+100，修为提升！」
    sys_text = ""
    m = re.search(r"[「『\"“]([^「」『』\"“”]{2,26})[」』\"”]", probe)
    if m:
        sys_text = m.group(1)
    else:
        m = re.search(r"(?:显示|字样|写着|文字为)[:：]?([^，。；\n]{2,26})", probe)
        if m:
            sys_text = m.group(1).strip("「」『』\"“”")
    if not sys_text and kind_key == "lightcurtain":
        m = re.search(r"[^，。；\n「」]*[+＋]\d+[^，。；\n]*", probe)
        if m:
            seg = m.group(0).strip()
            if probe[m.end():m.end() + 1] in (",", "，"):
                nxt = re.match(r"[^，。；\n]*", probe[m.end() + 1:]).group(0)
                if nxt.strip():
                    seg = seg + "，" + nxt.strip()
            sys_text = seg
        if not sys_text:
            sys_text = "功德+100，修为提升！"

    # 尺寸标注（系统光幕模板）：描述中的 约NNcm / NN米 等
    dims = re.findall(r"约?\s*\d+(?:\.\d+)?\s*(?:cm|CM|厘米|毫米|mm|米)",
                      probe)
    dims = [d.replace(" ", "") for d in dims]

    # 资产类型：描述含具体器物词优先
    stype = kind["label"]
    for w in _SPECIFIC_TYPES:
        if w in probe:
            stype = w + ("法器" if len(w) <= 2 and kind_key in (
                "fan", "bell", "mirror", "lamp", "orb", "gourd", "umbrella",
                "ring", "pouch", "seal", "scroll", "banner") else
                ("神兵" if kind_key in ("sword", "saber", "spear", "halberd",
                                        "bow", "hammer", "shield") else ""))
            break

    # 配色方案：主/辅/点缀（60/30/10）或色卡名（三视图板 5 枚）
    # 多字颜色优先当主色（单字「蓝/粉」作主色不够具体）
    def _fill_colors(n):
        multi = [c for c in colors if len(c) >= 2]
        single = [c for c in colors if len(c) < 2]
        pool = multi + single
        if theme_key and THEME_FX[theme_key]["accent"] not in pool:
            pool.append(THEME_FX[theme_key]["accent"])
        pool += ["月白", "玄黑", "鎏金", "朱红", "石青"]
        seen, out = set(), []
        for c in pool:
            if c not in seen:
                seen.add(c)
                out.append(c)
        return out[:n]

    # 材质：描述命中优先，否则类别默认
    mat = "、".join(mats[:4]) if mats else kind["materials"][0]

    # 特效：描述命中 + 主题特效合并
    fx_parts = []
    if fx_segs:
        fx_parts.append("、".join(fx_segs[:3]))
    if theme_key:
        fx_parts.append(THEME_FX[theme_key]["fx"])
    fx = "，".join(fx_parts) if fx_parts else GENERIC_FX

    # 意境诗句（设定板竖排文案）
    poem = THEME_FX[theme_key]["poem"] if theme_key else GENERIC_POEM
    poem_text = "；".join(poem[:2])

    # 结构分解 / 细节特写：描述含结构词则合并，已是类别部件子串的描述词
    # 不重复收录（如描述「剑身」与部件「剑身纹饰段」）
    struct = de._collect(probe, de.STRUCT_WORDS)
    parts = list(kind["parts"])
    for w in struct:
        if w not in parts and not any(w in p for p in parts):
            parts.insert(0, w)
    parts = parts[:8]
    details = kind["details"]

    # 核心形态描述：标签描述 / 剩余长段（过滤掉含版式强词的段，
    # 如「乾坤袋三视图展示板」——版式说明不是形态描述）；过短则按类别
    # 知识库扩写
    tpl_words = ([w for w in T0_WORDS if w != "光幕"] + T1_WORDS +
                 T2_WORDS + T3_WORDS)
    desc = labels.get("desc") or ""
    if not desc:
        segs = [s for s in de._segment(rest)
                if de._hanzi_count(s) >= 4 and s != name
                and not any(w in s for w in tpl_words)]
        if segs:
            desc = "；".join(segs[:3])
    if de._hanzi_count(desc) < 14 and kind_key == "lightcurtain":
        # 系统光幕专属扩写：避免「环绕器身」等实体道具措辞
        base = desc or ("%s悬浮展开" % stype)
        desc = ("%s；幕面悬浮于空中，%s点缀，%s，发光文字「%s」浮现幕面中央，"
                "边缘流光卷曲、光粒尘埃飘散，整体半透明全息质感" % (
                    base, ("、".join(colors[:2]) or "辉煌金"), fx, sys_text))
    elif de._hanzi_count(desc) < 14:
        base = desc or ("%s造型" % stype)
        desc = ("%s；主体以%s构成，%s点缀，%s，%s环绕器身，"
                "整体%s质感、结构清晰可辨" % (
                    base, mat, ("、".join(patterns[:2]) or "传统纹样"),
                    fx, "、".join(colors[:2]) or "主辅点缀配色",
                    ("华贵" if theme_key in ("fire", "light", "star") else
                     "冷冽" if theme_key in ("ice", "water", "moon") else
                     "神秘" if theme_key in ("dark", "poison") else
                     "灵动" if theme_key in ("wind", "sound", "wood") else
                     "精致")))

    fields = {"资产名": name, "资产类型": stype, "核心形态描述": desc,
              "材质列表": mat, "特殊视觉效果": fx}
    if theme_key and "题材体系" in tpl and not labels.get("题材"):
        pass  # 题材体系留空=跟随风格，交给组装器推导
    if template == "propsheet":
        fields["配色方案"] = "%s60%%、%s30%%、%s10%%" % tuple(_fill_colors(3))
        fields["纹饰类型"] = "、".join(patterns[:2]) if patterns else "鎏金传统纹样"
        fields["结构分解列表"] = "、".join(parts)
        fields["细节特写列表"] = "、".join(details[:4])
        fields["意境诗句"] = poem_text
    elif template == "asset3view":
        fields["配色方案"] = "、".join(_fill_colors(5))
        fields["细节特写列表"] = "、".join(details[:5])
        fields["底色氛围"] = "深蓝近黑星空质感底色"
    elif template == "syslight":
        fields["光幕文字"] = sys_text
        fields["纹饰类型"] = ("、".join(patterns[:2]) if patterns
                              else "鎏金道纹与八卦纹")
        fields["配色方案"] = "%s60%%、%s30%%、%s10%%" % tuple(_fill_colors(3))
        fields["细节特写列表"] = "、".join(details[:4])
        if len(dims) >= 2:
            fields["尺寸标注"] = "、".join(dims[:2])
        else:
            fields["尺寸标注"] = "宽约60cm、高约25cm"
        fields["底色氛围"] = "浅灰渐变展板底色"
    else:  # heroprop
        fields["配色方案"] = "%s60%%、%s30%%、%s10%%" % tuple(_fill_colors(3))
        fields["背景处理"] = "纯黑背景"

    order = [k for k, _l, _v in tpl["fields"]]
    matched = [(k, fields[k]) for k in order if k in fields and fields[k]]
    return {"template": template, "tpl_label": tpl["label"],
            "asset_kind": kind_key, "fields": fields, "matched": matched,
            "text_len": len(t), "auto_named": auto_named,
            "theme": theme_key or "", "override": override is not None}


# ---------------- 内置样例自测 ----------------

_SAMPLES = [
    ("propsheet", "一把冰霜长剑，剑身泛着幽蓝寒光，镶嵌冰晶宝石，寒气缭绕"),
    ("propsheet", "九曜天渊剑：鎏金雕纹缠绕通透蓝晶剑身，星辰宝石嵌于剑格核心，"
                  "星辉宝石点缀，星光自剑身漫溢"),
    ("asset3view", "乾坤袋三视图展示板：姜黄仙绸袋身、石青梦纱内衬，束口绳结缀"
                   "流光水晶坠饰，色卡含姜黄、石青、月白、朱砂、流金"),
    ("heroprop", "凤凰太刀单体渲染，青铜鎏金羽纹护手，玄蓝刃身，纯黑背景"),
    ("syslight", "金色道纹玉简光幕：正面悬浮发光卷轴光幕，显示「功德+100，"
                 "修为提升！」，鎏金道纹与八卦纹，金色流光粒子环绕，"
                 "宽约60cm、高约25cm"),
    ("propsheet", "流霞碎梦折扇，粉晶琉璃扇面，金纹扇骨，桃花宝石嵌扇芯，"
                  "粉柔流苏，桃花漫卷"),
]


def _demo():
    for expect, s in _SAMPLES:
        res = extract_asset(s)
        flag = "OK " if res["template"] == expect else "FAIL(期望%s)" % expect
        print("[%s] %s → %s（类别 %s%s）" % (
            flag, s[:20], res["tpl_label"], res["asset_kind"],
            "，自动命名" if res["auto_named"] else ""))
        for k, v in res["matched"]:
            print("    %-12s = %s" % (k, v if len(v) <= 44 else v[:44] + "…"))
        print()


if __name__ == "__main__":
    _demo()
    print("ASSET_EXTRACT_OK")
