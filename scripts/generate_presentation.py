"""Generate a 10-slide 16:9 Dark-Tech Capstone Presentation for the Sports Win-Rate Analytics Platform."""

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

# Clean Dark-Tech Color Palette (consistent with Web UI)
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
    border_pt: float = 1.2,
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
    space_after: int = 8,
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
    add_rect(slide, 0, 0, 13.333, 0.08, fill_color=CYAN, border_color=None)
    add_rect(slide, 9.2, 0, 4.133, 0.08, fill_color=MAGENTA, border_color=None)

    pill = add_rect(slide, 0.55, 0.30, 2.75, 0.32, fill_color=CARD_BG_ALT, border_color=CYAN, border_pt=1.0)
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

    add_textbox(slide, 0.55, 0.66, 12.2, 0.52, title, font_size=26, color=TEXT_MAIN, bold=True)
    if subtitle:
        add_textbox(slide, 0.55, 1.18, 12.2, 0.34, subtitle, font_size=13, color=TEXT_MUTED)

    add_rect(slide, 0.55, 1.56, 12.23, 0.02, fill_color=BORDER_DIM, border_color=None)

    add_textbox(
        slide,
        0.55,
        7.12,
        9.5,
        0.28,
        "Sports Win-Rate Analytics Platform  |  可驗證運動勝率數據分析與追蹤系統",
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
    body_size: int = 13.5,
    space_after: int = 7,
) -> None:
    add_rect(slide, left, top, width, height, fill_color=CARD_BG, border_color=accent, border_pt=1.2)
    add_rect(slide, left, top, width, 0.06, fill_color=accent, border_color=None)
    add_textbox(slide, left + 0.18, top + 0.16, width - 0.36, 0.38, title, font_size=title_size, color=accent, bold=True)
    add_bullets(
        slide,
        left + 0.18,
        top + 0.60,
        width - 0.36,
        height - 0.72,
        bullets,
        font_size=body_size,
        color=TEXT_MAIN,
        space_after=space_after,
    )


