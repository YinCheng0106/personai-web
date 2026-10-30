# PersonAI Phase 2B-1 — controlled build admission and evidence

2026-10-30 後續：[2B-1R 隔離證據](BUILD_ISOLATION_2B1R.md) 記錄 API wheel 成功；
[2B-1F](BUILD_OFFLINE_FONTS_2B1F.md) 完成離線字型；
[2B-1G](BUILD_PAGE_EXPORTS_2B1G.md) 修復 Page exports，取得完整隔離 Webpack build
成功與實際 BUILD_ID。一般 tsc／lint 仍有既有問題，auth 初始化錯誤、runtime／E2E
與完整 release admission 不因建置成功而通過。以下保留原 Phase 2B-1 歷史紀錄。

本次結果為 **BLOCKED／尚不可驗收**。只有準備工作與離線證據檢查完成；未執行 Next.js production build、API wheel build、安裝、資料庫操作、服務管理或部署。這份文件不把預定輸入當成實際建置輸入。

## 來源與核准設定

使用既有兩個主儲存庫的 `chore/demo-reliability-foundation`，沒有建立第二份來源 checkout。進場 Web SHA 為 `4647459a2a0dd272880227b60c8b03132126974e`，API SHA 為 `7819b5dcf074b84b46351411ec84b01e4f37feae`；兩者進場皆 clean，82 項既有離線測試通過。最後採用的本機 revisions 與 clean 狀態由 ignored admission manifest 記錄，不能用進場 SHA 代表後續修改。

使用者另外核准的公開 JSON：`config/demo-public-approved.v1.json`，恰好三個欄位：

| 欄位 | 核准值 |
| --- | --- |
| `NEXT_PUBLIC_BETTER_AUTH_URL` | `https://demo.yincheng.app` |
| `NEXT_PUBLIC_API_BASE` | `https://api-demo.yincheng.app` |
| `NEXT_PUBLIC_WS_BASE` | `wss://api-demo.yincheng.app` |

這是核准輸入，**不是已生效的 production bundle 設定**。網域目前仍屬緊急 demo；核准建置不等於授權切換網域或部署。

建立的私有、不完整 profile：

- Web：`/Users/yincheng/development/personai-web/.demo-config/web.build.env.local`。
- API：`/Users/yincheng/development/personai-api/.demo-config/api.build.env.local`。

兩個目錄均 0700、檔案均 0600，Git 忽略整個 `.demo-config/`。沒有複製任何既有憑證，也沒有產生 placeholder secret。Web 的 `DATABASE_URL`、`BETTER_AUTH_SECRET` 與 API 的 `DATABASE_URL` 刻意缺漏。`AUTH_AUDIENCE=personai-api` 採既有應用程式契約；其餘非私密 server URL、issuer、trusted origins、JWKS、CORS 均明確填入並以 Doctor 檢查。缺少上述三個值時 Doctor 必須失敗。

資料庫只是核准計畫：`127.0.0.1:55433/personai_demo_release`。首次建立 profile 前，`lsof` 未找到佔用，TCP bind 成功後立即 close，沒有 listen 或 PostgreSQL 連線。這不保證後續仍可使用，也不證明資料庫存在、權限、schema 或隔離。未接觸 55432 或 Supabase。

## 隔離設定與尚未解除的建置閘門

`next.config.mjs` 僅在明確設定 `PERSONAI_RELEASE_ID` 時選用 `.demo-releases/<32位小寫hex>/next`。不接受任意路徑、空值、絕對路徑或 traversal，拒絕輸出路徑元件為 symlink、非目錄，以及任何已存在的 next 產物目錄；未設定時仍回傳原本的空設定。這是輸出配置的準備，不是安全 build launcher，也不應直接執行 build。

`.demo-releases/` 為 Web 儲存庫內的 ignored 私有輸出位置。現有 `.next` 不移動、不刪除、不借用 cache。本階段沒有產生 production build 目錄。沒有呼叫 `next build` 或 `hatch build`。

首次 82 項 preflight 測試產生的兩個 Python `__pycache__` 目錄已保留，並以精確的 scripts 路徑忽略；後續測試一律使用 `-B`。它們不是 release 輸入，也沒有為了 clean 狀態刪除任何既有目錄。

