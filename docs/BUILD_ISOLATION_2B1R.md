# PersonAI Phase 2B-1R — build isolation evidence

2026-10-30（Asia/Taipei）。**API wheel 已產生並檢查；Web build 仍 BLOCKED；整體 release 不可標示 ready。** 本階段到此停止，沒有進入 Phase 2C。

## 1. 阻塞原因與需求分類

| 項目 | 實際證據與結論 |
| --- | --- |
| dotenv／繼承環境 | Next production loader 確實會載入本機 dotenv；本次來源僅從 commit 匯出，拒絕 active dotenv，以空白環境建立輸入，並觀察真正 loader。此隔離阻塞已解除。 |
| 原始 TypeScript 輸出 | Next 可能改寫 next-env.d.ts／tsconfig。所有建置在短期匯出來源執行，sandbox 禁止原儲存庫讀寫；原檔案位元組與 metadata 未變。此隔離阻塞已解除。 |
| Web 套件安裝 | 全新 node_modules 以 frozen lock、offline cache、禁止 lifecycle scripts 安裝成功；未借用開發 node_modules，未取得外部套件。此建置輸入已記錄。 |
| Google Fonts | 真正 Next production build 嘗試下載兩個 stylesheet，網路封鎖下失敗。這是本次 Web build 的直接失敗原因。 |
| PostgreSQL | pg-pool 的 constructor 僅保存設定，connect／query 才建立連線。實際匯入 auth.ts 的 probe 在 secret 檢查失敗前，Pool.connect 呼叫為 0。沒有證據要求先佈建 PostgreSQL；完整 Next build 在字型階段停止，之後是否有 DB-dependent 路徑仍 NOT VERIFIED。 |
| Better Auth secret | better-auth 1.6.9 在 production 初始化拒絕預設 secret；實際 auth.ts 匯入並 await auth.$context，確認缺 secret 時失敗。這證明初始化的要求，**尚不能宣稱完整 Next build 必然在此失敗**，因為此次 build 更早被字型阻擋。沒有產生或提供 synthetic／正式 secret。 |
| API wheel | Hatchling 從版本檔讀取版本並包裝來源，不必匯入應用程式、解析 runtime dependencies 或連線 DB。實際在無應用程式 env、無網路下成功。 |

需求分類：

- **Build-time**：Web 的 Node／Bun／Next、frozen bun.lock 對應的安裝內容、Google Fonts CSS 與字型檔；API 的 Python／Hatchling 與其 builder dependencies。
- **Runtime**：Better Auth secret、可用且隔離的資料庫／權限／schema、JWT issuer／audience／JWKS、CORS，以及 API runtime dependency resolution。這些不能由 wheel 包裝或失敗的 Web build 證明。
- **Test-only**：離線工具測試中的合成 origins／secret 拒絕案例／合成 Git repository，不是 release 輸入。API 既有一般應用程式測試使用記憶體 SQLite；PostgreSQL integration tests 是另行 opt-in，會建立測試資料庫／角色與執行 migrations，本次沒有執行。原有 117 指的是 demo 離線工具測試，不是全部應用程式測試。

## 2. 隔離策略

主要儲存庫仍是唯一來源；不建立 Git worktree、永久 checkout 或服務。每次由完整 committed SHA 執行 Git archive，另以 ls-tree 清單和 Git blob SHA 逐檔交叉核對，避免 export-ignore／export-subst 靜默改變輸入。拒絕 symlink、submodule、路徑逃逸、active dotenv、node_modules、.next、.demo-config 及 .demo-releases 輸入。

暫存根由 mkdtemp 在 canonical `/private/tmp` 建立，0700，確認目前 uid、canonical path、非 symlink 及 0600 ownership token。HOME、TMPDIR、cache 均指向該根。環境由零建立，不複製 os.environ，不讀 development profile，不匯入舊 .next，不設定 PERSONAI_RELEASE_ID。