def build_presentation() -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]
    total_pages = 10

    # =========================================================================
    # SLIDE 1: 封面 (Cover — 主打「可驗證、誠實記錄的系統」，避免單一子集誤導)
    # =========================================================================
    s1 = prs.slides.add_slide(blank_layout)
    set_slide_bg(s1)
    add_rect(s1, 0, 0, 13.333, 0.10, fill_color=CYAN, border_color=None)
    add_rect(s1, 8.8, 0, 4.533, 0.10, fill_color=MAGENTA, border_color=None)
    add_rect(s1, 0, 7.40, 13.333, 0.10, fill_color=VIOLET, border_color=None)

    add_rect(s1, 0.85, 1.45, 0.09, 4.35, fill_color=CYAN, border_color=None)
    add_rect(s1, 0.85, 4.05, 0.09, 1.75, fill_color=MAGENTA, border_color=None)

    badge = add_rect(s1, 1.25, 1.48, 3.85, 0.38, fill_color=CARD_BG_ALT, border_color=CYAN, border_pt=1.1)
    tf = badge.text_frame
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = "SPORTS DATA ANALYTICS  ·  PROJECT"
    r.font.name = FONT_EN
    r.font.size = Pt(10.5)
    r.font.bold = True
    r.font.color.rgb = CYAN

    add_textbox(
        s1, 1.25, 2.06, 11.2, 0.90,
        "Sports Win-Rate Analytics Platform",
        font_size=40, color=TEXT_MAIN, bold=True, font_name=FONT_EN,
    )
    add_textbox(
        s1, 1.25, 2.96, 11.2, 0.62,
        "多運動勝率分析與可驗證實盤追蹤系統",
        font_size=28, color=CYAN, bold=True,
    )
    add_textbox(
        s1, 1.25, 3.74, 10.8, 0.62,
        "整合公開賽事管線、多因子統計建模、賽前自動封盤對答案與消融回測之全端分析平台",
        font_size=15, color=TEXT_MUTED,
    )

    cover_stats: List[Tuple[str, str, RGBColor]] = [
        ("支援聯賽", "NBA · MLB · 英超", CYAN),
        ("核心驗證機制", "賽前封盤 · 自動對答案", MAGENTA),
        ("近期純實盤紀錄", "20 / 29 (69.0%, 累積中)", EMERALD),
        ("雲端與工程品質", "Render 部署 · 12 項測試", AMBER),
    ]
    for i, (lbl, val, col) in enumerate(cover_stats):
        cx = 1.25 + i * 2.82
        add_rect(s1, cx, 4.82, 2.60, 1.02, fill_color=CARD_BG, border_color=col, border_pt=1.2)
        add_textbox(s1, cx + 0.14, 4.94, 2.32, 0.30, lbl, font_size=11.5, color=TEXT_MUTED)
        add_textbox(s1, cx + 0.14, 5.28, 2.32, 0.45, val, font_size=15, color=col, bold=True)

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
        "專案動機與核心設計原則",
        "重點不在追求單一誇張勝率，而在建立「可解釋、可驗證、誠實留存實戰紀錄」的分析閉環",
    )

    add_card(
        s2, 0.55, 1.82, 5.95, 2.40,
        "問題定義",
        [
            "主觀預測難以驗證：缺乏事前存檔，容易流於事後挑準的講。",
            "賽前資訊變動快：傷兵與輪休多在開賽前公布，人工重算不易。",
            "缺少閉環檢討：沒有自動核對機制，難以確認模型改版是否有效。",
        ],
        accent=MAGENTA,
    )
    add_card(
        s2, 6.83, 1.82, 5.95, 2.40,
        "系統設計原則",
        [
            "可解釋拆解：每個量化因子對勝率的貢獻皆透明呈現，非黑盒。",
            "賽前封盤不可竄改：開賽前 30 分鐘鎖定預測，完賽後自動對答案。",
            "嚴謹防過度擬合：固定基準對照、消融實驗與統計煞車機制。",
        ],
        accent=CYAN,
    )

    sports = [
        ("籃球 (NBA)", "主要實盤驗證對象\nElo + 效率值、主場海拔、傷兵與近期狀態", CYAN),
        ("足球 (英超)", "支援三態結果 (主勝 / 和局 / 客勝)\nElo + 雙變數卜瓦松 (xG / xGA)", EMERALD),
        ("棒球 (MLB)", "休賽季期間採備援資料展示架構\nElo + 卜瓦松得分分佈、球場與天候參數", AMBER),
    ]
    for i, (stitle, sdesc, scol) in enumerate(sports):
        sx = 0.55 + i * 4.18
        add_rect(s2, sx, 4.55, 3.88, 2.22, fill_color=CARD_BG_ALT, border_color=scol, border_pt=1.2)
        add_rect(s2, sx, 4.55, 0.10, 2.22, fill_color=scol, border_color=None)
        add_textbox(s2, sx + 0.24, 4.74, 3.45, 0.40, stitle, font_size=17, color=scol, bold=True)
        add_textbox(s2, sx + 0.24, 5.24, 3.45, 1.35, sdesc, font_size=13.5, color=TEXT_MAIN)

    # =========================================================================
    # SLIDE 3: 系統整體架構
    # =========================================================================
    s3 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s3, 3, total_pages, "02 · ARCHITECTURE",
        "系統整體架構與雲端部署",
        "採 FastAPI 全端單體部署搭配 GitHub Actions 解耦排程，兼顧開發效率與長期自動化運作",
    )

    layers = [
        ("前端介面層", "深色數據儀表板、桌機 / 手機排版切換、SVG 對位圖與校準曲線視覺化", CYAN, 1.82),
        ("API 與資安層", "FastAPI REST API (/api/predict, /api/daily/*, /api/backtest, /api/vault) + security.py 防護中介層", MAGENTA, 3.02),
        ("核心運算層", "math_engine.py (模型計算) ｜ daily_tracker.py (封盤與對答案) ｜ backtester.py (滾動回測) ｜ knowledge_vault.py", VIOLET, 4.22),
        ("資料與維運層", "ESPN 公開即時介面 ｜ SQLite / Turso 雲端介面 (zlib 壓縮) ｜ GitHub Actions 30 分鐘排程 ｜ Render 雲端部署", EMERALD, 5.42),
    ]
    for title, desc, col, ly in layers:
        add_rect(s3, 0.55, ly, 12.23, 0.94, fill_color=CARD_BG, border_color=col, border_pt=1.3)
        add_rect(s3, 0.55, ly, 2.85, 0.94, fill_color=CARD_BG_ALT, border_color=col, border_pt=1.0)
        add_textbox(s3, 0.72, ly + 0.25, 2.55, 0.44, title, font_size=15, color=col, bold=True)
        add_textbox(s3, 3.60, ly + 0.24, 8.95, 0.52, desc, font_size=13.5, color=TEXT_MAIN)

    for ly in (2.76, 3.96, 5.16):
        add_textbox(s3, 6.45, ly - 0.04, 0.45, 0.28, "▼", font_size=13, color=CYAN, align=PP_ALIGN.CENTER)

    add_textbox(
        s3, 0.55, 6.56, 12.23, 0.35,
        "金鑰管理措施：API Key 採環境變數或執行期記憶體載入，並透過 .gitignore 排除 .env 與本機資料庫檔案。",
        font_size=12, color=AMBER,
    )

    # =========================================================================
    # SLIDE 4: 資料管線與賽前封盤機制
    # =========================================================================
    s4 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s4, 4, total_pages, "03 · DATA PIPELINE",
        "資料管線與開賽前 30 分鐘封盤機制",
        "透過自動化排程對齊台北時間、吸收賽前最新傷兵資訊，並於開賽前凍結預測紀錄",
    )

    steps = [
        ("1. 公開資料同步", "定時抓取 ESPN 即時賽程、戰績、傷兵名單與歷史完賽比分，異常時回退本地快取。", CYAN),
        ("2. 台北時間對齊", "將 UTC 開賽與完賽時間統一轉為 UTC+8，確保明日預測與隔天對答案日期一致。", MAGENTA),
        ("3. 賽前 30 分鐘封盤", "開賽前動態吸收最新傷兵更新；進入開賽前 30 分鐘後永久鎖定，開打後絕不修改。", VIOLET),
        ("4. 單日串關鎖定", "透過 daily_parlay_locks 鎖定單日 3 場組合，已開打或完賽場次不遞補替換。", EMERALD),
    ]
    for i, (st, sd, sc) in enumerate(steps):
        sx = 0.55 + i * 3.12
        add_rect(s4, sx, 1.85, 2.88, 2.55, fill_color=CARD_BG, border_color=sc, border_pt=1.3)
        add_rect(s4, sx, 1.85, 2.88, 0.08, fill_color=sc, border_color=None)
        add_textbox(s4, sx + 0.16, 2.08, 2.56, 0.40, st, font_size=15, color=sc, bold=True)
        add_textbox(s4, sx + 0.16, 2.58, 2.56, 1.65, sd, font_size=13, color=TEXT_MAIN)
        if i < 3:
            add_textbox(s4, sx + 2.88, 2.90, 0.24, 0.36, "▶", font_size=13, color=CYAN, align=PP_ALIGN.CENTER)

    add_card(
        s4, 0.55, 4.72, 12.23, 2.08,
        "解耦排程設計（GitHub Actions + Render）",
        [
            "將每 30 分鐘的賽程抓取、對答案與預先計算抽離至 GitHub Actions (sync_worker.py)，降低 Web 冷啟動延遲。",
            "實務發現：早盤鎖定容易漏掉賽前臨時輪休，因此改為「開賽前 30 分鐘封盤」，兼顧資訊完整度與公平性。",
            "所有對答案紀錄同步保存至快照檔，並提供 Turso 雲端資料庫介面以利長期累積。",
        ],
        accent=AMBER,
        body_size=13,
        space_after=6,
    )

    # =========================================================================
    # SLIDE 5: 多因子量化模型設計
    # =========================================================================
    s5 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s5, 5, total_pages, "04 · QUANT MODEL",
        "離散數學與多因子勝率模型 (math_engine.py)",
        "將球隊基礎實力與環境、傷兵、對位等離散結構正規化融合，並輸出可解釋之因子貢獻與分級",
    )

    add_card(
        s5, 0.55, 1.80, 5.95, 2.38,
        "1. 有向加權圖與協同矩陣",
        [
            "以球員為節點建立有向加權圖 G = (V, E, W)。",
            "跨隊有向邊表示對位壓制，同隊邊表示核心搭配協同。",
            "網頁端以 SVG 圖呈現雙方 5v5 節點狀態與壓制方向。",
        ],
        accent=CYAN,
        body_size=13,
    )
    add_card(
        s5, 6.83, 1.80, 5.95, 2.38,
        "2. 傷兵集合折損 (Set Impact)",
        [
            "依出賽狀態 (Out / Questionable) 計算可用陣容差集。",
            "以使用率 × 球員影響力 (VORP) 估算線性戰力缺口。",
            "多名核心同時缺陣時加入組合懲罰項 C(k, 2)。",
        ],
        accent=MAGENTA,
        body_size=13,
    )
    add_card(
        s5, 0.55, 4.40, 5.95, 2.40,
        "3. 馬可夫鏈狀態轉移",
        [
            "將近期連勝/平穩/連敗離散化為 3 種狀態。",
            "以拉普拉斯平滑估計 3×3 轉移矩陣 T，預測下場狀態分佈。",
            "搭配滾動淨勝分差，降低單場勝負波動干擾。",
        ],
        accent=VIOLET,
        body_size=13,
    )
    add_card(
        s5, 6.83, 4.40, 5.95, 2.40,
        "4. Elo / Poisson 融合與 S/A/C 分級",
        [
            "基礎實力採 MOV-Elo 與淨效率值（棒/足結合卜瓦松分佈）。",
            "納入主場環境、主客分拆與背靠背 (B2B) 休息天數差。",
            "依勝率差距、信心指數與多因子同向數標記 S / A / C 級。",
        ],
        accent=EMERALD,
        body_size=13,
    )

    # =========================================================================
    # SLIDE 6: 網頁互動介面展示 (保留 2 張實機高清截圖)
    # =========================================================================
    s6 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s6, 6, total_pages, "05 · WEB INTERFACE",
        "系統實機介面展示",
        "支援桌機與手機排版一鍵切換，整合即時賽程快選、因子貢獻拆解、明日串關與每日對答案總覽",
    )

    assets_dir = BASE_DIR / "docs" / "assets"
    img1 = assets_dir / "desktop_dashboard.jpg"
    img2 = assets_dir / "tomorrow_parlay.jpg"

    add_rect(s6, 0.55, 1.76, 5.95, 3.88, fill_color=CARD_BG_ALT, border_color=CYAN, border_pt=1.5)
    if img1.exists():
        add_picture_fit(s6, img1, 0.55, 1.76, 5.95, 3.88, pad=0.07)

    add_rect(s6, 6.83, 1.76, 5.95, 3.88, fill_color=CARD_BG_ALT, border_color=MAGENTA, border_pt=1.5)
    if img2.exists():
        add_picture_fit(s6, img2, 6.83, 1.76, 5.95, 3.88, pad=0.07)

    add_card(
        s6, 0.55, 5.80, 5.95, 1.14,
        "左圖：即時單場分析與賽程快選",
        ["點選即時賽程即可載入對戰拆解，檢視各因子貢獻、傷兵狀態與有向對位圖；支援手機 / 電腦排版切換。"],
        accent=CYAN, title_size=13.5, body_size=11.5, space_after=2,
    )
    add_card(
        s6, 6.83, 5.80, 5.95, 1.14,
        "右圖：明日預測清單與單日 3 關鎖定",
        ["依盤口分級排序並自動鎖定單日 3 關組合；可串接外部 AI API（或使用內建規則引擎）產出賽前摘要。"],
        accent=MAGENTA, title_size=13.5, body_size=11.5, space_after=2,
    )

    # =========================================================================
    # SLIDE 7: 知識寶庫與防過度擬合治理機制
    # =========================================================================
    s7 = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s7, 7, total_pages, "06 · KNOWLEDGE VAULT",
        "知識寶庫與防過度擬合機制 (knowledge_vault.py)",
        "避免模型因短期爆冷門胡亂調權重，導入樣本門檻、單步上限與影子測試 (Shadow Mode) 治理",
    )

    vault_steps = [
        ("1. 雙軌自動歸檔與壓縮", [
            "每日完賽對答案後自動寫入知識寶庫，依命中與誤差分類為高信心命中與失準復盤。",
            "以 SQLite / Turso 搭配 zlib 壓縮特徵快照，降低儲存空間並便於回溯。",
        ], CYAN),
        ("2. 統計煞車門檻 (Anti-Overfitting)", [
            "規定單一運動須累積滿 50 場有效樣本，才允許觸發權重微調提案。",
            "導入學習率衰減與單步上限 (±1.5%、總偏移 ±4%)，防止過度擬合短期波動。",
        ], EMERALD),
        ("3. 影子測試驗證 (Shadow Mode A/B)", [
            "候選權重不直接覆蓋線上模型，而是先在背景同步評分 14 場比賽。",
            "僅當影子模型 Brier Score 顯著優於線上權重時才晉升，否則自動退回。",
        ], MAGENTA),
        ("4. 實戰攔截案例", [
            "在 NBA 實盤累積達 50+ 場門檻後，系統首次自動啟動 14 場影子測試。",
            "結果線上權重 Brier (0.2136) 優於候選權重 (0.2140)，機制成功擋下未改善的微調。",
        ], AMBER),
    ]
    for i, (vt, vbullets, vc) in enumerate(vault_steps):
        row = i // 2
        col = i % 2
        vx = 0.55 + col * 6.28
        vy = 1.82 + row * 2.48
        add_card(s7, vx, vy, 5.95, 2.25, vt, vbullets, accent=vc, title_size=15.5, body_size=13)

    # =========================================================================
    # SLIDE 8: 資安防護與測試覆蓋
    # =========================================================================
    s8_sec = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s8_sec, 8, total_pages, "07 · SECURITY & QA",
        "公開服務資安防護與自動化測試",
        "針對雲端公開展示環境實作多層防護措施，並以自動化回歸測試守護核心邏輯",
    )

    sec_cards = [
        ("管理員權限驗證 (Admin Guard)", [
            "AI Key 設定、手動復盤寫入與排程觸發端點須驗證 ADMIN_ACCESS_TOKEN。",
            "採常數時間比對 (hmac.compare_digest)，避免時序側信道攻擊。",
        ], CYAN),
        ("請求限流與負載保護", [
            "實作 Per-IP 滑動視窗限流（一般 API 90 次/分、敏感操作 15 次/分）。",
            "限制請求內容上限 64KB，防範大量請求與惡意消耗 API 額度。",
        ], MAGENTA),
        ("HTTP 安全標頭與輸入驗證", [
            "套用 CSP、X-Frame-Options: DENY、nosniff 與 HSTS 等 OWASP 建議標頭。",
            "資料庫全面採參數化查詢，搭配 Pydantic 白名單驗證與前端 HTML 跳脫。",
        ], EMERALD),
        ("自動化回歸測試 (pytest)", [
            "撰寫 12 項端對端回歸測試，涵蓋數學引擎、資安防護、單日鎖盤與跨運動隔離。",
            "總程式碼測試覆蓋率達 84%（核心數學與回測模組超過 97%）。",
        ], AMBER),
    ]
    for i, (stitle, sbullets, scol) in enumerate(sec_cards):
        row = i // 2
        col = i % 2
        add_card(s8_sec, 0.55 + col * 6.28, 1.82 + row * 2.48, 5.95, 2.25, stitle, sbullets, accent=scol, title_size=15.5, body_size=13)

    # =========================================================================
    # SLIDE 9: 時間序滾動回測消融分析與實盤紀錄 (依建議修正統計呈現與誠實檢討)
    # =========================================================================
    s9_bt = prs.slides.add_slide(blank_layout)
    add_header_and_footer(
        s9_bt, 9, total_pages, "08 · EVALUATION & LIVE LOG",
        "時間序回測消融分析與實盤驗證紀錄",
        "採 Walk-Forward 時間序滾動評估（191 場 NBA 真實完賽樣本），並與近期純賽前封盤實戰對照",
    )

    add_textbox(
        s9_bt, 0.55, 1.72, 12.2, 0.34,
        "NBA 滾動回測消融實驗（36 場暖機，191 場真實 ESPN 完賽樣本）",
        font_size=14.5, color=CYAN, bold=True,
    )
    rows_data = [
        ["模型階段", "評估樣本", "準確率", "Brier Score", "與純 Elo 差異"],
        ["Baseline 1：純 Elo 評分（單因子基準）", "191 場", "56.5%", "0.2433", "基準"],
        ["Baseline 2：Elo + 主客場 + 疲勞（3 因子）", "191 場", "60.2%", "0.2385", "+3.7%"],
        ["Full Model：完整多因子融合（全場次）", "191 場", "56.5%", "0.2390", "0.0%"],
        ["高信心子集：S 級閘門篩選（獨立子集）", "37 場", "78.4%", "0.1618", "不同樣本池不直接相減"],
    ]
    table_shape = s9_bt.shapes.add_table(5, 5, Inches(0.55), Inches(2.10), Inches(12.23), Inches(2.38))
    table = table_shape.table
    col_widths = [5.13, 1.35, 1.45, 1.65, 2.65]
    for ci, cw in enumerate(col_widths):
        table.columns[ci].width = Inches(cw)

    for ri, row in enumerate(rows_data):
        for ci, val in enumerate(row):
            cell = table.cell(ri, ci)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if ri == 0:
                cell.fill.fore_color.rgb = RGBColor(16, 32, 72)
            elif ri == 2:
                cell.fill.fore_color.rgb = RGBColor(14, 38, 62)
            elif ri == 4:
                cell.fill.fore_color.rgb = RGBColor(8, 46, 42)
            else:
                cell.fill.fore_color.rgb = CARD_BG if ri % 2 == 1 else CARD_BG_ALT
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = val
            r.font.name = FONT_ZH
            r.font.size = Pt(12 if ri > 0 else 12.5)
            r.font.bold = (ri in (0, 2, 4))
            if ri == 0:
                r.font.color.rgb = CYAN
            elif ri == 4:
                r.font.color.rgb = EMERALD
            else:
                r.font.color.rgb = TEXT_MAIN

    add_card(
        s9_bt, 0.55, 4.70, 5.95, 2.18,
        "客觀發現與限制（不誇大複雜度）",
        [
            "簡單核心因子（3 因子 60.2%）在全場次表現最佳；加入複雜因子後全場次未再提升，可能源於因子重疊與樣本量有限。",
            "S 級子集（37 場 78.4%）僅代表高信心篩選潛力；英超排除和局二分類（30 場 73.3%）樣本偏小，皆仍需長期驗證。",
        ],
        accent=AMBER, title_size=14.5, body_size=12.2, space_after=6,
    )
    add_card(
        s9_bt, 6.83, 4.70, 5.95, 2.18,
        "近期純賽前封盤實盤紀錄（NBA，持續追蹤中）",
        [
            "12/26：3/5 (60.0%) ｜ 12/27：5/8 (62.5%) ｜ 12/28：9/12 (75.0%) ｜ 12/29：3/4 (75.0%)。",
            "4 日實盤累計 20 勝 9 敗 (69.0%)；目前已凍結參數停止微調，持續累積足夠場次以驗證長期穩定度。",
        ],
        accent=EMERALD, title_size=14.5, body_size=12.2, space_after=6,
    )

    # =========================================================================
    # SLIDE 10: 結論、開發方式與 Q&A
    # =========================================================================
    s10 = prs.slides.add_slide(blank_layout)
    set_slide_bg(s10)
    add_rect(s10, 0, 0, 13.333, 0.10, fill_color=CYAN, border_color=None)
    add_rect(s10, 8.8, 0, 4.533, 0.10, fill_color=MAGENTA, border_color=None)
    add_rect(s10, 0, 7.40, 13.333, 0.10, fill_color=EMERALD, border_color=None)

    add_textbox(
        s10, 0.8, 1.05, 11.73, 0.85,
        "Thank You  ·  Q & A",
        font_size=44, color=CYAN, bold=True, align=PP_ALIGN.CENTER, font_name=FONT_EN,
    )
    add_textbox(
        s10, 0.8, 1.98, 11.73, 0.45,
        "歡迎指導老師與評審現場檢視系統運作與實盤對答案紀錄",
        font_size=19, color=TEXT_MAIN, align=PP_ALIGN.CENTER,
    )

    add_rect(s10, 1.35, 2.82, 10.63, 1.08, fill_color=CARD_BG, border_color=EMERALD, border_pt=1.4)
    add_textbox(s10, 1.65, 2.94, 9.8, 0.32, "Live Public Demo（公開線上展示）", font_size=13.5, color=EMERALD, bold=True)
    add_textbox(s10, 1.65, 3.30, 10.0, 0.45, "https://sports-win-rate-analyzer.onrender.com", font_size=19, color=TEXT_MAIN, bold=True, font_name=FONT_EN)

    add_rect(s10, 1.35, 4.14, 10.63, 1.08, fill_color=CARD_BG, border_color=CYAN, border_pt=1.4)
    add_textbox(s10, 1.65, 4.26, 9.8, 0.32, "GitHub Repository（完整原始碼、測試與更新紀錄）", font_size=13.5, color=CYAN, bold=True)
    add_textbox(s10, 1.65, 4.62, 10.0, 0.45, "https://github.com/devilsatan78912-oss/Repository-name", font_size=18, color=TEXT_MAIN, bold=True, font_name=FONT_EN)

    add_rect(s10, 1.35, 5.46, 10.63, 0.78, fill_color=CARD_BG_ALT, border_color=BORDER_DIM, border_pt=1.0)
    add_textbox(
        s10, 1.60, 5.58, 10.15, 0.56,
        "開發說明：本專案採 AI 協作開發，由開發者主導需求定義、架構迭代、實盤驗收與錯誤修正（如賽前封盤機制、跨運動隔離與資料一致性）。",
        font_size=12, color=TEXT_MUTED, align=PP_ALIGN.LEFT,
    )

    add_textbox(
        s10, 1.0, 6.48, 11.33, 0.50,
        "免責聲明：本系統僅供資料科學、統計建模與軟體工程學術研究展示，所有勝率與回測結果均基於公開資料推算，不構成任何博弈或投資建議。",
        font_size=11, color=TEXT_MUTED, align=PP_ALIGN.CENTER,
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUTPUT_PATH))
    return OUTPUT_PATH


if __name__ == "__main__":
    out = build_presentation()
    print(f"Presentation generated successfully: {out} ({out.stat().st_size} bytes)")
