# PersonAI Phase 2B-1H — Release Build Gate Closure

2026-10-30（Asia/Taipei）。**決策：PARTIAL。** Webpack production build、
完整乾淨 typecheck、認證建置期副作用修正與來源／產物完整性均 PASS；
完整 lint 仍有既有工具 findings，v1/v2 combined admission 未通過。
Runtime／E2E 仍 NOT VERIFIED，沒有進入 Phase 2C。

## 1. Better Auth 根因與修正

固定版本 Better Auth **1.6.9**、Next **16.1.7**。原本的載入路徑為：

```text
Next page-data collection / route discovery
  → src/app/api/auth/[...all]/route.ts 的 static import
  → src/lib/auth.ts 頂層 new Pool(...) 與 betterAuth(...)
  → better-auth/dist/auth/full.mjs: betterAuth → createBetterAuth
  → auth/base.mjs: const authContext = initFn(options)
  → context/init.mjs → context/create-context.mjs
  → production validateSecret 拒絕 default secret
```

`createAuthContext` 為 async；初始化失敗會成為 rejected context Promise。
原 route 匯入沒有 await context，route adapter 也只建立 handler closures。
Next 的 `server/next-server.js` 安裝 `unhandledRejection` listener 並記錄錯誤，
沒有讓此類拒絕直接終止程序；這解釋 2B-1G 印出錯誤卻仍 exit 0。
不能把 build exit 0 當成 auth context 可用。

分類：**A 確實發生，B 為可避免的副作用；C 的缺設定 runtime 失敗也真實存在。**
未觀察到「缺 secret 仍提供認證」或「已序列化可用 auth context」；本次不將
缺少 runtime 設定的 artifact 視為可直接啟動的完整 release。

僅修改 route：繼續使用 `toNextJsHandler`，改傳入 async handler，收到 request
才 `await import("@/lib/auth")`，再原樣呼叫 `auth.handler(request)`。
模組快取繼續共用同一 auth instance；沒有加入 secret、catch/fallback response、
build-phase sentinel、環境驗證略過或新的認證架構。

`src/lib/auth.ts`、auth-client、JWT/JWKS/session 設定與依賴均未改動。
issuer/audience、15 分鐘 JWT、subject/payload、30 天 JWKS rotation/grace、
trusted origins、密碼最低長度、UUID 與 `personai_auth` search path 全部保留。
這是來源設定保留與負向控制，**不是 JWT/session 的正向 runtime 驗收**。

