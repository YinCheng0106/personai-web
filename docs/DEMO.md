# PersonAI Demo Configuration Doctor — Phase 1

## 用途與結果界線

Doctor 僅離線、唯讀比對明確提供的 Web／API 設定與 demo 政策。它不匯入應用程式、不載入 dotenv 套件、不使用行程環境變數覆寫輸入，也不搜尋 `.env`、`.env.local`、遠端 Supabase 設定或正式環境憑證。

此工具不負責部署、服務管理或判斷應用程式是否可展示。

| 結果 | 意義 |
| --- | --- |
| `PASS P_CONFIGURATION` | 本次明確輸入的設定符合 Phase 1 離線政策；不是應用程式 readiness |
| `FAIL E_*` | 設定缺漏、含糊、無效或違反政策，需人工修正來源後重跑 |
| `NOT VERIFIED N_*` | 離線設定不足以確認該事項；不推定成功或失敗 |

退出碼 `0` 表示設定檢查沒有 FAIL；即使退出碼是 `0`，仍會有 NOT VERIFIED。退出碼 `1` 表示設定或檔案檢查失敗，`2` 表示 CLI 引數無效。自動化只能把 `0` 視為設定檢查通過，不能據此宣告 demo 就緒。

## 安全執行方式

需要 Python 3.10 以上與標準函式庫，不需安裝依賴。以下檔案路徑、連接埠與資料庫名稱是操作範例，不會由工具建立或配置。先由負責人確認獨立 demo 資料庫，再手動提供完整引數。

```bash
cd /Users/yincheng/development/personai-web
python3 -B scripts/demo_doctor.py \
  --web-env /absolute/path/to/demo-web.env \
  --api-env /absolute/path/to/demo-api.env \
  --mode local \
  --db-host 127.0.0.1 \
  --db-port 5544 \
  --db-name personai_demo \
  --db-isolation isolated-demo
```

公開展示改用 `--mode public`，仍須明確指定其餘引數。公開 Web、API、JWKS 與允許來源需用 HTTPS，WebSocket 需用 WSS；資料庫仍限定明確核准的本機 loopback 目標。工具沒有核准遠端資料庫的開關。

```bash
python3 -B scripts/demo_doctor.py --help
python3 -B -m unittest discover -s scripts/tests -p 'test_demo_doctor.py' -v
```

勿在命令列放入密碼、token 或完整資料庫 URL。Doctor 不提供 `--database-url` 或 dump 設定功能；錯誤訊息也不回顯輸入路徑、未知變數名稱、值或原始例外。

## 設定契約

### 必填值

Web 必須明確提供下列九個欄位，不能依賴應用程式的預設值：

| Web 欄位 | 要求 |
| --- | --- |
| `DATABASE_URL` | 下述獨立 demo PostgreSQL 目標 |
| `BETTER_AUTH_SECRET` | 至少 32 個字元、非已知 placeholder、無前後空白；工具只檢查形式，不證明隨機性 |
| `BETTER_AUTH_URL` | Web 根 origin |
| `NEXT_PUBLIC_BETTER_AUTH_URL` | 必須與 server origin 字串完全相同 |
| `BETTER_AUTH_TRUSTED_ORIGINS` | 逗號分隔的完整 Web origin 清單 |
| `AUTH_ISSUER` | 必須與 Better Auth origin、API issuer 字串完全相同 |
| `AUTH_AUDIENCE` | Web／API 完全一致的單一值，不含空白或逗號 |
| `NEXT_PUBLIC_API_BASE` | API 根 origin，HTTP 或 HTTPS |
| `NEXT_PUBLIC_WS_BASE` | WebSocket 根 origin，WS 或 WSS |

API 必須明確提供 `DATABASE_URL`、`AUTH_ISSUER`、`AUTH_AUDIENCE`、`AUTH_JWKS_URL`、`CORS_ORIGINS`。API 的 JWKS 必須精確等於 `BETTER_AUTH_URL` 加上 `/api/auth/jwks`，不接受替代來源或路徑。

Web 的 `src/lib/auth.ts`、`src/lib/auth-client.ts`、`src/lib/api.ts`、`src/lib/socket.ts`，以及 API 的 `src/personai_api/config.py`、`src/personai_api/database.py` 是此版契約的原始碼依據。未匯入或啟動這些模組。

### URL 與來源清單

