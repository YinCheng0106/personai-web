# PersonAI Phase 2C-2 — Runtime Assembly & Dependency Locking

2026-11-05（Asia/Taipei）。本期結果 **PARTIAL**：Web 離線 assembly **PASS**；
API 依賴鎖定完成，但 wheelhouse 缺 45 個精確 wheel，API assembly **BLOCKED**。
Migration 靜態輸入包 **PASS**。Runtime／E2E **NOT VERIFIED**。
沒有啟動 Web、API、HTTP server 或 PostgreSQL，沒有執行 migration 或部署。

## 1. 來源、證據與本機變更

原始 Web 與 API checkout 均位於使用者指定位置，進場工作目錄乾淨，分支均為
`chore/demo-reliability-foundation`。Web 進場 HEAD `8605e93`；API HEAD 保持
`3e88c665a045aafd37036e5cccdce7230bc056e6`。
本期只在原始 Web checkout 新增工具、測試與文件，沒有 worktree、其他 checkout、
push、PR、merge、來源重建或應用程式變更。

工具與獨立審閱紀錄提交：`3621fb4628d53d83231033c58a78d2db35e40312`
（`feat(runtime): assemble isolated demo-local runtime inputs`）。
本報告與 evidence JSON 另以文件提交保存。

精確新增檔案（沒有修改既有 tracked files）：

- `scripts/demo_runtime_assembly.py`
- `scripts/demo_api_runtime_lock.py`
- `scripts/tests/test_demo_runtime_assembly.py`
- `config/demo-runtime-assembly-review.v1.json`
- `docs/RUNTIME_ASSEMBLY_2C2.md`
- `docs/RUNTIME_ASSEMBLY_2C2.evidence.json`

API repository 沒有修改或提交。Runtime artifacts、wheelhouse、依賴快取、manifest
與暫存安裝目錄均留在 Git 外；沒有建立 venv。

原始證據路徑來自 Phase 2C-1 報告與 machine-readable evidence，沒有猜測 archive 路徑：

| 用途 | 原始位置 |
| --- | --- |
| v4 candidate／approval | `/Users/yincheng/.codex/backups/personai-phase2c1-20261031-drhysfq9/local-candidate.v4.json`、`local-approval.v4.json` |
| 核准 Web evidence | `/Users/yincheng/.codex/backups/personai-phase2c1-20261031-drhysfq9/web/` |
| 核准 API evidence | `/Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm/` |
| 歷史 public v3 evidence | `/Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp/` |

`/Users/yincheng/development/personai-demo` 存在、不是 symlink，沒有 `.git`；
唯讀 Git HEAD probe 回傳 128，故不宣稱它有可驗證的 Git branch／HEAD。
只做路徑中繼資料與 Git probe，沒有讀取、複製或修改 emergency application／env bytes。
Emergency demo 不屬於本次必要 assembly 輸入。

## 2. 獨立授權與原件保存

原 demo-local Web source／tooling：`edd1197302983bab8f194047c834a595cb79b06b`。
原 BUILD_ID：`l2z97VFr9obeyGzQ4CKIL`。
原 Web archive SHA-256：
`baca069daf941f6a412000b1e7c569c642e9239dfbc1b475d201bad5503da7d8`。
原 API wheel SHA-256：
`aa9bfc8d27bd9ac75e5954e77eae4529fa9a60cc38c79d2c15eeecd81beaad4f`。
原 local configuration fingerprint：
`sha256:54aa4d8ca3e770b242a24669808b35ecc5fd7110fac544f739df24805251ce33`。

工具在進場與最終驗證均重新執行既有 v4 verifier；歷史 public v3 也重新通過。
原 candidate `af1cecb151764106b10bb40867ffd49ef0477485c861ff8a3dfca852fd80bc4a`
與 approval `eb2bd49a1db12644f4e775aa1fad06ea6416ef34128b57c895d5ca00fbb02ca5`
摘要保持。Public 原 archive／BUILD_ID／candidate／approval 及既有驗證工具 bytes 保持。
沒有重寫、重新產生或放寬歷史證據。

Web verifier 從原 v4-pinned output、Git tree／source manifest 與 dependency evidence
重新建立預期集合，再與 assembly／新 manifest 比對。重新計算一份被竄改 manifest
的 digest，不能讓它通過。新 assembly digest 是身分與完整性資訊。

API lock 是本期新審閱的 dependency selection；其摘要另存 Git 中的 review JSON，
與 assembly 內生成檔分開保存。所有紀錄均為 unsigned local consistency evidence，
沒有使用者簽章、authenticated builder attestation 或 upstream authenticity 保證。

