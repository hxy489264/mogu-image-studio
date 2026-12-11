# -*- coding: utf-8 -*-
"""MJ 纯风格库（单一数据源，纯数据无 GUI 依赖）。

来源：全网搜集 Midjourney / AI 绘画高频风格词 + 图像反推（资产提取）提示词，
按 12 类归纳。**只收风格描写**——画风/光影/色彩/镜头/构图/质感/氛围/画质等，
不含任何具体人物、角色、场景、地点、剧情描写。可安全注入任意主体复用。

两块内容：
  STYLE_LIB   : 分类 → [{id,name,text,source}]，每条是一组纯英文风格描写词。
  EXTRACT_TPL : 全网整理的「图像反推 / 资产提取」系统提示词模板（中文指令），
                供智能识别模式构造发给豆包的指令参考。

GUI 左区风格册「MJ风格」大类引用本模块（工具栏 🎬 MJ风格 一键定位到该大类）。
book_style_items() 把纯风格词转成「中文简介显示名 + 英文注入词」的左区条目。
本模块是风格数据的唯一来源，与 mj_prompts.py（带主体的成品图提示词）互补。
"""

# ---------------------------------------------------------------- 纯风格库
# 每条 text 为纯英文风格词串（逗号分隔），绝不含主体/场景名词。
STYLE_LIB = {
    "画风媒介": [
        ("photorealistic", "照片级写实，最强写实指令"),
        ("hyperrealistic", "超写实，细节比 photorealistic 更重"),
        ("cinematic", "电影感，宽画幅+浅景深+戏剧光"),
        ("oil painting, impasto, visible brushstrokes", "油画厚涂，可见笔触"),
        ("watercolor painting, soft, loose, delicate", "水彩，通透柔和"),
        ("ink wash painting, negative space, splashed ink", "水墨写意，留白泼墨"),
        ("ukiyo-e woodblock print, flat color, bold outlines", "浮世绘版画，平涂硬边"),
        ("concept art, digital painting, artstation", "概念设计，游戏影视 CG"),
        ("anime style, cel shading, manga key visual", "日系动漫，赛璐璐平涂"),
        ("Studio Ghibli style, soft watercolor, detailed background", "吉卜力风，柔水彩细背景"),
        ("flat design, vector illustration, minimalist, geometric", "扁平矢量，极简几何"),
        ("isometric 3D diorama, miniature scale, pastel palette", "等距 3D 立体透视，粉彩"),
        ("3D render, octane render, physically based rendering", "照片级 3D 渲染"),
        ("matte painting, epic scale, detailed environment", "绘景，史诗大场面"),
        ("gouache, art nouveau, art deco", "水粉，新艺术/装饰艺术"),
        ("surrealism, neo-realism, post-impressionism", "超现实/新现实/后印象"),
        ("risograph print, 2-color, visible grain, zine aesthetic", " Risograph 双色印刷颗粒"),
        ("pixel art, low poly, claymation style", "像素/低多边形/定格动画质感"),
        ("fresco texture, mural painting, hand-brushed ink bleed", "壁画纹理，手绘墨渗"),
        ("double exposure, silhouette blend, minimal background", "双重曝光，剪影叠合"),
    ],
    "摄影电影": [
        ("35mm film photography, analog, grain, vintage", "35mm 胶片摄影，复古颗粒"),
        ("cinematic photography, movie still, film still", "电影摄影，电影剧照"),
        ("cinematic film still, anamorphic widescreen", "电影剧照，宽银幕变形"),
        ("documentary photography, candid, authentic, gritty", "纪实摄影，抓拍粗砺"),
        ("street photography, candid, urban atmosphere", "街头摄影，抓拍"),
        ("editorial photography, studio photography, commercial, clean", "杂志/影棚/商业摄影"),
        ("macro photography, extreme close-up, detailed texture", "微距摄影，极特写细节"),
        ("long exposure, light trails, silky water", "长曝光，光轨，丝滑水面"),
        ("aerial drone shot, bird's-eye view", "航拍俯视"),
        ("vintage photograph, faded film look, retro color", "老照片，褪色怀旧"),
        ("film noir, dramatic shadows, detective film aesthetic", "黑色电影，强阴影"),
        ("65mm IMAX-style scan, 6K, epic cinematic", "IMAX 扫描，史诗电影"),
    ],
    "光影": [
        ("golden hour lighting, warm tones, long shadows", "黄金时刻暖光，长影"),
        ("blue hour, cool twilight ambience", "蓝调时刻，冷调暮色"),
        ("rim lighting, backlit, glowing edges", "轮廓光/逆光，边缘发光"),
        ("soft diffused light, overcast, no harsh shadows", "柔光漫射，阴天无硬影"),
        ("cinematic lighting, high contrast, motivated light", "电影光，高对比有光源"),
        ("volumetric lighting, god rays, light beams through haze", "体积光/丁达尔光束"),
        ("chiaroscuro, strong light and deep shadow", "明暗对照法，强光深影"),
        ("side lighting, split lighting, half face in shadow", "侧光/分割光，半明半暗"),
        ("hard key light, negative fill, specular highlights", "硬主光，负补光，高光"),
        ("practical lighting, tungsten practicals, neon practicals", "现场光，钨丝灯/霓虹"),
        ("low-key lighting, deep blacks, moody", "低调暗光，深色氛围"),
        ("high-key lighting, bright, airy, soft", "高调明亮，通透柔和"),
        ("soft window light, curtains diffusion", "柔和窗光"),
        ("moonlight, cool monochrome night light", "月光冷调夜光"),
        ("backlight through haze, light wrap, halation, lens bloom", "雾中逆光，光晕泛光"),
        ("harsh midday sunlight, crunchy contrast", "正午硬光，强对比"),
        ("bi-color neon lighting, cyan and magenta", "青品双色霓虹光"),
        ("dust motes in light beams, floating particles", "光束中浮尘颗粒"),
        ("Rembrandt lighting, triangular cheek light", "伦勃朗光，三角颊光"),
    ],
    "色彩调色": [
        ("teal and orange color grading, warm skin cool shadows", "青橙调，暖肤冷影"),
        ("bleach bypass, desaturated, high contrast, metallic", "漂白 bypass，去饱和金属感"),
        ("muted colors, low saturation, restrained editorial", "低饱和克制编辑感"),
        ("pastel palette, soft candy tones, low contrast", "粉彩低对比柔和"),
        ("warm color grade, golden amber tones", "暖调金琥珀"),
        ("cool color grade, blue palette, icy tones", "冷调蓝冰"),
        ("monochrome, black and white, high contrast", "黑白高对比"),
        ("sepia toned, vintage film, warm nostalgia", "棕褐色调怀旧"),
        ("duotone, split toning, warm highlights cool shadows", "双色调/分离色调"),
        ("cross-processed, surreal color shifts, faded film", "交叉冲印，褪色偏移"),
        ("Kodachrome palette, rich reds and greens, high contrast", "柯达克罗姆浓艳红绿"),
        ("cool blue and purple palette, Blade Runner grading", "冷蓝紫科幻调"),
        ("desaturated military green and grey, gritty documentary", "军绿灰去饱和纪实"),
        ("warm golden amber grade, 1970s period film", "金琥珀年代片调"),
        ("moody green tint, rose tint, complementary color scheme", "绿/玫瑰色调，互补色"),
        ("gradient color wash, dreamy transitions", "渐变色晕染"),
        ("matte finish, filmic contrast, soft rolloff, deep shadows", "哑光胶片对比柔过渡"),
        ("high dynamic range, flat log look, punchy contrast", "HDR/Log/强对比"),
        ("milky highlights, lifted blacks, faded blacks", "奶白高光，抬黑/褪黑"),
        ("cyanotype, infrared film, lomoChrome purple", "蓝晒/红外/紫调实验"),
    ],
    "镜头景别": [
        ("close-up shot", "特写"),
        ("extreme close-up shot", "极特写"),
        ("macro shot", "微距"),
        ("medium shot", "中景"),
        ("medium close-up shot", "中近景"),
        ("full body shot", "全身"),
        ("wide shot", "远景"),
        ("wide establishing shot", "远景建立镜头"),
        ("extreme wide shot, tiny figure for scale", "极远景，人物渺小显比例"),
        ("low angle shot, looking up, heroic", "低角度仰拍"),
        ("high angle shot, looking down", "高角度俯拍"),
        ("bird's-eye view, top-down", "鸟瞰俯视"),
        ("worm's eye view, ground level", "贴地仰视"),
        ("Dutch angle, tilted frame", "斜角倾斜构图"),
        ("over-the-shoulder shot", "过肩镜头"),
        ("two-shot", "双人镜头"),
        ("POV shot, point of view", "主观视角"),
        ("insert shot, detail cutaway", "插入细节镜头"),
        ("silhouette shot, backlit outline", "剪影镜头"),
        ("35mm lens look", "35mm 焦段"),
        ("50mm lens look, natural perspective", "50mm 标准焦段"),
        ("85mm lens look, portrait compression", "85mm 人像焦段"),
        ("24mm wide-angle lens look", "24mm 广角"),
        ("anamorphic lens, oval bokeh, lens flare", "变形宽银幕镜头，椭圆散景"),
        ("fisheye lens, extreme distortion", "鱼眼畸变"),
        ("tilt-shift, miniature effect", "移轴微缩效果"),
        ("shallow depth of field, creamy bokeh", "浅景深奶油散景"),
        ("deep focus, everything sharp", "全景深，处处清晰"),
        ("f/1.4 aperture, soft background", "f/1.4 大光圈虚化"),
        ("f/8 aperture, sharp throughout", "f/8 全景清晰"),
    ],
    "构图": [
        ("rule of thirds", "三分法"),
        ("centered composition, symmetrical", "居中/对称构图"),
        ("asymmetrical composition, off-center", "不对称/偏置构图"),
        ("negative space, generous breathing room", "留白"),
        ("leading lines", "引导线"),
        ("framing, frame within frame", "框架构图"),
        ("foreground, midground, background layers", "前中后三层景深"),
        ("one-point perspective, strong vanishing point", "一点透视强消失点"),
        ("dynamic diagonal lines", "动态对角线"),
        ("layered composition, depth", "层次构图"),
        ("golden ratio composition", "黄金比例构图"),
        ("tight crop, intimate framing", "紧凑裁切"),
        ("wide negative space for text", "大面积留白供放字"),
        ("balanced composition, calm", "均衡构图"),
        ("dramatic scale, overwhelming environment", "强烈尺度对比"),
    ],
    "质感材质": [
        ("weathered texture, aged patina", "风化质感，岁月包浆"),
        ("polished metal, brushed metal, specular reflection", "抛光/拉丝金属"),
        ("matte finish, glossy finish", "哑光/亮光"),
        ("cracked glaze texture, celadon", "开片瓷纹，青瓷"),
        ("satin weave detail, silk sheen", "缎面织纹，丝光泽"),
        ("handmade paper fiber, xuan paper texture", "手工纸纤维，宣纸纹"),
        ("silk scroll surface, lacquered wood grain", "绢帛表面，漆木纹"),
        ("hand-brushed ink bleed, wet ink effect", "手绘墨渗，湿墨效果"),
        ("translucent jade, gold leaf, metallic silver", "通透玉/金箔/银"),
        ("fine film grain, visible grain", "细腻胶片颗粒"),
        ("rough burlap, natural linen wrinkles", "粗麻布，亚麻褶皱"),
        ("smooth porcelain, chipped paint, peeling lacquer", "光洁瓷/剥落漆"),
        ("rust and oxidation, dust and grit", "锈蚀氧化，尘垢"),
        ("frost and ice crystals, dewdrops, water droplets", "冰晶/露珠/水珠"),
        ("subsurface scattering, raytraced reflections", "次表面散射，光线追踪反射"),
    ],
    "氛围情绪": [
        ("ethereal, otherworldly, dreamlike", "空灵超现实梦幻"),
        ("nostalgic, warm nostalgia, vintage mood", "怀旧温暖"),
        ("dystopian, post-apocalyptic atmosphere", "反乌托邦末世"),
        ("serene, tranquil, peaceful", "宁静安详"),
        ("mysterious, uncanny, eerie but beautiful", "神秘诡谲而优美"),
        ("epic, heroic, grand cinematic scale", "史诗宏大"),
        ("gritty, raw, visceral", "粗砺真实"),
        ("moody, tense, ominous", "氛围感紧张不祥"),
        ("romantic, intimate, tender", "浪漫亲密"),
        ("melancholic, restrained grief, quiet solitude", "忧郁克制，静默孤独"),
        ("hopeful, uplifting, warm", "希望温暖"),
        ("whimsical, playful, storybook", "童话奇趣"),
        ("surreal, hypnotic, psychedelic", "超现实迷幻"),
        ("poetic, contemplative, journalistic detachment", "诗意沉思，纪实冷静"),
        ("overwhelming scale, quiet solitude, vast emptiness", "宏大尺度下的孤寂空旷"),
    ],
    "画质细节": [
        ("8K, ultra high resolution", "8K 超高分辨率"),
        ("hyperdetailed, intricate details", "超细节，精雕细琢"),
        ("sharp focus, ultra sharp, crisp detail", "锐焦清晰"),
        ("masterpiece, best quality, award-winning", "杰作最佳质量获奖感"),
        ("physically based rendering, global illumination", "物理渲染全局光照"),
        ("raytraced reflections, subsurface scattering", "光追反射次表面散射"),
        ("HDR, high dynamic range", "高动态范围"),
        ("clean cinematic film shot", "干净电影质感画面"),
        ("photorealistic 8K, museum quality", "照片级 8K，博物馆级"),
        ("ultra detailed, highly detailed", "极致细节"),
        ("no text, no watermark, no signature", "无文字水印签名"),
    ],
    "东方国风": [
        ("Chinese ink wash painting, Song dynasty aesthetic", "水墨宋韵"),
        ("traditional Chinese painting, gongbi meticulous style", "国画工笔重彩"),
        ("xuan paper texture, ink bamboo, negative space", "宣纸墨竹留白"),
        ("celadon glaze, vermillion accent, cinnabar orange", "青瓷朱砂配色"),
        ("indigo blue, moon white, jade green palette", "靛蓝月白玉青 palette"),
        ("blue-and-white porcelain, scholar's rock, gold foil", "青花瓷供石金箔"),
        ("misty haze, distant silhouettes, vast negative space", "雾霭远景大留白"),
        ("upturned eaves, moon gate, lattice window", "飞檐月亮门花窗"),
        ("white walls dark grey tiles, Jiangnan garden", "粉墙黛瓦江南园林"),
        ("brushstroke calligraphy, Chinese seal stamp, cloud pattern", "书法笔触印章云纹"),
        ("Eastern imperial classical cinema style", "东方古典电影风"),
        ("wuxia aesthetic, xianxia fantasy atmosphere", "武侠仙侠意境"),
        ("Japanese ukiyo-e, anime key visual", "浮世绘/日漫主视觉"),
        ("asymmetrical composition, poetic minimalism", "不对称构图诗意极简"),
        ("soft diffused light, no harsh shadows, ink-wash gradient", "柔光无硬影水墨渐变"),
    ],
    "渲染技术": [
        ("octane render", "Octane 渲染"),
        ("unreal engine 5, UE5 Lumen", "虚幻引擎 5"),
        ("vray render", "V-Ray 渲染"),
        ("physically based rendering, PBR", "基于物理的渲染"),
        ("global illumination, ambient occlusion", "全局光照环境光遮蔽"),
        ("ray tracing, raytraced reflections", "光线追踪"),
        ("subsurface scattering", "次表面散射"),
        ("matte painting, digital compositing", "绘景数字合成"),
        ("3D render, CGI animation frame", "3D 渲染 CGI 动画帧"),
        ("AAA game cinematic, high-end CG", "AAA 游戏级过场 CG"),
        ("volumetric rendering, atmospheric haze", "体积渲染大气雾霭"),
    ],
    "胶片相机": [
        ("Kodak Portra 400, warm skin tones", "柯达 Portra 400 暖肤色"),
        ("Fujifilm Pro 400H, cool green cast", "富士 400H 冷绿"),
        ("Kodak Vision3 500T cinematic film", "柯达 500T 电影胶片"),
        ("Cinestill 800T, halation, tungsten glow", "Cinestill 800T 泛光"),
        ("Kodachrome, Ektachrome slide film", "柯达克罗姆/爱克塔反转片"),
        ("ARRI Alexa 35, ARRI Alexa Mini", "阿莱 Alexa 摄影机"),
        ("RED V-Raptor, Sony Venice 2", "RED/Sony 电影机"),
        ("Hasselblad, Leica M11, Canon EOS R5", "哈苏/徕卡/佳能"),
        ("35mm film, 65mm film, medium format", "35mm/65mm/中画幅"),
        ("Polaroid, instant film texture", "宝丽来拍立得质感"),
    ],
}