macOS sandbox-exec 對整個子行程樹拒絕 network*；拒絕所有檔案寫入，只放行當次暫存根與 /dev/null；拒絕使用者 home 的讀取，只放行明確的 Bun binary／唯讀 cache 和既有 Hatch builder 環境。原始兩個 repository 與 personai-demo 因此都不能被 builder 讀寫。這是本機 OS 邊界，並非防禦 root／同 uid 可改寫觀察者的獨立可信 builder。

原有目錄不刪除、不覆寫。清理僅接受本次 root／token，且須先確認外部 0700 evidence directory 的 preserved.json、每個保留檔案及其摘要。證據先保存，再移除本次來源。失敗的 .next 不被包裝為產物。

首次 Web 嘗試期間曾在同一來源樹建立 auth 診斷檔，該 receipt 明確標為 inadmissible，僅保留診斷用途。正式結果使用另一個全新 root、重新匯出與 frozen install，沒有並行來源修改；正式 build 前所有追蹤檔案摘要相符，build 後追蹤檔案變動為空。

## 3. 檔案與來源版本

本次 Web 新增：

- scripts/demo_build_isolation.py：來源匯出、空白環境、sandbox invocation、證據清理檢查的明確 primitives；沒有部署／服務介面。
- scripts/demo_next_env_observer.cjs：觀察實際 @next/env loadEnvConfig 回傳值與 process.env；設定偏差立即失敗，不輸出未知值／secret／secret hash。
- scripts/tests/test_demo_build_isolation.py：19 項隔離測試。
- docs/BUILD_ISOLATION_2B1R.md：本報告。

另在 docs/CONTROLLED_BUILD.md 加入本報告指標。沒有更改 UI、auth、Next config、tsconfig、next-env 或 API repository 任何檔案。

進場 Web `ad4e95157396a8d651250720e987421a3e8bb2f9`／API `3e88c665a045aafd37036e5cccdce7230bc056e6`，兩者 branch 都是 chore/demo-reliability-foundation 且 clean。

工具本機提交：`7420145dd9277ca878c78a584e9dddb82b0b2c64`，`chore(build): add network-denied ephemeral build isolation`。Web 正式失敗建置採此 exact commit，API 成功 wheel 採上述 API baseline。建置前後原儲存庫 Git status 均 clean。此文件的後續 docs commit 不改變上述 artifact／invocation 身分。沒有 push 或 GitHub writes。

## 4. 實際 Web build

工具鏈：Node v26.12.1、Bun 1.4.4、Next 16.1.7、TypeScript 5.9.3，macOS 本機 sandbox。

在全新匯出目錄安裝：

```text
/Users/yincheng/.bun/bin/bun install --frozen-lockfile --offline --ignore-scripts --backend=copyfile --no-env-file --cache-dir=/Users/yincheng/.bun/install/cache
```

退出 0；Bun 回報 888 packages installed。bun.lock 建置輸入及安裝後 SHA-256 均為 `dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。不執行安裝 scripts；沒有開放外部 registry 網路。

正式 build：

```text
/opt/homebrew/bin/node node_modules/next/dist/bin/next build
```

在 sandbox 中退出 **1**，失敗原因為 next/font Google Fonts：

- `https://fonts.googleapis.com/css2?family=Geist:wght@100..900&display=swap`
- `https://fonts.googleapis.com/css2?family=Geist+Mono:wght@100..900&display=swap`

這兩個 CSS 通常再引用 fonts.gstatic.com 字型檔；因本次 CSS 未取得，**未觀察或宣稱特定 gstatic URL／字型 digest**。無 BUILD_ID、無 Web release archive、無成功 production artifact。部分失敗輸出不保留為可部署產物。