已檢查本機安裝的 Next.js 16.1.7 實作：

- `node_modules/@next/env/dist/index.js`：production 依序讀取 `.env.production.local`、`.env.local`、`.env.production`、`.env`。繼承值優先，但本機檔案仍被讀取，而且會補入缺少的變數。`__NEXT_PROCESSED_ENV` 也不能阻止前面的檔案讀取。合成測試直接執行已安裝的 loader 證實繼承值保留、本機額外值仍進入環境；沒有對真實 `.env.local` 執行 loader。
- `node_modules/next/dist/lib/typescript/writeAppTypeDeclarations.js`：route types import 含 distDir，隔離建置會試圖改寫根目錄 `next-env.d.ts`。
- `node_modules/next/dist/lib/typescript/writeConfigurationDefaults.js`：可能改寫 tsconfig 的 include。根目錄 `next-env.d.ts` 與 `tsconfig.json` 都必須保留。
- `src/app/layout.tsx` 使用 `next/font/google`，全封鎖網路的 build 可能需要額外處理字型輸入；本次未下載字型，未使用舊 build cache 規避。
- `src/lib/auth.ts` 在匯入時建立 `pg.Pool`；沒有在本階段匯入它，也沒有假設 production build 絕不查詢資料庫。

實際 build 仍缺少：專用憑證／secret、有效環境的受控供應與 dotenv 讀取隔離、TypeScript 輸出隔離、建置時網路／資料庫連線的 fail-closed 邊界、完整依賴與字型輸入證據。只有設定 `distDir` 或設定幾個 process variables 都不能解除上述閘門。`prepare` 永遠只建立 BLOCKED 的 admission 草稿，不會自動執行或授權 build。

## 工具鏈與依賴限制

進場觀察：Bun 1.4.4、Node v26.12.1、Next.js 16.1.7、預設 Python 3.13.11、Hatch 1.16.5。預設 Python 沒有 hatchling 或 build；Hatch 自己的既有 pipx Python 環境可找到 hatchling 1.29.0。這些是可用工具的觀察，並非一個已執行建置的 toolchain。

Web 有 `bun.lock`，沒有因本階段安裝或改寫 `node_modules`。未驗證現有安裝完整符合 lockfile，也沒有把既有安裝宣稱為 frozen resolution。未來若安裝，需在明確核准且不改動 development 的隔離依賴位置使用 frozen lock。

API 的標準 Hatchling wheel 定義已存在，版本為 `0.0.1`，不必為了產生標準 wheel 修改版本檔。`pyproject.toml` 的 build requirement `hatchling` 未 pin，runtime dependencies 使用下限，沒有完整 runtime lockfile；wheel 也不內含 FastAPI 等 runtime 依賴。必須分開記錄 builder 實際套件版本、wheel 的 Requires-Dist 與未來 runtime resolution。不能把 Hatch 工具環境的套件清單當作已解析的 API runtime 環境。

## v2 離線證據契約

`scripts/demo_build_evidence.schema.v2.json` 與 `scripts/demo_build_evidence.py` 為獨立 v2。Phase 2A 的 v1 schema、產生器、驗證規則與原測試均保留。v1 的 strict verify 仍不允許升格建置驗證。

v2 記錄：兩個完整 revisions／clean 狀態、五個明確來源輸入檔 digest、核准 public config 與 fingerprint、綁定來源和輸入的 fingerprint、同次 run 的 invocation IDs、指令識別、exit code、建置前後 source snapshots、工具鏈版本、實際 Next BUILD_ID、wheel 版本、artifact digest、依賴 inventory digest、runtime 與 E2E 固定 NOT VERIFIED。

`builds: null` 加上非空 blockers 明確表示 **尚未建置**。驗證器必須以非零退出，不得把草稿當 release。`prepare` 需要來源 clean；私有 profile 不完整不會被既有 process environment 或 development `.env` 補值。