保護快照在初始 assembly 後、最終驗證前建立，之後比對 2,431 筆檔案／中繼資料零差異：
Web 2,182、API 71、三組原始 evidence 48／48／82。
這個快照的時間範圍不延伸成進場前的證明；進場 clean Git status、固定來源／產物摘要、
受限寫入範圍與重新通過的完整 admission 分別提供其餘證據。
沒有匯入任何 development `.env`，也沒有複製或使用 emergency secrets。

## 3. 私有 staging 與 Web 實際結果

Root：`/Users/yincheng/.local/share/personai-runtime/demo-local/`。
分開使用 `web/`、`api/`、`manifests/`、`tmp/`。
所有新建目錄 0700，組裝程序 umask 077；正式 Web assembly 全部檔案 0600、
regular files、單一 hard-link count。最後全 root 沒有 symlink。
Bun 暫存安裝產生的已知 `.bin` links 經 owner、scope、exact link target 與原核准
target hash 驗證後，轉成一般檔案；沒有變更原證據或既有使用者檔案。
沒有建立 PostgreSQL、secrets、backups 或 live process state 目錄。
沒有清除失敗的自有暫存資料，也沒有永久 duplicate application source checkout。

正式 assembly：
`/Users/yincheng/.local/share/personai-runtime/demo-local/web/phase2c2-20261105-c/`。

Manifest：
`/Users/yincheng/.local/share/personai-runtime/demo-local/manifests/phase2c2-20261105-c.web.json`。

| 身分／完整性 | 值 |
| --- | --- |
| Schema／profile | 1／demo-local |
| Assembly ID | `web-demo-local-1814d06d46069cf14a6ca2af` |
| Assembly digest | `1814d06d46069cf14a6ca2af426a5231b0a895370a49a71b146606003b02d3c3` |
| Manifest 檔案 SHA-256 | `c18917645eb371d3fe93a3baf014a27bf7940931573643fa493abd0c029491e9` |
| File-inventory canonical digest | `943fc549952d2d3de1e3ae26584e3ce1409615a10edf8a9b8a90745fb44a1cd2` |
| 檔案數 | 58,024：原 output 215、依賴 57,798、exact-source supplements 11 |
| NFT | 13 traces、733 個引用，完整涵蓋 |

Assembly digest 定義為排除 `assembly_id`／`assembly_digest` 兩欄後，整份 manifest
的 canonical JSON SHA-256；manifest 檔案摘要另計。兩者均不同於原 `.next` archive
身分。Manifest 內含每個檔案 hash、來源補充清單、依賴 inventory、Node／Bun／Next、
OS／architecture、原 candidate／approval／artifact／source 身分及 metadata-only launch contract。

Archive 在任何 extraction 寫入前驗證整個摘要、全部 entries、215 筆 output hash、
BUILD_ID 與完整 manifest，拒絕 absolute／traversal／duplicate／link／未知檔案／不符 mode。
原 tar 中一個已審閱的空 SWC cache 目錄被精確辨識，不複製空目錄到 runtime；沒有接受
任意額外目錄。原 archive 本身完全未修改。

11 個補充檔案均直接讀取 exact approved Git revision 並核對 source manifest：
`package.json`、`bun.lock`、`next.config.mjs`、`scripts/verify_local_fonts.mjs`、
NFT 引用的 `src/lib/auth.ts`、`public/logo.png`，以及 Geist 的兩個 WOFF2、
`LICENSE.txt`、`OFL.txt`、`manifest.json`。字型／license／public bytes 均完整核對。
沒有重新匯出整個應用原始碼、rebuild 或引入 standalone output。

## 4. Node 依賴與啟動契約

使用原核准的 exact Bun argv，於自有 tmp 內從零安裝：

```text
/Users/yincheng/.bun/bin/bun install --frozen-lockfile --offline --ignore-scripts --backend=copyfile --no-env-file --cache-dir=/Users/yincheng/.bun/install/cache
```