最小可重現方案：單獨受限的字型取得步驟，只接受上述精確 CSS requests，固定 User-Agent，拒絕任意 redirect；從回應只擷取 HTTPS fonts.gstatic.com 的精確字型 URL，另以 host／path allowlist 取得。保存原 CSS、WOFF2、來源／授權、SHA-256 與 immutable input manifest。再以原有 Geist／Geist Mono 的相同字型配置做離線 local-font 輸入，維持 UI 字體設計；真正 builder 繼續完全斷網。此方案尚未實作；不以 mock 字型／空 CSS、舊 cache 或改 UI 通過建置。

## 5. 實際 API wheel

精確來源：`3e88c665a045aafd37036e5cccdce7230bc056e6`，clean；完整 source manifest 和建置後來源比對保留。

```text
/Users/yincheng/.local/pipx/venvs/hatch/bin/python -B -m hatchling build -t wheel
```

退出 **0**。Python 3.13.11（Anaconda）、Hatchling 1.29.0；builder dependencies 為 packaging 26.0、pathspec 1.0.4、pluggy 1.6.0、trove-classifiers 2026.1.14.14。沒有執行 Hatch env 建立或 pip install。使用明確既有 builder interpreter；版本、依賴清單與 builder 檔案摘要另存。SOURCE_DATE_EPOCH=1700000000 是包裝時間輸入，不是來源時間證據。

產物：`personai_api-0.0.1-py3-none-any.whl`。

SHA-256：`aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f`。

檢查 METADATA／WHEEL／RECORD、所有 RECORD hash 與大小、重複／危險路徑；25 個 Python 來源檔案與 commit 匯出摘要相符。未匯入應用程式、未解析或安裝 runtime dependencies、未設定 DB URL、auth secret 或 API runtime settings。wheel 沒有 Next BUILD_ID。

pyproject 的 Hatchling requirement 未 pin、runtime requirements 仍為下限；本次用既有 builder 的明確版本與檔案摘要記錄補足觀察，沒有宣稱上游來源已獨立驗證或未來任意 builder resolution 都相同。wheel 不含完整 runtime 環境、資料庫 schema／migrations 執行證據或 deployment credential。

## 6. 有效環境

正式 Next invocation 透過 Node preload 觀察實際 @next/env loader，4 次回傳全部符合：

| 欄位 | 實際核對值 |
| --- | --- |
| NEXT_PUBLIC_BETTER_AUTH_URL | https://demo.yincheng.app |
| NEXT_PUBLIC_API_BASE | https://api-demo.yincheng.app |
| NEXT_PUBLIC_WS_BASE | wss://api-demo.yincheng.app |
| BETTER_AUTH_URL／TRUSTED_ORIGINS／AUTH_ISSUER | https://demo.yincheng.app |
| AUTH_AUDIENCE | personai-api |
| AUTH_JWKS_URL | https://demo.yincheng.app/api/auth/jwks |
| CORS_ORIGINS | https://demo.yincheng.app |
| dotenvFilesLoaded | 0 |
| DATABASE_URL／BETTER_AUTH_SECRET／BETTER_AUTH_SECRETS／AUTH_SECRET | 不存在 |

所有 PG* 輸入、未知 NEXT_PUBLIC_* 與 Quick Tunnel origins 都拒絕。未使用 NODE_ENV=test，未偽造 production credentials。此成功只驗證**失敗 build 已到達 loader 的有效環境**，不代表存在嵌入正確值的完成 bundle，也不等於 runtime Doctor PASS。

沒有實際 DB target。`127.0.0.1:55433/personai_demo_release` 仍只是計畫，未佈建、未測試可用性／連線／權限。若 pg 嘗試預設連線，也會被 network* 邊界拒絕；沒有允許 localhost 作為例外。API wheel 包裝沒有使用這些公開設定，故 API runtime 設定生效仍 NOT VERIFIED。

## 7. 測試、證據與保留

Web 與 API 兩個原工作目錄分別執行同一 demo 離線測試 suite，皆 **136 passed = 原有 117 + 新增 19**。沒有執行需 DB 的應用程式測試、migrations 或 PostgreSQL tests。node --check 和 Git diff whitespace check 通過。

