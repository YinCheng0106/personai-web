# PersonAI Phase 2C-1 — Local-Origin Build & Admission

2026-10-31（Asia/Taipei）。**決策：PASS，僅限 demo-local Web build 與本機
build admission。** Runtime readiness／E2E readiness 均 **NOT VERIFIED**。
本期沒有 runtime assembly、DB provisioning、服務啟停或公開部署。

## 1. Git 基線與本機提交

使用原始 Web／API checkout 的 `chore/demo-reliability-foundation`，沒有修改 main、
remote branches 或建立 worktree；沒有 push、PR、merge。進場 Web HEAD 是
`559c49c3ef4561830c81a274546db86121fc0928`，不是原 public build source。
只有五個指定 2C-0 未追蹤檔案，沒有覆蓋或丟棄任何未追蹤檔案。

先審閱五檔的 source、synthetic fixtures、example contract、報告與 evidence JSON，
確認沒有真實 credentials／私鑰，且沒有產品或既有 admission 修改；原樣執行完整
210 個 offline tests，全部通過後提交：

- `fde0cd7` — `docs(runtime): preserve Phase 2C-0 offline contract baseline`
- `edd1197302983bab8f194047c834a595cb79b06b` —
  `feat(build): add explicit-profile local build admission v4`

第二筆是本次 Web **source 與 tooling revision**；API 保持
`3e88c665a045aafd37036e5cccdce7230bc056e6`，沒有 API 變更或重建 wheel。
本報告／evidence 是建置完成後的另一筆文件提交，不是建置來源。

## 2. 本期精確檔案清單

全部為新增檔案；沒有修改既有產品、歷史工具或 schema。

Phase 2C-0 原樣保存（5 檔）：

- `scripts/demo_runtime_contract.py`
- `scripts/tests/test_demo_runtime_contract.py`
- `scripts/demo_runtime_contract.example.json`
- `docs/RUNTIME_READINESS_2C0.md`
- `docs/RUNTIME_READINESS_2C0.evidence.json`

Phase 2C-1 實作（9 檔）：

- `config/demo-build-profiles.v4.json`
- `scripts/demo_build_profile.py`
- `scripts/demo_local_build.py`
- `scripts/demo_next_env_observer_v4.cjs`
- `scripts/demo_release_admission_v4.py`
- `scripts/demo_release_admission.schema.v4.json`
- `scripts/tests/test_demo_build_profile.py`
- `scripts/tests/test_demo_release_admission_v4.py`
- `docs/RELEASE_ADMISSION_V4.md`

本期結果（2 檔）：

- `docs/LOCAL_ORIGIN_BUILD_2C1.md`
- `docs/LOCAL_ORIGIN_BUILD_2C1.evidence.json`

## 3. 獨立核准 demo-local profile

| Browser public key | 精確核准值 |
| --- | --- |
| NEXT_PUBLIC_BETTER_AUTH_URL | `http://127.0.0.1:3100` |
| NEXT_PUBLIC_API_BASE | `http://127.0.0.1:8100` |
| NEXT_PUBLIC_WS_BASE | `ws://127.0.0.1:8100` |

Server contract：

```text
BETTER_AUTH_URL=http://127.0.0.1:3100
BETTER_AUTH_TRUSTED_ORIGINS=http://127.0.0.1:3100
AUTH_ISSUER=http://127.0.0.1:3100
AUTH_AUDIENCE=personai-api
AUTH_JWKS_URL=http://127.0.0.1:3100/api/auth/jwks
CORS_ORIGINS=http://127.0.0.1:3100
```

Planned DB：`127.0.0.1:55433/personai_demo_release`，契約固定
`provisioned: false`；本期未建立、查詢或連線資料庫。

Local public configuration fingerprint：
`sha256:54aa4d8ca3e770b242a24669808b35ecc5fd7110fac544f739df24805251ce33`。
與 public 的 `sha256:5f27d833e9f36b40fc2d1ec197fd76fa384ee4ba7a56e6a7cbca1041170527b2`
不同，沒有借用 public fingerprint。

## 4. Profile-aware admission

[完整 v4 契約](RELEASE_ADMISSION_V4.md)。v1/v2/v3 原程式與 schema bytes 保持，
沒有放寬 public-only 的 v3 env semantics。新 v4 CLI 強制明確 `--profile`，
嚴格 candidate／approval schema 同時綁定 profile、精確 public config、server
contract、planned DB、source pair、tooling revision 與允許的 exact argv。
Web receipt／每筆實際 Next observation 也必須符合選定 profile。

