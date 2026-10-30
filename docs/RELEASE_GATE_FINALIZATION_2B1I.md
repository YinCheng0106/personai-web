# PersonAI Phase 2B-1I — Release Gate Finalization

2026-10-31（Asia/Taipei）。**決策：PASS，限本階段 build-quality／local provenance admission。**
Runtime／E2E 仍 **NOT VERIFIED**；沒有進入 Phase 2C，亦不代表可公開發布。

## 1. 進場狀態與證據

兩個 repository 分支均為 `chore/demo-reliability-foundation`，進場工作目錄乾淨。
Web HEAD `705d7cc4b87ff1748c2da0d57272b54b18487a11` 是 2B-1H 文件提交；
2B-1H Web archive 的真正 source 是 `fc8fd81050565a4d2b60fb896a9396839fcba859`。
API HEAD 為 `3e88c665a045aafd37036e5cccdce7230bc056e6`，本階段完全未修改。
Emergency demo 不是可讀取 HEAD 的 Git repository；以檔案保護快照核對，沒有修改。

已檢閱 2B-1H 報告、原始 lint JSON、v1/v2 contracts、preload 與其真正 Next
loader 測試、原始 receipts、source/dependency/output manifests 與封存產物。
既有 H Web 與 R API 原件重新經 v3 核對成功，未改寫歷史收據或歸屬。

## 2. 五筆 lint findings 的根因與處置

位置以原始 `scripts/demo_next_env_observer.cjs` 為準。

| 位置 | ESLint rule | 根因與執行後果 | 正確性／release 阻擋 |
| --- | --- | --- | --- |
| 5:16 | `@typescript-eslint/no-require-imports`，error | `require('node:module')` 與全域 import-style 規則不相容；原 loader 可正常運作 | 未證實為應用程式缺陷；使嚴格完整 lint 失敗 |
| 6:12 | 同上，error | `require('node:fs')`，同上 | 同上 |
| 7:14 | 同上，error | `require('node:path')`，同上 | 同上 |
| 28:35 | `@typescript-eslint/no-unused-vars`，warning | 宣告 `parent` 但實際以 `arguments` 轉送；沒有漏傳參數 | 不影響正確性；單獨不使現行 lint 命令退出非零 |
| 28:43 | 同上，warning | 宣告 `isMain`，同上 | 同上 |

這是 **build environment observer preload**，不是 React／MediaPipe hook。
最小修正為改用固定 Node 26 提供的同步 `process.getBuiltinModule()`，並移除
兩個未直接使用的具名參數；原本 `load.apply(this, arguments)` 完全保留。
沒有非同步 import 時序改變、lint disable、設定例外或應用程式重構。

新增真正 Node loader regression：`this`、parent、isMain 原樣轉送，普通模組的
cache identity／單次初始化保留，重複載入 preload 不重複安裝 wrapper，
普通模組不產生 env receipt。原有真正 Next env loader 的 valid／dotenv／secret／
JWT／quick-tunnel 允許與拒絕測試全通過。未新增 timer、subscription、資源或 closure。
React hooks、dependency arrays、MediaPipe 初始化與清理程式均未修改；
既有 pose-analysis 測試通過，但不提升為實體相機／MediaPipe runtime 驗收。

## 3. 修改檔案與本機提交

實作提交：`755ed2560a4be889dae769fc279975ca3d7f5d29`

`fix(build): finalize lint and versioned release admission`

- `scripts/demo_next_env_observer.cjs`：上述四行行為等價修正及工具版本註解。
- `scripts/tests/test_demo_build_isolation.py`：1 個 loader forwarding/cache regression。
- `scripts/demo_release_admission.py`：獨立 v3 verifier 與固定錯誤碼 CLI。
- `scripts/demo_release_admission.schema.v3.json`：嚴格 candidate／approval contracts。
- `scripts/tests/test_demo_release_admission.py`：31 個 synthetic offline admission tests。
- `docs/RELEASE_ADMISSION_V3.md`：contract、使用方式、核准與信任邊界。

本報告是產物完成後的文件提交，不是 artifact build source。沒有更動 API、
應用程式來源、依賴、lockfile、ESLint 規則、原始 `.env`、開發 `.next` 或 auth 設定。

## 4. v3 設計與 admission

v2 的拒絕有明確原因：同一 run_id、完整 source pair、共同 input fingerprint 與
原始 exact command 都是其既有語意；它不接受 `--webpack`，也不能直接拼接歷史
API 與後續 Web 的 observer receipts。本次 **v1／v2 程式及 schema 均未變更**。

v3 使用各自明確 evidence root，分別引用原始 Web／API receipt bytes 及 SHA-256，
不製造共同 invocation ID。Receipt digest 固定各個獨立 invocation 的身分。
Candidate 另記各自 source commit、source manifest、實際 artifact digest，
Web BUILD_ID／完整 output manifest，以及 dependency／toolchain／install／
Next loader observation／build log sidecars；evidence tooling revision 獨立固定。