# ---------------------------------------------------------------- MJ 风格册
# 像「风格收集册」那样按用途分类：人物 / 场景 / 道具，每类下再分风格子类。
# 全部条目复用 STYLE_LIB 已校验过的纯英文风格词——只含风格描写，不含主体。
# 这是独立 MJ 风格册的单一数据源（左区通用风格库不再混入 MJ 条目）。
MJ_BOOK_CATS = ["人物", "场景", "道具"]

# 每个用途大类 → [(风格子类, [该子类引用的 STYLE_LIB 分类...])]
# 引用 STYLE_LIB 的分类名，条目直接复用其英文词串与中文注解，保证零漂移。
_MJ_BOOK_MAP = {
    "人物": [
        ("画风媒介", ["画风媒介"]),
        ("摄影电影", ["摄影电影"]),
        ("光影", ["光影"]),
        ("色彩调色", ["色彩调色"]),
        ("镜头景别", ["镜头景别"]),
        ("构图", ["构图"]),
        ("氛围情绪", ["氛围情绪"]),
        ("画质细节", ["画质细节"]),
        ("胶片相机", ["胶片相机"]),
    ],
    "场景": [
        ("画风媒介", ["画风媒介"]),
        ("光影", ["光影"]),
        ("色彩调色", ["色彩调色"]),
        ("镜头景别", ["镜头景别"]),
        ("构图", ["构图"]),
        ("东方国风", ["东方国风"]),
        ("氛围情绪", ["氛围情绪"]),
        ("渲染技术", ["渲染技术"]),
        ("画质细节", ["画质细节"]),
    ],
    "道具": [
        ("画风媒介", ["画风媒介"]),
        ("摄影电影", ["摄影电影"]),
        ("光影", ["光影"]),
        ("色彩调色", ["色彩调色"]),
        ("镜头景别", ["镜头景别"]),
        ("构图", ["构图"]),
        ("质感材质", ["质感材质"]),
        ("氛围情绪", ["氛围情绪"]),
        ("画质细节", ["画质细节"]),
    ],
}