對明確提供的 PRODUCED 紀錄，`verify` 要求：兩個 build receipts 全部存在、同一 run、兩個指令成功、來源在前後及目前一致、精確核准 public config、兩個 artifact 及兩個依賴 inventory digest 一致。Web tar 需有 `next/BUILD_ID`、`required-server-files.json`、server/static 項目且 ID 相符；wheel 檢查 personai-api METADATA／版本及必要包裝項目。不解壓縮、不匯入應用程式，拒絕 symlink 與 traversal。

**信任限制：這些 receipts 是本機未簽章觀察紀錄，工具不認證作者，也不證明來源到產物的因果關係。** 任何有權同時改 manifest、receipts、驗證器與檔案的人均能重寫證據。成功訊息刻意為 `BUILD RECORDS AND ARTIFACT BYTES CHECKED`；不輸出無條件的 VERIFIED BUILD。它不是可信 builder、簽章 attestation、完整 runtime 封裝檢查或可部署性證明。SHA-256 只證明比對的位元組一致。

`rollback-check` 只是重新驗證操作者明確指定的既有 candidate；不自動挑最新、不搬移或覆寫檔案、不切換指標、不啟停服務。即使檢查成功，也不等於授權實際 rollback。

```bash
python3 -B scripts/demo_build_evidence.py prepare \
  --web-repo /Users/yincheng/development/personai-web \
  --api-repo /Users/yincheng/development/personai-api \
  --approved-public-config config/demo-public-approved.v1.json \
  --web-env .demo-config/web.build.env.local \
  --api-env /Users/yincheng/development/personai-api/.demo-config/api.build.env.local
```

輸出為非私密 JSON 草稿，退出碼 **1**。請只用 exclusive-create 寫入全新私有輸出檔；不要用一般 shell redirect 覆寫既有產物。`verify`／`rollback-check` 使用共同的兩個 repo 與 approval 引數，另明確指定 `--manifest` 與 `--artifact-root`，不接受 env 輸入。診斷只印固定代碼，CLI 引數錯誤為 2，其他失敗為 1，離線紀錄檢查成功為 0。

## 驗證與保留證據

```bash
python3 -B -m unittest discover -s scripts/tests -v
```

新增測試全部採合成 SHA、example.com origins、合成 tar／wheel／依賴 inventory。涵蓋有效紀錄、缺漏／修改產物、dirty、public mismatch、Quick Tunnel、錯誤 ID、digest、失敗 invocation、部分產物、schema、secret redaction、唯讀 rollback 與真正 CLI 非零退出。額外檢查每一個 server 必填值、錯誤資料庫／JWKS／CORS、0600／0700 與不得環境 fallback、Next config traversal 拒絕，以及實際安裝 loader 的合成優先序測試。主測試行程封鎖 socket／DNS，CLI 子行程也封鎖 socket。

最終在 Web、API 兩個工作目錄分別執行同一套測試，皆為 **117 passed（原有 82＋新增 35）**。實際 dedicated profile 的 Doctor 退出碼為 1，恰有 Web DATABASE_URL、Web BETTER_AUTH_SECRET、API DATABASE_URL 三項 E_REQUIRED；這是正確阻擋，不是 configuration PASS。

私有進場保留快照、最後報告與 BLOCKED admission manifest 放在 `.demo-releases/phase2b1-20261030/`。保留快照含原 development env 的內部比對摘要，不能公開。對外報告不包含秘密或秘密 digest。最終以 snapshot 位元組／metadata 比對確認 `.next`、既有 env、`next-env.d.ts` 與 `tsconfig.json` 保留，並重新檢查原有服務 PID；沒有連線服務做 health probe。

## 下一步與 Phase 2C

先在 **Phase 2B-1** 補齊安全必要輸入與隔離實作，檢查來源／設定、提交後 clean，才能執行全新受控 build，取得真正 BUILD_ID、wheel、artifact digests 與本機建置觀察證據。需要獨立可信來源到產物保證時，另加明確 trust policy 與 builder attestation，不能讓本機 JSON 自我認證。

只有 2B-1 實際產物驗收後，最小 Phase 2C 才是另案核准：先做既有服務唯讀清冊，再設計獨立 candidate 的 PID／cwd／封裝／build identity 查核。新服務、資料庫佈建、停啟、切換 tunnel 與真實 E2E 各自需要明確範圍；本次均未執行。