新測試涵蓋來源 bytes／清單、export-ignore 缺檔、active dotenv、dirty source、symlink、ownership token／permissions、無繼承環境、JWT／public drift、Quick Tunnel、證據摘要清理閘門，以及實際 macOS sandbox 對 loopback／外部連線與外部寫入的拒絕。另以實際安裝的 Next loader 在合成 fixture 驗證 hook 的成功與失敗案例。

私有證據根（0700，內檔 0600）：

`/Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm`

主要內容：兩個 source manifests、建置前後 source status、正式 web-confirm.receipt.json／build log／4 次 env observations、inadmissible 首次 Web receipt、API receipt／build log／wheel／METADATA／RECORD verification、依賴 inventory、builder file digests、sandbox profiles、兩份完整測試 log、preservation summary 與私有前後快照。此目錄含環境檔案的內部比較摘要，**不應整包公開**。

兩個本次自有暫存來源均已在證據檔案逐一摘要核對後移除，cleanup.json 記錄完整路徑；未留下永久來源副本。保留的兩份 preserved records 記錄各自清理前的證據集合，後續新增的最終報告／Git status 紀錄不回寫既有摘要。

Web dependencies inventory 包含 1,009 個有 name/version 的 package.json（含套件內的附屬 package metadata，不能當作頂層套件數）、57,798 個 file／symlink entries，沒有指向 node_modules 外的 symlink。檔案清單 SHA-256：`8292c3c74dcfd66e5c26aa20b878afe1a68bb65c1d83f34c4f43bfc156abcd20`。沒有將既有快取宣稱為獨立認證的上游套件來源。

11 組保護路徑的位元組與 metadata 前後完全一致，包含原 Web .next、next-env.d.ts、tsconfig.json、兩邊的 env files 與 .demo-config。已知 14 個 demo／tunnel 相關行程仍存在，PID／啟動時間／executable 顯示均於 10/29 啟動；沒有重啟或 health probe。更廣泛候選清單中 7 個工具行程已結束，明確另列，未冒稱所有系統行程都不變。

未更動 personai-demo；未執行 DB provisioning／migrations／Supabase／Cloudflare 操作、service management、GitHub writes、部署或 promotion。唯一持久來源變更是本報告列出的 Web 建置工具／測試／文件。

## 8. BLOCKED／NOT VERIFIED

- Web：**BLOCKED**，字型輸入未固定／未離線供應，無成功 build／BUILD_ID。
- Better Auth production 初始化：缺 secret 已證實失敗；完整 build 如何處理該路徑，以及任何安全 build-only sentinel 的非部署性，仍未證明。本次沒有 synthetic secret。
- 完整 Next build 是否需要 DB：**NOT VERIFIED**；不得據此要求先佈建 DB，也不得宣稱絕不需要。
- API：wheel bytes／package identity／source 對應已檢查；完整 runtime dependency lock、啟動、JWT／JWKS、schema、API 功能仍 **NOT VERIFIED**。
- Web／API compatibility、服務採用新 artifact、登入／相機／MediaPipe／雙人 PK／E2E：**NOT VERIFIED**。
- 本機觀察紀錄未簽章，沒有獨立可信 builder attestation；不把 JSON／digest 視為自我認證。
- 合併 release：**BLOCKED／NOT READY**。既有 v1／v2 驗證閘門沒有放寬，也沒有製造 PRODUCED combined manifest。

## 9. 最小安全下一步

仍限 Phase 2B-1：先固定並審閱同字型的離線 CSS／WOFF2 輸入，再從 clean commit 重新匯出、frozen install、斷網 build，觀察下一個實際失敗。若到達 Better Auth secret 閘門，先證明 build-only 輸入不會固化成可生效部署憑證；證明不足就保持 Web BLOCKED。這一步不需要先佈建資料庫，也不授權 Phase 2C／服務操作。