def _build_mj_book():
    """按用途组织风格册：{大类: {子类: [(英文词, 中文注)...]}}。"""
    book = {}
    for cat in MJ_BOOK_CATS:
        book[cat] = {}
        for sub, src_cats in _MJ_BOOK_MAP.get(cat, []):
            phrases = []
            for sc in src_cats:
                phrases.extend((w, note) for w, note in STYLE_LIB.get(sc, []))
            book[cat][sub] = phrases
    return book


MJ_BOOK = _build_mj_book()

# 纯风格配方骨架（无主体，仅风格维度组合，可直接接在主体后）
STYLE_RECIPES = [
    "cinematic film still, soft window light from left, shallow depth of field, "
    "85mm lens look, Kodak Portra 400, subtle film grain, teal and orange color grade",
    "film noir, low-key lighting, dramatic chiaroscuro, deep blacks, monochrome, "
    "high contrast, 50mm lens look, 35mm film grain",
    "photorealistic, golden hour lighting, rim light, shallow depth of field, "
    "85mm f/1.4, warm color grade, creamy bokeh, ultra detailed",
    "Chinese ink wash painting, xuan paper texture, negative space, soft diffused light, "
    "misty atmosphere, indigo and moon white palette, gongbi brushwork",
    "high-end Chinese fantasy CG, volumetric god rays, warm cool contrast, soft bloom, "
    "cinematic halation, ethereal atmosphere, octane render, 8K",
    "studio product photography, soft softbox lighting, clean beige background, "
    "subtle reflection, commercial shot, ultra sharp, minimal composition",
    "documentary photography, natural afternoon sunlight, dust particles in light, "
    "realistic texture, 35mm lens, muted colors, candid atmosphere",
    "3D render, octane render, physically based rendering, global illumination, "
    "raytraced reflections, matte finish, pastel palette, isometric composition",
    "anime key visual, cel shading, flat color, detailed background, soft lighting, "
    "vibrant colors, Studio Ghibli influence",
    "cyberpunk aesthetic, bi-color neon lighting, rain-slick reflections, "
    "cyan and magenta palette, low-key, cinematic wide angle, film grain",
]

