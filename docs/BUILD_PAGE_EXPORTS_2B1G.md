# PersonAI Phase 2B-1G — Page export repair and isolated Webpack build

2026-10-30（Asia/Taipei）。**Page export 修復 PASS；完整隔離 Webpack production
build PASS；整體驗收 PARTIAL**（既有一般 tsc／lint 問題仍在，runtime／E2E
未驗證）。工作停止於 2B-1G，沒有執行 Phase 2C、部署或 runtime 設定。

## 1. 本機來源與已證實根因

進場 Web：`chore/demo-reliability-foundation`，
`982c3e8eeaecb1673919128ce3e781d47d677dcd`，工作樹 clean。
API：同名分支，`3e88c665a045aafd37036e5cccdce7230bc056e6`，clean。
沒有查詢或假定 GitHub main 與本機相同；emergency demo 僅受保護、不作來源。

核對 2B-1F 原始 `webpack-supplemental/web-build.log`：Next 16.1.7 在編譯完成後
因 `src/app/register/page.tsx` 的 `validateName` named export 拒絕 Page 型別。
該頁還匯出 `validateEmail`、`validatePassword`、`validateConfirm`；四者都不在
固定 Next 版本的 Page／Layout export-name 合約中。原單元測試直接從 Page
匯入這四個函式，使純驗證邏輯與入口模組耦合。

