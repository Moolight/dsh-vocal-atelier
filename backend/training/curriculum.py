"""分级练声课程库：面向完全不会发声的新手，白话教学 + 可量化达标判据。"""
from __future__ import annotations

LEVELS = [
    {"id": "L0", "name": "零基础 · 先让嗓子放松", "desc": "不会唱没关系，先把气、喉和耳朵准备好"},
    {"id": "L1", "name": "稳定发声 · 唱得平、唱得久", "desc": "不跑调、不破音、不憋气"},
    {"id": "L2", "name": "音准与换声 · 唱得准", "desc": "听得出差多少，过得了换声区"},
    {"id": "L3", "name": "乐句与表现 · 唱成一句歌", "desc": "换气、节奏、咬字连起来"},
]

CURRICULUM = [
    {
        "id": "l0_breath", "level": "L0", "title": "腹式呼吸与「嘶——」", "duration_min": 3,
        "why": "唱歌不是用嗓子硬顶，是靠气息托着。多数人一紧张就耸肩、憋气，声音立刻发抖。",
        "steps": [
            "站直或坐直，一只手放胸口，一只手放肚子。",
            "用鼻子慢慢吸气，只让肚子鼓起来，胸口尽量不动。",
            "嘴巴微张开，发「嘶——」均匀往外吐气，尽量别忽强忽弱。",
            "能撑到 8 秒就算过关，每天 3 次。",
        ],
        "mistakes": ["吸气耸肩", "一口气猛吐完", "憋得脸发红"],
        "target_type": "breath", "target_note": None, "target_hz": None,
        "criteria": {"min_stable_sec": 4.0, "max_break_ratio": 0.35},
        "tip": "这段几乎不靠音高，主要听气息是否连续、有没有断口。",
    },
    {
        "id": "l0_relax", "level": "L0", "title": "松开下巴和喉部", "duration_min": 3,
        "why": "喉咙一紧，高音就挤、低音就闷。先学会「不费力地出声」。",
        "steps": [
            "轻轻左右转头、活动下巴，像打哈欠那样让喉咙自然打开。",
            "闭着嘴发「嗯——」，感受鼻梁和嘴唇有一点震动。",
            "音量只要别人刚好听得见，千万别用力。",
            "持续 4–6 秒，重复 3 次。",
        ],
        "mistakes": ["下巴往前伸", "用力夹紧喉咙", "一上来就大声"],
        "target_type": "hum", "target_note": None, "target_hz": None,
        "criteria": {"min_stable_sec": 3.0, "max_cents_std": 65.0},
        "tip": "「嗯」比「啊」更容易放松，先找震动感，不用管好不好听。",
    },
    {
        "id": "l0_hum", "level": "L0", "title": "闭口哼鸣找自己的中音", "duration_min": 4,
        "why": "先找到「最不费力的那个音」，以后所有歌都围着它转。",
        "steps": [
            "点下面的标准音听两遍（C4，也就是钢琴中央 C）。",
            "闭嘴发「嗯——」，轻轻跟着那个高度哼，不用唱响。",
            "觉得太高就往下挪一点，太低就往上挪一点，找到最轻松的位置。",
            "稳住 4 秒，重复 3 次。",
        ],
        "mistakes": ["模仿别人音色", "硬追标准音高度", "憋着气哼"],
        "target_type": "match", "target_note": "C4", "target_hz": 261.63,
        "criteria": {"max_mean_abs_cents": 60.0, "min_stable_sec": 3.0},
        "tip": "目标是「靠近且不紧」，不是分毫不差；差一两个半音很正常。",
    },
    {
        "id": "l1_sustain", "level": "L1", "title": "「啊」长音不晃", "duration_min": 4,
        "why": "能稳住一个音，才算真正开始唱歌。晃多半是气不够，不是嗓子不行。",
        "steps": [
            "听 C4 标准音，轻轻用「啊」跟上去。",
            "保持同样音量唱 4 秒，想象声音是一条平直的线。",
            "尾音别塌下去，也别越唱越紧。",
            "录一段给自己听，看系统报的音高抖动有多少。",
        ],
        "mistakes": ["越唱越响", "尾音往下掉", "中途换气"],
        "target_type": "sustain", "target_note": "C4", "target_hz": 261.63,
        "criteria": {"max_cents_std": 40.0, "min_stable_sec": 3.5, "max_mean_abs_cents": 45.0},
        "tip": "抖动超过 40 音分时，先退回「嘶——」练气息，再回来唱。",
    },
    {
        "id": "l1_slide", "level": "L1", "title": "滑音：让嗓子学会上下走", "duration_min": 4,
        "why": "不会滑音的人一换音就断、就破。滑一遍等于给声带做拉伸。",
        "steps": [
            "用「嗯——」从 comfortable 的中音慢慢往上滑 3 个半音。",
            "像坐电梯一样平滑，别一格一格蹦，也别冲。",
            "到顶后再慢慢滑回来，重复 3 次。",
            "全程不破音、不挤嗓子就算过关。",
        ],
        "mistakes": ["猛冲高音", "滑到一半断掉", "越滑越响"],
        "target_type": "slide", "target_note": None, "target_hz": None,
        "criteria": {"min_stable_sec": 2.0, "max_break_ratio": 0.30},
        "tip": "这一段看的是顺不顺，不是滑得多高。",
    },
    {
        "id": "l1_scale5", "level": "L1", "title": "五声音阶慢爬", "duration_min": 5,
        "why": "五声音阶几乎怎么唱都好听，最适合建立「音与音之间距离」的感觉。",
        "steps": [
            "依次听并跟唱 C4 → D4 → E4 → G4 → A4，每音约 1 秒。",
            "每个音都先用「嗯」找位置，再换成「啊」。",
            "再从上往下唱回来，重复 2 遍。",
            "重点：不清楚就慢一点，别赶拍子。",
        ],
        "mistakes": ["越往上越用力", "音与音之间跳着够", "只记住旋律没听音高"],
        "target_type": "range", "target_note": "C4–A4", "target_hz": None,
        "criteria": {"max_mean_abs_cents": 45.0, "max_break_ratio": 0.30},
        "tip": "系统会把你每个半音准不准列出来，专挑最飘的那个再练。",
    },
    {
        "id": "l1_dynamics", "level": "L1", "title": "轻 → 响 → 轻，音高别跑", "duration_min": 4,
        "why": "很多人一加大音量就跑调，是因为用喉咙使劲而不是加气息。",
        "steps": [
            "在 C4 上先轻轻唱 2 秒。",
            "2 秒内慢慢变响，再 2 秒慢慢收轻。",
            "像拉手风琴，音高始终在同一条线上。",
            "如果一响就偏高，说明该加气而不是加嗓子。",
        ],
        "mistakes": ["一响就冲高", "一轻就虚掉", "靠脖子发力"],
        "target_type": "sustain", "target_note": "C4", "target_hz": 261.63,
        "criteria": {"max_cents_std": 45.0, "min_stable_sec": 4.0},
        "tip": "响的时候若偏高，刻意把音量降一档再试。",
    },
    {
        "id": "l2_match", "level": "L2", "title": "单音对表：差几个音分一眼看清", "duration_min": 4,
        "why": "零基础最缺的是「我到底偏高还是偏低」的耳朵，这一课专门练这个。",
        "steps": [
            "听 C4 标准音 2 秒，立刻跟唱 3 秒。",
            "录下来看反馈：偏高就想象稍微叹口气，偏低就轻轻提一点笑肌。",
            "再唱一次，把平均偏差压到 25 音分以内。",
        ],
        "mistakes": ["靠硬挤把音顶上去", "不看反馈反复盲唱", "音准了但声音发紧"],
        "target_type": "match", "target_note": "C4", "target_hz": 261.63,
        "criteria": {"max_mean_abs_cents": 25.0, "min_stable_sec": 2.5},
        "tip": "25 音分大约是四分之一半音，人耳已经听得出「准」了。",
    },
    {
        "id": "l2_interval", "level": "L2", "title": "三度跳进：C4 → E4 不塌不高", "duration_min": 4,
        "why": "一跳音就跑，是新手最常见的问题。三度是最先该练稳的跳进。",
        "steps": [
            "听 C4 唱稳 1 秒，再听 E4。",
            "唱「C4—E4」，第二个音用同一个气息轻轻送上去，别猛顶。",
            "来回 4 次，看系统报的落点音分。",
        ],
        "mistakes": ["第二个音冲过头", "跳之前先吸气断掉", "用脖子把音拽上去"],
        "target_type": "range", "target_note": "C4–E4", "target_hz": None,
        "criteria": {"max_mean_abs_cents": 35.0, "max_break_ratio": 0.25},
        "tip": "跳音前先想好目标音的高度，再唱，别先出声再找。",
    },
    {
        "id": "l2_passaggio", "level": "L2", "title": "换声区平滑过渡", "duration_min": 5,
        "why": "真声换假声那一两下最容易发虚，学会「不硬顶」就能少破很多音。",
        "steps": [
            "用唇颤音（嘴唇放松打嘟噜）从 A3 慢慢滑到 D4。",
            "经过 B3 / C4 附近时故意放轻，让声音自己换挡。",
            "滑回来再重复 3 次。",
        ],
        "mistakes": ["到换声点突然加力", "屏住气硬冲", "干脆不唱直接跳过去"],
        "target_type": "slide", "target_note": "A3–D4", "target_hz": None,
        "criteria": {"max_break_ratio": 0.28, "min_stable_sec": 2.0},
        "tip": "破一次不算失败，关键是下一次能不能更轻地过去。",
    },
    {
        "id": "l3_phrase", "level": "L3", "title": "一句歌与换气点", "duration_min": 5,
        "why": "单音稳了，还要连成一句；不会换气，再好的音也会在句尾塌掉。",
        "steps": [
            "选一句熟悉的歌词（4–8 秒），先念一遍找换气位置。",
            "用舒服的音高轻轻唱出来，句中不硬断。",
            "录下来看「最长稳定段」与「断音比例」。",
        ],
        "mistakes": ["一句话里气用光", "每个字都重新发力", "句尾越唱越轻到没声"],
        "target_type": "phrase", "target_note": None, "target_hz": None,
        "criteria": {"min_stable_sec": 3.0, "max_break_ratio": 0.30},
        "tip": "先念后唱，念的时候就把气口定好。",
    },
    {
        "id": "l3_rhythm", "level": "L3", "title": "节奏与咬字", "duration_min": 5,
        "why": "唱得像说话或赶拍，多半是字没落在拍子上。",
        "steps": [
            "打开节拍器或轻点脚，每拍一个字念歌词。",
            "保持同样节奏轻轻唱，字头清楚、字尾别拖泥带水。",
            "录 8–10 秒，听自己有没有抢拍或含糊。",
        ],
        "mistakes": ["抢拍", "咬字太紧像念稿", "辅音把音高带跑"],
        "target_type": "phrase", "target_note": None, "target_hz": None,
        "criteria": {"max_break_ratio": 0.32, "min_stable_sec": 2.5},
        "tip": "这一课主要靠自己回听，系统给稳定度与断音参考。",
    },
    {
        "id": "l3_song", "level": "L3", "title": "唱完整一段副歌", "duration_min": 6,
        "why": "把前面所有东西合起来，在真实歌曲里检验。",
        "steps": [
            "选一首你喜欢的歌，只唱副歌 20–30 秒。",
            "别追求高音，优先把每一句唱稳、唱清楚。",
            "看综合评分，再回头补最弱的那一项。",
        ],
        "mistakes": ["一开始就挑最难的歌", "硬顶不属于自己的高音", "只听不透只能量"],
        "target_type": "song", "target_note": None, "target_hz": None,
        "criteria": {"max_cents_std": 55.0, "max_break_ratio": 0.35, "min_stable_sec": 3.0},
        "tip": "唱完这一步，再去做「简单采样」定自己的舒适区，顺序才对。",
    },
]


def get_curriculum() -> dict:
    return {"levels": LEVELS, "lessons": CURRICULUM}


def get_lesson(lesson_id: str) -> dict | None:
    return next((x for x in CURRICULUM if x["id"] == lesson_id), None)


def next_lesson(lesson_id: str) -> dict | None:
    ids = [x["id"] for x in CURRICULUM]
    if lesson_id not in ids:
        return CURRICULUM[0]
    i = ids.index(lesson_id)
    return CURRICULUM[i + 1] if i + 1 < len(ids) else None