# ---------------------------------------------------------------- 资产提取提示词模板
# 来源：全网图像反推 / image-to-prompt 系统指令（蜗蜗助手、wikiprompt、
# getvideoprompts、promptify 等）提炼。核心协议：只解构可复现的视觉事实，
# 杜绝文学抒情与剧情臆测；输出英文风格短语。供 ai_extract 构造指令参考。
EXTRACT_TPL = {
    "逆向解构协议": (
        "你是深谙计算机图形学、商业摄影与生成式 AI（Midjourney v6/v7、FLUX.1、SDXL）"
        "底层原理的视觉逆向工程师。严格遵循【视觉逆向解构协议】：\n"
        "① [Medium & Art Style] 呈现媒介与画风；② [Lighting] 光源类型/入射角/色温/阴影衰减；"
        "③ [Color Grading] 色调/对比/饱和度/胶片模拟；④ [Cinematography] 机位/焦段/光圈景深；"
        "⑤ [Composition] 构图法则/留白/层次；⑥ [Texture] 材质纹理；⑦ [Mood] 氛围情绪；"
        "⑧ [Quality] 画质细节。杜绝文学性抒情与剧情臆测，仅记录可被绘图引擎解析的视觉事实。"
    ),
    "纯风格提取": (
        "从用户描述里只抽取可复用的视觉风格，输出英文风格短语。"
        "严禁输出任何具体人物、角色、服装、场景、地点、物件、剧情描写——"
        "只保留媒介画风、光影、色彩调色、镜头景别、构图、质感材质、氛围情绪、画质八类风格词。"
    ),
    "分层反推": (
        "按五层解构：Aspect/Frame 画幅构图 → Color Harmony 色彩关系 → "
        "Volumetric Lighting 体积光与亮度 → Optical Rig 镜头焦段 → "
        "Surface Texture & Render Engine 材质与渲染引擎。每层只给风格词，不描述主体。"
    ),
    "安全Brief": (
        "把风格拆成四件事描述：调色板（2-3 色及关系）、对比度、光线方向与色温、"
        "完成质感（颗粒/高光滚降）。用行话描述而不要点名具体电影或导演。"
    ),
}

