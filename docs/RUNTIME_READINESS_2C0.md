# PersonAI Phase 2C-0 — Isolated Runtime Readiness

2026-10-31（Asia/Taipei）。**2C-0 設計與離線檢查完成；實際 runtime startup 仍 BLOCKED。**
Runtime／E2E **NOT VERIFIED**。沒有啟動 Web/API、建立 DB、執行 migration、
產生可用密鑰、安裝 runtime 依賴、改寫 `.env` 或進行公開部署。

## 1. 原始 release 證據重驗

唯一永久來源仍是 `/Users/yincheng/development/personai-web` 與
`/Users/yincheng/development/personai-api`，兩者均沿用既有
`chore/demo-reliability-foundation` checkout。進場 HEAD 分別為
`559c49c3ef4561830c81a274546db86121fc0928` 與
`3e88c665a045aafd37036e5cccdce7230bc056e6`，工作目錄乾淨；Web HEAD
包含建置後文件，不是建置 source identity。沒有建立 worktree／duplicate checkout。

實際讀取並重新執行 v3 verifier，核對 candidate、approval、原始 receipts、
Git source manifests、dependency/toolchain/install/env sidecars、output manifest、
封存內容與既存 admission result。完整核對結果保存在
`RUNTIME_READINESS_2C0.evidence.json`。所有 mandatory evidence 均存在且吻合；
任何後續缺失／變更都必須重新拒絕，不能沿用本次 PASS。

| 項目 | 實際核對身分 |
| --- | --- |
| Web source / tooling revision | `755ed2560a4be889dae769fc279975ca3d7f5d29` |
| Web BUILD_ID | `Ep8oiZ87kpf2OwMzBaHxL` |
| Web archive SHA-256 | `734991f733b2fac8b903900228444990d900a53b3421b210c8bf70a3f6f71c33` |
| API source | `3e88c665a045aafd37036e5cccdce7230bc056e6` |
| API wheel SHA-256 | `aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f` |
| Candidate SHA-256 | `3e1f0a6d984556d1c2be2636557bf553a8a69c712cccfd615d13c07f6d34e9d9` |
| Approval SHA-256 | `e97ca032a912786fe408d2c33990aa8f1b1730a250d9c67a6ba060cd6a508d0b` |
| Public config fingerprint | `sha256:5f27d833e9f36b40fc2d1ec197fd76fa384ee4ba7a56e6a7cbca1041170527b2` |

Web evidence root：`/Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp`。
API root：`/Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm`。
正式檔案是 `final-release-candidate.v3.json`、`final-release-approval.v3.json`、
`final-admission-result.json`；原始 artifact／receipts 沒有改寫。

已確認 Web frozen offline install、Bun lock 前後相符、57,798 筆 dependency
inventory、7 次有效 Next env observations（無 dotenv／private inputs），以及
明確核准的 Webpack build argv。Node `v26.12.1`、Bun `1.4.4`、Next `16.1.7`、
TypeScript `5.9.3`、Better Auth `1.6.9`、React `19.2.4`、pg `8.20.0`。
API builder 是 Python `3.13.11`／Hatchling `1.29.0`；builder environment
證據只證明 wheel 建置條件，沒有 runtime dependency install 證據。

**COMBINED ADMISSION PASS（build only）**。這些仍是 unsigned local observations，
不認證作者、不建立外部 builder attestation，也不能防止 approval 與所有本機輸入
被協同重寫。2B-1I 的 build-quality 歷史 PASS 不轉成此次 runtime PASS。

## 2. Web 與 API 的 runtime packaging

### 2.1 實際封存內容與必要補件

Web tar 只有 `next/`，291 個 members／215 個 regular files，組裝時必須對應到
runtime root 的 `.next/`。`distDir=.next`、沒有 standalone output。13 份 NFT
traces 共列出 733 個 unique files，其中 706 個不在封存內：704 個 node_modules
檔案，另有 `package.json` 與 `src/lib/auth.ts`。完整名稱見 evidence JSON。

現有 tar **不是完整可執行套件**。最小可重現的首版組裝策略如下，均尚未執行：

1. 先重驗原 tar，再安全解到新的自有 runtime directory；拒絕 absolute paths、
   traversal、links、重複 entries。保留 tar 原 bytes，不回寫或重新壓縮原件。