Exit 0、888 packages；完整 child tree network denied，快取只有讀取權限，不能取得新套件。
Lock before／after 都是
`dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。
沒有複製 development node_modules。57,741 個 regular package payload entries
逐一與原核准 inventory 相符。Bun 在此受限 staging 建立 8 個原核准 `.bin` aliases，
省略 49 個；新 assembly 對全部 57 個 aliases 依原核准 target bytes 轉成 regular files。
原 dependency evidence 的 57,798 entries 沒有被改寫或宣稱新的 install raw inventory 完全相同。
完整安裝、差異及轉換 receipt 各自保存。

| 實際 probe | 結果 |
| --- | --- |
| Node | v26.12.1、process.platform darwin、process.arch arm64 |
| Bun／Next | 1.4.4／16.1.7 |
| Sharp／libvips | 0.34.5／8.17.3；成功在記憶體產生 1×1 PNG |
| SWC | 16.1.7；native binding target `aarch64-apple-darwin` |
| Mach-O／linkage | Sharp、libvips、SWC 均 arm64；file／otool 證據保存 |
| Config／fonts | exact-source config 動態載入成功，執行原字型完整性驗證；stock `.next` |
| NFT／public | 733 references、全部 public/font/source hashes 通過 |

啟動契約只記錄如下 argv，cwd 固定為 assembly root：

```text
/opt/homebrew/bin/node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3100
```

正式支援的是上述 direct Node CLI 路徑。沒有執行它，也沒有呼叫 Next server factory、
匯入 PersonAI auth／API 應用程式，或綁定應用監聽 port。
Config／native probe 使用 network-denied sandbox；home 中開發檔案不可讀，
只額外允許 Node realpath 所需的祖先目錄 metadata；這項例外沒有放開開發或 credential
檔案內容。允許讀取的 staging／既有 Bun 工具與快取各自明列在 sandbox policy。
Runtime env／credentials 仍需後續獨立核准，不能由本期 launch metadata 推論服務已可用。

Secrets scanner 拒絕 dotenv／credential filename、private-key／credential DSN literals，
同時由完整 allowlisted inventory 阻擋任何新增或修改內容。五個原 dependency 的
test/template/parser literals 經檢視後，以精確路徑＋既有核准 hash 豁免；範圍記錄於
manifest／工具常數，任一 byte 改變即失去豁免。這不是通用 credential 掃描的完整性保證。

## 5. API exact lock、wheelhouse 與 CPython

正式 API input root：
`/Users/yincheng/.local/share/personai-runtime/demo-local/api/phase2c2-20261105-b/`。

- `dependency-lock.json`：56 個 package exact versions、94 條有效 dependency relationships、
  Python／platform markers、extras fixed point、完整 supported tags、每個 wheel filename／
  SHA-256／來源 URL／cached-index identity／Requires-Python／metadata digest。
- `requirements.lock`：所有 direct／transitive exact pins、extras、`--hash=sha256:`。
- `metadata/`、`indices/`：保留獨立檢查所用的各套件 metadata 與原 cached Simple API bytes。
- `wheelhouse/`：11 個符合新 lock 的精確 wheel bytes，包含原 PersonAI wheel。
- `wheelhouse-status.json`：45 個缺件的完整 filename、version、platform tags、URL、hash
  與 acquisition proposal。

Lock SHA-256：`b81317d20ee31eaa50a8c8b555028ef0493dd25cd38d769855ff8ebdf88e44ea`。
Requirements SHA-256：`1a2f450ace7627fc3280dafdfb39ce01857603bfae1e68551f095d69a3b96225`。

直接依賴與 wheel METADATA 均比對 exact API Git `pyproject.toml`，確認九個直接
requirements／Requires-Python 相符。版本選擇保留既有 PersonAI 開發環境的靜態 installed
metadata，不為使用較新的快取而升級；沒有從該環境匯入或複製可執行 runtime packages。
只計算 approved wheel 所需 closure，不攜入該開發環境其餘套件。
九個直接依賴 pins：FastAPI 0.135.2 [standard]、websockets 16.0、NumPy 2.4.4、
pandas 3.0.1、SQLAlchemy 2.0.51、psycopg 3.3.4 [binary]、python-dotenv 1.2.2、
PyJWT 2.13.0 [crypto]、Alembic 1.19.1。SQLAlchemy 在這個 Darwin `arm64` marker
集合沒有要求 greenlet，未憑其他架構的慣例額外加入它。

目標實際確認：CPython **3.12.13**，Darwin **arm64**，SOABI **cpython-312-darwin**，
sysconfig platform `macosx-26.0-arm64`，supported tags **1,284**。
Real executable：
`/opt/homebrew/Cellar/python@3.12/3.12.13_4/Frameworks/Python.framework/Versions/3.12/bin/python3.12`。
Binary SHA-256：`2956d46359a7e0f017fe3577d965902aa94e4af7be77d95c077e423e4711af4a`。
沒有使用 API builder 的 Python 3.13 作 runtime，也沒有 fallback 到 system/global Python。
工具明確使用目標 Python 的 pip-vendored packaging 解析 metadata／tags；它不是 runtime
隱含套件來源。

56 個所選目標 wheel 的 metadata SHA-256，全部與保留 PyPI index 的 core-metadata claim
一致；有效 dependency versions、Requires-Python、markers 與 wheel tags 全部通過。
這是靜態 metadata／tag 相容性。11 個本機 wheel 的 bytes 摘要也通過新 lock；
不宣稱原 v4 已核准這些第三方 runtime dependencies。

**45 個 wheel bytes 缺失，API gate BLOCKED。** 缺件包含 NumPy／pandas／psycopg-binary／
cryptography／pydantic-core／uvloop 等 native distributions；完整清單見 status JSON。
沒有下載、sdist、native compilation、venv、安裝、pip check 或 API/native dependency import。
後三項狀態均為 **NOT RUN**，不能由相容 tag 或存在於別的開發環境推論通過。

最小取得提案是：另行核准 status JSON 中精確 45 個 `files.pythonhosted.org` wheel URLs、
filenames 與預期 SHA-256；只取這些 binary wheels，限制目的地及下載量，不做 registry
resolution、不換版、不取 sdist。取得後逐一對照此獨立保留 lock；若摘要或 metadata 不符
即拒絕，禁止以實際下載到的 hash 重寫核准 lock。之後才另建 isolated 3.12.13 venv，
以 `--no-index --require-hashes --only-binary=:all:` 從完整 wheelhouse 安裝、pip check、
native imports 與 inventory；這些沒有在本期假裝完成。

## 6. Migration 靜態輸入包

`migration-inputs/` 保存 exact API source 的 12 個檔案：`alembic.ini`、
`alembic/env.py`、`alembic/script.py.mako`、四個 version scripts，以及
`src/personai_api/{__init__,__about__,config,database,db_models}.py`。
檔案集合以內容摘要固定，`migration-manifest.json` 與 Git review 另保留獨立摘要。

Bundle digest：`dea9c5813d9980e71af9d0c3ca470034f337c4f340a47667bcf77319a0fb99f5`。
Manifest SHA-256：`b9c718b1834324825c1e543c8fc0ed3400303fdecad7431f5b56fd079007a17a`。
AST inspection 確認 chain `0001 → 0002 → 0003 → 0004`，head **0004**。
沒有執行 migration module、Alembic `upgrade/downgrade/stamp`、SQL generation、
Better Auth SQL、DB roles 或 RLS。

這是供審閱的 immutable-by-content inputs，owner 仍有本機檔案權限；hash detects tampering，
不宣稱硬體唯讀。原 ini 有 `prepend_sys_path = %(here)s/src`；原 env.py 會匯入 database／
models，database module 會載入 dotenv 並建立 engine。後續 migrator 必須使用另經審閱的
設定，從隔離 wheel venv 匯入、停用 dotenv，且 runtime／migrator credentials 分離；
runtime 不得具有 DDL 權限。沒有把此靜態包當成可直接執行的 migrator。

## 7. 實際驗證結果與保留失敗

| 檢查 | 實際結果 |
| --- | --- |
| 完整既有＋新 offline suite | 294 tests PASS，含既有 254＋新 40；CPython 3.12.13 再跑亦 PASS |
| 新 assembly tests、外層 network-denied runner | 40 tests PASS |
| Fresh offline Bun install | PASS，888 packages，lock unchanged，無 network acquisition |
| Web inventory／native／config／NFT／public | PASS；另一 verifier invocation 重驗 PASS |
| 原 v4 local admission | exit 0，build only |
| 原 v3 public regression | exit 0，build only |
| API reviewed-lock／source／metadata／tags | PASS；完整 closure、無 unpinned transitive |
| API verifier | exit 2，wheelhouse BLOCKED；migration static inputs PASS |
| Git diff whitespace check | PASS |
| Full ESLint／tsc／Vitest | 本期未重跑；沒有 TS／TSX、產品設定或依賴版本變動 |
| Runtime／E2E | NOT VERIFIED |

40 個新 tests 覆蓋錯 v4 reference、BUILD_ID、modified supplement、public 缺失／腐損、
NFT gaps／escape、native identity／architecture、incomplete wheelhouse、unfixed transitive、
wrong wheel hash／tag、unexpected runtime files、manifest tampering／self-authorization、
symlink／hardlink／traversal／mode／duplicate／sdist、secret filename／content、
owned alias materialization，以及實際 CLI failure exit／safe redaction。

保留的失敗與修正：

1. 初版 archive validator 拒絕原 archive 的空 SWC cache directory；未寫入 assembly 前停止，
   檢視精確路徑後只加入該空目錄允許項。
2. 首次 install raw inventory 因少 49 個已知 `.bin` aliases 而 fail closed；regular payload
   bytes 全部一致。新組裝明確記錄此差異，從原 evidence target hashes materialize aliases，
   沒有放寬或重寫歷史 dependency evidence。
3. Secrets scan 拒絕 upstream fixture／template／parser strings；檢視後以五個 exact file
   hashes 保留最小例外。沒有通用關閉 secrets 檢查。
4. 第一個 native probe 因 home deny 規則擋住 Node 祖先 `lstat` 而失敗；只允許 ancestor
   metadata 後通過，開發目錄內容與網路仍禁止讀取。
5. 額外嘗試將整個既有 suite 再包外層 macOS sandbox：exit 1，220 tests、7 failures、7 errors；
   主要是 inner `sandbox_apply: Operation not permitted` 與 Git fixture commit exit 128。
   原始 log 完整保存，沒有把它報為 PASS，也沒有修改歷史 sandbox／tests。
   此額外 runner 不支援本機巢狀 sandbox；既有 runner 的完整 294 tests、各自 OS sandbox
   controls，以及新 40 tests 的外層 network-denied runner 分開記錄。

完整套件中的既有 network negative controls 對 localhost／外部 IP 的 connect 均在 OS
barrier 被拒絕，沒有建立 TCP／PostgreSQL 連線；沒有 application listener 或 HTTP request。

主要新 evidence 在 runtime root 的 `manifests/` 與 `tmp/`：
`phase2c2-final-revalidation.json`、`phase2c2-preservation-result.json`、
`phase2c2-native-linkage.json`、`phase2c2-emergency-metadata.json`；
`final-cpython312-offline-suite.log`、`final-network-denied-assembly-tests.log`、
`final-network-denied-suite.log`，及各 attempt install／native receipts。

可獨立重驗 Web（不啟動服務）：

```bash
python3 -B scripts/demo_runtime_assembly.py verify \
  --web-repo /Users/yincheng/development/personai-web \
  --api-repo /Users/yincheng/development/personai-api \
  --evidence /Users/yincheng/.codex/backups/personai-phase2c1-20261031-drhysfq9 \
  --api-evidence /Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm \
  --public-evidence /Users/yincheng/.codex/backups/personai-phase2b1i-20261031-5md_yncp \
  --run-id phase2c2-20261105-c
