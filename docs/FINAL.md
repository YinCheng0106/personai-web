# PersonAI 畢業專題結案

2026 年 12 月完成。團隊已停止維護、公開展示與帳號服務。[作品介紹](https://personai-site.vercel.app)保留動作分解與合成資料截圖。靜態原始碼在 [portfolio](../portfolio/README.md)。舊版展場手冊、網域、建置准入紀錄與部署範本只供歷史查考，請勿沿用舊環境或嘗試連回展場。

## 專題成果

我們想知道，一般相機能否讓居家運動者在練習時看到姿勢回饋，事後回顧自己的訓練。最終版本支援深蹲、伏地挺身、次數與姿勢提示、歷史熱力圖、身體量測紀錄，以及雙人房間的 10 秒準備倒數與 60 秒對戰。

- Next.js 16、React 19、TypeScript 與 MediaPipe 在瀏覽器處理相機影像。應用程式透過已驗證的 WebSocket 傳送 33 個關鍵點、可見度、影格編號、時間或未偵測到姿勢的訊息。對手看不到相機影像。
- [FastAPI 後端](https://github.com/YinCheng0106/personai-api)負責可見度檢查、濾波、關節角度、動作狀態機、計次與訓練紀錄。對戰由伺服器計時，依協定檢查用戶端回報的分數。詳見[計時協定](PK_TIMER_PROTOCOL.md)與[追蹤規格](Pose_Visibility_Tracking_Contract_v1.md)。
- Better Auth 在 PostgreSQL 的 `personai_auth` 管理登入狀態與金鑰。FastAPI 以 JWKS 驗證 JWT，透過 SQLAlchemy 存取個人紀錄。Alembic 管理 `public` 內的應用程式資料表。

## 從空白環境重現

將兩個儲存庫的結案版本放在同一個父目錄下。使用 Bun 1.3.14、Node.js 22.12 以上、Python 3.12、Hatch、PostgreSQL 17 與支援相機的瀏覽器。首次安裝套件與取得 MediaPipe 模型、WASM 需要網路。僅瀏覽介紹頁時，直接依 [portfolio 說明](../portfolio/README.md)啟動即可。

1. 在個人專用的本機 PostgreSQL 建立空白資料庫。以下指令假設本機已設定可建立資料庫的帳號與驗證方式。請勿指向共用或正式資料庫。

   ```sh
   createdb personai
   export DATABASE_URL="postgresql://localhost:5432/personai"
   psql -X -v ON_ERROR_STOP=1 "$DATABASE_URL" -c 'CREATE SCHEMA personai_auth'
   ```

2. 在 `personai-api` 執行 `hatch env create`，從 `.env.sample` 建立自己的 `.env`。兩個專案都使用上述本機 URL，必要時填入自己的資料庫帳號。設定 issuer 為 `http://localhost:3000`、audience 為 `personai-api`、JWKS 為 `http://localhost:3000/api/auth/jwks`，CORS 允許該 Web 來源。執行 `hatch run alembic upgrade head` 與 `hatch run alembic check`，再以 `hatch run fastapi dev src/personai_api/main.py` 啟動單一 API 程序。
3. 在另一個終端機進入 `personai-web`，執行 `bun install --frozen-lockfile`。從 `.env.sample` 建立 `.env.local`，替換資料庫 URL 和 `BETTER_AUTH_SECRET`（以 `openssl rand -hex 32` 在本機產生）。確認 Better Auth URL、前端 URL、trusted origins 與 issuer 都使用同一個 localhost 來源，REST 和 WS 分別指向 `http://localhost:8000` 與 `ws://localhost:8000`。保留範本的模型和 WASM 設定。
4. 執行 `bun run auth:migrate` 與 `bun run dev`。開啟 <http://localhost:3000>，以全新的測試身分註冊並允許相機。兩人對戰需要兩個不同帳號與獨立工作階段。請勿輸入真實健康資料。

上例使用資料庫擁有者建立專用 schema，與 CI 一致。另附的 `scripts/bootstrap-auth-schema.sql` 假設已有 postgres、anon 和 authenticated 角色。不要為了示範在共用叢集增設角色。環境檔、私鑰與資料庫內容均不隨原始碼發行。

## 驗證範圍與限制

執行 `bun run lint`、`bun run typecheck`、`bun run test:coverage`、`bun run build`。瀏覽器測試會建立測試帳號，僅能使用隔離資料庫。完整步驟見[測試指南](TESTING.md)。啟動器的雜湊鎖檔保留於 `launcher/requirements.lock`，原展場的 macOS 路徑、快取、備份、網域及外部通道不屬於重現條件。

每台相機只追蹤一人。光線、遮擋與視角會影響計次。訓練回饋與熱量為估算，缺少體重時熱量可為未知。沒有足夠的真人標註資料可量化準確率。對戰房間使用記憶體狀態，連線中斷後須重開，未提供競賽級防作弊能力。退役後無法使用原公開入口、帳號、連線探測或現場雙機流程驗收。
