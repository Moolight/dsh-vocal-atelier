"""生成公开分享素材：二维码、朋友圈/QQ空间海报、落地页。"""
from __future__ import annotations

import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "share"
OUT.mkdir(exist_ok=True)

REPO = "https://github.com/Moolight/dsh-vocal-atelier"
RELEASE = "https://github.com/Moolight/dsh-vocal-atelier/releases/tag/v1.4.0"
DOWNLOAD = "https://github.com/Moolight/dsh-vocal-atelier/releases/download/v1.4.0/VocalAtelier-1.4.0-win-x64.zip"
SITE = "https://moolight.github.io/dsh-vocal-atelier/"
VERSION = "v1.4.0"

UA = {"User-Agent": "Mozilla/5.0"}
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


def fetch(url: str, dst: Path) -> None:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        dst.write_bytes(r.read())


def qr(url: str, name: str, size: int = 320) -> Path:
    dst = OUT / name
    import urllib.parse
    api = "https://api.qrserver.com/v1/create-qr-code/?size=%dx%d&margin=8&data=%s" % (
        size, size, urllib.parse.quote(url, safe=""))
    fetch(api, dst)
    return dst


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def rounded(draw: ImageDraw.ImageDraw, box, r, fill, outline=None, width=1) -> None:
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_width: int) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=fnt) <= max_width:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def make_poster(size: tuple[int, int], qr_repo: Path, qr_release: Path, name: str) -> Path:
    W, H = size
    img = Image.new("RGB", (W, H), "#0a1220")
    d = ImageDraw.Draw(img, "RGBA")
    # 渐变背景
    for y in range(H):
        t = y / H
        c = (int(9 + 10 * t), int(16 + 20 * t), int(28 + 26 * t))
        d.line([(0, y), (W, y)], fill=c)
    # 网格
    for x in range(0, W, 48):
        d.line([(x, 0), (x, H)], fill=(120, 180, 220, 14), width=1)
    for y in range(0, H, 48):
        d.line([(0, y), (W, y)], fill=(120, 180, 220, 14), width=1)
    # 光晕
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([W - 360, -180, W + 140, 320], fill=(80, 200, 245, 36))
    gd.ellipse([-160, H - 360, 260, H + 80], fill=(140, 120, 245, 28))
    img = Image.alpha_composite(img.convert("RGBA"), glow)
    d = ImageDraw.Draw(img, "RGBA")

    pad = 68 if W > 900 else 56
    y = pad if H > 1200 else 48
    d.text((pad, y), "开源 · 本地优先", font=font(26, True), fill="#7fe0f2")
    y += 48
    d.text((pad, y), "声域工坊", font=font(84 if H > 1200 else 70, True), fill="#f2f8fd")
    y += 104 if H > 1200 else 86
    d.text((pad, y), "Vocal Atelier " + VERSION, font=font(34, True), fill="#8bd7ef")
    y += 62
    lines = ["量出你嗓子真正舒服的音区，", "再让作曲、作词、编曲都围着它转。"]
    for ln in lines:
        d.text((pad, y), ln, font=font(32), fill="#cfe2f2")
        y += 46

    y += 18
    feats = [
        ("零基础练声纠错", "13 课练声路径，录一段就告诉你偏高/偏低、气够不够、下一步练什么"),
        ("声域报告", "半音热力图、换声点、推荐调性与移调建议"),
        ("分部件词曲编", "作曲 / 作词 / 编曲 / 演唱独立重生成，支持原伴奏改词"),
        ("可选大模型", "本地 Qwen 按设备下载，或接 OpenAI 兼容 API；带 token 用量与余额"),
        ("可唱、可导出", "多轨 MIDI / MusicXML / LRC / SRT / WAV·FLAC·MP3 / Reaper 工程"),
    ]
    card_w = W - pad * 2
    card_h = 92 if H > 1200 else 78
    gap = 14 if H > 1200 else 10
    for title, desc in feats:
        rounded(d, [pad, y, pad + card_w, y + card_h], 16, (20, 36, 54, 190), (52, 86, 112, 180), 1)
        d.text((pad + 24, y + 14), title, font=font(25 if H > 1200 else 22, True), fill="#9be6f7")
        d.text((pad + 24, y + 48 if H > 1200 else y + 42), desc, font=font(18 if H > 1200 else 16), fill="#a9c1d6")
        y += card_h + gap

    # 使用路径条
    y += 8
    band_h = 92 if H > 1200 else 74
    rounded(d, [pad, y, pad + card_w, y + band_h], 16, (16, 42, 58, 210), (60, 130, 160, 170), 1)
    d.text((pad + 24, y + 14), "使用路径", font=font(20 if H > 1200 else 17, True), fill="#7fe0f2")
    d.text((pad + 24, y + 46 if H > 1200 else y + 40), "练声 → 采样 → 声域报告 → 词曲编 → 导出",
           font=font(22 if H > 1200 else 18, True), fill="#e2f2fb")

    # 二维码区
    qy = H - (250 if H > 1200 else 214)
    rounded(d, [pad, qy, W - pad, H - pad + 20], 20, (14, 27, 42, 220), (52, 86, 112, 180), 1)
    qsize = 140 if H > 1200 else 118
    q1 = Image.open(qr_repo).convert("RGB").resize((qsize, qsize))
    q2 = Image.open(qr_release).convert("RGB").resize((qsize, qsize))
    img.paste(q1, (pad + 24, qy + 20))
    img.paste(q2, (pad + 24 + qsize + 40, qy + 20))
    d.text((pad + 24, qy + 20 + qsize + 4), "开源仓库", font=font(15), fill="#9db8cd")
    d.text((pad + 24 + qsize + 40, qy + 20 + qsize + 4), "发布页 / 下载", font=font(15), fill="#9db8cd")
    tx = pad + 24 + qsize * 2 + 80
    d.text((tx, qy + 24), "扫码访问开源仓库", font=font(22 if H > 1200 else 19, True), fill="#e8f4fb")
    d.text((tx, qy + 58), "github.com/Moolight/", font=font(17 if H > 1200 else 14), fill="#9db8cd")
    d.text((tx, qy + 82), "dsh-vocal-atelier", font=font(17 if H > 1200 else 14), fill="#9db8cd")
    d.text((tx, qy + 118), "Windows x64 · 桌面端 " + VERSION, font=font(17 if H > 1200 else 14), fill="#7fe0f2")
    d.text((tx, qy + 144), "发布页可下载干净版 ZIP", font=font(16 if H > 1200 else 13), fill="#9db8cd")
    d.text((pad, H - pad - 4), "开源仓库：github.com/Moolight/dsh-vocal-atelier", font=font(15), fill="#6f8ca5")
    img.convert("RGB").save(OUT / name, quality=95)
    return OUT / name