# ---------------------------------------------------------------- 辅助函数


def cat_list():
    return list(STYLE_LIB)


def entries(cat):
    """条目 → {id,name,remark,source}。
    STYLE_LIB 每条是 (英文风格词串, 中文注解)：name/remark 都用英文词串
    （可直接注入生图），中文注解存 note 仅作速查，不进提示词。
    """
    out = []
    for i, item in enumerate(STYLE_LIB.get(cat, []), 1):
        phrase = item[0]
        note = item[1] if len(item) > 1 else ""
        out.append({"id": "mjs-%s-%02d" % (cat, i),
                    "name": phrase, "remark": phrase,
                    "note": note, "source": "全网搜集"})
    return out


def flat_list():
    out = []
    for cat in STYLE_LIB:
        out.extend(entries(cat))
    return out


def catalog_text(max_per_cat=14):
    """给豆包的风格词速查目录：分类 → 英文示例词（压缩，控制 token）。"""
    lines = []
    for cat, items in STYLE_LIB.items():
        words = [x[0] for x in items[:max_per_cat]]
        lines.append("%s: %s" % (cat, " | ".join(words)))
    return "\n".join(lines)


# ---- MJ 风格册访问接口（供独立风格册面板使用） ----

def book_cats():
    """用途大类：人物 / 场景 / 道具。"""
    return list(MJ_BOOK_CATS)


