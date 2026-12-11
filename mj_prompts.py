# -*- coding: utf-8 -*-
"""MJ 提示词素材库（数据模块，无 GUI 依赖）。

两块内容：
1. PROMPTS：客户 docx《mj 提示词》原文提示词，按「真人 / 漫剧 / 场景」分组，
   每条含 name（短标题）与 text（完整英文提示词，逐字保留原文）。
2. WORDS / RECIPES / PARAMS：全网整理的 Midjourney 提示词体系——
   镜头/光线/风格词库、按用途配方骨架、参数速查与版本兼容。

说明：工具接的是豆包 / TT Image / Agnes 等 API，并非 Midjourney 本身。
MJ 的 `--ar --stylize --no` 等命令行参数对它们无效，故 PARAMS 仅作知识速查；
真正能直接喂给工具的，是 PROMPTS 与 WORDS/RECIPES 里的英文描述段落。
GUI「MJ 提示词库」面板负责浏览 / 搜索 / 一键复制。
"""

# ---------------------------------------------------------------- 客户 docx 提示词
PROMPTS = {
    "真人": [
        {
            "name": "古风仕女·弹古筝（庭院暖光）",
            "text": ("Cinematic medium shot of an elegant ancient Chinese noblewoman sitting gracefully "
                     "in a quiet traditional courtyard, playing a guzheng. She gently moves her fingers "
                     "across the strings, calm and refined expression. Ivory white embroidered silk robe "
                     "with delicate traditional patterns, soft flowing sleeves, natural silk texture and "
                     "subtle wrinkles. Long black hair in an elegant ancient Chinese updo, decorated with "
                     "jade hairpins and pearl ornaments. Translucent soft peach skin, natural glowing skin, "
                     "delicate realistic skin texture, soft facial highlights. Guzheng shows polished aged "
                     "wood texture, fine strings, traditional craftsmanship. Ancient Chinese courtyard with "
                     "aged wooden architecture, gray tile roofs, bamboo shadows, traditional garden elements. "
                     "Warm golden backlight through tree branches, soft hair rim light, glowing silk sleeve "
                     "edges, gentle light particles. Character occupies 50% of frame, low angle, foreground "
                     "guzheng strings, shallow depth of field, soft creamy bokeh. 85mm lens, ARRI Alexa 35, "
                     "Kodak film color, eastern imperial classical cinema style, ultra realistic, historical "
                     "oriental aesthetic, cinematic lens flare, no CGI golden hour. "
                     "Negative Prompt: anime, cartoon, 3D render, CGI, game character, fantasy armor, "
                     "western princess, modern makeup, plastic skin, beauty filter, studio lighting, hard "
                     "flash, dramatic spotlight, oversaturated colors, cheap costume, fake jewelry, "
                     "artificial pose, perfect smile, unrealistic hands, extra fingers, low quality, "
                     "modern objects"),
        },
        {
            "name": "宫殿极远景·回眸（渺小人物）",
            "text": ("Masterpiece, ultra detailed, 8k, epic cinematic, Unreal Engine 5, octane render, "
                     "physically based rendering, photorealistic CG animation frame, extreme wide shot, vast "
                     "imperial palace hall, enormous high ceiling, carved wooden beams, golden pillars, huge "
                     "ancient landscape scroll painting on entire back wall, long silk banners, palace "
                     "lanterns, court space receding into frame, wide empty floor, one ancient Chinese beauty "
                     "looking back over shoulder, figure occupying only 10% of frame, tiny human in monumental "
                     "interior, full body, elaborate silver gold hair ornaments, long black hair blown by wind, "
                     "embroidered hanfu, enormous translucent silk ribbons billowing wildly, layered gauze "
                     "sleeves, gold thread patterns, jade pendants, golden rim light from side window, "
                     "volumetric dust light rays, deep focus, every part sharp, subtle film grain, dramatic "
                     "sentimental mood, no bad anatomy, no deformed limbs, no stiff fabric, no modern objects, "
                     "no text, no watermark, no overexposure, no bokeh, no blurred background"),
        },
        {
            "name": "雪夜古城·撑伞独行",
            "text": ("Masterpiece, highest quality, ultra detailed, 8k, ultra sharp, clean cinematic film "
                     "shot, Unreal Engine 5, octane render, physically based rendering, photorealistic CG "
                     "animation frame, extreme wide shot, snow covered ancient Chinese city street, towering "
                     "city gates, red lanterns hanging along street, wooden pavilions, stone archway, heavy "
                     "snow falling, warm light glowing from windows, one ancient Chinese noblewoman walking "
                     "alone, holding large paper umbrella, figure occupying 10% of frame, tiny human scale "
                     "against architecture, full body composition, photorealistic East Asian female face, "
                     "realistic facial features, natural skin texture, subtle pores, lifelike eyes, realistic "
                     "nose and lips, less stylized, less anime, long black hair dusted with snow, golden hair "
                     "ornaments, luxury deep red and white hanfu, thick outer robe, translucent inner sleeves, "
                     "fur collar, jade pendant, umbrella tilted by wind, intense warm lantern light against "
                     "cold blue snow light, strong rim light, glowing snow particles, volumetric winter mist, "
                     "dreamy ethereal atmosphere, deep focus, entire scene sharp, no shallow depth of field, "
                     "no grain, no bad anatomy, no deformed hands, no blurry face, no plastic texture, no "
                     "modern elements, no text, no watermark, no bokeh, no anime/cartoon/doll face"),
        },
        {
            "name": "江南庭院·双人煎茶纪实",
            "text": ("A cinematic documentary scene inside an ancient Jiangnan courtyard, two young Chinese "
                     "women preparing tea together, one boiling water near a wooden table, the other arranging "
                     "tea cups and flowers, old white wall, weathered wooden window, bamboo screen, stone "
                     "ground covered with sunlight patterns, natural afternoon sunlight filtering through "
                     "trees, soft glowing atmosphere, dust particles visible in sunlight, quiet friendship, "
                     "realistic ancient household life, no posing, historically accurate rural hairstyles, "
                     "simple low buns, cotton linen clothing with natural wrinkles, handmade ceramic texture, "
                     "soft facial light, translucent soft pink skin tone, natural glowing skin, Canon EOS R5 "
                     "RF50mm f1.2 lens, shallow depth of field but environmental focus, cinematic life "
                     "photography"),
        },
        {
            "name": "江南庭院·五人午后劳作",
            "text": ("A cinematic medium wide shot of an old Jiangnan courtyard in late afternoon, five young "
                     "Chinese women wearing simple linen clothing doing everyday activities, one weaving "
                     "fabric, one preparing tea, others chatting softly, sunlight entering through wooden "
                     "windows and tree branches, beautiful patterns of light and shadow on aged white walls, "
                     "warm sunlight wrapping around faces, soft reflected light from stone ground, glowing "
                     "dust particles in the air, gentle breeze moving white cloth, realistic ancient village "
                     "life, natural expressions, no posing, translucent soft pink skin tone, realistic skin "
                     "texture, handmade cotton linen fabric, weathered wood texture, dreamlike natural "
                     "sunlight, cinematic atmospheric depth. Canon EOS R5 RF85mm f1.2 lens, shallow depth "
                     "of field, ultra realistic"),
        },
        {
            "name": "葬礼之后·空椅静默（剧情片）",
            "text": ("cinematic drama still, late afternoon after a funeral in a small East Asian town, a "
                     "beautifully dressed young woman sits alone on a plastic chair outside an old family "
                     "house, still wearing formal black clothes, everyone else has already left, dozens of "
                     "empty chairs remain scattered behind her, a white funeral flower has fallen onto the "
                     "wet ground, through the open doorway an elderly woman quietly removes framed "
                     "photographs from the altar, the young woman holds a set of house keys but does not "
                     "move, autumn wind lifting the edge of her black coat, pale overcast sky, muted colors, "
                     "50mm lens, layered composition through doorway and foreground objects, natural light, "
                     "realistic skin, subtle 35mm grain, no dramatic crying, restrained grief, silence after "
                     "a major life event, visual storytelling, cinematic realism"),
        },
        {
            "name": "战火废城·凌晨独行（战争片）",
            "text": ("cinematic war drama still, a lone exhausted young man walking through an abandoned "
                     "European town at 3 a.m., seen from far behind, tiny human figure surrounded by enormous "
                     "ruined buildings, orange fire burning inside distant windows while white signal flares "
                     "slowly fall through the black sky, wet cobblestone reflecting fire and moonlight, thick "
                     "smoke drifting across the street, one overturned bicycle in foreground, his coat torn "
                     "and muddy, shoulders lowered but still moving forward, no heroic pose, extreme depth, "
                     "28mm lens, realistic practical firelight, volumetric smoke, slight motion blur, subtle "
                     "anamorphic bloom, film grain, overwhelming scale, loneliness and determination"),
        },
    ],
    "漫剧": [
        {
            "name": "仙子·金树满月（端茶）",
            "text": ("High-end Chinese fantasy cinematic CG, an elegant eastern fairy seated beside a glowing "
                     "golden sacred tree beneath the full moon, elaborate black updo with gilded phoenix "
                     "crown, dangling hair ornaments and golden tassels, eyes gently closed, serene and distant "
                     "expression. She holds a celadon teacup in one hand while the other hand is raised "
                     "delicately among the branches. Luxurious black-gold and ivory ceremonial hanfu with "
                     "intricate gilded floral embroidery, metallic ornaments, layered sleeves and flowing silk "
                     "drapery. A radiant golden tree fills the left side with sparkling warm bokeh, while a "
                     "huge cool-white full moon glows against the deep blue night sky on the upper right, with "
                     "crimson ribbons crossing the distant background. Medium close-up, slightly low angle, "
                     "shallow depth of field, strong contrast between warm golden tree light and cool "
                     "moonlight, luminous highlights tracing hair, jewelry, embroidery and leaves, soft bloom, "
                     "cinematic halation, ethereal atmosphere, premium AAA Eastern fantasy character CG."),
        },
        {
            "name": "仙子·金树斜倚（慵懒）",
            "text": ("Chinese fantasy CG portrait of a young celestial maiden reclining lazily beneath a "
                     "radiant golden tree, eyes peacefully closed, cheek resting against one hand while the "
                     "other holds a pale celadon teacup. Soft loose bangs, ornate gilded crown, long tassels, "
                     "delicate court dress with pink-gold floral embroidery, intricate metallic shoulder "
                     "ornaments and gilded sleeve details. A huge semi-translucent golden-red carved fan or "
                     "wing-like ornament dominates the right side, covered in elaborate filigree patterns and "
                     "luminous gilded reliefs. Dense golden foliage creates glowing bokeh on the left, while a "
                     "softly blurred full moon floats high in the background. 85mm portrait lens, medium "
                     "close-up, extremely shallow depth of field, soft bloom and cinematic glow, dreamy, "
                     "luxurious, Chinese fantasy CG."),
        },
        {
            "name": "中秋月宫·华服贵女",
            "text": ("peaceful Mid-Autumn palace fantasy, premium Japanese-inspired aesthetic. Mid Autumn "
                     "moonlit scene. Breathtakingly beautiful young adult Chinese noblewoman, early twenties, "
                     "exquisite classical features, luminous fair skin, rose red lips, elaborate black court "
                     "updo with gold ornaments and dangling tassels. Seated gracefully among dense golden "
                     "osmanthus branches, holding a small celadon teacup, face turned slightly left, eyes "
                     "peacefully closed, chin gently lifted. Magnificent court robes of heavy ivory silk and "
                     "smoky blue floral brocade interwoven with champagne gold threads and apricot gold "
                     "blossoms. Broad blue and gold skirt panels sweep diagonally in flowing waves. Long ivory "
                     "sleeves and translucent vermilion embroidered shawl cascade right. Abundant golden "
                     "foliage fills the left with sparkling highlights against deep blue shadows. Upper right: "
                     "crisp silver white full moon with lavender gray lunar markings. Warm gold foliage, "
                     "luminous ivory, smoky blue silk, restrained vermilion accents. Delicate warm facial "
                     "light, cool midnight blue sky, rich bronze shadows, serene celestial grandeur."),
        },
    ],
    "场景": [
        {
            "name": "地下悬崖长廊·聊斋古城",
            "text": ("Cinematic medium shot through an extremely long ancient Chinese wooden corridor carved "
                     "into a gigantic underground cliff interior. Massive vermilion columns and dark wooden "
                     "beams fill the foreground, ornate carved brackets, weathered lacquer, rows of glowing red "
                     "lanterns receding into the distance, rainwater dripping from curved roof edges. Beyond "
                     "open railings, a vast subterranean city visible through blue mist, countless tiny orange "
                     "lights on distant buildings, enormous rock formations enclosing the space like a natural "
                     "underworld. Strange Tales from a Chinese Studio atmosphere mysterious, uncanny, visually "
                     "magnificent. No religious imagery, no Buddhist architecture, no celestial palace, no "
                     "creatures. Only one single distant anonymous figure walking at the far end. Strong one "
                     "point perspective with off center composition, foreground architecture dominating, deep "
                     "vanishing point. Saturated red lacquer, glowing amber, deep blue green shadows, luminous "
                     "cyan mist, wet reflective textures, atmospheric depth. Realistic aged ancient Chinese "
                     "construction, intricate carved wood. Photorealistic cinematic fantasy, subtle 35mm grain, "
                     "ARRI Alexa, HDR, 8K, masterpiece."),
        },
        {
            "name": "废弃戏台·地下古城",
            "text": ("Cinematic medium shot of an abandoned traditional Chinese opera stage hidden in an "
                     "underground ancient city. Stage built from weathered dark timber and aged vermilion "
                     "lacquer, partially collapsed carved roof, torn crimson curtains, faded theatrical "
                     "ornaments and wooden props scattered across empty stage, extinguished paper lanterns "
                     "hanging unevenly from eaves. One warm lantern still glowing, casting amber reflection "
                     "across a narrow underground river in the foreground. Wet black stone, moss, drifting "
                     "mist. Ancient wooden buildings climbing cavern walls, distant red lanterns and tiny "
                     "windows suggesting a vast subterranean city, stone bridge disappearing into blue gray "
                     "haze. No people, performers, animals, Buddhist elements, gods, statues, or heavenly "
                     "atmosphere. Strange Tales from a Chinese Studio, eerie but beautiful, mysterious Chinese "
                     "folklore. Saturated vermilion red, deep teal blue, amber orange, muted gold. Low camera "
                     "near water surface, asymmetrical composition, stage on one side, deep negative space, "
                     "atmospheric perspective, volumetric mist, wet reflective textures, peeling lacquer, "
                     "intricate details. Ultra photorealistic, 8K, HDR, cinematic masterpiece."),
        },
        {
            "name": "水上悬浮古城·镜面湖",
            "text": ("Ancient Eastern city floating on a vast perfectly still black green lake, viewed from "
                     "just above the water surface. Hundreds of traditional wooden buildings on enormous stone "
                     "foundations rising directly from the water, multi level pavilions connected by narrow "
                     "wooden bridges, lower floors partially submerged and visible through the transparent dark "
                     "surface. Warm amber lanterns glowing beneath the waterline, vermilion doors and beams "
                     "reflected across the lake, deep emerald vegetation on submerged structures, enormous old "
                     "trees emerging from water supporting entire buildings in their branches. Strange pale "
                     "aquatic creatures with enormous distorted silhouettes moving beneath the surface. A long "
                     "elegant lantern-lit boat passing between buildings. Distant architecture dissolving into "
                     "saturated cobalt blue mist. Enormous curved stone bridges reflected upside down. No clear "
                     "horizon city appears to extend above and below the surface. 32mm lens, medium wide "
                     "cinematic framing, large architectural masses cropped by frame edges, strong foreground "
                     "reflections. Deep cobalt, emerald, turquoise, vermilion, amber, muted violet palette. "
                     "Soft moonlike ambient light mixed with warm lantern glow. Physically accurate wet wood "
                     "stone, moss, fabric. Subtle ripples, floating particles, cinematic global illumination, "
                     "35mm film grain, 8K HDR photorealistic quality. No protagonist, no religious architecture, "
                     "no modern elements."),
        },
        {
            "name": "地下溶洞剧场·巨兽尾影",
            "text": ("Ancient Eastern theater inside a vast subterranean cavern. Enormous weathered wooden "
                     "opera stage built against a natural limestone wall. Intricate vermilion beams, turquoise "
                     "painted carvings, hundreds of small amber lanterns surrounding the empty stage. Faded "
                     "colorful silk curtains hanging motionless. Behind the stage, an enormous irregular rock "
                     "opening leads into a deeper cavern. Strange turquoise mineral veins glowing subtly in "
                     "stone. Brilliant emerald moss on lower walls. Narrow underground stream passing beneath "
                     "the stage. Empty wooden seats disappearing into darkness. One tiny human silhouette near "
                     "the entrance for scale only. No audience, no performers. An enormous unknown creature "
                     "partially concealed behind the rock opening - only a long segmented tail visible, species "
                     "indeterminate. Deep cobalt blue atmosphere, saturated turquoise, emerald, vermilion, "
                     "amber gold, subtle violet. Mysterious but not oppressive. Medium cinematic shot, 50mm "
                     "lens, camera slightly below stage. Enormous foreground stone lower left, stage pushed "
                     "right, strong asymmetry, diagonal roofline, partially obstructed view, large negative "
                     "space around cavern opening. Layered foreground rock, middle ground stage, background "
                     "cavern. Volumetric underground mist. Realistic aged timber, painted wood, fabric, stone, "
                     "moss, lantern illumination. Physically accurate materials, cinematic global illumination, "
                     "subtle 35mm film grain, photorealistic, 8K HDR, vibrant cinematic grading. No sky, "
                     "sunlight, religious imagery, sacred animals, or modern elements."),
        },
    ],
}