def main() -> None:
    qr_repo = qr(REPO, "qr_repo.png")
    qr_release = qr(RELEASE, "qr_release.png", 320)
    make_poster((1080, 1440), qr_repo, qr_release, "poster_moments_1080x1440.png")
    make_poster((1080, 1080), qr_repo, qr_release, "poster_qqzone_1080x1080.png")

    # 落地页
    html = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>声域工坊 Vocal Atelier</title>
<style>
body{{margin:0;background:#0a1220;color:#e9f2fa;font:16px/1.7 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}}
.wrap{{max-width:860px;margin:0 auto;padding:32px 20px 60px}}
h1{{font-size:34px;margin:0 0 6px}} .sub{{color:#8bd7ef;font-size:15px;margin-bottom:22px}}
img{{width:100%;border-radius:16px;border:1px solid #243c52;box-shadow:0 18px 50px rgba(0,0,0,.35)}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:22px 0}}
a.btn{{display:block;text-align:center;padding:14px 16px;border-radius:12px;text-decoration:none;font-weight:600}}
a.primary{{background:#6cc7e8;color:#06131d}} a.secondary{{background:#12283a;color:#cfe8f7;border:1px solid #2c566e}}
.card{{background:#111d2b;border:1px solid #243c52;border-radius:16px;padding:20px;margin:16px 0}}
ul{{margin:8px 0 0 18px;padding:0}} li{{margin:4px 0}}
.qr{{display:flex;gap:22px;align-items:center;flex-wrap:wrap;margin-top:16px}}
.qr img{{width:150px}} .qr small{{color:#8aa3ba;display:block;margin-top:6px}}
@media(max-width:640px){{.grid{{grid-template-columns:1fr}}}}
</style></head><body><div class="wrap">
<h1>声域工坊 · Vocal Atelier</h1>
<div class="sub">量出你嗓子真正舒服的音区，再让作曲、作词、编曲都围着它转 · 开源 {VERSION}</div>
<img src="poster_moments_1080x1440.png" alt="声域工坊预览">
<div class="grid">
<a class="btn primary" href="{DOWNLOAD}">下载 Windows x64 桌面版（{VERSION}）</a>
<a class="btn secondary" href="{REPO}">访问 GitHub 开源仓库</a>
</div>
<div class="card"><strong>它能做什么</strong>
<ul>
<li>零基础 13 课练声：听标准音、录一段跟唱，给出偏高/偏低、抖动、气息与具体矫正建议</li>
<li>声域报告：半音热力图、换声点、推荐调性；支持简单/深度采样</li>
<li>分部件词曲编：作曲、作词、编曲、演唱独立重生成；支持原伴奏·改词 / 重唱</li>
<li>可选大模型：按设备下载本地 Qwen，或接 OpenAI 兼容 API，显示 token 用量与余额</li>
<li>工程导出：多轨 MIDI、MusicXML、LRC/SRT、WAV/FLAC/MP3、Reaper 工程包</li>
</ul></div>
<div class="card"><strong>开源范围（有限开源）</strong>
<ul>
<li>公开：程序源码、文档、构建脚本</li>
<li>不公开/不入库：任何人的声域档案、录音、报告、API Key、本地模型权重</li>
<li>运行数据默认留在本机；可选 ComfyUI / 本地大模型 / 网络 API，由使用者自行启用</li>
</ul></div>
<div class="card"><strong>扫码查看</strong>
<div class="qr"><div><img src="qr_repo.png"><small>开源仓库</small></div><div><img src="qr_release.png"><small>发布页 / 下载</small></div></div>
</div>
</div></body></html>"""
    (OUT / "index.html").write_text(html, encoding="utf-8")

    copy_zh = f"""# 分享文案（微信朋友圈 / QQ空间）

## 版本 A · 朋友圈（短，适合配海报）
做了一个给自己用的唱歌工具：**声域工坊 Vocal Atelier**。
先量出你嗓子真正舒服的音区，再按这个音区写歌；不会发声也能从 13 课练声开始，录一段就告诉你哪里偏高、哪里气不够。还能分部件改词曲编、导出 MIDI / 乐谱 / 工程包。
开源了，Windows 桌面版可下载：{REPO}
在线预览：{SITE}

## 版本 B · 朋友圈（功能清单）
最近在折腾这个：**声域工坊** —— 本地优先的唱歌与写歌工具 🎤
· 练声纠错：13 课 + 逐句反馈
· 声域报告：热力图 / 换声点 / 推荐调性
· 词曲编：作曲、作词、编曲、演唱可分别重生成
· 支持原伴奏改词、可选本地 Qwen 或 API
· 导出多轨 MIDI / MusicXML / LRC / WAV·FLAC·MP3
项目页：{REPO}
发布页（v1.4.0 桌面版）：{RELEASE}
在线预览：{SITE}

## 版本 C · QQ空间（稍长）
分享一个自己写的小项目：**声域工坊 · Vocal Atelier**（开源）。
它想解决的问题很简单：很多人不是不想唱，是不知道自己的嗓子适合什么调、怎么练。
现在可以：
1️⃣ 零基础练声：13 课，从呼吸、哼鸣到换声区；录一段跟唱，会告诉你是偏高还是偏低、抖不抖、气够不够。
2️⃣ 声域报告：半音热力图、换声点、推荐调性和移调建议。
3️⃣ 写歌：作曲 / 作词 / 编曲 / 演唱拆成四个部件，各自能重做；原伴奏也能保留旋律改词。
4️⃣ 可选大模型：按设备下载本地 Qwen，或填 OpenAI 兼容 API Key；用量和余额直接显示。
5️⃣ 导出：多轨 MIDI、MusicXML、LRC/SRT、WAV/FLAC/MP3、Reaper 工程包。
仓库（只公开代码，不含任何个人数据/录音/模型）：{REPO}
桌面版 v1.4.0 下载：{DOWNLOAD}
在线预览（落地页）：{SITE}

## 配图与二维码
- 朋友圈海报：`share/poster_moments_1080x1440.png`
- QQ空间海报：`share/poster_qqzone_1080x1080.png`
- 仓库二维码：`share/qr_repo.png`
- 发布页二维码：`share/qr_release.png`
- 落地页（可一起发或自己托管）：`share/index.html`

## 链接
- 开源仓库：{REPO}
- 在线预览 / 落地页：{SITE}
- 发布页：{RELEASE}
- 桌面版直链：{DOWNLOAD}

## 有限开源说明（发之前可看一眼）
- 公开：程序源码、文档、构建脚本与使用说明。
- 不公开、不入库：个人声纹档案、录音、报告、API Key、本地模型权重、音频成品。
- 使用时产生的数据默认只保存在本机；ComfyUI、本地大模型、网络 API 都由使用者自行决定是否启用。
"""
    (OUT / "share_copy.md").write_text(copy_zh, encoding="utf-8")
    print("share assets generated:", [p.name for p in OUT.iterdir()])


if __name__ == "__main__":
    main()