2. 從 exact Web Git revision 匯出 `package.json`、`bun.lock`、`next.config.mjs`、
   `scripts/verify_local_fonts.mjs`、完整 `public/` 與 traces 指定的 `src/lib/auth.ts`。
   逐檔對 Git blob／既存 source manifest 核對；不複製原 `.env`、`.next` 或 node_modules。
3. 在可丟棄的組裝目錄做原 frozen offline install（含原 build-time dependency set，
   ignore-scripts）；逐檔與已核准 dependency inventory 比對。這會多占空間，但避免
   首版手工裁剪 CLI 的未列入 trace 依賴。快取缺檔即停止，取得新依賴需另外核准。
   原完整 dependency bytes 尚未隨 tar 封存，快取未來可用性不是保證。
4. 另產生組裝 manifest：每個檔案的來源、SHA-256、模式、toolchain／OS／arch、
   原 candidate／approval digests、命令與組裝摘要。給組裝包新的 digest／assembly ID，
   不把它稱為與 `.next` tar byte-identical。
5. 首版使用固定 Node 的 stock `next start --hostname 127.0.0.1 --port 3100`，
   cwd 指向自有組裝 root。這只是**未執行的命令設計**；不從原 repo 啟動，不帶
   `PERSONAI_RELEASE_ID`，不接受自動換埠。自訂 server 增加相容性負擔，本期不採用。

`next.config.mjs` 每次載入都會驗證 public 原始字型，所以即使兩個 emitted WOFF2
已在 `.next/static/media/`，也不能只留下 emitted fonts。缺少的 public 共 6 檔：
`logo.png`、兩個原始 WOFF2、`LICENSE.txt`、`OFL.txt`、字型 `manifest.json`。
logo 透過 Next Image 使用 default optimizer；trace 明確需要 Sharp
`sharp-darwin-arm64.node` 與 libvips `libvips-cpp.8.17.3.dylib`。目前 installed package
metadata 為 Sharp `0.34.5`／libvips package `1.2.4`；組裝須對已核准 inventory
逐檔核對，不能把現有開發 node_modules 當作 runtime 證據。

Next `16.1.7` 的 package engines 要求 Node `>=20.9.0`。本機 Darwin arm64／
Node `v26.12.1` 符合宣告範圍，**尚未做 native loading／production serving 相容性測試**。
SWC 的平台 package 也由 frozen install 管理；不能把 build-only SWC 成功當作
Sharp runtime 成功。純 JS pg 不要求使用 pg-native；不啟用未驗證 native driver。

### 2.2 Standalone 與重新建置的身分