# ---------------------------------------------------------------- MJ 独立风格模块
# 单一数据源：左区风格库「MJ风格」大类 与 独立 MJ 面板 都从这里读取，
# 保证两处内容永远同步。人物 = 客户 docx 真人7 + 漫剧3（原文逐字）；
# 场景 = 客户 docx 场景4（原文逐字）；道具 = 按 docx 文风整理的道具提示词。
PROP_PROMPTS = [
    {
        "name": "仙侠长剑·霜寒神兵（冷蓝反光）",
        "text": ("Cinematic prop product shot of an ancient Chinese immortal hero's long sword, "
                 "full blade laid diagonally across a dark weathered stone slab. Slide-shaped steel "
                 "blade with fine frost-blue gradient temper lines, razor sharp edge catching a cold "
                 "rim light, intricate silver cloud and mountain engraving along the fuller, a small "
                 "jade pommel with braided crimson silk tassel. Faint blue glowing runes etched into "
                 "the blade surface, tiny ice particles drifting around the guard. Low angle close-up, "
                 "shallow depth of field, deep charcoal background with soft mist, rim lighting from "
                 "upper left, cool blue and warm amber contrast, photorealistic metal reflections, "
                 "ARRI Alexa 35, 85mm macro lens, ultra detailed 8K, physically based rendering. "
                 "Negative Prompt: cartoon, anime, 3D render, plastic texture, modern objects, text, "
                 "watermark, blurry, deformed blade, extra edges"),
    },
    {
        "name": "古风玉佩·缠金珐琅（静物微距）",
        "text": ("Cinematic macro still life of an ancient Chinese jade pendant ornament, centrally "
                 "composed on muted dark silk fabric. Translucent celadon green jade carved into a "
                 "cloud-and-dragon motif, fine natural stone veins and subtle internal fractures, "
                 "wrapped with thin gilded filigree wire and tiny red coral beads, a hand-knotted "
                 "deep crimson silk cord. Soft window light from upper left, gentle golden rim light "
                 "along the jade edge, shallow depth of field, creamy bokeh, dust motes in the light "
                 "beam. 100mm macro lens look, museum artifact photography, ultra realistic texture, "
                 "subtle 35mm film grain, warm neutral grading, photorealistic 8K. "
                 "Negative Prompt: modern jewelry, plastic, glass fake jade, oversaturated, text, "
                 "watermark, harsh flash, blurry, extra strings"),
    },
    {
        "name": "青瓷茶具·江南案头（自然窗光）",
        "text": ("Cinematic still life of a traditional Jiangnan tea set arranged on an aged wooden "
                 "tea table near a lattice window. A celadon glazed teapot and three small tea cups "
                 "with crackle glaze, faint steam rising from warm tea, a bamboo tea scoop and a "
                 "small ceramic water jar beside them. Soft afternoon window light casting delicate "
                 "lattice shadows across the table, dust particles glowing in the light, weathered "
                 "wood grain, a single sprig of green leaves. Muted natural palette, calm meditative "
                 "mood, shallow depth of field, 50mm lens, Canon EOS R5, documentary product "
                 "photography, ultra realistic, subtle film grain, no people, no text, no watermark, "
                 "no modern objects"),
    },
    {
        "name": "鎏金宫灯·夜色微光（悬浮道具）",
        "text": ("Cinematic product shot of an ornate ancient Chinese palace lantern floating in a "
                 "dark night void. Octagonal carved wooden frame with gilded cloud motifs, crimson "
                 "silk panels glowing warm amber from within, dangling gold tassels and small jade "
                 "pendants swaying gently. Intricate carved brackets, peeling aged lacquer texture, "
                 "warm lantern light spilling onto the surrounding darkness, faint floating embers, "
                 "soft volumetric glow, deep blue-black background. Medium close-up, slight low "
                 "angle, shallow depth of field, 50mm lens, ARRI Alexa, high-end Chinese fantasy "
                 "game prop render, physically based rendering, ultra detailed 8K, photorealistic. "
                 "Negative Prompt: modern electric lamp, neon, text, watermark, overexposed, plastic, "
                 "cartoon, deformed frame"),
    },
]


