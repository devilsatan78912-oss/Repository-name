# Sports Win-Rate Analytics Platform (多運動勝率數據分析與預測系統)

一個結合**離散數學圖論、集合論、馬可夫鏈、統計分佈（Elo / Poisson）**與 **AI 賽前簡報 + 知識寶庫自我復盤機制** 的多運動勝率分析網頁平台。

支援三大職業球類運動：**籃球 (Basketball / NBA)**、**棒球 (Baseball / MLB)** 與 **足球 (Soccer / Premier League)**。

---

## 一、 專案目錄架構

```text
D:\sports-win-rate-analyzer\
├── app.py                     # FastAPI 後端入口、REST API 與靜態網頁託管
├── requirements.txt           # Python 相依套件清單
├── .env.example               # 環境變數範本（API Key 絕不寫死在程式碼中）
├── .gitignore                 # Git 忽略規則 (.env, __pycache__, .venv, *.db)
├── README.md                  # 專案說明與離散數學模型文件
├── data/                      # 本地快取資料、歷史賽果與知識寶庫 SQLite 資料庫
│   ├── knowledge_vault.db     # SQLite + zlib 壓縮知識寶庫（自動建立）
│   └── sports_cache.json      # 公開數據快取 / 備援狀態檔
├── static/                    # 現代感單頁 Web UI（深色量化儀表板）
│   ├── index.html
│   ├── styles.css
│   └── app.js
└── src/
    ├── __init__.py
    ├── config.py              # 路徑、運動項目參數與可調式模型權重
    ├── data_fetcher.py        # 公開 API 抓取介面 + 離線備援測試資料集
    ├── math_engine.py         # 離散數學與多因子勝率計算核心
    ├── knowledge_vault.py     # 知識寶庫（黃金命中盤 / 失準復盤 / 動態權重進化）
    ├── backtester.py          # 歷史回測引擎（準確率 / Brier Score / ROI / 校準曲線）
    ├── ai_analyst.py          # AI 數據分析串接（Gemini / OpenAI + 規則版降級）
    └── scheduler.py           # 每 30 分鐘自動更新排程與勝率異動追蹤
```

---

## 二、 快速安裝與啟動

### 1. 建立虛擬環境並安裝套件

```powershell
cd D:\sports-win-rate-analyzer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 設定環境變數（選填）

```powershell
Copy-Item .env.example .env
```

編輯 `.env` 填入 `GEMINI_API_KEY` 或 `OPENAI_API_KEY`。若未填寫，系統仍可完整運行，AI 簡報將自動輸出結構化規則版摘要。

### 3. 一鍵啟動網頁平台（本機）

```powershell
python app.py
```

啟動後請於瀏覽器開啟：`http://127.0.0.1:8000`

### 4. 部署為公共網頁（免費取得永久公開網址）

本專案已內建 `render.yaml` 與 `Dockerfile`，將程式碼推送到 GitHub（`https://github.com/devilsatan78912-oss/Repository-name.git`）後，即可一鍵部署成公開網站：

- **Render（推薦，免寫設定）**：
  1. 前往 [Render](https://render.com/) 並使用 GitHub 登入。
  2. 點選 **New + → Blueprint**，選擇 `devilsatan78912-oss/Repository-name`。
  3. Render 會自動讀取 `render.yaml`，點選 **Apply** 後約 2 分鐘即可取得公開網址 `https://sports-win-rate-analyzer.onrender.com`。
  4. （選填）在 Render 的 **Environment** 分頁填入 `GEMINI_API_KEY` 或 `OPENAI_API_KEY` 即可啟用雲端 AI 簡報。
- **Hugging Face Spaces（Docker 免費託管）**：
  1. 建立新的 Docker Space，將本專案推送上去即可自動建置並公開存取。

---

## 三、 底層離散數學與統計建模說明

本系統核心位於 `src/math_engine.py`，針對主隊 $H$ 與客隊 $A$ 建立五維量化因子：

### 1. 基礎實力評分（Elo + Poisson Distribution）
- **Elo 勝率基準**：
  $$P_{\text{Elo}}(H) = \frac{1}{1 + 10^{-(R_H - R_A)/400}}$$
- **卜瓦松分佈（棒球 / 足球）**：依據雙方預期得分 / 預期進球率 $(\lambda_H, \lambda_A)$，以離散機率質量函數 $P(X=k) = \frac{\lambda^k e^{-\lambda}}{k!}$ 計算勝負（與足球和局）機率矩陣。

### 2. 場地與環境因子（Venue & Environment）
結合主場加成、海拔修正（如丹佛高原對體能與投球尾勁影響）、球場係數（Park Factor）、風向、草皮與室內外屋頂條件，輸出正規化場地優勢分數 $\Delta_{\text{venue}}$。

### 3. 球員互剋與協同矩陣（Directed Weighted Graph & Adjacency Matrix）
建構有向加權圖 $G = (V, E, W)$，其中節點集合 $V = V_H \cup V_A$ 為雙方可用核心球員：
- **跨隊互剋邊（Matchup Suppression）**：$w(u \to v) \in [-1, 1]$ 表示球員 $u$ 對對手 $v$ 的對位壓制（如籃球外線鎖防、棒球投打對決、足球邊鋒對位邊後衛）。
- **同隊協同邊（Teammate Synergy）**：$w(u \leftrightarrow u') > 0$ 表示雙核檔拆/連線加成。
- 透過鄰接矩陣 $M$ 聚合主客隊淨對位優勢：
  $$\Delta_{\text{graph}} = \text{Synergy}(V_H) - \text{Synergy}(V_A) + \sum_{u \in V_H, v \in V_A} \big(M_{u,v} - M_{v,u}\big)$$

### 4. 傷兵名單折損（Combinatorial / Set Impact）
設球隊完整名單為集合 $U$，傷兵集合為 $I \subseteq U$，則可用陣容為差集 $R = U \setminus I$。
考量每位缺陣球員的節點權重 $c_i$（如 EPM / WAR / xG）與替代球員落差 $\text{VORP}_i$，並加入**多核心同時缺陣的非線性協同折損項**：
$$\text{Impact}(I) = \sum_{i \in I} c_i \cdot \text{VORP}_i \cdot \alpha_{\text{status}}(i) + \beta \binom{|I_{\text{core}}|}{2}$$

### 5. 近期戰術與狀態轉移（Markov Chain Transition Matrix）
將球隊近期狀態離散化為 $S = \{\text{Hot}, \text{Steady}, \text{Cold}\}$ 並搭配戰術風格（如快打/陣地戰、高壓逼搶/防守反擊），以轉移矩陣 $T \in \mathbb{R}^{3 \times 3}$ 計算下一場進入強勢狀態的期望機率向量 $\pi_{t+1} = \pi_t T$。

### 6. 知識寶庫動態進化（Self-Adaptive Rules）
`src/knowledge_vault.py` 使用 SQLite + `zlib` 壓縮紀錄每筆預測的「黃金命中盤」與「失準復盤」。每次計算勝率前，模型讀取歷史誤差教訓並微調五項因子權重 $w_k$（冷啟動時自動退回預設權重）。

---

## 四、 免責聲明 (Disclaimer)

本專案僅供**學術研究、離散數學與資料科學教學展示**之用，所有勝率預測、回測指標與 AI 賽前簡報皆基於統計模型與公開/模擬數據推算，**不構成任何形式之投注、博弈或財務建議**。運動賽事存在高度不確定性與突發事件，請勿將本系統用於任何商業博弈用途。