獨立 approval 固定整份 candidate 的**原始檔案** SHA-256、兩個來源、tooling
revision、public config 與允許的 command IDs。這是本次授權內經 agent 審閱的
本機 build-admission approval，沒有宣稱使用者簽章或外部 builder attestation。
`web-webpack` 同時必須存在於程式明確 argv allowlist、approval 及原 receipt；
不接受額外 flags、shell command、basename normalization。Install argv 也精確核對。

Verifier 將每份 source manifest 對上指定 revision 的完整 Git tree/blobs，
並將實際載入的 checker/schema/dependency bytes 對上 tooling revision。
Web archive 核對路徑、完整性、215 筆輸出摘要與 BUILD_ID；API 核對 package
identity、29 筆 RECORD 的完整 coverage/hash/size，以及 25 個 packaged Python
source 對原 Git source。所有摘要均以實際封存 bytes 計算。
Public config 的核准值與 fingerprint、實際 Next env observations、無 dotenv／
private inputs、frozen install lock 一致性與必要 sidecars 皆核對。

缺失、替換、修改、來源陳舊、source/artifact 不符與 partial candidates 均拒絕；
「陳舊」指不符合獨立核准的來源／bytes，不是憑時間任意拒絕相同 source 的歷史 wheel。
沒有新增 wall-clock expiry 政策。未知 schema、誤報 runtime PASS 亦拒絕。
CLI 只輸出固定診斷，不回顯私密值、路徑、argv 或 exception payload。

**本機未簽章 manifest／approval／收據與雜湊不是密碼學 attestation**。
它們能證明相對於獨立保留 approval 的一致性，不能認證作者、證明 build 因果關係，
也不能抵抗所有本機輸入與 approval 被協同重寫。Runtime／E2E 欄位僅允許 NOT VERIFIED。

## 5. 建置與測試結果

實作先經完整 lint、181 個離線 tests 與 full patch 審閱才提交；
之後由乾淨 exact committed source 做全新 Git archive/export 與 frozen offline install。
Install/build 的 0700 ephemeral root、從零建立的環境、原 home/repo 禁讀、
root 外禁止寫入、整個程序樹 network deny 都沿用既有 pipeline，無 localhost 例外。

| 檢查 | 最終結果 |
| --- | --- |
| Webpack production build | PASS，exit 0，10/10 static pages；實際命令記錄 `--webpack` |
| 完整 TypeScript | PASS，production build type validation 及 `tsc --noEmit --incremental false` exit 0；原 tsconfig 所有 include 保留，使用全新 production generated types |
| 完整 ESLint | PASS，95 files，0 errors／0 warnings，exit 0 |
| Web Vitest | PASS，23 files／184 tests，OS network denied |
| Offline reliability suite | PASS，乾淨 export Web cwd 181 tests；API cwd 181 tests |
| v3 focused tests | PASS，31 cases，包含成功及拒絕 CLI 的實際 exit code |
| 真正 Next env preload | PASS，7 次實際 observations 全有效，dotenvFilesLoaded=0／privateInputsAbsent=true |
| Auth build-time negative controls | PASS，真正 source 與 compiled route；細節如下 |
| Historical H Web＋R API v3 | PASS，原始來源與收據保持 |
| Final I Web＋R API v3 CLI | PASS，exit 0，build admission only |

31 個 v3 tests 涵蓋正確／跨 invocation 配對、明確核准 Webpack、未核准或額外命令、
錯誤 BUILD_ID、artifact digest mismatch、source 交換、缺 artifact／receipt／role／
sidecar、partial candidate、public config／fingerprint 改變、未知版本、receipt 篡改／
替換、陳舊來源／approval、source manifest 篡改、wheel source／RECORD 錯誤、
tooling revision 不符、重複 evidence、env 觀察不符、secret redaction 與非零退出碼。

保留開發及外部 harness 的失敗記錄：v3 fixture 初始使用非 canonical macOS temp
path／pretty JSONL；已修正測試資料，沒有放寬 verifier。完整 suite 外加 sandbox
會使其內部 `sandbox-exec` 回報 Operation not permitted；最終沿用 suite 各自受控根
與負向控制，不宣稱完整 Python runner 具有外層 OS sandbox。Suite 不安裝 runtime
依賴或呼叫服務。Source auth probe 的首次 native Node invocation 不支援 tsconfig
alias；最終外部 resolver 僅將 `@/lib/auth` 映到原始未改動檔案，compiled probe 不需
resolver。這些都不是以修改產品或壓掉錯誤取得 PASS。

Production auth probe 全程無 DATABASE_URL／auth secrets、無 HTTP server、network
被 OS 拒絕；匯入時 Pool=0／unhandled rejection=0，並行 GET/POST 都因缺 secret
拒絕；之後只共用 1 Pool，connect=0、query=0、unhandled=0。沒有提供可用 runtime
credentials、DB 或正向 JWT/session/JWKS 驗收。

## 6. 精確來源與 artifact 身分

