"""歌手演唱优化提升方案：从声域档案量化诊断到可执行的每日练习表。"""
from __future__ import annotations

from datetime import datetime

from ..analysis.comfort import note_name
from ..config import REPORTS_DIR, ensure_dirs
from ..io.profile_store import safe_name


def build_coaching_plan(profile: dict, save: bool = True) -> dict:
    a = profile.get("analysis", {})
    if not a.get("ok"):
        raise ValueError("声域档案不完整，请先完成采样分析")

    singer = profile.get("singer", "歌手")
    lo, hi = a["comfortable_midi"]
    span = round(hi - lo, 1)
    center = round((lo + hi) / 2)
    timbre = a.get("timbre") or {}
    passaggio = a.get("passaggio") or {}
    pass_name = passaggio.get("name", "未明显检出")
    stability_vals = [v["stability"] for v in a.get("per_note", {}).values()]
    avg_stability = round(sum(stability_vals) / max(1, len(stability_vals)), 3)
    cents_vals = [v["cents_std"] for v in a.get("per_note", {}).values()]
    worst_cents = sorted(
        ((v["cents_std"], k, v["share"]) for k, v in a.get("per_note", {}).items()),
        reverse=True,
    )[:3]
    endurance = float(timbre.get("longest_stable_phrase_sec") or 0.0)
    mean_err = float(timbre.get("mean_pitch_error_cents") or (sum(cents_vals) / max(1, len(cents_vals))))
    keys = [k["key"] for k in (a.get("recommended_keys") or [])[:3]]
    risky = [v["name"] for v in a.get("per_note", {}).values() if v["label"] in ("吃力", "危险")]

    actions = []
    # 1 换声区
    if passaggio.get("midi") is not None:
        pm = passaggio["midi"]
        actions.append({
            "id": "passaggio",
            "priority": "high",
            "category": "换声区",
            "title": f"把 {note_name(pm - 2)}–{note_name(pm + 2)} 练成无缝过渡",
            "detail": f"换声点约在 {pass_name}（不稳定度 {passaggio.get('instability')}）。"
                      "用唇颤音从舒适中音滑过这个区间，不冲高、不加音量，让声带自己换挡。",
            "exercise": "唇颤音「嗯——」5 度上行再下行，3 组 × 5 次；每天 4 分钟。破音就退 1 个半音重来。",
        })
    # 2 音准
    if worst_cents and worst_cents[0][0] > 25:
        notes = "、".join(f"{k}({c:.0f}音分)" for c, k, _ in worst_cents)
        actions.append({
            "id": "intonation",
            "priority": "high",
            "category": "音准",
            "title": "针对最容易飘的三个音做单音校准",
            "detail": f"波动最大的半音：{notes}。平均音准偏差约 {mean_err:.0f} 音分。",
            "exercise": "钢琴/调音器给标准音，先听 2 秒再轻声模仿，每个音 3 次 × 2 组；只求准，不求响。",
        })
    # 3 气息耐力
    target_sec = max(6.0, round((endurance or 3.0) * 1.3, 1))
    actions.append({
        "id": "endurance",
        "priority": "mid",
        "category": "气息",
        "title": f"把稳定长音从 {endurance or '待测'} 秒拉到 {target_sec} 秒",
        "detail": "乐句长度应匹配气息耐力；长音抖或尾音发虚，多半是气息支撑不够而非音域不够。",
        "exercise": f"在 {note_name(center)} 附近发「嘶——」匀速呼气，记录秒数，每天 3 次；"
                    f"再用同样气息唱「啊——」，目标 {target_sec} 秒不晃。",
    })
    # 4 核心音区
    actions.append({
        "id": "core",
        "priority": "mid",
        "category": "音色",
        "title": f"巩固核心区 {note_name(center - 3)}–{note_name(center + 3)} 的松弛感",
        "detail": f"当前舒适区 {a['comfortable_range']}（跨 {span} 个半音），平均稳定度 {avg_stability:.0%}。"
                  "把最常唱的音练到「轻而不虚」，比硬扩高音更划算。",
        "exercise": "五声音阶上下行，每音 1 拍，先 mp 再 mf；每天 3 遍，录下来听尾音是否发紧。",
    })
    # 5 选曲与移调
    actions.append({
        "id": "repertoire",
        "priority": "high",
        "category": "选曲",
        "title": "按舒适区重新定调，别硬顶原调",
        "detail": f"优先从 {keys[0] if keys else '推荐调性'} 起稿；{a.get('transpose_hint', '')}"
                  + (f" 暂避持续停留在 {', '.join(risky[:6])} 等高风险音。" if risky else ""),
        "exercise": "挑一首常唱的歌，用移调工具试 ±2~5 个半音，找到副歌最高音刚好落在 "
                    f"{note_name(int(hi) - 2)} 附近的位置，记为本人的「演出调」。",
    })
    # 6 护嗓
    actions.append({
        "id": "care",
        "priority": "low",
        "category": "护嗓",
        "title": "练前轻声热身，破音当天不反复硬顶",
        "detail": "高音破一次是信号，不是不够努力；连唱高音段建议每 2 句留一次换气。",
        "exercise": "练前 3 分钟闭口哼鸣 + 肩颈放松；练后 2 分钟用舒适区最低音轻滑收声。",
    })

    daily_plan = [
        {"min": 3, "name": "热身", "content": f"闭口哼鸣 + {note_name(center - 2)} 附近轻声滑音"},
        {"min": 4, "name": "换声区", "content": "唇颤音跨过 " + (pass_name if passaggio else "中高音过渡")},
        {"min": 4, "name": "音准", "content": "标准音跟唱 3 个易飘半音"},
        {"min": 3, "name": "气息", "content": f"「嘶——」与「啊——」长音，目标 {target_sec} 秒"},
        {"min": 1, "name": "放松", "content": "低音轻滑收声，不说话 1 分钟"},
    ]

    targets = [
        f"换声区 {pass_name} 附近稳定度提升 20%（4–6 周）",
        f"稳定长音从 {endurance or '待测'} 秒提升到 {target_sec} 秒（4 周）",
        f"平均音准偏差收敛到 15 音分以内（当前约 {mean_err:.0f}）",
        f"演出曲目的副歌最高音锁定在 {note_name(int(hi) - 1)} 以下",
    ]

    md_lines = [
        f"# {singer} · 演唱优化提升方案",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}｜采样模式：{profile.get('mode')}",
        "",
        "## 一、现状速览",
        "",
        f"- 舒适音区：**{a['comfortable_range']}**（可用区 {a['usable_range']}，跨 {span} 半音，中位 {note_name(center)}）",
        f"- 换声点：**{pass_name}**｜平均稳定度：**{avg_stability:.0%}**｜平均音准偏差：**约 {mean_err:.0f} 音分**",
        f"- 气息耐力：最长稳定长音 **{endurance or '待测'} 秒**",
        f"- 推荐调性：**{' / '.join(keys)}**",
        f"- 高风险音：{', '.join(risky) if risky else '未明显检出'}",
        "",
        "## 二、分项建议（按优先级）",
        "",
    ]
    for i, act in enumerate(actions, 1):
        md_lines += [
            f"### {i}. [{act['priority'].upper()}] {act['title']}（{act['category']}）",
            "",
            act["detail"],
            "",
            f"**怎么练**：{act['exercise']}",
            "",
        ]
    md_lines += ["## 三、每天 15 分钟训练表", "", "| 时长 | 环节 | 内容 |", "|---|---|---|"]
    for d in daily_plan:
        md_lines.append(f"| {d['min']} 分钟 | {d['name']} | {d['content']} |")
    md_lines += ["", "## 四、可量化目标", ""]
    for t in targets:
        md_lines.append(f"- {t}")
    md_lines.append("")

    plan = {
        "singer": singer,
        "diagnosis": {
            "comfortable_range": a["comfortable_range"],
            "usable_range": a["usable_range"],
            "span_semitones": span,
            "passaggio": pass_name,
            "avg_stability": avg_stability,
            "mean_pitch_error_cents": round(mean_err, 1),
            "endurance_sec": endurance or None,
            "recommended_keys": keys,
            "risky_notes": risky,
        },
        "actions": actions,
        "daily_plan": daily_plan,
        "targets": targets,
        "markdown": "\n".join(md_lines),
    }
    if save:
        ensure_dirs()
        path = REPORTS_DIR / f"{safe_name(singer)}-演唱提升方案.md"
        path.write_text(plan["markdown"], encoding="utf-8")
        plan["report_path"] = str(path)
    return plan
