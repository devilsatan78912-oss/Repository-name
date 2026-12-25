"""Generate a 9-slide 16:9 Cyberpunk Dark-Tech Presentation for the Sports Win-Rate Analytics Platform."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# Output paths
BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = BASE_DIR / "docs" / "Sports_WinRate_Analytics_Presentation.pptx"

# Cyberpunk Dark-Tech Color Palette (consistent with Web UI)
BG_DARK = RGBColor(5, 8, 22)          # #050816
CARD_BG = RGBColor(12, 19, 44)        # #0C132C
CARD_BG_ALT = RGBColor(18, 26, 58)    # #121A3A
CYAN = RGBColor(0, 245, 255)          # #00F5FF
MAGENTA = RGBColor(255, 0, 170)       # #FF00AA
VIOLET = RGBColor(157, 78, 221)       # #9D4EDD
EMERALD = RGBColor(0, 255, 157)       # #00FF9D
AMBER = RGBColor(255, 207, 0)         # #FFCF00
TEXT_MAIN = RGBColor(238, 247, 255)   # #EEF7FF
TEXT_MUTED = RGBColor(147, 175, 212)  # #93AFD4
BORDER_DIM = RGBColor(38, 62, 108)    # #263E6C

FONT_ZH = "Microsoft JhengHei"
FONT_EN = "Segoe UI"


def set_slide_bg(slide, color: RGBColor = BG_DARK) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_rect(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    fill_color: Optional[RGBColor] = CARD_BG,
    border_color: Optional[RGBColor] = CYAN,
    border_pt: float = 1.25,
    shape_type=MSO_SHAPE.RECTANGLE,
):
    shape = slide.shapes.add_shape(
        shape_type, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    if fill_color is not None:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill_color
    else:
        shape.fill.background()

    if border_color is not None:
        shape.line.color.rgb = border_color
        shape.line.width = Pt(border_pt)
    else:
        shape.line.fill.background()
    return shape


def add_textbox(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    font_size: int = 16,
    color: RGBColor = TEXT_MAIN,
    bold: bool = False,
    align=PP_ALIGN.LEFT,
    font_name: str = FONT_ZH,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.05)
    tf.margin_right = Inches(0.05)
    tf.margin_top = Inches(0.03)
    tf.margin_bottom = Inches(0.03)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = font_name
    run.font.size = Pt(font_size)
    run.font.bold = bold
    run.font.color.rgb = color
    return tb


def add_bullets(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    items: List[str],
    font_size: int = 14,
    color: RGBColor = TEXT_MAIN,
    bullet_prefix: str = "▸ ",
    space_after: int = 6,
):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.04)
    tf.margin_right = Inches(0.04)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for idx, item in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = f"{bullet_prefix}{item}"
        run.font.name = FONT_ZH
        run.font.size = Pt(font_size)
        run.font.color.rgb = color
    return tb


def add_header_and_footer(slide, page_num: int, total_pages: int, tag: str, title: str, subtitle: str = "") -> None:
    set_slide_bg(slide)
    # Top neon accent strip
    add_rect(slide, 0, 0, 13.333, 0.08, fill_color=CYAN, border_color=None)
    add_rect(slide, 9.2, 0, 4.133, 0.08, fill_color=MAGENTA, border_color=None)

    # Tag pill
    pill = add_rect(slide, 0.55, 0.30, 2.6, 0.32, fill_color=CARD_BG_ALT, border_color=CYAN, border_pt=1.0)
    tf = pill.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = tag
    r.font.name = FONT_EN
    r.font.size = Pt(10.5)
    r.font.bold = True
    r.font.color.rgb = CYAN

    # Title
    add_textbox(slide, 0.55, 0.66, 12.2, 0.55, title, font_size=26, color=TEXT_MAIN, bold=True)
    if subtitle:
        add_textbox(slide, 0.55, 1.18, 12.2, 0.36, subtitle, font_size=13, color=TEXT_MUTED)

    # Divider line
    add_rect(slide, 0.55, 1.56, 12.23, 0.02, fill_color=BORDER_DIM, border_color=None)

    # Footer
    add_textbox(
        slide,
        0.55,
        7.12,
        9.5,
        0.28,
        "Sports Win-Rate Analytics Platform  |  離散數學 × 多因子量化分析 × AI 賽前簡報",
        font_size=10,
        color=TEXT_MUTED,
    )
    add_textbox(
        slide,
        11.3,
        7.12,
        1.48,
        0.28,
        f"{page_num:02d} / {total_pages:02d}",
        font_size=10.5,
        color=CYAN,
        bold=True,
        align=PP_ALIGN.RIGHT,
        font_name=FONT_EN,
    )


def add_picture_fit(
    slide,
    img_path: Path,
    box_left: float,
    box_top: float,
    box_width: float,
    box_height: float,
    pad: float = 0.08,
) -> None:
    """Insert an image centered inside a box while preserving its exact aspect ratio."""
    with Image.open(img_path) as im:
        iw, ih = im.size
    avail_w = box_width - pad * 2
    avail_h = box_height - pad * 2
    scale = min(avail_w / iw, avail_h / ih)
    w = iw * scale
    h = ih * scale
    left = box_left + (box_width - w) / 2.0
    top = box_top + (box_height - h) / 2.0
    slide.shapes.add_picture(str(img_path), Inches(left), Inches(top), width=Inches(w), height=Inches(h))


def add_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str,
    bullets: List[str],
    accent: RGBColor = CYAN,
    title_size: int = 16,
    body_size: int = 13,
) -> None:
    add_rect(slide, left, top, width, height, fill_color=CARD_BG, border_color=accent, border_pt=1.25)
    add_rect(slide, left, top, width, 0.06, fill_color=accent, border_color=None)
    add_textbox(slide, left + 0.16, top + 0.14, width - 0.32, 0.4, title, font_size=title_size, color=accent, bold=True)
    add_bullets(
        slide,
        left + 0.16,
        top + 0.58,
        width - 0.32,
        height - 0.70,
        bullets,
        font_size=body_size,
        color=TEXT_MAIN,
        space_after=5,
    )


def build_presentation() -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_pages = 10

    # =========================================================================
    # SLIDE 1: 封面 (Cover)
    # =========================================================================
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_bg(s1)
    # Decorative cyber glow strips
    add_rect(s1, 0, 0, 13.333, 0.12, fill_color=CYAN, border_color=None)
    add_rect(s1, 8.8, 0, 4.533, 0.12, fill_color=MAGENTA, border_color=None)
    add_rect(s1, 0, 7.38, 13.333, 0.12, fill_color=VIOLET, border_color=None)

    # Left vertical neon bar
    add_rect(s1, 0.85, 1.45, 0.10, 4.4, fill_color=CYAN, border_color=None)
    add_rect(s1, 0.85, 4.10, 0.10, 1.75, fill_color=MAGENTA, border_color=None)

    # Cyber badge
    badge = add_rect(s1, 1.25, 1.48, 4.3, 0.40, fill_color=CARD_BG_ALT, border_color=CYAN, border_pt=1.2)
    tf = badge.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = "CYBER-QUANT 3D  ·  CAPSTONE PROJECT"
    r.font.name = FONT_EN
    r.font.size = Pt(11)
    r.font.bold = True
    r.font.color.rgb = CYAN

    add_textbox(
        s1, 1.25, 2.08, 11.2, 0.95,
        "Sports Win-Rate Analytics Platform",
        font_size=40, color=TEXT_MAIN, bold=True, font_name=FONT_EN,
    )
    add_textbox(
        s1, 1.25, 3.00, 11.2, 0.65,
        "多運動勝率數據分析與預測系統",
        font_size=28, color=CYAN, bold=True,
    )
    add_textbox(
        s1, 1.25, 3.78, 10.8, 0.65,
        "結合離散數學圖論、集合論、馬可夫鏈、Walk-Forward 真實回測與知識寶庫自我進化之全端量化平台",
        font_size=15, color=TEXT_MUTED,
    )

    # Bottom KPI highlight cards on cover
    cover_stats: List[Tuple[str, str, RGBColor]] = [
        ("三大職業運動", "NBA · MLB · 英超", CYAN),
        ("7 大量化因子", "圖論 · 集合 · 馬可夫鏈", MAGENTA),
        ("NBA S 級實測", "85.2% (23/27)", EMERALD),
        ("雲端公開部署", "Render Live Web App", AMBER),
    ]
    for i, (lbl, val, col) in enumerate(cover_stats):
        cx = 1.25 + i * 2.82
        add_rect(s1, cx, 4.85, 2.60, 1.02, fill_color=CARD_BG, border_color=col, border_pt=1.3)
        add_textbox(s1, cx + 0.14, 4.96, 2.32, 0.30, lbl, font_size=11.5, color=TEXT_MUTED)
        add_textbox(s1, cx + 0.14, 5.28, 2.32, 0.45, val, font_size=15.5, color=col, bold=True)

    add_textbox(
        s1, 1.25, 6.45, 10.8, 0.40,
        "Live Demo：https://sports-win-rate-analyzer.onrender.com   ｜   GitHub：devilsatan78912-oss/Repository-name",
        font_size=11.5, color=TEXT_MUTED, font_name=FONT_EN,
    )

    # =========================================================================
    # SLIDE 2: 專案動機與核心目標
    # =========================================================================
    s2 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s2, 2, total_pages, "01 · MOTIVATION & GOALS",
        "專案動機與核心目標",
        "解決傳統主觀猜測與黑盒預測痛點，打造可解釋、可驗證、每日自我進化的量化分析平台",
    )

    add_card(
        s2, 0.55, 1.80, 5.95, 2.45,
        "🎯 傳統運動分析的三大痛點",
        [
            "主觀偏誤嚴重：過度依賴直覺或單一戰績，忽略背靠背疲勞與對位剋制。",
            "傷兵與賽程資訊零散：賽前臨時輪休常導致勝率劇烈反轉，人工難以即時重算。",
            "缺乏閉環復盤機制：預測失準後未系統化歸因，模型無法從錯誤中學習修正。",
        ],
        accent=MAGENTA,
    )
    add_card(
        s2, 6.83, 1.80, 5.95, 2.45,
        "🚀 本系統核心目標與設計原則",
        [
            "跨運動統一架構：支援籃球 (NBA)、棒球 (MLB)、足球 (英超) 動態切換參數。",
            "可解釋離散數學建模：每項因子貢獻度可視化拆解，非黑盒子輸出。",
            "全自動化每日閉環：自動抓隔日賽程 → 3 關串關 → 隔日自動對答案 → 權重進化。",
        ],
        accent=CYAN,
    )

    # 3 Sport feature strips at bottom
    sports = [
        ("🏀 籃球 (NBA)", "MOV-Elo + 淨效率值\n高海拔 / B2B 疲勞 / EPM & VORP", CYAN),
        ("⚾ 棒球 (MLB)", "Elo + 卜瓦松得分分佈\n球場係數 / 風向屋頂 / 投打互剋 WAR", AMBER),
        ("⚽ 足球 (英超)", "Elo + 雙變數卜瓦松 (含和局)\n草皮氣候 / 高壓逼搶 / xG 貢獻度", EMERALD),
    ]
    for i, (stitle, sdesc, scol) in enumerate(sports):
        sx = 0.55 + i * 4.18
        add_rect(s2, sx, 4.55, 3.88, 2.25, fill_color=CARD_BG_ALT, border_color=scol, border_pt=1.3)
        add_rect(s2, sx, 4.55, 0.10, 2.25, fill_color=scol, border_color=None)
        add_textbox(s2, sx + 0.24, 4.72, 3.45, 0.42, stitle, font_size=17, color=scol, bold=True)
        add_textbox(s2, sx + 0.24, 5.25, 3.45, 1.35, sdesc, font_size=13.5, color=TEXT_MAIN)

    # =========================================================================
    # SLIDE 3: 系統整體架構
    # =========================================================================
    s3 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s3, 3, total_pages, "02 · SYSTEM ARCHITECTURE",
        "系統整體架構與雲端部署",
        "採用 FastAPI 全端一鍵啟動架構，整合背景排程、SQLite + zlib 知識寶庫與 Render 雲端自動部署",
    )

    # 4 horizontal architectural layers
    layers = [
        ("展示層 (Frontend UI)", "賽博龐克 3D HUD (60fps 霓虹粒子 Canvas / 360° 炫彩邊框 / 手機↔電腦一鍵響應式排版 / 動態發光 SVG 有向圖)", CYAN, 1.82),
        ("資安與 API 層 (FastAPI)", "security.py (OWASP CSP / 限流 / 管理員鎖 / XSS 防護) + REST API：/api/predict · /api/daily/* · /api/backtest · /api/vault · /api/ai/config", MAGENTA, 3.02),
        ("核心運算與排程引擎 (src/)", "math_engine.py (7 因子建模) ｜ backtester.py (Walk-Forward 消融) ｜ daily_tracker.py (3 關串關/自動對答案) ｜ ai_analyst.py ｜ scheduler.py", VIOLET, 4.22),
        ("資料與基礎設施層 (Data & Cloud)", "ESPN 公開即時 API (賽程/盤口/傷兵/歷史比分) ｜ SQLite + zlib 壓縮知識寶庫 (data/) ｜ Render Cloud (render.yaml + Dockerfile)", EMERALD, 5.42),
    ]
    for title, desc, col, ly in layers:
        add_rect(s3, 0.55, ly, 12.23, 0.96, fill_color=CARD_BG, border_color=col, border_pt=1.4)
        add_rect(s3, 0.55, ly, 3.25, 0.96, fill_color=CARD_BG_ALT, border_color=col, border_pt=1.0)
        add_textbox(s3, 0.70, ly + 0.24, 2.95, 0.48, title, font_size=14.5, color=col, bold=True)
        add_textbox(s3, 3.98, ly + 0.18, 8.60, 0.65, desc, font_size=13, color=TEXT_MAIN)

    # Downward connectors
    for ly in (2.78, 3.98, 5.18):
        add_textbox(s3, 6.45, ly - 0.04, 0.45, 0.30, "▼", font_size=14, color=CYAN, align=PP_ALIGN.CENTER)

    add_textbox(
        s3, 0.55, 6.56, 12.23, 0.35,
        "安全規範：所有 API Key 透過 .env 或執行期記憶體管理，.gitignore 排除敏感金鑰與本地資料庫，零外洩風險。",
        font_size=12, color=AMBER,
    )

    # =========================================================================
    # SLIDE 4: 底層資料管線 (data_fetcher.py)
    # =========================================================================
    s4 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s4, 4, total_pages, "03 · DATA PIPELINE",
        "底層資料管線設計 (data_fetcher.py)",
        "整合 ESPN 公開即時介面、台北時間跨日對齊、即時傷兵同步與離線備援快取機制",
    )

    steps = [
        ("Step 1 · 公開資料抓取", "串接 ESPN Scoreboard、即時盤口 (Spread / O-U)、真實傷兵醫療報告與歷史完賽 API，零付費金鑰即取真數據。", CYAN),
        ("Step 2 · 台北時間對齊", "統一轉換為 UTC+8 台北開賽時間，同步查詢「當日 + 隔日」並自動標記 [今日] / [明日] / [後天]。", MAGENTA),
        ("Step 3 · 動態球隊補齊", "自動對應 30 支 NBA / MLB 與 20 支英超中文隊名，動態依即時戰績計算基準 Elo 與傷兵名單。", VIOLET),
        ("Step 4 · 備援與強制同步", "寫入 data/ 快取防斷網，並具備跨日偵測與手動強制刷新機制，確保對答案不吃舊快取。", EMERALD),
    ]
    for i, (st, sd, sc) in enumerate(steps):
        sx = 0.55 + i * 3.12
        add_rect(s4, sx, 1.85, 2.88, 2.65, fill_color=CARD_BG, border_color=sc, border_pt=1.35)
        add_rect(s4, sx, 1.85, 2.88, 0.08, fill_color=sc, border_color=None)
        add_textbox(s4, sx + 0.14, 2.05, 2.60, 0.42, st, font_size=14.5, color=sc, bold=True)
        add_textbox(s4, sx + 0.14, 2.55, 2.60, 1.80, sd, font_size=12.5, color=TEXT_MAIN)
        if i < 3:
            add_textbox(s4, sx + 2.88, 2.95, 0.24, 0.40, "▶", font_size=14, color=CYAN, align=PP_ALIGN.CENTER)

    add_card(
        s4, 0.55, 4.78, 12.23, 2.05,
        "⏱️ 30 分鐘排程與每日換日自動同步 (scheduler.py)",
        [
            "每 30 分鐘自動重新抓取賽程與傷兵異動，計算「與 30 分鐘前相比的勝率變化量 Δ%」，若 |Δ%| ≥ 3% 於網頁最上方觸發霓虹警示條。",
            "每日台北時間 00:05 與 08:05 自動執行跨日換日同步：自動核對昨日 ESPN 真實最終比分，並鎖定明日最新賽事預測。",
            "防休眠喚醒補抓：若 Render 免費版休眠後於隔天被開啟，偵測到日期已跨日即刻自動拉取最新賽程，確保畫面永遠保持最新。",
        ],
        accent=AMBER,
        body_size=12.5,
    )

    # =========================================================================
    # SLIDE 5: 離散數學與勝率模型核心 (math_engine.py)
    # =========================================================================
    s5 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s5, 5, total_pages, "04 · DISCRETE MATH ENGINE",
        "離散數學與 7 大量化勝率模型核心 (math_engine.py)",
        "以嚴謹離散數學結構搭配統計分佈，將多維賽事資訊融合為可解釋的正規化勝率與 S/A/C 高信心分級",
    )

    add_card(
        s5, 0.55, 1.78, 5.95, 2.38,
        "1. 有向加權圖 & 鄰接矩陣 (Graph / Adjacency Matrix)",
        [
            "建構有向加權圖 G = (V, E, W)，節點 V 為雙方核心球員。",
            "跨隊有向邊 w(u→v) 量化對位壓制（鎖防 / 投打對決）；同隊邊量化雙核協同加成。",
            "網頁端以動態發光 SVG 網路圖即時呈現壓制流向與權重。",
        ],
        accent=CYAN,
        body_size=12.5,
    )
    add_card(
        s5, 6.83, 1.78, 5.95, 2.38,
        "2. 傷兵名單集合論折損 (Combinatorial Set Impact)",
        [
            "定義可用陣容差集 R = U \\ I，扣除 Out / Questionable 節點。",
            "線性折損：依使用率 × VORP × 狀態係數 α 動態重算戰力缺口。",
            "非線性組合懲罰：多核同時缺陣加入 β · C(|I_core|, 2) 協同瓦解項。",
        ],
        accent=MAGENTA,
        body_size=12.5,
    )
    add_card(
        s5, 0.55, 4.38, 5.95, 2.45,
        "3. 馬可夫鏈狀態轉移矩陣 (Markov Chain)",
        [
            "將球隊近期表現離散化為三態 S = {Hot, Steady, Cold}。",
            "以拉普拉斯平滑估計 3×3 轉移矩陣 T，預測下場狀態向量 π_(t+1) = π_t · T。",
            "結合近期滾動淨勝分差（Rolling Net Margin），避免短連勝雜訊誤判。",
        ],
        accent=VIOLET,
        body_size=12.5,
    )
    add_card(
        s5, 6.83, 4.38, 5.95, 2.45,
        "4. MOV-Elo / Poisson 融合 + 疲勞 + S 級閘門",
        [
            "基礎實力：FiveThirtyEight 淨勝分加權 Elo + 棒/足卜瓦松得分分佈。",
            "實戰環境因子：主客場分拆勝率、背靠背 (B2B) 疲勞扣分、海拔與氣候。",
            "S 級高信心閘門：排除強隊 B2B 陷阱，僅於多因子高度共振時標記 🔥 S 級。",
        ],
        accent=EMERALD,
        body_size=12.5,
    )

    # =========================================================================
    # SLIDE 6: 網頁互動介面展示 (已自動嵌入實機高清截圖)
    # =========================================================================
    s6 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s6, 6, total_pages, "05 · CYBERPUNK 3D WEB UI",
        "網頁互動介面展示（賽博龐克 3D HUD 實機畫面）",
        "全站採深色炫彩賽博龐克 3D 介面設計，支援即時 ESPN 賽程快選、因子拆解視覺化與電腦/手機一鍵切換",
    )

    assets_dir = BASE_DIR / "docs" / "assets"
    img1 = assets_dir / "desktop_dashboard.jpg"
    img2 = assets_dir / "tomorrow_parlay.jpg"

    # Left Frame: Desktop Cyberpunk 3D HUD + Live 13-Game Schedule
    add_rect(s6, 0.55, 1.76, 5.95, 3.88, fill_color=CARD_BG_ALT, border_color=CYAN, border_pt=1.8)
    if img1.exists():
        add_picture_fit(s6, img1, 0.55, 1.76, 5.95, 3.88, pad=0.07)

    # Right Frame: Tomorrow Predictions & Auto 3-Leg Parlay + Live CLV
    add_rect(s6, 6.83, 1.76, 5.95, 3.88, fill_color=CARD_BG_ALT, border_color=MAGENTA, border_pt=1.8)
    if img2.exists():
        add_picture_fit(s6, img2, 6.83, 1.76, 5.95, 3.88, pad=0.07)

    # UI feature captions below screenshots
    add_card(
        s6, 0.55, 5.80, 5.95, 1.14,
        "左圖：炫彩賽博 3D 主畫面 & 即時賽程快選",
        ["即時顯示 ESPN 明後天 13 場賽程與盤口，支援 60fps 粒子網格、360° 炫彩邊框與手機/電腦一鍵切換。"],
        accent=CYAN, title_size=13.5, body_size=11.5,
    )
    add_card(
        s6, 6.83, 5.80, 5.95, 1.14,
        "右圖：明日預測總覽 & 自動 3 關串關 (含即時 CLV)",
        ["自動依最高分級挑選 3 關組合並計算聯合過關機率與對收盤線優勢 (CLV)，右上角內建 ⚡ AI API 設定中心。"],
        accent=MAGENTA, title_size=13.5, body_size=11.5,
    )

    # =========================================================================
    # SLIDE 7: 預測失準復盤與知識寶庫 (knowledge_vault.py)
    # =========================================================================
    s7 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s7, 7, total_pages, "06 · KNOWLEDGE VAULT",
        "預測失準復盤與知識寶庫 (knowledge_vault.py)",
        "透過 SQLite + zlib 壓縮儲存與每日自動對答案回寫機制，實現 7 大因子權重自動進化的完整閉環",
    )

    # Closed-loop 4 boxes
    vault_steps = [
        ("1. 每日自動對答案 (零重複)", "daily_tracker.py 涵蓋三大運動自動核對 ESPN 真實最終比分，嚴格去重並記錄昨日 3 關串關結果。", CYAN),
        ("2. 自動回寫雙軌歸檔", "對完答案自動寫入知識寶庫：高信心命中歸檔「🏆 黃金命中盤」，失準歸檔「🔍 失準復盤」(zlib 壓縮)。", EMERALD),
        ("3. 六大失準原因自動診斷", "自動歸因：臨時輪休傷兵、主客場權重過高、B2B 背靠背疲勞低估、低比分紅牌失誤、馬可夫失真、對位低估。", MAGENTA),
        ("4. 7 因子動態進化心法", "math_engine.py 預測前讀取復盤規則微調全部 7 大因子權重（具冷啟動保護），並支援一鍵 AI 復盤瘦身。", AMBER),
    ]
    for i, (vt, vd, vc) in enumerate(vault_steps):
        row = i // 2
        col = i % 2
        vx = 0.55 + col * 6.28
        vy = 1.82 + row * 2.48
        add_card(s7, vx, vy, 5.95, 2.25, vt, [vd], accent=vc, title_size=16, body_size=13.5)

    # =========================================================================
    # SLIDE 8: 系統資安防護架構 (security.py)
    # =========================================================================
    s8_sec = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s8_sec, 8, total_pages, "07 · WEB SECURITY",
        "雲端公開網站 6 層資安防護架構 (security.py)",
        "針對公開部署環境落實 OWASP 防護標準，兼顧「訪客公開展示」與「管理權限與 API 額度安全」",
    )

    sec_cards = [
        ("🔒 管理員密碼鎖 (Admin Guard)", [
            "敏感寫入端點（AI Key 設定、手動復盤、排程觸發）受 ADMIN_ACCESS_TOKEN 保護。",
            "採常數時間比對 (hmac.compare_digest) 防止時序攻擊。",
        ], CYAN),
        ("🛡️ 防刷量限流 (Rate Limiter)", [
            "Per-IP 滑動視窗限流：一般 API 90 次/分、AI 分析與同步 15 次/分。",
            "超量回傳 429 Too Many Requests，杜絕機器人刷爆 AI API 額度。",
        ], MAGENTA),
        ("🧱 OWASP 安全標頭 & 隱藏端點", [
            "全站強制 CSP、X-Frame-Options: DENY (防點擊劫持)、nosniff 與 HSTS。",
            "雲端環境自動關閉 /docs Swagger 端點，防掃描器枚舉後端結構。",
        ], EMERALD),
        ("🧹 輸入白名單 & XSS / SQLi 防護", [
            "SQLite 全面參數化查詢防 SQL Injection；Pydantic 強制隊伍代碼正則白名單。",
            "前端 escapeHtml() 跳脫外部 ESPN 傷兵文字，封包上限 64KB 防 DoS。",
        ], AMBER),
    ]
    for i, (stitle, sbullets, scol) in enumerate(sec_cards):
        row = i // 2
        col = i % 2
        add_card(s8_sec, 0.55 + col * 6.28, 1.82 + row * 2.48, 5.95, 2.25, stitle, sbullets, accent=scol, title_size=15.5, body_size=13)

    # =========================================================================
    # SLIDE 9: 歷史回測實證與未來展望 (backtester.py)
    # =========================================================================
    s8 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s8, 9, total_pages, "08 · BACKTEST & ROADMAP",
        "Walk-Forward 真實歷史回測與未來展望",
        "以 ESPN 過去 30 天 192 場真實 NBA 完賽數據執行零未來洩漏滾動驗證，量化證明每階段因子貢獻",
    )

    # Real Ablation Study Table
    add_textbox(s8, 0.55, 1.72, 12.2, 0.35, "📊 NBA 真實歷史完賽數據消融實驗對照表（36 場暖機，156 場滾動實測）", font_size=14.5, color=CYAN, bold=True)
    rows_data = [
        ["模型實驗階段", "有效樣本", "預測準確率", "Brier Score", "相較純 Elo 提升"],
        ["Baseline 1：純 Elo 評分（單因子基準）", "156 場", "53.2%", "0.2513", "0.0%"],
        ["Baseline 2：Elo + 主客場分拆 + B2B 疲勞（3 因子）", "156 場", "59.0%", "0.2380", "+5.8%"],
        ["Full Model：完整 7 因子離散數學融合（全場次）", "156 場", "56.4%", "0.2435", "+3.2%"],
        ["Pro Gate：完整 7 因子 + 🔥 S 級高信心閘門（精選盤）", "27 場", "85.2%", "0.1238", "+32.0%"],
    ]
    table_shape = s8.shapes.add_table(5, 5, Inches(0.55), Inches(2.12), Inches(12.23), Inches(2.45))
    table = table_shape.table
    col_widths = [5.43, 1.40, 1.80, 1.80, 1.80]
    for ci, cw in enumerate(col_widths):
        table.columns[ci].width = Inches(cw)

    for ri, row in enumerate(rows_data):
        for ci, val in enumerate(row):
            cell = table.cell(ri, ci)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if ri == 0:
                cell.fill.fore_color.rgb = RGBColor(16, 32, 72)
            elif ri == 4:
                cell.fill.fore_color.rgb = RGBColor(8, 46, 42)
            else:
                cell.fill.fore_color.rgb = CARD_BG if ri % 2 == 1 else CARD_BG_ALT
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = val
            r.font.name = FONT_ZH
            r.font.size = Pt(12.5 if ri > 0 else 13)
            r.font.bold = (ri == 0 or ri == 4)
            if ri == 0:
                r.font.color.rgb = CYAN
            elif ri == 4:
                r.font.color.rgb = EMERALD
            else:
                r.font.color.rgb = TEXT_MAIN

    # Future Roadmap cards below table
    add_card(
        s8, 0.55, 4.80, 5.95, 2.05,
        "🔬 實測結論（跨運動驗證）",
        [
            "NBA 高信心 S 級閘門將準確率由 53.2% 提升至 85.2%，Brier 誤差大幅砍半至 0.1238。",
            "英超足球真實完賽數據實測全場次準確率達 75.0%（Brier 0.1872），驗證跨運動泛化能力。",
        ],
        accent=EMERALD, title_size=14.5, body_size=12.5,
    )
    add_card(
        s8, 6.83, 4.80, 5.95, 2.05,
        "🌟 未來展望與擴充方向",
        [
            "外部 AI 深度整合：結合 Gemini / OpenAI 即時讀取賽前文字新聞與教練訪問情緒分析。",
            "多聯賽與雲端持久化：擴充至 NHL / 網球 / 電競，並導入雲端資料庫 (Supabase/Turso) 長期追蹤。",
        ],
        accent=MAGENTA, title_size=14.5, body_size=12.5,
    )

    # =========================================================================
    # SLIDE 9: Q&A / GitHub 與 Live Demo 網址
    # =========================================================================
    s9 = prs.slides.add_slide(blank_layout)
    set_slide_bg(s9)
    add_rect(s9, 0, 0, 13.333, 0.12, fill_color=CYAN, border_color=None)
    add_rect(s9, 8.8, 0, 4.533, 0.12, fill_color=MAGENTA, border_color=None)
    add_rect(s9, 0, 7.38, 13.333, 0.12, fill_color=EMERALD, border_color=None)

    add_textbox(
        s9, 0.8, 1.25, 11.73, 0.95,
        "Thank You  ·  Q & A",
        font_size=46, color=CYAN, bold=True, align=PP_ALIGN.CENTER, font_name=FONT_EN,
    )
    add_textbox(
        s9, 0.8, 2.25, 11.73, 0.50,
        "歡迎指導老師與評審現場體驗公開網頁並指教",
        font_size=20, color=TEXT_MAIN, align=PP_ALIGN.CENTER,
    )

    # Live Demo & GitHub cards
    add_rect(s9, 1.35, 3.20, 10.63, 1.15, fill_color=CARD_BG, border_color=EMERALD, border_pt=1.5)
    add_textbox(s9, 1.65, 3.32, 9.8, 0.35, "🌐 Live Public Demo（公開網頁即時展示）", font_size=14, color=EMERALD, bold=True)
    add_textbox(s9, 1.65, 3.72, 10.0, 0.45, "https://sports-win-rate-analyzer.onrender.com", font_size=19, color=TEXT_MAIN, bold=True, font_name=FONT_EN)

    add_rect(s9, 1.35, 4.62, 10.63, 1.15, fill_color=CARD_BG, border_color=CYAN, border_pt=1.5)
    add_textbox(s9, 1.65, 4.74, 9.8, 0.35, "💻 GitHub Open-Source Repository（完整原始碼與文件）", font_size=14, color=CYAN, bold=True)
    add_textbox(s9, 1.65, 5.14, 10.0, 0.45, "https://github.com/devilsatan78912-oss/Repository-name", font_size=18, color=TEXT_MAIN, bold=True, font_name=FONT_EN)

    add_textbox(
        s9, 1.0, 6.35, 11.33, 0.55,
        "免責聲明：本專案僅供離散數學、統計建模與運動資料科學學術研究展示，所有勝率與回測指標皆基於公開統計資料推算，不構成任何形式之博弈或投資建議。",
        font_size=11, color=TEXT_MUTED, align=PP_ALIGN.CENTER,
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUTPUT_PATH))
    return OUTPUT_PATH


if __name__ == "__main__":
    out = build_presentation()
    print(f"Presentation generated successfully: {out} ({out.stat().st_size} bytes)")