來源各自比對完整 Git tree/blobs；載入工具／schema／profile config／observer／collector
另對 tooling revision。Web 驗證 artifact、BUILD_ID、完整 output manifest、原始
receipt、install lock／dependencies／logs／環境 observations；API 獨立核對原 wheel
的 source、完整 RECORD、package identity 與 25 個 packaged Python sources。
跨 invocation 配對有各自 evidence root，沒有製造共用 invocation ID。

Agent 在本期使用者授權內審閱實際 candidate 後，另存本機 approval，固定完整
candidate bytes 摘要、精確 source/tooling/profile/config 與 `web-webpack`／`api-wheel`
commands。沒有宣稱使用者簽章或 authenticated builder attestation。Unsigned local
receipts／approval 的保證限於相對於獨立保留核准檔的一致性，不能抵抗全部證據與
approval 被協同重寫。Runtime／E2E 欄位只允許 NOT VERIFIED。

## 5. 實際品質與建置結果

| Gate | 結果與證據 |
| --- | --- |
| Phase 2C-0 Git baseline | PASS，210 tests 後原樣提交五檔 |
| demo-local configuration contract | PASS，精確 local public/server/DB 計畫 |
| Profile-aware admission validation | PASS，43 focused tests + 真正 Next loader 1 test／9 subcases |
| Web production build | PASS，fresh offline explicit Webpack，exit 0，10/10 static pages |
| Web BUILD_ID／artifact digest | PASS，獨立新身分，215 regular output files 完整核對 |
| API wheel build-evidence compatibility | PASS，原 wheel／source／RECORD／sidecars；未安裝 runtime dependencies |
| Full typecheck | PASS，提交前完整 tsconfig + isolated typegen；建置後 fresh production generated types 再執行完整 tsc |
| Full lint | PASS，96 files，0 errors／0 warnings |
| Offline tests | PASS，最終完整 suite 254 tests；原 v1/v2/v3 與 2C-0 tests 保留 |
| Web Vitest | PASS，23 files／184 tests |
| Local combined build admission | PASS，真正 v4 CLI exit 0，限 build evidence |
| Runtime readiness | **NOT VERIFIED** |
| E2E readiness | **NOT VERIFIED** |

43 個 v4 tests 包含正確 local/public、public supplied as local、local supplied as
public、錯 origin/port/scheme／HTTP-WS pairing、issuer、public fingerprint mismatch、
missing approval、altered artifact、錯 BUILD_ID、缺 receipt、stale/swapped source、
未核准 command／額外 flags、unknown schema/profile、tooling mismatch、secret redaction
與真正 CLI 非零退出。真正 Next loader 另測 valid、public values、wrong port、scheme、
dotenv、secret、JWT、Quick Tunnel、unknown profile；全程沒有匯入應用或啟動服務。

提交前 tsc/lint/Vitest 使用 disposable source snapshot，frozen offline install，
OS deny network；其後僅有 Python receipt-format label／fixture／新增 Python test
與文件變動，完整 final offline suite 驗證最終 Python bytes。最後才建立乾淨 source
commit。Production build 從該 exact commit 重新 export、全新 install、無既有 output。
建置後完整 tsc 使用 `--noEmit --incremental false`，215 筆 output manifest 再核對未變。

保留一次 precommit 外部 QA harness 的失敗：初版安全 guard 漏列已追蹤的
`.env.sample` 範本，在任何 install/build 前拒絕；依既有 export policy 允許
`.example/.sample` 後重新從全新 workspace 執行。沒有允許 active dotenv 或放寬
產品驗證。失敗 evidence root `personai-phase2c1-20261031-g3h9oiqz` 留存。
Next 的 module.register deprecation warnings 保留於原 log，沒有更動依賴或壓制訊息。

## 6. 獨立建置身分與隔離證據

| 項目 | 實際值 |
| --- | --- |
| Web source | `edd1197302983bab8f194047c834a595cb79b06b` |
| Tooling revision | `edd1197302983bab8f194047c834a595cb79b06b`，獨立欄位／核對 |
| BUILD_ID | `l2z97VFr9obeyGzQ4CKIL` |
| Web artifact SHA-256 | `baca069daf941f6a412000b1e7c569c642e9239dfbc1b475d201bad5503da7d8` |
| Output manifest SHA-256 | `b1f39c0851a593ac9809bafd06f7d7abc0e6775966c42c0ec5ea922636fdc890` |
| Candidate SHA-256 | `af1cecb151764106b10bb40867ffd49ef0477485c861ff8a3dfca852fd80bc4a` |
| Approval SHA-256 | `eb2bd49a1db12644f4e775aa1fad06ea6416ef34128b57c895d5ca00fbb02ca5` |