```

可獨立重驗 API inputs（現況應 exit 2）：

```bash
/opt/homebrew/bin/python3.12 -B scripts/demo_api_runtime_lock.py --verify \
  --wheel /Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm/personai_api-0.0.1-py3-none-any.whl \
  --destination /Users/yincheng/.local/share/personai-runtime/demo-local/api/phase2c2-20261105-b \
  --api-repo /Users/yincheng/development/personai-api \
  --api-source-manifest /Users/yincheng/.codex/backups/personai-phase2b1r-20261030-2fkygpjm/api.source.json
```

## 8. Gate 與最小下一階段提案

| Component | Gate |
| --- | --- |
| 原 v4／v3 admissions、archive／wheel preservation | PASS |
| Web offline assembly／Node closure／NFT／native／public | PASS（離線範圍） |
| API exact dependency lock／Python tag metadata | PASS（靜態輸入範圍） |
| API wheelhouse／venv／pip check／native runtime | BLOCKED（缺 45 wheels） |
| Migration input bundle | PASS（靜態範圍；execution NOT VERIFIED） |
| Phase 2C-2 整體 | PARTIAL |
| Runtime readiness／E2E | NOT VERIFIED |

最小安全下一步先是獨立核准上述 45 個精確 wheels 的取得與離線安裝驗證，補足 2C-2
API gate。解除後，Phase 2C-3 可另案僅核准 demo-local PostgreSQL 的 provisioning：
先檢查 `127.0.0.1:55433`／指定 data root 的所有權與衝突，審閱專用
`personai_demo_release` DB、最小 runtime／migrator roles、新建且互不共用的本機 credentials，
以及 migration／Better Auth schema 與 RLS 計畫。必要的 DB 啟動與 migration 必須在該案
明確界定；Web／API startup、帳號／session、E2E、public exposure 另列驗收範圍。
本期完全沒有實作 provisioning、credentials、schema 或任何 2C-3／2C-4 行為。

**停止於 Phase 2C-2。**