- 根 origin 採標準形式，例如 `http://localhost:3000`；不能附尾端 `/`、路徑、帳密、query 或 fragment，連空的 `?`、`#` 都拒絕。JWKS 是唯一允許指定固定路徑的欄位。
- 主機須為小寫 ASCII、完整且無歧義；拒絕空連接埠、補零連接埠、反斜線、百分比主機、非標準數字 IP、主機尾端 `.`。IPv6 使用方括號。
- API 與 WS 必須主機與有效連接埠一致，並對應 `http→ws` 或 `https→wss`。預設 80／443 可與明確指定相同連接埠對應。
- HTTPS Web 不得搭配 HTTP API／WS。`public` 模式全部相關 origin 均須 HTTPS／WSS 與形式上可公開的主機；`local` 模式僅接受 `localhost`、`127.0.0.1`、`[::1]`。
- Trusted origins 與 CORS 清單都須包含主要 Web origin。Phase 1 採保守政策：兩個清單的集合必須完全一致，每個項目都通過所選模式的 URL 檢查。順序與逗號旁空白不影響集合比對；重複項目、空項目、萬用字元都失敗。
- 所有已解析欄位（含未使用欄位）若含 `trycloudflare.com` 或其子網域，視為淘汰的 Quick Tunnel 設定並失敗。掃描包含一層百分比解碼；不查詢 Cloudflare 或判斷隧道是否還在運作。即使目前可連線，此政策仍拒絕 Quick Tunnel。
- 除上述契約欄位外，不驗證所有可選 URL，例如 MediaPipe CDN／模型位置；離線 Doctor 本身可執行，不代表整個應用程式能離線運作。

### PostgreSQL 與隔離政策

兩份 `DATABASE_URL` 必須指向相同的主機、明確連接埠及資料庫名稱，且精確符合 `--db-host`、`--db-port`、`--db-name`。

- `--db-host` 僅接受 `localhost`、`127.0.0.1`、`::1`。不做 DNS 查詢，也不把它們視為可互換的字串。遠端、LAN、Supabase、pooler 或其他未核准主機一律 FAIL。
- `--db-port` 必須為 1–65535，URL 也須明確列出，不推定 PostgreSQL 預設埠。
- 資料庫名稱須由小寫英文字開頭、只含小寫英數字與底線，並以底線分隔的 `demo` 命名，例如 `personai_demo`、`personai_demo_2026`、`demo_personai` 或 `demo`。`personai`、`postgres`、`template1` 均不符合此隔離政策。
- Web 接受 `postgres://`、`postgresql://`；API 另接受原始碼支援的 `postgresql+psycopg://`。Web 不接受 SQLAlchemy 專用 scheme。
- 帳號及密碼不可空白；拒絕已知的示例密碼。特殊保留字元須百分比編碼，例如密碼中的 `@` 寫成 `%40`；不輸出解碼結果。允許 Web／API 使用不同資料庫角色與密碼，因為可能採最小權限分工。
- 所有 query 與 fragment 一律拒絕，包含 `sslmode`、`host`、`port`、`dbname`、`options`，避免參數改寫目標或 schema。這是 demo 政策，不是一般 PostgreSQL URL 相容性宣告。
- `--db-isolation isolated-demo` 是操作者明確聲明，不是工具取得的實際隔離證據。資料庫存在與否、角色權限、既有資料、連接埠轉送仍為 `NOT VERIFIED N_DB_ISOLATION`。

目前 Web 原始碼指定 `personai_auth` search path，API 使用其既有資料層。Doctor 不檢查 schema、資料表或 migration；同一獨立 demo 資料庫內可有兩個應用元件的資料。

### 環境檔解析

僅接受 UTF-8 一般檔案，最大 1 MiB；拒絕輸入檔本身是 symlink、目錄、FIFO 或其他特殊檔案。不支援 BOM、跨行值或 escape 語法。

支援空白行、整行 `#` 註解、`KEY=value`、`export KEY=value`、單引號／雙引號 literal 值，以及以空白分隔的行尾 `#` 註解。註解會被忽略，不會執行。引號只用來界定 literal，不提供 shell 或 dotenv 插值。

拒絕重複 key（即使值相同）、`$` 插值／命令替換、反引號、反斜線、控制字元，以及未加引號的 shell 運算子或含空白值。未加引號且沒有空白分隔的內嵌 `#` 也拒絕，避免不同 dotenv 解析器對註解產生歧義。需要保留的 `#`、空白、`&` 等 literal 可使用引號，但 URL 仍需通過對應結構規則。資料庫憑證中的特殊字元應百分比編碼。Doctor 的嚴格子集合不能保證所有 dotenv 實作解讀完全相同，因此實際行程環境仍為 NOT VERIFIED。

未知 key 不視為必填、不顯示名稱或值，但仍須符合 literal 語法並接受 Quick Tunnel 殘留檢查。解析失敗不能因應用程式另有預設值而略過。

## 穩定診斷碼與排解