實際 build 為台灣時間 **2026-10-31 20:52:44–20:52:55**，命令：
`/opt/homebrew/bin/node node_modules/next/dist/bin/next build --webpack`。
Node v26.12.1、Bun 1.4.4、Next 16.1.7、TypeScript 5.9.3、Better Auth 1.6.9。
888 packages 全新 offline frozen install，lockfile before/after 均為
`dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。

沿用原隔離 primitives：0700 private disposable export、精確 committed source、
不匯入原始 `.env`、從零建立 env、root 外禁止寫入、原 home/repositories 禁讀、
整個 child tree network deny（無 localhost 例外）、全新 `.next`／cache、固定本機 Geist
與 emitted font digests。沒有 DATABASE_URL、Better Auth secrets 或 runtime credentials。
7 筆實際 `@next/env` observations 均有效、dotenvFilesLoaded=0、privateInputsAbsent=true。
編譯後 static JavaScript 實際含三個 local origins，沒有既有 public origins／Quick Tunnel。

2,181 筆原 checkout tracked/type-config/development `.next` bytes／metadata 項目零差異；
exported tracked source 亦零變動。兩次 QA workspace 與正式 build workspace 均在保存
證據後，以 UID／0700／owner token／preserved digest guards 清除；沒有永久 duplicate
checkout。沒有讀寫 emergency demo，也沒有操作既有服務、Supabase、Cloudflare。

此產物是完整 `.next` archive，**不是完整可部署 runtime bundle**。
本期定義可重建的輸入／命令／profile，不宣稱兩次 build bytes 必然相同。

## 7. 原公開產物保留

原 public Web source `755ed2560a4be889dae769fc279975ca3d7f5d29`、BUILD_ID
`Ep8oiZ87kpf2OwMzBaHxL`、artifact SHA-256
`734991f733b2fac8b903900228444990d900a53b3421b210c8bf70a3f6f71c33` 全部保持。
原 candidate `3e1f0a6d984556d1c2be2636557bf553a8a69c712cccfd615d13c07f6d34e9d9` 與
approval `e97ca032a912786fe408d2c33990aa8f1b1730a250d9c67a6ba060cd6a508d0b`
bytes 未變。原 release 透過 2C-0 release CLI／v3 verifier 重新通過，local build 後再核
四個原件摘要與歷史工具 bytes。

原 API wheel SHA-256 保持
`aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f`；
API checkout 乾淨且 HEAD 不變。Build evidence 相容不代表 API dependencies、native
imports、JWT、DB、HTTP 或 WebSocket 已實際運作。

## 8. 證據位置與最小 Phase 2C-2 提案

主 evidence root（0700，檔案 0600）：
`/Users/yincheng/.codex/backups/personai-phase2c1-20261031-drhysfq9`

- `web/`：原始 build receipt、完整 source/dependency/output manifests、artifact、
  build/install logs、sandbox policy、實際 Next loader observations、font receipts。
- `local-candidate.v4.json`／`local-approval.v4.json`／`approval-review.json`。
- `local-admission-result.json`／`local-admission-cli.log`。
- `precommit-*`／`focused-*`／`postbuild-typecheck.*`：品質結果。
- `public-preservation.json`／`compiled-browser-origins.json`／`workspace-cleanup.json`。

API evidence root 維持原
`/Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm`。
Repo 內 machine-readable 摘要見 [evidence JSON](LOCAL_ORIGIN_BUILD_2C1.evidence.json)。

本期沒有尚待解除的 build/admission blocker。後續 runtime blockers 包括完整
Node/Python runtime closure、API transitive lock／wheelhouse／native compatibility、
DB／roles／migration／Better Auth SQL／RLS／secrets、live ownership／supervisor／egress
控制，以及 auth／DB／API／WS／相機／PK／E2E。MediaPipe 仍有遠端 WASM/model 預設
來源，本期沒有宣稱完整離線相機流程。

**最小安全 Phase 2C-2 提案（未實作）**：僅在新、私有的 assembly staging root
重驗 v4 admission／original artifacts，從 exact source 準備 Node NFT closure、
public assets／fonts／固定 config，先審閱並固定 API 完整 transitive lock、wheelhouse
與平台 hashes，產生可供後續 assembly 的檔案 inventory／manifest 與離線 dependency
coverage 報告。任何需要下載的輸入先列來源、版本、hash 與授權範圍；不能靜默連網。
本提案不包含 DB、migration、runtime secrets、帳號、服務啟動、auth requests 或 public
exposure；這些仍需後續階段明確範圍與驗收。**停止於 Phase 2C-1。**