官方整合背景：[Better Auth Next.js integration](https://better-auth.com/docs/integrations/next)、
[secret options](https://better-auth.com/docs/reference/options)。實際函式行為依
本次 frozen install 的 1.6.9 原始碼，不以目前網站版本替代。

## 2. 實際負向控制

全程 production、無 DATABASE_URL／BETTER_AUTH_SECRET／BETTER_AUTH_SECRETS／AUTH_SECRET，
OS 拒絕整個程序樹 network；沒有 HTTP server、連線 DB 或供應任何 secret。
在呼叫前攔截實際 pg Pool 的 connect/query，若被呼叫立即失敗。

| 對象 | 匯入時 Pool 數 | 匯入時未處理拒絕 | 並行 GET/POST 缺 secret 結果 | connect/query |
| --- | ---: | ---: | --- | --- |
| 2B-1G 原 route + 真正 auth 模組 | 1 | 1，default secret | 兩者 rejected | 0 / 0 |
| 修正後 committed source | 0 | 0 | 兩者 rejected；共用 1 Pool | 0 / 0 |
| 真正 production 編譯後 route 的 userland handlers，Node | 0 | 0 | 兩者 rejected；共用 1 Pool | 0 / 0 |

原 route 的未處理拒絕只由**外部診斷程式**監聽，以便計數；產品程式未加入
攔截或消音。編譯後控制直接載入 `.next/server/app/api/auth/[...all]/route.js`，
未啟動 Next server。此控制不建立可用 runtime，也不等於 Phase 2C。

Phase 2C 仍須在啟動前提供正式管理的 runtime secret 與隔離 DB 設定，並驗證
schema、JWT issuer/audience/JWKS、session/cookie、API dependencies 與相容性。
本次沒有建立、複製或佈建上述輸入。

## 3. Typecheck、lint 與工具限制分類

進場 committed Web HEAD：`aca0e8b412b749ff6653f61fca346d0c8a2d9051`。
2B-1G artifact 仍屬更早的 `6bd3379`，不是這個文件提交。

所有正式檢查使用 Git archive 匯出與獨立 frozen offline install；沒有借用
開發 `.next`／node_modules／dotenv。完整 tsc 保留原 tsconfig 的所有 include
與規則，使用 `--noEmit --incremental false`，未另設排除來源的 tsconfig。

| 類別 | 證據與判斷 |
| --- | --- |
| 真正 source errors | 進場 clean export 的一般 tsc exit 0；`next typegen` 後 exit 0；修正提交的完整 production type validation 與一般 tsc 都 exit 0。此次無尚未修復的可重現來源型別錯誤。 |
| 舊 Next generated types | 將原開發 `.next/types`／`.next/dev/types` 複製到獨立診斷 export，精確重現 `.next/types/validator.ts:62,125` 的兩個 TS2307，指向已不存在的 forgot-password/reset-password Page。沒有清除或改寫原 `.next`。 |
| 既有 lint errors | `scripts/demo_next_env_observer.cjs:5,6,7`：3 個 `@typescript-eslint/no-require-imports` errors；`:28` 的 `parent`、`isMain`：2 個 `@typescript-eslint/no-unused-vars` warnings。進場與修正後 JSON findings 完全一致。 |
| lint 性質 | 現有 CommonJS `--require` preload 與全域套用的 TypeScript import-style lint 不相容；本次實際 loader 與離線負向控制仍通過。屬既有 release-tooling quality debt，未證實為應用程式 runtime 缺陷；嚴格 full-lint gate 仍 FAIL。未停用任何規則或改動 hook。 |
| Turbopack | 預設 `build` script 仍為 `next build`。2B-1F 已記錄 sandbox 下 PostCSS subprocess bind port 被拒；本次沒有重跑或宣稱預設 Turbopack 已通過。PASS 限明確 `--webpack` invocation。 |
| 建置 warnings | Node 26 的 module.register deprecation 保留在 log；未藉此修改依賴或放寬 sandbox。 |

第一輪外部 collector 誤以 production build profile 執行單元測試，造成 React.act
與 API mock-origin failures；外層 sandbox 也阻擋離線 suite 自行建立受控暫存根。
已保留完整失敗 logs，改用由零建立的 test profile 重跑。Vitest 繼續 OS 斷網；
離線 Python suite 在獨立 export 執行，沿用自己的 sandbox negative controls。
這些診斷失敗未當成產品 source defects，也未靠產品修改使其通過。

## 4. 修改、審閱與本機提交

已測試、審閱的 source commit：

`fc8fd81050565a4d2b60fb896a9396839fcba859`

`fix(auth): defer route initialization until request handling`

- `src/app/api/auth/[...all]/route.ts`：延後匯入，保留 GET/POST adapter。
- `tests/auth-route.test.ts`：10 個狹窄回歸案例，涵蓋匯入不初始化、session/JWKS/token/
  sign-in/sign-out request 與 Response/cookie/header/body 原樣傳遞、重用、handler
  拒絕與模組初始化失敗傳遞。使用真正 Better Auth Next adapter，auth 模組 mock。

提交前有完整 184 tests、完整 tsc、變更檔 ESLint、真實 source 負向控制與
完整 patch 審閱；提交後另做全新 committed export/install/build 與相同驗證。
測試開發時的 mock-cache／factory error 包裝修正與失敗 logs 皆保留。

本文件 `docs/BUILD_GATE_CLOSURE_2B1H.md` 是產物完成後的純報告；後續文件提交
不會改變 artifact source SHA，不把舊 artifact 歸屬於文件 HEAD。
API repository 無修改。沒有 push、merge 或 PR。

## 5. 測試結果

| 檢查 | 進場 clean commit | 修正 commit |
| --- | --- | --- |
| Web Vitest | 22 files / 174 passed | 23 files / **184 passed** |
| 離線可靠性 suite | 149 passed | Web cwd **149 passed**；API cwd **149 passed** |
| 完整 typecheck | PASS | PASS，包括新的 production generated types |
| 變更檔 ESLint | 不適用 | PASS |
| 完整 ESLint | exit 1，3 errors / 2 warnings | 相同 findings，exit 1 |
| 真實 auth 缺 secret 控制 | 如第 2 節 | source 與編譯產物皆 PASS |
| 完整 Webpack production build | 沿用歷史 receipt | exit 0，10/10 static pages，動態 auth route |
| 原檔案保護 | 初始快照 | 4,707 筆受保護項目，零差異 |

離線 Python suite 不是 API 應用程式／DB 測試。Vitest 的 mock request 不是
對公開 API 的驗收；OS network deny 阻擋對外連線。

## 6. 精確 build/provenance 對帳

| 產物 | 精確 source commit | BUILD_ID | SHA-256 |
| --- | --- | --- | --- |
| 2B-1G Web archive，歷史原件 | `6bd337922b6d591277ddbac411d91936a4e4eb66` | `UZzl0ltmXWY33tI0rvne_` | `dd252c5f3cf0942a944250cfdd08861ae99e8cba37365cb426b258d87502d62e` |
| 2B-1H Web archive，新產物 | `fc8fd81050565a4d2b60fb896a9396839fcba859` | `1kDtrboM2DGq4OyHjoVi4` | `91a068684c3a0e313ca5f6a8395805f0ee9510bff303594e2aae0b3e8da7bbf9` |
| 2B-1R API wheel，既有原件 | `3e88c665a045aafd37036e5cccdce7230bc056e6` | 不適用 | `aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f` |

歷史 Web 的 214 個 files 與新 Web 的 215 個 files 均重新串流計算摘要，
逐一符合原 output manifest；archive 無重複／危險路徑／symlink／special entries，
BUILD_ID 與 receipt 一致。歷史 Web source manifest 也逐檔比對其 Git blobs。
API wheel identity、29 筆 RECORD（含不自帶 hash 的 RECORD 列）、每筆有效
hash/size、25 個 Python source 與原 commit 全部相符。
API **沒有重建**、沒有 runtime dependency resolution／installation／compatibility
驗證；wheel build PASS 不提升為 runtime PASS。

新 build：2026-10-30 **19:52:57–19:53:11（台灣時間）**，命令：

```text
/opt/homebrew/bin/node node_modules/next/dist/bin/next build --webpack
```

Node v26.12.1、Bun 1.4.4、Next 16.1.7、TypeScript 5.9.3、Better Auth 1.6.9、
React 19.2.4、pg 8.20.0。安裝使用 frozen lock、offline cache、ignore-scripts、
copyfile backend；bun.lock 前後 SHA-256 皆為
`dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。

每次 install/build 在獨立 0700 ephemeral root，source export 與 ls-tree/blob
交叉核對，依賴 inventory 完整保存；不讀原 repository/env，root 外寫入與
整個程序樹 network 均拒絕，無 localhost 例外。真正 Next env observations
7 次皆 valid、dotenvFilesLoaded=0、private inputs absent；public/auth 設定
沿用隔離工具的明確固定值。新 build log 沒有 BetterAuthError。
build 期間 source 未變動，原追蹤檔 bytes/metadata 不變。

Geist 與 Geist Mono 來源、授權、emitted WOFF2 皆符合原 pinned manifest；
未取得新字型或使用網路字型。新 archive 是 `.next` build output，並非含
public、node_modules、runtime credentials 的完整可部署 bundle。

v1 合約明確沒有 accepted attestation path；matching bytes 只證明一致性。
v2 要求嚴格的 full source pair、input fingerprint、同 run_id、exact command
與完整 receipt；其 Web command 目前不接受 `--webpack`。本次獨立歷史 API
receipt 與新 Web receipt 不能直接拼成 `PRODUCED` manifest。
**沒有改寫歷史收據、變更 v1/v2 schema 或放寬 admission。**
新增的 `release-evidence-index.json` 只列個別來源與驗證狀態，清楚標記不是
v1/v2 admission manifest。所有證據仍是本機未簽章觀察，不是可信 builder attestation。

## 7. 證據、保護與決策

私有證據根（0700，檔案 0600）：

`/Users/yincheng/.codex/backups/personai-phase2b1h-20261030-2x9o2khy`

包含初始與最終檢查、raw logs、失敗嘗試、source/dependency/output manifests、
實際 env receipts、sandbox profile、source/compiled auth probes、reviewed.patch、
歷史／新 artifact integrity、release evidence index 與保護快照。
自有 ephemeral roots 在證據摘要確認後清除，不留下永久 worktree/checkout。
原開發 `.next`、env、ignored artifacts、API 與 emergency demo 狀態保持。
沒有服務啟停或 health probe、DB/Supabase/PostgreSQL 操作、migration、
Cloudflare 變更、secret provisioning、GitHub 寫入、部署或 Phase 2C。

| 決策項目 | 狀態 |
| --- | --- |
| Source provenance | PASS：精確 committed source/export 與 artifact/receipt 對帳；限本機 unsigned observations |
| Web production build | PASS：fresh、斷網、明確 Webpack invocation |
| API wheel build | PASS：既有成功 wheel 與本次完整性復核；runtime dependencies/compatibility 未驗證 |
| Typecheck / lint quality | PARTIAL：完整 typecheck PASS；完整 lint FAIL，既有 3 errors / 2 warnings |
| Authentication build-time safety | PASS：移除非必要初始化；缺 secret 的 source/compiled 請求仍拒絕 |
| Runtime readiness | NOT VERIFIED |
| End-to-end readiness | NOT VERIFIED |
| v1/v2 combined admission | BLOCKED / NOT PRODUCED |
| Phase 2B-1H 整體 | PARTIAL，停止於本階段 |

沒有剩餘已重現的 Webpack/source-type build blocker。仍不能宣稱所有 release
gates 已關閉：嚴格 lint 未通過，combined evidence 尚未符合現有合約，且預設
Turbopack 沒有此環境下的新成功證據。

最小安全後續為獨立處理 CJS preload 的 lint 相容性，並保留真實 Next loader
成功／失敗測試；另對明確 Webpack invocation 與跨次 API wheel reuse 定義
可審閱的版本化 evidence contract，或依現有合約重新取得相符 invocation。
不得以改寫舊 receipts／停用規則通過關卡。本次不實作上述額外工具變更。

Phase 2C 僅提出方案：上述 relevant gates 解除後，在另外授權的隔離環境中，
明確管理 runtime credentials、專用 DB/schema 與鎖定的 API runtime dependencies；
先檢查 source/artifact identity、再驗證啟動、session/JWT/JWKS 與 Web/API
相容性，最後才另行安排完整使用者流程。不得沿用 emergency demo／正式 DB。
這是後續範圍提案，不是本次執行授權或 readiness 宣告。