def _build_mj_styles():
    """按 人物/场景/道具 三类构造风格条目（docx 原文逐字复用）。"""
    styles = {"人物": [], "场景": [], "道具": []}
    for it in PROMPTS["真人"] + PROMPTS["漫剧"]:
        styles["人物"].append({
            "name": "【MJ风格·人物】" + it["name"], "remark": it["text"],
            "source": "客户docx原文"})
    for it in PROMPTS["场景"]:
        styles["场景"].append({
            "name": "【MJ风格·场景】" + it["name"], "remark": it["text"],
            "source": "客户docx原文"})
    for it in PROP_PROMPTS:
        styles["道具"].append({
            "name": "【MJ风格·道具】" + it["name"], "remark": it["text"],
            "source": "MJ整理"})
    return styles


MJ_STYLES = _build_mj_styles()
MJ_CATS = ["人物", "场景", "道具"]


def mj_style_list():
    """扁平风格列表，供左区风格库注入（id/name/remark 结构与 styles.json 一致）。"""
    out = []
    for cat in MJ_CATS:
        for i, it in enumerate(MJ_STYLES[cat], 1):
            out.append({"id": "mj-%s-%02d" % (cat, i),
                        "name": it["name"], "remark": it["remark"]})
    return out


# ---------------------------------------------------------------- MJ 词库
WORDS = {
    "镜头景别": [
        "close-up shot 特写", "extreme close-up 极特写", "macro 微距",
        "medium shot 中景", "full-body shot 全身", "wide establishing shot 远景建立镜头",
        "low angle 低角度仰拍", "high angle 俯拍", "bird's-eye view 鸟瞰",
        "aerial / drone shot 航拍", "dutch angle 斜角", "35mm / 50mm / 85mm lens look 镜头焦段",
        "fisheye 鱼眼", "tilt-shift 移轴", "shallow depth of field 浅景深",
        "deep focus 全景深", "bokeh 奶油散景", "rule of thirds 三分法",
        "centered / symmetrical composition 居中/对称", "negative space 留白",
        "leading lines 引导线", "framing 框架构图",
    ],
    "光线": [
        "golden hour lighting 黄金时刻暖光", "blue hour 蓝调时刻", "overcast soft lighting 阴天柔光",
        "harsh midday sunlight 正午硬光", "moonlight 月光冷调", "fog diffusion / misty 雾气漫射",
        "Rembrandt lighting 伦勃朗光", "rim lighting / backlit 轮廓光", "neon lighting 霓虹光",
        "dramatic chiaroscuro 强明暗对比", "volumetric lighting / god rays 体积光/丁达尔",
        "studio softbox lighting 影棚柔光", "high-key lighting 高调明亮",
        "warm backlight 暖色逆光", "soft window light 柔和窗光",
    ],
    "风格媒介": [
        "cinematic photography 电影摄影", "editorial photography 杂志大片",
        "documentary photography 纪实摄影", "studio portrait 影棚肖像",
        "photorealistic / hyperrealistic 超写实", "35mm film grain 胶片颗粒",
        "concept art 概念艺术", "digital painting 数字绘画", "oil painting 油画",
        "watercolor illustration 水彩", "anime style / cel shading 动漫赛璐璐",
        "octane render / unreal engine 5 照片级3D", "matte painting 绘景",
        "isometric illustration 等距插画", "pixel art 像素风", "artstation quality 高精度",
    ],
    "色彩氛围": [
        "teal shadows and warm highlights 青橙调", "muted colors 低饱和", "vibrant 鲜艳",
        "pastel 柔和粉彩", "monochromatic 单色", "moody 氛围感", "ethereal 空灵",
        "otherworldly 超现实", "dreamy 梦幻", "epic cinematic 史诗电影感",
        "sentimental / restrained grief 克制情绪", "warm gold and cool blue contrast 冷暖对比",
    ],
}