| 項目 | 身分 |
| --- | --- |
| 新 Web build source | `755ed2560a4be889dae769fc279975ca3d7f5d29` |
| 新 Web BUILD_ID | `Ep8oiZ87kpf2OwMzBaHxL` |
| 新 Web archive SHA-256 | `734991f733b2fac8b903900228444990d900a53b3421b210c8bf70a3f6f71c33` |
| API wheel source，未重建 | `3e88c665a045aafd37036e5cccdce7230bc056e6` |
| API wheel SHA-256 | `aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f` |
| Evidence tooling revision | `755ed2560a4be889dae769fc279975ca3d7f5d29` |

Web build：2026-10-31 **00:22:38–00:22:48（台灣時間）**。
實際命令 `/opt/homebrew/bin/node node_modules/next/dist/bin/next build --webpack`。
Node v26.12.1、Bun 1.4.4、Next 16.1.7、TypeScript 5.9.3、Better Auth 1.6.9。
Lockfile 前後皆 `dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。
Pinned Geist／Geist Mono 的原始與 emitted digests 也符合既有 font manifest。

歷史 H Web 原件仍是 source `fc8fd81050565a4d2b60fb896a9396839fcba859`、
BUILD_ID `1kDtrboM2DGq4OyHjoVi4`、SHA-256
`91a068684c3a0e313ca5f6a8395805f0ee9510bff303594e2aae0b3e8da7bbf9`。
歷史與新 Web 都是 `.next` archive，不是包含 public/node_modules/credentials 的完整
可部署 bundle。API 是原 `personai_api-0.0.1-py3-none-any.whl`，未做 runtime install。

私有 evidence root（0700，檔案 0600）：

`/Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp`

正式候選／核准／結果：`final-release-candidate.v3.json`、
`final-release-approval.v3.json`、`final-admission-result.json`、`final-admission-cli.log`。
API evidence root 保留原 `personai-phase2b1r-20261030-2fkygpjm`；
歷史 Web root 保留原 `personai-phase2b1h-20261030-2x9o2khy`。

核准 public config fingerprint：`sha256:5f27d833e9f36b40fc2d1ec197fd76fa384ee4ba7a56e6a7cbca1041170527b2`。

Candidate SHA-256：`sha256:3e1f0a6d984556d1c2be2636557bf553a8a69c712cccfd615d13c07f6d34e9d9`。

Approval SHA-256：`sha256:e97ca032a912786fe408d2c33990aa8f1b1730a250d9c67a6ba060cd6a508d0b`。

## 7. 最終 release gate 與限制

| Gate | 結果 |
| --- | --- |
| SOURCE PROVENANCE | PASS，限本機 unsigned source/export/receipt/artifact 一致性 |
| WEB PRODUCTION BUILD | PASS，fresh offline explicit Webpack |
| API WHEEL BUILD | PASS，原 wheel build 與本次完整性核對；未重建 |
| FULL TYPECHECK | PASS |
| FULL LINT | PASS，0 errors／0 warnings |
| AUTHENTICATION BUILD-TIME SAFETY | PASS，無 secret 的 source／compiled 負向控制 |
| COMBINED ADMISSION | PASS，v3 build-only；v1／v2 原語意不變 |
| RUNTIME READINESS | NOT VERIFIED |
| END-TO-END READINESS | NOT VERIFIED |
| Phase 2B-1I | PASS，停止於本階段 |

尚存界限：預設 Turbopack build 未取得本環境成功證據；PASS 僅限明確核准的
Webpack。Node module.register deprecation warnings 保留，沒有更動依賴。
API runtime dependencies／版本相容性、DB/schema、可用 auth、camera/MediaPipe、
兩人 PK、行動裝置與完整使用者流程均未驗證，沒有宣稱 reproducible build。

4,707 筆受保護項目的 bytes／metadata 零差異，exported tracked source 在檢查後
仍完全符合 committed manifest；本次自有 ephemeral root 已以 ownership/token 與
preserved evidence digest guards 清除，無永久 duplicate source checkout。
沒有 deployment/public promotion、Cloudflare/Supabase/PostgreSQL/migration、
secret provisioning、既有服務操作、emergency demo 修改、GitHub push/merge/PR，
亦沒有建立 worktree。既有服務以 PID/start/executable 唯讀觀察，非健康檢查。

## 8. 最小安全 Phase 2C 範圍（僅提案，未執行）

以另行授權的單一隔離 runtime 環境，先重驗本候選來源／產物／設定身分，
明確鎖定並驗證 API runtime dependencies，再提供受管理且只屬該環境的
runtime secrets 與專用 DB/schema；不得重用 emergency demo 或正式 DB。
先驗證缺設定的啟動失敗、最小啟動與 Web/API 相容性，再驗證
session/cookie、JWT issuer/audience/JWKS 及授權拒絕路徑。
本範圍不包含 public exposure、部署、正式環境變更或完整相機／雙人 PK E2E；
後者須另列明確 acceptance scope。此段不構成本次實作或操作授權。