| 代碼 | 意義與處理方式 |
| --- | --- |
| `E_ARGUMENTS` | 必要 CLI 引數缺漏或格式錯誤；先查看 `--help`，勿貼入秘密 |
| `E_ENV_FILE` | 檔案不存在、非一般檔案、symlink、無法讀取、超過限制或不是 UTF-8；確認明確輸入路徑與權限 |
| `E_ENV_SYNTAX` | 非 literal assignment、不支援的引號／shell 語法或控制字元；手動整理專用 demo 輸入 |
| `E_ENV_DUPLICATE` | 重複 assignment；保留唯一、經確認的值 |
| `E_REQUIRED` | 必填欄位缺漏或空白；明確提供，不借用 production 預設 |
| `E_AUTH_SECRET` | Better Auth secret 過短、已知 placeholder 或含前後空白；由負責人安全產生 demo 專用值 |
| `E_URL` | scheme、主機、連接埠、路徑、帳密或參數不符合 URL 契約；檢查相關欄位，勿將秘密貼到診斷紀錄 |
| `E_PUBLIC_TRANSPORT` | 公開模式缺少 HTTPS／WSS 或主機形式不適合公開；人工確認公開來源 |
| `E_LOCAL_ORIGIN` | 本機模式含非 loopback origin；確認模式與環境未混用 |
| `E_AUTH_ORIGIN` | Better Auth server 與 browser origin 不同 |
| `E_JWT_ISSUER` | Web／API issuer 與 Web Better Auth origin 不同 |
| `E_JWT_AUDIENCE` | Web／API audience 不同或不是明確單一值 |
| `E_JWKS` | JWKS 不等於 Web origin 加 `/api/auth/jwks` |
| `E_API_WS` | API 與 WS scheme、主機或有效連接埠不對應 |
| `E_MIXED_CONTENT` | HTTPS Web 使用不安全的 API／WS |
| `E_ORIGIN_LIST` | 清單含空項目或重複項目 |
| `E_ORIGIN_MISSING` | 清單缺少主要 Web origin |
| `E_ORIGIN_SET` | CORS 與 trusted origin 集合不同；確認額外來源是否必要，勿直接放寬成萬用字元 |
| `E_QUICK_TUNNEL` | 輸入含淘汰的 Quick Tunnel 主機；人工確認穩定 demo origin 後修正輸入 |
| `E_DB_POLICY` | 核准目標不是 loopback、埠無效、名稱無 demo 區隔或缺隔離聲明 |
| `E_DB_URL` | PostgreSQL URL 結構或 scheme 無效、目標資訊缺漏 |
| `E_DB_CREDENTIALS` | 帳密缺漏、已知 placeholder、編碼／控制字元不合規 |
| `E_DB_PARAMETERS` | URL 含 query／fragment；確認參數用途，勿用參數覆寫核准目標 |
| `E_DB_HOST` | 遠端或不符合明確核准的 loopback 主機 |
| `E_DB_PORT` | 不符合明確核准的埠 |
| `E_DB_NAME` | 不符合明確核准的 demo 資料庫名稱 |
| `E_DB_TARGET` | Web 與 API 指向不同資料庫目標 |
| `P_CONFIGURATION` | 僅設定檢查通過 |
| `N_BUILD_PROVENANCE` | 無可靠的 commit＋環境指紋綁定證據，不推定 `.next` 正確 |
| `N_DB_ISOLATION` | 未查驗實際資料、權限、schema、資料庫擁有者或轉送目標 |
| `N_RUNTIME` | 未驗證 DNS、TLS、JWKS 回應、服務、相機、MediaPipe、登入或 PK |
| `N_ENV_EFFECTIVE` | 明確檔案不證明行程環境／瀏覽器 bundle 的實際值 |
| `N_READINESS` | 設定通過不代表應用程式就緒 |

同一項錯誤可能引發多個關聯診斷。先處理檔案／語法／必填值，再修正 URL 與跨元件一致性。不要以「放寬 CORS」或「改接正式資料庫」消除錯誤。

## development、demo、production 分離

既有 development 設定、專用 demo 設定、production 設定應分開管理。不得把既有 `.env` 自動當成 demo 核准資料；Doctor 也不會替使用者選檔。相同資料庫名稱不證明環境獨立，本機埠也可能轉送至遠端，因此仍需要另階段的證據。

`NEXT_PUBLIC_*` 會進入瀏覽器建置。修改輸入檔不代表既有 `.next` 或已啟動的服務會使用新值。Phase 1 不讀取、刪除或重建 `.next`；即使存在 `BUILD_ID` 或檔案時間看似合理，也固定回報 `N_BUILD_PROVENANCE`，不猜測 commit／環境對應，不印出秘密雜湊或環境指紋。

## 測試與下一階段界線

`scripts/tests/test_demo_doctor.py` 使用 `unittest`、記憶體字典與自動清理的暫存檔。測試封鎖同一行程的 socket／DNS 呼叫，並以合成資料執行 CLI 子行程，確認真正的退出碼與秘密不回顯；不使用任何現有環境檔或連接外部服務。使用 `-B` 避免 `__pycache__`。

本階段不安裝依賴、不建立資料庫、不執行 migration、不啟停服務、不改連接埠／DNS／Cloudflare、不接觸正式資料，也不修改 `/Users/yincheng/development/personai-demo`。

最小 Phase 2 建議：另行核准一份建置 provenance manifest 契約，將 source commit 與允許公開的 client 設定指紋綁定，再規劃驗證方式。不得把 server secret、密碼或完整資料庫 URL 納入可分享的 manifest。此建議尚未實作；建置、服務管理、部署與實際 E2E 均需新授權。
