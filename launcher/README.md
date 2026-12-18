# PersonAI 展場操作

在這台 Mac 登入圖形工作階段，開啟終端機。先接電，展示期間保持喚醒。

```sh
cd ~/development/personai-web
./personai local
```

開啟 [本機版](http://localhost:3410)。請使用 localhost，讓登入網址、Cookie 和 CORS 一致。首次使用相機要允許瀏覽器存取。Local 只供這台 Mac 使用。其他裝置需改用 Public。

## 12 月 17 日現場核對

- [ ] 開場前接電、開蓋、登入 Mac，確認網路與磁碟空間。在上方目錄依序執行 `./personai prepare`、`./personai local`、`./personai doctor`、`./personai backup`。確認兩版快取可用、本機 healthy、備份完成。先試單機登入和動作分析。
- [ ] 核准公開後執行 `./personai public`、`./personai doctor`。確認公開網址、JWKS、CORS、REST/JWT/WS、通道與 PreventUserIdleSystemSleep 都正常。通道用 `caffeinate -i` 防止系統閒置睡眠，關閉通道即釋放。仍須保持開蓋與登入，避免手動睡眠。
- [ ] 以兩台實機分別用場地 Wi-Fi、行動網路開正式網站，使用不同展示帳號。允許相機，測真人深蹲、離開畫面、返回、重設、儲存與歷史紀錄隔離。避免輸入真實健康資料。
- [ ] 兩人進同一個新房號，確認 10 秒倒數、60 秒對戰、雙方分數與勝負。測中途斷線後重開房，最後兩端登出。共用裝置請關閉所有私密視窗。
- [ ] 異常先看 `./personai status` 和 `./personai logs`。確定通道仍在且無進行中對戰才用 `./personai restart`。網路不穩、異常註冊或雙機未通過就執行 `./personai local` 回單機。資料庫身分或遷移異常請停用並保留現場，勿覆寫原庫。
- [ ] 收展時先 `./personai local`，再 `./personai doctor`。確認 tunnel stopped、兩個正式入口均回 530，並用手機行動網路重新整理確認無法登入。若無法聯網，對外停用狀態仍需補查。最後 `./personai backup`，需要關機時再 `./personai stop`。

Public 允許自行註冊。正式通道的登入與註冊依 Cloudflare 提供的來源 IP 各自限流，Better Auth 1.6.9 預設每 10 秒最多 3 次，記憶體計數會隨 Web 重啟歸零。共用 Wi-Fi 可能共用額度，請事先備好展示帳號，遇到 429 先停至少 10 秒再試。這項限制無法阻止多來源濫用。

| 指令 | 用途 |
| --- | --- |
| `./personai prepare` | 有網路時先備好兩版 Next.js、MediaPipe 與 Python 套件。不啟動服務 |
| `./personai local` | 先停止正式通道，再啟用本機版。失敗時也請確認通道狀態 |
| `./personai public` | 開放 [正式網站](https://personai.yincheng.app) 和 [API](https://personai-api.yincheng.app/server)，任何人可到達登入及註冊頁 |
| `./personai status` | 查實際 PID、監聽埠、資料庫、版本、登入和網路探測 |
| `./personai doctor` | 加查工具、原始碼、快取、埠衝突、前次錯誤和 Cloudflare。Local 下也會匿名查正式入口是否已停止 |
| `./personai logs` | 最近 50 筆啟停、失敗、耗時，以及受管程序退出狀態。刻意不保存原始 HTTP、SQL 及程式輸出 |
| `./personai backup` | 資料庫運作時產生私人格式的 PostgreSQL 自訂封存檔，以 pg_restore --list 檢查內容目錄 |
| `./personai restart` | 重啟目前模式的 Web、API 與適用的通道，保留運作中的資料庫。正式通道已停止時須明確指定 local 或 public |
| `./personai stop` | 依序關閉正式通道、API、Web、資料庫。保留帳號、紀錄及快取 |

同模式重複啟動會核對健康狀態。切換、重新建置後啟動與 restart 都會中斷現有對戰，先儲存再操作。兩個模式共用這套專用資料庫，登入來源不同，切換後請重新登入。活動結束先執行 `./personai local`、`./personai doctor`，確認 tunnel stopped。需要關機時先 backup 再 stop。登出或重開機後不自動公開。

## 本機配置

- 固定使用相鄰的 personai-web 與 personai-api 主目錄。這台 Apple Silicon Mac 使用 Homebrew Python 3.12、Node、postgresql@17、cloudflared 與 ~/.bun/bin/bun。Docker 和 Compose 只做選用檢查。
- Web 建置暫存區只帶入前端輸入與固定版本相依套件，產生 standalone server。API 直接載入 ../personai-api/src，使用單一 Uvicorn worker。啟動器不載入主專案環境檔，API 停用 dotenv。快取依來源內容和執行環境分開，變更程式後先重新 prepare。
- 所有服務綁定 127.0.0.1。Local 使用 3410、8410。Public 使用 3310、8310，通道管理埠 49317。PostgreSQL 17 使用 55434，SCRAM 驗證，資料庫 personai。Better Auth 使用 personai_auth，API 使用 public。JWT audience 固定 personai-api，issuer 和 CORS 跟隨網頁來源，API 從同機 Web 讀取 JWKS。
- 私有目錄 `~/.local/share/personai-runtime/production/` 權限 0700。保護 keys.json、admin.pw、tunnel.token、pgdata 與備份。資料庫備份含敏感資料，未加密，也沒有包含叢集角色與啟動器金鑰。另以安全方式保管原始金鑰。不要上傳這個目錄。
- 首次準備需網路或可用套件快取。Python 套件鎖定雜湊，優先使用現存離線 wheel。MediaPipe WASM 來自 tasks-vision 0.10.35，模型依 SHA-256 驗證，兩者由同源 /vision 提供。來源與工具版本不變、快取完好時，Local 核心功能可離線使用。

## 故障處理

狀態碼 0 代表成功，1 代表失敗，2 代表部分服務異常或診斷發現衝突，3 代表已停止，4 代表其他操作持有鎖。unverified 表示當下無法確認該項。歷史錯誤會保留，請以時間和當前狀態判讀。

1. 埠衝突時用 `lsof -nP -iTCP:3410 -sTCP:LISTEN` 查來源，依提示替換埠號。不要以埠號直接終止程序。操作鎖由核心釋放，不要刪鎖檔。
2. 公開啟動失敗時執行 `./personai local`，再看 doctor 和 logs。檢查網路、DNS、TLS、通道路由及 Cloudflare 驗證頁。Local 下正式網址回 HTTP 530 是本次觀察到的正常停用結果。若仍可開啟正式應用程式，先確認有沒有其他連接器。
3. 遷移、角色權限或叢集識別不符時停止操作，保存現況。執行中的已識別資料庫可先 backup。只自動初始化空白專用叢集，僅接受 schema.json 核對過的 Better Auth 1.6.9 與 Alembic 0004。新遷移需先審查和備份，不要刪 PGDATA、重建金鑰或手動 stamp。
4. 鏡頭異常時檢查瀏覽器權限、其他視訊程式與 /vision 資產。正式展示前請用兩支實機完成相機、動作和 PK 彩排。

## 正式通道

已完成首次設定。日常只需 `./personai public`。專用 personai-production 為遠端管理的 Named Tunnel，cloudflared 直接跑在 Mac。兩筆代理 CNAME 指向同一正式通道。規則依序為 personai.yincheng.app → http://127.0.0.1:3310、personai-api.yincheng.app → http://127.0.0.1:8310，最後回 http_status:404。WSS 共用 API 路由。啟動器不寫 DNS。不要同時安裝常駐 connector 或改用舊展示憑證。

只有在經授權的新機器首次設定時，才需在 Cloudflare 控制台的「網路功能 → Tunnels → personai-production」確認上列路由、UUID 與 DNS，複製連接器指令，在本機終端機執行 `./personai setup`，輸入 UUID，將指令貼到隱藏輸入欄。不要貼進聊天或 shell 命令列。拒絕覆寫既有憑證。需要回復舊 DNS 時，先停止正式通道，再由獲授權的管理者依本機 cloudflare-before.json 核對舊目標，另行確認任何紀錄移除。日常切回 Local 無須改 DNS。

## 驗證

```sh
/opt/homebrew/bin/python3.12 -B -m unittest discover -s launcher
```

進階測試會建立測試帳號與運動紀錄。Local 運作時可用 `node launcher/offline.mjs` 進行模擬攝影機測試，需安裝專案 Playwright Chromium。完整雙人測試使用專用 venv 的 python 執行 `-IB launcher/smoke.py local`，約 70 秒。只有正式通道已獲授權且正在運作時才使用 public 參數。測試不會清除資料。