Standalone 能自動收集必要 node_modules 並提供 server.js，對後續縮小 bundle 有益；
官方仍要求另帶 public／static assets。相關行為已與 installed Next source 交叉查看，
參考 [Next output 文件](https://nextjs.org/docs/app/api-reference/config/next-config-js/output)。
官方目前文件版本高於本案 `16.1.7`，不將新文件特性直接套用到本 artifact。

本期不改 output、不重建。日後若選 standalone，必須提交 config 變更、建立新的
source revision、全新 output manifest／BUILD_ID／artifact digest／candidate／approval，
重跑完整 lint、typecheck、tests 與隔離 build admission。不得在原 archive 補上
standalone 然後聲稱是原核准 build。

### 2.3 API wheel 與 Python

wheel 為 `personai_api-0.0.1-py3-none-any.whl`，Requires-Python `>=3.11`，純 Python
tag 只描述本 package，**不代表依賴無原生碼或所有較新 Python 都已驗證**。
9 個直接依賴是：FastAPI standard、websockets、NumPy、pandas、SQLAlchemy、
psycopg binary、python-dotenv、PyJWT crypto、Alembic；皆為下限，沒有 runtime lock。
standard extra 還引入 Uvicorn、Pydantic 等 transitive dependencies；NumPy／pandas、
psycopg-binary、cryptography、pydantic-core、greenlet／可能的 uvloop 等需檢查平台 wheel。

本機可見 Python `3.11.3`、Homebrew `3.12.13`、Anaconda `3.13.11`；首個 local
runtime **提議固定 CPython 3.12.13／Darwin arm64**，不是已驗收的相容性結論。
先在自有環境解析並審閱完整 pinned transitive lock、wheelhouse、SHA-256、ABI／平台，
再 `--no-index`／require-hashes 安裝、pip check、離線 native import smoke。
任何 sdist compilation 或下載都需明確處理，不靜默改用全域／開發依賴。

wheel 沒有 `alembic/` 與 `alembic.ini`，須從 exact API source 另外產生唯讀 migration
bundle 和完整 Git-derived digests，禁止使用 cwd 的未固定 migrations。原 ini 的
`prepend_sys_path=.../src` 不適合 wheel-only layout：使用已審閱的組裝 migration
config，只從 venv 匯入 wheel，並將此衍生 config 另列 digest，不能悄悄改原 ini。

## 3. demo-local／demo-public 設定契約

| 項目 | demo-local | demo-public（僅設計） |
| --- | --- | --- |
| Web/browser／Better Auth origin | `http://127.0.0.1:3100` | `https://demo.yincheng.app` |
| API | `http://127.0.0.1:8100` | `https://api-demo.yincheng.app` |
| WS | `ws://127.0.0.1:8100` | `wss://api-demo.yincheng.app` |
| AUTH_ISSUER，Web/API | 等於 local Web origin | 等於 public Web origin |
| AUTH_AUDIENCE | `personai-api` | `personai-api` |
| AUTH_JWKS_URL，API | local Web origin + `/api/auth/jwks` | public Web origin + `/api/auth/jwks` |
| BETTER_AUTH_URL／TRUSTED_ORIGINS | 只有 local Web origin | 只有 public Web origin |
| CORS_ORIGINS，API | 只有 local Web origin | 只有 public Web origin |
| Web/API backend bind | `127.0.0.1:3100`／`:8100` | 提議仍僅 loopback；proxy／exposure 另議 |

三個 NEXT_PUBLIC 值必須在 build 時固定到該欄的三個 origins，且 runtime env 必須
相同。不可混用 localhost、127.0.0.1、不同 port 或 public issuer。Local 使用
新 cookie/session／測試帳號；不讀 public browser storage、token 或 cookie。
此提議 local public-config 的 canonical fingerprint 為
`sha256:54aa4d8ca3e770b242a24669808b35ecc5fd7110fac544f739df24805251ce33`；
它只是已定義的設定身分，目前沒有相對應 local build／BUILD_ID／admission。

**現有 approved public artifact 不得供 demo-local browser 測試。** 不能因為 Node
server 綁 loopback 就認為 browser 不會打 public API。Local 要另建 candidate：
新的 config fingerprint、全新 BUILD_ID（不得沿用 public ID）、tar digest、完整 output
manifest、frozen dependency／toolchain／env observations、quality checks 和獨立 approval。
同 source commit 配不同 build config 也必須有不同 candidate 身分；若改 build tooling
或設定程式，則另固定新的 source/tooling revision。

目前 v3 admission 明確核准 public config，且仍有固定 public env 驗證。**本期不放寬 v3**。
Local candidate 需要另經審閱的 profile-aware build isolation／admission 版本與負向測試，
才能取得 local build admission；新 runtime checker 的成功不代替此 gate。

未來 local runtime 須由 supervisor 的乾淨 env allowlist 啟動，明確提供全部 mandatory
設定；拒絕額外 NODE_OPTIONS、PG*、proxy、PYTHONPATH／PYTHONHOME／使用者 site、
開發 env fallback。Node 不載入任何 `.env*`；API 需固定並驗證支援
`PYTHON_DOTENV_DISABLED=1` 的 python-dotenv（已查看本機 `1.2.2` 實作，尚未安裝到
runtime），且 venv／cwd 不含任何 `.env`。不從 repo cwd 匯入 API。

Local browser 與服務的測試環境須阻擋所有非 loopback egress，拒絕 demo public hosts；
JWKS 只允許 local Web，禁止 redirect 到 public。Playwright 在 navigation 前先套用
network allowlist，WebSocket 另有攔截；OS 防火牆／sandbox 負向控制也必須有效。
MediaPipe WASM 與 pose model 目前另有 jsDelivr／Google Storage 預設網址，
**本期沒有聲稱完整離線相機流程**；阻擋外連時它們會失敗。若要相機測試，需另行審閱
模型／WASM 來源、授權、摘要及離線封裝，並透過新的 build config/candidate 固定。

兩個 profiles 的目錄、秘密、DB instance 與資料完全分離。因本提案兩者都使用固定
DB port 55433／Web 3100／API 8100，所以**不能同時運行**；切換也不得自動停另一個。
Public 不讀 local DB，也不接既有 public demo。任何並行埠配置需另改契約與候選。

## 4. 專用 PostgreSQL 契約（尚未配置）

目標固定 `127.0.0.1:55433/personai_demo_release`，不使用 emergency DB、Supabase、
現有 development DB 或隱含 SQLite fallback。提議目錄如下，尚未建立：

```text
/Users/yincheng/.local/share/personai-runtime/demo-local/
  identity.json                 # profile / owner UID / instance identity
  releases/<assembly-id>/       # 只有衍生 runtime files，不是 source checkout
  postgres/data/                # 此 instance 專屬 PGDATA，0700
  postgres/socket/              # 私有 socket directory，0700
  secrets/                      # 0700
  state/                        # 0700，PID/start metadata、非秘密摘要
  backups/                      # 0700，僅此 instance
```

Public 改用相鄰 `demo-public/` 私有 root，禁止 links／共用 PGDATA。Instance identity
分別為 `personai-release-demo-local-v1`／`personai-release-demo-public-v1`，建立後另外
保存 PostgreSQL system_identifier、PG major、data_directory、port、listen_addresses、
database OID 與 bootstrap receipt。僅靠路徑或名稱不能證明實際隔離。

提議首版固定 Homebrew PostgreSQL `17.11`（本機 `postgres --version` 已見），
啟動前另固定 binary realpath／digest／版本，避免 Homebrew upgrade 改變執行檔。
`listen_addresses='127.0.0.1'`，固定 55433；socket 只在私有目錄。
HBA 只允許該專用 database 的指定 roles 從 127.0.0.1/32 以 SCRAM 驗證，
不設 trust、不容許非 loopback、不沿用系統 service。

Roles（以下 local 名稱，public 全部以 public 取代 local）：

| Role | 權限與生命週期 |
| --- | --- |
| instance bootstrap administrator | 僅本 instance 初始化／備份與還原管理；不交給 app |
| `personai_demo_local_owner` | NOLOGIN，擁有 DB／schemas／objects |
| `personai_demo_local_migrator` | 專用短期 LOGIN，可 SET ROLE owner 做已核准 DDL；配置後撤銷 LOGIN／移除 runtime 可見密碼 |
| `personai_demo_local_web` | LOGIN，僅 personai_auth schema USAGE／必要 DML／sequence 權限；不是 owner／superuser／BYPASSRLS |
| `personai_demo_local_api` | LOGIN，僅 public 應用表的必要 DML／sequence 權限；不是 owner／superuser／BYPASSRLS |

撤銷 PUBLIC 的 database CONNECT／public schema CREATE，明確授權各 runtime role。
Web pool 既有 `search_path=personai_auth`；API schema 為 public。
Application migration chain 靜態確認為 `0001 → 0002 → 0003 → 0004`，head **0004**；
必須套用 exact-source migration bundle，再實際檢查 public.alembic_version、必要表／
constraints／indexes／privileges，不可用空白 stamp 偽造成功。需要的 app tables 為
inbody_profiles、workout_records、body_profiles、body_measurements。

**RLS 缺口：**0002／0003 enable RLS，卻沒有 grant 給專用 API role 的 policies。
把 migration owner 和 runtime role 分開後，普通 API role 預設被拒絕。
禁止以 superuser／BYPASSRLS 解決。提議在新、獨立 demo DB 的 provisioning SQL 建立
role-scoped policies（receipt revision `demo-api-role-v1`）：僅 API runtime role 可按
現有 API 應用層授權模型存取 app tables；owner／migrator 與 Web 無額外 runtime
存取。若採 USING/WITH CHECK true，必須明確理解這是僅授權受信任 API role 的
backend contract，而不是 DB 逐使用者授權。具體 SQL、DML grants 與拒絕測試須先
審閱，未提供可執行 SQL、未將它混入舊 migration。PostgreSQL 的 owner bypass 與
default-deny 語意見 [官方 RLS 文件](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)。

Better Auth 不由 Alembic 初始化。從 exact Web source、固定 Better Auth／auth CLI
`1.6.9` 與 JWT plugin config 產生並審閱 SQL，schema 固定 personai_auth；不要使用
`npx ...@latest`。核心 user、session、account、verification，加上 JWT 的 jwks table，
實際欄位／indexes 以該版產生的 SQL 為準。保存 auth schema SQL digest、執行 receipt、
驗證結果，再由 migrator 套用、grant runtime 權限。現有 `auth:generate` 會匯入
auth.ts／Pool，不能在本期或未受控環境執行。CLI schema generation／migration 功能
參考 [Better Auth database 文件](https://better-auth.com/docs/concepts/database)，
本案仍以固定安裝版驗證為必要 gate。

僅建立標記為 synthetic 的帳號／session／運動資料，不匯入真實資料、備份或 emergency
帳號。認證成功測試會讓 Better Auth 產生並儲存 JWT private keys，這也是**後續密鑰
配置行為**，本期不觸發。

碰撞檢查在 provisioning 前與 start 前各做一次：TCP 全部 bind families（含 wildcard／
IPv6）、所有 postgres/postmaster process metadata、PGDATA realpath／owner／mode、
postmaster.pid／socket lock、既有 identity／system_identifier。55433 即使無 listener，
也不能認定沒有其他使用相同 data_dir 的 instance。任何未知 owner、stale lock、
system ID 不符均停止人工核對，不刪 pidfile、不自動重用。

Backup 僅限新 instance／此 DB，加密且 0600；bootstrap／migrator credentials 另管。
還原只到已核准的獨立 instance，核對 system identity／schema revision／auth key
一致性；不覆蓋其他 DB。損壞時保留 PGDATA 與 logs，不以 rm/initdb 自動重建。
應用程式回退只能選相容 schema 的舊 assembly；不自動 downgrade DB。

## 5. runtime secrets 與提供流程（尚未生成）

Mandatory secrets：每個 profile 的 BETTER_AUTH_SECRET、Web DB role 密碼、API DB role
密碼；配置階段另需獨立 bootstrap／migration role credentials。Web/API DATABASE_URL
各包含對應密碼，兩者不可共用。JWT 使用 JWKS asymmetric keys，API **不需要**共用
BETTER_AUTH_SECRET 或新增 AUTH_SECRET；JWT private keys 由後續受控 Better Auth
初始化儲存於專用 auth DB，備份時視為 secret。Audience／issuer／origins 不是秘密，
但仍 mandatory，不可採原始碼預設值。單一 Web process 使用 build 產生的 Server
Actions key，未要求新增 runtime encryption-key override；多 instance／key override
是另外的 build／rotation contract。

日後獲授權後：使用 OS CSPRNG 為每個 credential 各取至少 32 random bytes（建議
base64url），不從任何開發／emergency／public env 複製。以 profile-specific 私有
root、umask 077、exclusive/no-follow 原子寫入建立 secret files；目錄 0700，檔案
0600，owner 是管理者 UID，拒絕 hardlinks／symlinks。生成工具只輸出固定成功碼，
不輸出值或 credential hashes，不經 argv、shell export、shell history／CI logs。
記錄「生成器版本／時間／profile／credential ID」，不記值。可在生成流程記憶體內
檢查新批次互異；無須讀取 emergency secrets 來比較。這種來源控制才能建立不重用，
字串長度測試本身不能證明 randomness 或跨環境不重用。

Supervisor 以私有 file descriptor 讀入 secret JSON 並提供給受管 child 的 environment；
不得 `source`／eval，不能 dump env。Secret files 不在 repository、public directory、
Next output 或組裝可下載包內；額外檢查不在 Git tree。Logs 以 0600 保存並過濾 URL
userinfo、session、Authorization／Cookie；現有 library logs 的實際遮罩仍需後續驗證。
不允許 fallback、共享 env file、缺值自動補上開發 credentials。Rotation 要更新新
profile credentials、受控重啟自有程序並註銷舊 sessions；不能影響既有服務。

## 6. 程序擁有權、順序與安全生命週期（設計，未提供 launcher）

提議 ports 為 Web 3100、API 8100、DB 55433，全部 loopback。2026-10-31
20:30:04 台灣時間的唯讀 `lsof -nP ... -sTCP:LISTEN` 查詢無輸出、exit 1，未見
這三埠的 listener；`ps ... comm` 篩選亦未見 postgres／cloudflared／next／uvicorn。
這是當時、當前可見 process scope 的觀察，**不保證可用、不構成持有或健康檢查**。
啟動時仍必須重新核對；不探測現有服務 endpoints。

未來 supervisor：

1. 以 0700 state dir／exclusive lock 建立單次 owner run identity。重驗 build admission、
   original artifacts、assembled `.next` 全 manifest、BUILD_ID、source exports、node／
   python binaries、dependencies、migrations metadata、private env／profile／DB target。
   新 local candidate 沒有 admission 就停止。拒絕已存在且無法完全識別的服務。
2. 記錄 PID、OS process start identity（避免 PID reuse）、UID、executable realpath／
   digest、cwd、run identity、parent／process group、assembly digest、BUILD_ID。
   argv 只包含固定非秘密 flags。PID file 不是證明；要與 OS metadata 重新比對。
3. 依序 DB → DB identity／schema／role readiness → Web → local JWKS／auth readiness
   → API → authenticated API／WS smoke。DB provisioning/migration 先於 application
   start，必須是已核准操作。API 單一 worker，PK rooms 目前是 process-local state。
4. DB readiness 要實際核對 system ID／data_directory／port／schema revisions；
   Web `/`、logo、static files／BUILD_ID 與 auth JWKS；API `/server` 只證明 process
   response，另測 JWT issuer/audience／無效 token 拒絕、正確 session 與 DB query。
   WS analyze／PK 需要另列 authenticated smoke，不能以 HTTP 200 推論成功。
5. `status` 只回報自有程序，secret metadata 不列出；未知 owner 顯示拒絕／需人工
   處理。`stop` 在 signal 前再次核對全部 OS identity，優先 supervisor child handle／
   OS process handle；單純 check-then-kill PID 存在 race，不足以保證安全。失去 handle
   或 identity 變更就拒絕自動 stop，絕不按 port／名稱 `kill`／pkill／fuser。
6. 失敗只清理**此 run 新建立且仍持有正確 identity** 的子程序，逆序 API → Web → DB；
   不停止進場已存在的任何服務。逾時不能自動擴大搜尋或殺程序。不清 DB、不刪資料。
7. Restart 要重新完整 preflight，不用 stale PID；Web/API 可在相容 schema 下由同一
   assembly 重啟。DB crash 保留現場、核對 PG recovery 完成後才啟 app；未知 process／
   port conflict／migration fail 都停止，不自動接管。公開 connectors 不在管理範圍。

2C-0 的 process_identity 僅是純資料比較測試，**沒有實作安全 signaling、launcher、
supervisor 或 live collector**，也不將 JSON 內的 observations 當作即時 OS 證明。

## 7. 新增離線工具、合約與負向驗證

新增 `scripts/demo_runtime_contract.py`，只用標準函式庫與既有 admission modules。
`release` 固定本次來源／candidate／approval／artifact digests，先執行原 v3 verifier
再讀 tar 的 path／BUILD_ID／required-server-files／NFT；不 extract、不修改任何產物。
可重複執行：

```bash
python3 -B scripts/demo_runtime_contract.py release \
  --candidate /Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp/final-release-candidate.v3.json \
  --approval /Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp/final-release-approval.v3.json \
  --web-evidence-root /Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp \
  --api-evidence-root /Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm \
  --web-repo /Users/yincheng/development/personai-web \
  --api-repo /Users/yincheng/development/personai-api
```

`check --contract <absolute-path>` 是未來已審閱 assembly contract 的**離線一致性**
檢查，不會收集 live OS/DB、連線、安裝、生成密鑰或操作服務。合約必須由獨立審閱
固定，不能把即將檢查的檔案現算 digest 後自行填入就稱為核准。
`demo_runtime_contract.example.json` 故意留有 pending 值且不能通過；不是 credentials
或 startup config，不可填入現有 public artifact 以取得 local PASS。

檢查範圍：artifact bytes／BUILD_ID、profile／fingerprint、完整 mandatory env、
private owner/modes、固定 DB target／角色、同 profile secrets 互異、traces 與 public／
config support files 的 inventory coverage／實際 digests、Python 關鍵 packages inventory／
lock linkage、migration revision metadata、port／unexpected process observation。
拒絕 emergency／Supabase 字串、path traversal／symlink、unknown top-level keys；CLI
只輸出固定錯誤碼，無 input paths／值／raw exceptions。

界限：契約內的 fingerprint／digest 不是 local build admission；migration metadata
是 supplied evidence，不能證明 live schema；dependency inventory 不能證明 Python
transitive resolution、native imports、CLI closure 或實際 startup 成功；port/process
snapshot 沒有持有 port、OS freshness 或 signaling 保證。這些均是後續 gate，不能
因本 checker 回傳 0 而啟動。工具沒有 `start`／`stop`／`provision` 命令。

新 synthetic tests 共 **29 個**（含多組 subtests），測試缺少／竄改 artifact、錯誤
BUILD_ID／public-local profile／fingerprint、缺 secret／env key、unsafe DB variants、
credential 重複、0600／0700、錯 JWKS／CORS／dotenv、port conflict／missing observation、
unexpected process／PID reuse、缺少／竄改 dependency、缺 Python dependency、錯誤／
缺少 migration revision metadata、錯 DB instance、emergency／Supabase、path escape／
symlink／tar traversal 與 CLI 非零退出／遮罩。Fixtures 都在自有 TemporaryDirectory；
不連線、不 import apps、不使用真實 DB／秘密或修改既有服務。

## 8. 檔案、驗證結果與下一階段授權

本期僅新增以下五個 Web repo 檔案；API repo 未修改：

- `scripts/demo_runtime_contract.py`
- `scripts/tests/test_demo_runtime_contract.py`
- `scripts/demo_runtime_contract.example.json`
- `docs/RUNTIME_READINESS_2C0.md`
- `docs/RUNTIME_READINESS_2C0.evidence.json`

| 本期實際檢查 | 結果 |
| --- | --- |
| 原 v3 CLI 與新增 release CLI | PASS，包含 artifact／source／config／BUILD_ID／sidecars |
| 既存最終品質證據 | 10 份檔案 digest 符合原 final-evidence-digests；保留既有失敗及其成功重試紀錄 |
| 新增 runtime contract tests | 29 cases PASS（包含 subtests 與真實 CLI 非零／遮罩） |
| 完整 scripts/tests，Web cwd | 210 tests PASS |
| 同一完整 suite，API cwd | 210 tests PASS |
| Pending 範本 | 預期拒絕，exit 1／E_STRUCTURE |
| 新檔案 whitespace／原 tracked diff 檢查 | PASS |

驗證結果亦以 evidence JSON 記錄。本期未重新執行 Web build／產品 Vitest／lint，沒有
應用程式變更；既有品質結果僅核對原證據，不提升為 runtime 驗證。
沒有 Git commit／push／PR／merge，沒有修改原 release
archive、原始環境檔、既有 build admission 程式／schema 或任何產品 runtime source。
Emergency demo 沒有讀取或修改；既有 development services、Cloudflare connectors、
Supabase 皆沒有操作。唯一額外 user-level 寫入為必要 task-observer session checkpoint。

剩餘 blockers：local-origin candidate／profile-aware admission 尚不存在；Web 完整
assembly 尚未產生；API transitive lock／wheelhouse／venv／native compatibility 未驗證；
固定 migration bundle／Better Auth SQL／demo-only RLS policy 未審閱配置；專用 PG
instance／角色／secret 尚未建立；安全 supervisor／live identity collector／egress guard
尚未實作驗收；實際 JWT／session／JWKS／DB／API／WS 與完整 E2E 尚未驗證。

實際 local runtime 啟動需要**下一階段明確授權**，最小範圍可限於：

> 允許從兩個原始 repository 實作並審閱 demo-local profile-aware build admission 與
> 安全 supervisor，建立新的 local-origin Web candidate 並通過品質／provenance gates；
> 在上述專用私有 root 組裝已固定、已審閱的 Node/Python runtime dependencies；
> 生成全新 local-only credentials；建立綁定 127.0.0.1:55433 的獨立 PostgreSQL instance
> 與 personai_demo_release，套用已審閱 migration／Better Auth SQL／角色與 RLS policies；
> 重新核對埠與 OS 身分後，只啟動自有 loopback Web 3100／API 8100 做有限 auth／DB／
> API／WS smoke，再依已驗證 ownership 安全停止。所需下載／wheelhouse 取得須先列明
> 網域、版本與 hashes；runtime／browser 只允許 loopback egress。不得操作 emergency
> demo、既有服務、Supabase、Cloudflare 或任何公開部署／promotion。

此段只是可供下一階段使用的授權範圍，**本期未請求或取得該授權，也未執行**。
停在 Phase 2C-0。
