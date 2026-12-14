# 短線波段每日檢核表

匯總台股短線波段所需的美股、總經、法人與籌碼數據的靜態網頁。GitHub Actions 每個交易日自動抓資料並 commit 到 `data/`，GitHub Pages 直接提供網頁。

## 內容與資料來源

| 時間點 | 指標 | 來源 |
|---|---|---|
| 開盤前 | 道瓊、那斯達克、S&P 500、費半；NVDA、TSM、AMD、AVGO、MU、ASML、ARM、INTC、QCOM、SMCI；AAPL、MSFT、GOOGL、AMZN、META、TSLA、PLTR、ORCL、SPCX；三星、SK 海力士 | Yahoo Finance |
| 開盤前 | 台指期夜盤（近月） | 期交所 |
| 開盤前 | 美債 1／2／10／20 年殖利率、10 年−2 年利差 | 美國財政部官方每日殖利率曲線 |
| 開盤前 | 黃金、白銀、比特幣 | Yahoo Finance |
| 盤中 | 美元/新台幣、電子類成交比重、加權指數 | Yahoo Finance、證交所 |
| 盤後 15:00 | 三大法人買賣超（外資、投信、自營自行/避險）、觀察名單個股法人、買賣超排行 | 證交所、櫃買中心 |
| 盤後 16:00 | 外資/投信台指期淨未平倉、選擇權 P/C Ratio | 期交所 |
| 晚間 | CPI、核心 CPI、非農、失業率 | FRED |
| 晚間 | 融資融券餘額、借券賣出餘額 | 證交所 |
| 晚間 | 三大法人個股買賣超前 15（外資／投信／自營商，依金額） | 證交所、櫃買中心 |
| 晚間 | 主動式 ETF 個股加減碼、新進／出清、各檔異動明細 | 各投信官網 PCF，經 [active-etf](https://nctuwanglin.github.io/active-etf/) 彙整 |
| 每週 | 千張大戶持股比例 | 集保結算所開放資料 |

「今日訊號」依檢核表規則自動判讀（外資連買、期現同步、P/C 是否跌破 100%、融資暴增配法人賣超、自營避險轉向、台幣升貶、夜盤跳空、投信連買中小型 AI 股、主動式 ETF 共識加減碼）。

主動式 ETF 的股數變化已扣除申購買回造成的被動增減；這部分依賴第三方彙整站，若該站停更，頁面會略過此區塊，其他資料不受影響。

### 沒有免費 API、改放連結的項目
- 盤中內外盤比、大單敲進頻率（即時逐筆資料）
- 主力分點買賣超與籌碼集中度
- 大盤融資維持率（證交所不直接公布）
- 借券賣出餘額目前只有上市股票（上櫃股顯示「—」）

## 設定

編輯 `config.json`：
- `watchlist.large`：大型 AI 權值股（看外資）
- `watchlist.small`：中小型 AI 股（看投信），上市櫃皆可
- `history_days`：保留幾個交易日的歷史

## 本機執行

```bash
pip install requests
python scripts/fetch.py
python -m http.server 8000   # 開 http://localhost:8000
```

## 部署

1. 推到 GitHub。
2. Settings → Pages → Source 選 `Deploy from a branch`，分支 `main`、資料夾 `/ (root)`。
3. Actions 頁籤可手動執行「更新每日資料」。排程（台北時間）：週一至五 07:30、15:45、22:45，各時段後另有兩次備援補跑。

本頁僅為資訊整理，不構成投資建議。

## 準時觸發（Cloudflare Worker）

GitHub 自己的排程常延遲數小時或直接跳過，所以用 `cloudflare-trigger/` 這支 Cloudflare Worker 準時呼叫「更新每日資料」；GitHub 原排程保留當備援。

設定一次即可：
1. GitHub → Settings → Developer settings → Fine-grained tokens → 建立 token，Repository access 只選本 repo，Permissions → Actions 設為 Read and write。
2. 在 `cloudflare-trigger/` 執行 `wrangler secret put GITHUB_TOKEN`，貼上 token。
3. `wrangler deploy`。

token 到期前要重做步驟 1、2。