# ---------------------------------------------------------------- MJ 配方骨架
RECIPES = [
    ("人物肖像", "portrait of [人物描述], soft window light from left, shallow depth of field, "
                 "85mm lens look, natural skin texture --ar 3:4"),
    ("电商产品图", "[产品] product photography, on minimal stone pedestal, studio softbox lighting, "
                  "clean beige background, commercial shot, ultra sharp --ar 1:1"),
    ("公众号头图", "flat illustration of [主题概念], geometric shapes, limited palette of deep blue "
                 "and coral, generous negative space for text --ar 16:9"),
    ("概念场景/小说配图", "[场景] epic scale, volumetric god rays, matte painting style, "
                       "artstation quality --ar 21:9"),
    ("纪实电影感", "cinematic documentary scene, [人物+动作], natural afternoon sunlight, "
                 "dust particles visible in light, realistic skin, 35mm lens --ar 16:9"),
    ("中式奇幻CG", "High-end Chinese fantasy cinematic CG, [角色], elaborate hanfu, "
                 "golden tree and full moon, warm-cool contrast, soft bloom, AAA quality"),
]

# ---------------------------------------------------------------- MJ 参数速查（知识，非工具直接参数）
PARAMS = {
    "结构公式": "主体 → 场景/环境 → 光线 → 风格/媒介 → 构图 → --参数；越重要越靠前，参数统一放末尾",
    "常用参数": [
        "--ar 16:9 画幅（横16:9/竖9:16/方1:1/海报3:4）",
        "--v 8.2 版本（V8.2 为 2026-07 起默认）",
        "--stylize / --s 0-1000 风格化（日常100-250，越高压越低服从提示）",
        "--chaos / --c 0-100 四宫格差异（0稳定，30+找灵感）",
        "--seed 固定随机种子做 A/B 对照",
        "--no 排除元素（blur, text, watermark, extra fingers）",
        "--raw 减少默认美化（注意不是 --style raw，V8 已改）",
        "--sref + --sw 风格参考迁移色调/纹理/光影",
    ],
    "版本兼容": (
        "V8.1/8.2：不支持 --q、--cref/--cw、:: 多重权重；角色一致性改用 Edit 模型（最多4张参考图）；"
        "支持 --hd 原生2K。V7：用 --oref/--ow 做角色一致，支持 --q 2/4。V6/Niji6：--cref/--cw、:: 权重。"),
    "实操心法": (
        "① 单变量迭代：固定 seed，一次只改一个词；② 先定画幅再写描述；"
        "③ 光线词比风格词改变更大；④ 低 stylize 确认构图后再加；"
        "⑤ --no 是排除倾向非硬约束，要绝对没有须在正向写清留白。"),
    "负面清单": "blur, text, watermark, signature, deformed, extra fingers, fused fingers, low quality, oversaturated",
}


def all_text(group=None):
    """取某组（或全部）提示词的拼接文本，供复制。"""
    groups = [group] if group else list(PROMPTS)
    out = []
    for g in groups:
        for item in PROMPTS.get(g, []):
            out.append("[%s·%s]\n%s" % (g, item["name"], item["text"]))
    return "\n\n".join(out)


if __name__ == "__main__":
    n = sum(len(v) for v in PROMPTS.values())
    print("PROMPTS:", n, "条 | 真人", len(PROMPTS["真人"]),
          "漫剧", len(PROMPTS["漫剧"]), "场景", len(PROMPTS["场景"]))
    print("MJ_STYLES:", {c: len(v) for c, v in MJ_STYLES.items()},
          "| flat:", len(mj_style_list()))
    print("WORDS groups:", list(WORDS), "| RECIPES:", len(RECIPES))