參考：[Next 官方 Invalid Layout or Page Export 說明](https://nextjs.org/docs/messages/invalid-segment-export)。
實際允許名稱以**本機 16.1.7** 的
`next/dist/build/webpack/plugins/next-types-plugin/index.js` 為準，未使用新版
文件的清單取代固定版本行為。

檢查全部 **7 個 Page、1 個 Layout**：修復後 Page 僅有 default export；
根 Layout 僅有 default 與合法的 `metadata`。沒有發現其他違規 named exports。

## 2. 精確修改與來源提交

建置來源提交：**`6bd337922b6d591277ddbac411d91936a4e4eb66`**
（`fix(register): extract validators from Next page entrypoint`）。

| 檔案 | 修改 |
| --- | --- |
| `src/lib/register-validation.ts` | 新增純 TypeScript 模組，承接 EMAIL_RE 與四個驗證函式；無 imports、環境變數或初始化副作用。 |
| `src/app/register/page.tsx` | 移除四個 named exports，改從新模組匯入；保留 default Page。 |
| `tests/register-validation.test.ts` | 原測試保留並改用新 import；新增 28 個邊界／精確訊息案例。 |
| `tests/app-entry-exports.test.ts` | 新增 18 個 export-name、合法名稱、type-only、直接／別名／wildcard／namespace 轉匯出及頁面 import 相容性案例。 |

抽取內容與原函式逐字比對一致，僅移除檔案結尾的多餘空行；Page 除移除該段
與新增 import 外，其餘內容完全相同。姓名、Email trim、長度界線、密碼檢查
順序、confirm 精確比對及全部錯誤訊息保留。既有 UI、強度計算、表單提交、
redirect、Better Auth 設定／流程、依賴、Next config、tsconfig 均未修改。

沒有 TypeScript suppression、ignoreBuildErrors、安全檢查略過或預設 bundler
變更。本報告是建置完成後的純文件修改，不改變該次 invocation 的來源身分。

## 3. 測試與檢查

| 檢查 | 實際結果 |
| --- | --- |
| 原離線工具測試，Web cwd | 149 passed，exit 0。 |
| 同一離線工具測試，API cwd | 149 passed，exit 0；不是 API runtime／DB 測試。 |
| 全部 Vitest | 22 files／174 tests passed，exit 0；含既有註冊表單邊界測試及新增 46 tests。 |
| 本次四檔 ESLint | exit 0。 |
| 全部 ESLint（最後重跑） | exit 1；既有 `scripts/demo_next_env_observer.cjs` 第 5–7 行的 3 個 no-require-imports errors，以及第 28 行 2 個 unused-vars warnings。該檔未改動。 |
| 一般 `tsc --noEmit --incremental false` | exit 2；原 `.next/types/validator.ts` 參照不存在的 forgot-password／reset-password Page，兩個 TS2307。原 `.next` 保留。 |
| 原始碼獨立 tsc | exit 0；外部暫存 tsconfig extends 原設定，排除舊 `.next` glob，保留全部原始碼、測試與設定；原 tsconfig 未變。 |
| 全新 Next production type validation | PASS，使用新的 `.next/types`，完整 build exit 0。 |
| staged whitespace／範圍審閱 | PASS，提交前檢查完整 patch、新檔、原函式比對與測試結果。 |

獨立 tsc 只是定位舊 generated types 的診斷，不取代正式 Next 型別驗證，也沒有
排除應用程式型別錯誤。完整 Next build 確實執行 TypeScript，未關閉驗證。
export 測試檢查名稱，值、props 與 client／server 規則仍由 Next build 驗證。

首次完整 lint 曾與離線測試的短期 fixture 目錄碰撞而 ENOENT；待測試結束後
重跑。新增測試中的 `module` 變數命名 lint 已改正；上表是最後狀態。
所有初次／失敗診斷 log 均保留，不將工具掃描失敗當成應用程式建置失敗。

## 4. 真正隔離建置

沿用 `scripts/demo_build_isolation.py` primitives，未修改隔離／環境觀察器。
從上述 clean commit 執行 Git archive，與 ls-tree／blob 逐檔交叉核對；
建立獨立 0700 ephemeral root，沒有新 worktree／永久 checkout。
全新 node_modules、全新 `.next`、無 active dotenv，未重用任何失敗輸出。

環境由零建立；HOME／TMPDIR／cache 指向該次 root。既有 Bun binary 與 offline
cache 僅明確唯讀。macOS sandbox 對完整安裝／建置子行程樹 `(deny network*)`，
無 loopback 例外；拒絕原使用者 home 讀取與 root 外寫入。沒有放寬 sandbox。

安裝命令：

```text
/Users/yincheng/.bun/bin/bun install --frozen-lockfile --offline --ignore-scripts --backend=copyfile --no-env-file --cache-dir=/Users/yincheng/.bun/install/cache
```

exit 0；888 packages installed。bun.lock 前後 SHA-256 均為
`dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。
依賴 inventory 57,798 entries；其 JSON SHA-256：
`259d27a31f83cfd8fb2ce187a39238c056def2b55948a1fa818d61be6dd1d893`。
Node v26.12.1、Bun 1.4.4、Next 16.1.7、TypeScript 5.9.3、Better Auth 1.6.9、
React 19.2.4、pg 8.20.0。

實際命令：

```text
/opt/homebrew/bin/node node_modules/next/dist/bin/next build --webpack
```

2026-10-30 **19:15:40–19:15:54（台灣時間）**；**exit 0**。
編譯 3.9s，隨後完成 TypeScript、page data collection、10/10 static pages、
final optimization 與 build traces。`/api/auth/[...all]` 為 dynamic route；
其餘列出的頁面為 static。建置整段期間原來源沒有編輯或診斷檔寫入。

有效公開設定：

| 變數 | 實際值 |
| --- | --- |
| NEXT_PUBLIC_BETTER_AUTH_URL | https://demo.yincheng.app |
| NEXT_PUBLIC_API_BASE | https://api-demo.yincheng.app |
| NEXT_PUBLIC_WS_BASE | wss://api-demo.yincheng.app |
| BETTER_AUTH_URL／BETTER_AUTH_TRUSTED_ORIGINS／AUTH_ISSUER／CORS_ORIGINS | https://demo.yincheng.app |
| AUTH_AUDIENCE | personai-api |
| AUTH_JWKS_URL | https://demo.yincheng.app/api/auth/jwks |

真正 `@next/env` observations **7 次，全部 valid，dotenvFilesLoaded=0**。
DATABASE_URL、BETTER_AUTH_SECRET、BETTER_AUTH_SECRETS、AUTH_SECRET、PG* 全部未提供。
沒有讀取既有 Supabase credentials、emergency demo secrets，或捏造 secret。

一次 collector 預檢因傳入的 SHA 與 HEAD 不符而在建立 workspace 之前拒絕；
其 log 另存 `collector-preflight-rejected.log`。修正為實際 SHA 後只有上述
一次真正建置 invocation；預檢沒有執行安裝或 build。

## 5. BUILD_ID、產物與字型完整性

**BUILD_ID：`UZzl0ltmXWY33tI0rvne_`**。

| 項目 | SHA-256 |
| --- | --- |
| `.next/BUILD_ID` 原始 bytes | `164f53f4b57ed500aa5e3a03e9e2049d574cbbea0bf1709a46cea63fc506eb8d` |
| `web-next-output.tar.gz` | `dd252c5f3cf0942a944250cfdd08861ae99e8cba37365cb426b258d87502d62e` |
| `web-output-digests.json` | `714eb22b984a7ad9e7d6135e6aa9704db59221d428d5de9891a298cf1bed4ef0` |
| Geist WOFF2 | `2ffebe993e969069a9789d15164b7715d42491b5835516c5e3b935d5f81b05f1` |
| Geist Mono WOFF2 | `afaacc4c5fbba89d2ebf7a02dc4070208540874592a5504d57175782fe893101` |

封存包含成功 `.next` 輸出，共 **214 files**，逐一串流重新計算摘要，與輸出
manifest 完全一致；無重複名稱、路徑逃逸、symlink 或 special entries。
封存內 BUILD_ID 與 receipt 一致。兩個 emitted font 分別為：

- `.next/static/media/739f45a8b71a2bd5-s.p.woff2`（Geist）。
- `.next/static/media/690f6d3b44e8cbb9-s.p.woff2`（Geist Mono）。

原 public 字型與授權摘要也全部通過原 manifest 檢查，版本／來源仍是官方
Geist v1.7.2。此 archive 是成功的 **Next build output**，不是包含 public、
依賴與 runtime 設定的完整可部署 bundle；未產生 combined release manifest，
也未放寬既有 admission／provenance 合約。

## 6. 後續錯誤、Turbopack 與驗證限制

page data collection 期間實際印出：

```text
[BetterAuthError]: You are using the default secret. Please set `BETTER_AUTH_SECRET` ...
```

`src/app/api/auth/[...all]/route.ts` 匯入 `src/lib/auth.ts`，後者建立 Better Auth；
固定依賴的 `createBetterAuth` 會呼叫非同步 context initializer，而
`create-context.mjs` 的 production secret 檢查會拒絕預設值。
**這次錯誤沒有使 Next build 非零退出**，後續所有建置步驟仍完成。
因此本次沒有「下一個阻止建置完成的 blocker」，也不能把 secret 錯誤隱藏，
或把 build 成功當成 auth context 可用。

這次完整 build 證實：在未提供 DB URL／secret、全程斷網的條件下，該 commit
能完成 Webpack build。不代表 runtime 不需要 PostgreSQL／secret，也不證明
登入、JWT、REST、WebSocket、PK、相機／MediaPipe 或 E2E 可用。沒有供應
credentials、執行 DB 指令、啟動服務或 HTTP health probe；runtime admission
仍不具驗收條件。既有 API wheel PASS 參照先前證據，本次未重建 API。

2B-1F 的獨立 Turbopack receipt／panic 已保存：globals.css → PostCSS
subprocess → binding to a port → `Operation not permitted (os error 1)`。
本次未重跑 Turbopack，限制**仍未解除**；預設 package build script 未改。
成功的是使用明確 `--webpack` 的 production invocation。

## 7. 保留狀態與證據位置

原來源 build 前後所有 tracked bytes／metadata 一致，exported tracked changes
為空；build 前後 Git status clean。API HEAD／工作樹未變。
3,820 筆保護快照零差異，包含原 Web `.next`、dotenv、next-env／tsconfig、
demo 設定，以及 API／emergency demo 的非依賴來源。沒有修改 emergency demo。

process inventory 以 PID／start time／comm 比對；進場未找到 cloudflared／
next-server／uvicorn／hatch／Bun／PersonAI 名稱候選。沒有 restart／stop
既有程序，不將「未找到候選」宣稱為服務運作正常或可用。

證據根（0700，檔案 0600）：

`/Users/yincheng/.codex/backups/personai-phase2b1g-20261030-hipwkemc`

保存原始 build／install logs、receipt、source manifest、依賴 inventory、
sandbox profile、實際 env observations、型別 guard、字型／CSS、測試與檢查
logs、審閱 patch、保護快照、process inventory、產物與完整性驗證。
exit／原始 log 先保存，再做產物斷言，避免失敗收集器掩蓋真實 build 結果。
當次 `/private/tmp/personai-build-xlav_qpc` 已在 preserved.json 摘要閘門通過後
清除；沒有刪除原 `.next` 或任意其他目錄。

沒有 Cloudflare 變更、Supabase 操作、PostgreSQL mutation、migration、
服務重啟、GitHub push／merge／PR、部署或 Phase 2C。

**決策：PARTIAL。** 本階段 Page 修復、回歸測試與完整隔離 Webpack build
均 PASS；一般 tsc／完整 lint 的既有問題及 auth 初始化錯誤如實保留。
建置證據不提升為 runtime／E2E／deployment acceptance。