def book_subcats(cat):
    """某用途大类下的风格子类列表。"""
    return list(MJ_BOOK.get(cat, {}))


def book_entries(cat, sub=None):
    """取条目：大类 + 可选子类 → [{id,name,remark,note,source}]。
    name/remark 都是纯英文风格词串（可直接注入①栏参与合并），note 中文注解。"""
    out = []
    subs = [sub] if sub and sub != "全部" else book_subcats(cat)
    for s in subs:
        for i, (phrase, note) in enumerate(MJ_BOOK.get(cat, {}).get(s, []), 1):
            out.append({"id": "mjb-%s-%s-%02d" % (cat, s, i),
                        "name": phrase, "remark": phrase, "note": note,
                        "sub": s, "source": "MJ风格册"})
    return out


def book_flat(cat=None):
    cats = [cat] if cat else MJ_BOOK_CATS
    out = []
    for c in cats:
        out.extend(book_entries(c))
    return out


def book_style_items():
    """展平成左区风格册条目：中文简介做显示名，英文风格词做注入内容。

    name = 【MJ风格·人物】照片级写实  →  列表里一眼看懂的中文
    remark = photorealistic           →  选中后写入①栏参与合并的纯英文风格词
    """
    out = []
    for cat in book_cats():
        for e in book_entries(cat):
            note = (e.get("note") or "").strip()
            short = note
            for sep in ("，", ",", "、", "；", ";"):
                if sep in short:
                    short = short.split(sep, 1)[0]
                    break
            short = short.strip() or e["name"]
            if len(short) > 18:
                short = short[:18] + "…"
            out.append({
                "id": e["id"],
                "name": "【MJ风格·%s】%s" % (cat, short),
                "remark": e["remark"],
                "tag": "MJ风格·%s" % cat,
                "note": note,
                "sub": e["sub"],
            })
    return out


if __name__ == "__main__":
    total = sum(len(v) for v in STYLE_LIB.values())
    print("STYLE_LIB cats:", len(STYLE_LIB), "entries:", total,
          "recipes:", len(STYLE_RECIPES), "extract tpl:", len(EXTRACT_TPL))
    for c in STYLE_LIB:
        print(" ", c, len(STYLE_LIB[c]))
    print("MJ_BOOK:", {c: len(book_flat(c)) for c in book_cats()})
