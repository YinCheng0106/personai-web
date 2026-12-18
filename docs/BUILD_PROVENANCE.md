# PersonAI Demo Build Provenance — Phase 2A

本階段提供版本化 manifest、離線產生器／驗證器與合成測試。它證明紀錄格式、明確輸入的比對結果及指定檔案的位元組是否一致。**它不證明產物由所記錄的原始碼與環境建置，也不證明正在執行的服務身分。**

Phase 1 的 `scripts/demo_doctor.py`、測試與兩份 `docs/DEMO.md` 均保留原內容。Phase 2A 沒有建置、啟動應用程式、安裝依賴、操作資料庫、部署或更動 Cloudflare。緊急 `personai-demo` 不屬於來源，也不由工具探索。

## v1 schema

結構定義：[`demo_provenance.schema.v1.json`](../scripts/demo_provenance.schema.v1.json)。驗證器只實作這份 schema 使用的 `type`、`required`、`properties`、`additionalProperties: false`、`const`、`pattern`，不是通用 JSON Schema 引擎。`x-diagnostic` 是固定診斷碼提示。所有層級拒絕額外欄位；以下欄位全部必填，`null` 也必須明確存在。

| 欄位 | 契約 |
| --- | --- |
| `schema_version` | 整數 `1`；拒絕未知版本、字串、布林或浮點數 |
| `sources.web.commit`、`sources.api.commit` | 各自完整、非全零、40 位小寫十六進位 Git SHA-1 commit；不接受 abbreviated SHA、branch 名稱或 SHA-256 repository |
| `sources.web.dirty`、`sources.api.dirty` | 真正的 JSON boolean；記錄 Git tracked 修改與 nonignored untracked 檔案，含 submodule 狀態。任一 `true` 即檢查失敗 |
| `public_config` | 只有下節三個欄位，且值必須逐字等於另外明確提供的人工核准清單 |
| `public_config_fingerprint` | `sha256:` 加 64 位小寫十六進位，必須重算相符 |
| `input_fingerprint` | 綁定 schema、兩個來源紀錄、公開設定指紋，演算法如下 |
| `build_observation.next_build_id` | 預設 `null`；有觀察紀錄時限定 1–128 位英數字、`_`、`-`。不是 source SHA，也不是可信建置證據 |
| `build_observation.artifact_sha256` | 預設 `null`；有觀察紀錄時為單一完整 release 封裝檔的 `sha256:` digest |
| `build_observation.input_fingerprint` | 預設 `null`；有觀察紀錄時須等於頂層輸入指紋，否則 `E_BUILD_STALE` |
| `build_verification`、`runtime_verification` | 只能是字串 `NOT VERIFIED`；自行改寫為 VERIFIED／PASS 等一律失敗 |

`build_observation` 三欄必須全部 `null` 或全部有值。產生器只產生全 `null`，沒有匯入舊 `.next`、採信 `BUILD_ID` 或自行補上 digest 的選項。非空觀察紀錄只供測試及明確檔案比對，不能自我認證。JSON schema 負責結構；人工核准值、指紋重算、dirty 拒絕、三欄原子性與檔案比對等語意必須由 Python 驗證器執行，不能只跑一般 JSON Schema validator。

### 公開設定與人工核准

只允許這三個既有瀏覽器設定：

```json
{
  "NEXT_PUBLIC_BETTER_AUTH_URL": "https://web.example.com",
  "NEXT_PUBLIC_API_BASE": "https://api.example.com",
  "NEXT_PUBLIC_WS_BASE": "wss://api.example.com"
}
```

這是合成範例，不是目前已核准的部署設定。操作者必須提供專用的 public-only JSON，以及**另外經人工審閱的精確值清單**；兩者格式相同、全部值逐字相符才通過。不應把待檢查檔直接當成核准依據。工具無法證明誰審閱過核准檔，這是外部信任前提；即使工具允許相同路徑，也不能據此宣稱已獲批准。

前兩個 URL 只接受 HTTP／HTTPS，WS URL 只接受 WS／WSS。限制 ASCII 小寫 DNS／IPv4 origin，最多 256 字元；不接受 IPv6、路徑、帳密、query、fragment、escaping、控制字元或非標準連接埠形式。值清單必須由人確認確實可公開，不能把秘密藏進主機名稱。僅靠 `NEXT_PUBLIC_` 名稱或 hash 都不代表安全。

不接收 `.env` 或 process dump；不讀取 process environment 作為設定 fallback。`DATABASE_URL`、password、token、`BETTER_AUTH_SECRET`、私鑰，以及其他未知欄位全部拒絕，且在產生指紋前拒絕。這不是對任意私人設定做 hash 後公開。manifest 中會明文包含這三個核准值；未核准值不會輸出。

API 的公開端點由 Web 的 API／WS origin 表示；API 的完整設定、JWT／CORS／資料庫／secret 不納入本指紋。Phase 1 Doctor 繼續負責其明確輸入的跨元件設定檢查。這個刻意受限的指紋**不是完整建置環境指紋**，不能證明 API 實際使用何種設定，也不取代 Phase 1 的 HTTPS、JWT、CORS、Quick Tunnel 與隔離政策。

### 指紋演算法

`canonical(x)` 是 Python `json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")`，不含結尾換行。`fingerprint(x)` 是 `sha256:` 加上 `SHA256(canonical(x))` 的小寫 hex。

- `public_config_fingerprint = fingerprint(public_config)`。
- `input_fingerprint = fingerprint({"schema_version": 1, "sources": sources, "public_config_fingerprint": public_config_fingerprint})`。
- 有建置觀察紀錄時，其 `input_fingerprint` 須完全相同。變動來源、dirty 狀態或核准公開設定，均使原紀錄失效。
- `artifact_sha256` 直接 hash 封裝檔完整原始位元組，不是 JSON、不包含 manifest 本身，也不是目錄 digest。release 封裝應涵蓋 Web 與 API 的所有執行輸入，包括必要依賴與 lockfiles；v1 不替操作者打包或證明封裝完整性。

指紋與 digest 都不是簽章。攻擊者若能同時改 manifest、核准檔、產物與輸入檔，能重新計算所有值。v1 不提供可信 builder、獨立 attestation、簽章驗證或供應鏈安全保證。

## 安全 CLI 與退出碼

Python 3.10 以上、標準函式庫與已安裝 Git 即可，不需新增依賴。以下命令只說明離線契約用法；本階段不產生實際 release manifest，因為尚無核准公開設定與建置證據。

```bash
cd /Users/yincheng/development/personai-web
python3 -B scripts/demo_provenance.py generate \
  --web-repo /Users/yincheng/development/personai-web \
  --api-repo /Users/yincheng/development/personai-api \
  --public-config /absolute/path/public-candidate.json \
  --approved-public-config /absolute/path/operator-approved-public.json
```

`generate` 只把 JSON 印到 stdout，診斷輸出到 stderr，不自行寫檔。它唯讀取得兩個 repository 根目錄的 HEAD commit 與 Git status；停用 optional locks 及 fsmonitor，不執行 hooks、checkout、fetch、stage 或 commit。任一來源 dirty 時，仍輸出如實記錄 `dirty: true` 的診斷草稿，但退出 `1`，不能交付為 release。**目前四個 Phase 1 檔案及 Phase 2A 新檔尚未追蹤，兩個來源因此都會 dirty；本階段不為了清除 dirty 而 commit 或忽略檔案。**

日後有明確儲存的草稿時，可用 `check` 加上同樣四個來源／設定引數及 `--manifest /absolute/path/manifest.json`。`check` 只做紀錄一致性與目前來源／核准值比對；stdout 不輸出內容。額外提供 `--artifact /absolute/path/release.archive`、`--build-id-file /absolute/path/explicit-build-id`，才會比對指定檔案。沒有檔案探索，不會自動開啟 `.next`。ID 檔只能含一個合法 ID，可帶單一 LF；拒絕 CRLF、空白、多行或多個候選 ID。封裝與 ID 比對只是觀察，不建立可信關係。

JSON 輸入僅讀取明確指定、最大 64 KiB 的 UTF-8 一般檔案，拒絕 duplicate keys、NaN、Infinity、最末路徑元件為 symlink、FIFO 或目錄。產物採串流 digest，拒絕 symlink／目錄，並檢查讀取前後檔案身分及時間／大小有無變動；輸入仍須保持靜止。工具不防禦有權同時修改輸入與驗證器的本機攻擊者。

| 命令／結果 | 退出碼與解讀 |
| --- | --- |
| `generate`／`check` 成功 | `0`，`PASS P_MANIFEST_CONSISTENCY`；只表示離線紀錄一致，固定同時標示建置與 runtime NOT VERIFIED |
| dirty、設定／結構／檔案比對失敗 | `1`；不得因 stdout 有 JSON 就忽略失敗 |
| `verify` | 除上述檢查外，要求明確 ID／產物比對；**Phase 2A 固定 `1` 與 `E_BUILD_EVIDENCE`**。即使全部位元組相符也無獨立建置證據 |
| CLI 引數錯誤 | `2`，`E_ARGUMENTS`，不回顯輸入 |

缺少其他結構欄位等較早錯誤時，`verify` 可先回報該錯誤而非 `E_BUILD_EVIDENCE`；所有失敗均非零。不得把 `check` 的 `0` 當成 release gate。v1 沒有任何讓嚴格驗證成功的開關。

### 穩定診斷碼

訊息不含原始例外、Git stderr、路徑、未知欄位名稱或設定值。JSON stdout 是成功通過核准值檢查後的公開紀錄，不是診斷 dump。

| 代碼 | 意義 |
| --- | --- |
| `E_ARGUMENTS` | CLI 引數缺漏、未知或組合不合法 |
| `E_FILE`、`E_JSON` | 輸入不可讀／型態不允許／過大／非 UTF-8，或 JSON 語法／重複 key／非有限值錯誤 |
| `E_REQUIRED`、`E_FIELDS`、`E_STRUCTURE` | 必填缺漏、額外欄位、型態錯誤 |
| `E_SCHEMA_VERSION` | schema 未知或版本型態錯誤 |
| `E_SOURCE_GIT`、`E_SOURCE_REVISION` | 非 repository 根目錄、Git 查詢失敗、缺少 commit 或 SHA 格式錯誤 |
| `E_SOURCE_DIRTY`、`E_SOURCE_CHANGED` | 記錄或目前來源 dirty，或目前來源不同 |
| `E_PUBLIC_CONFIG`、`E_CONFIG_APPROVAL` | 公開欄位／URL 違規，或目前輸入／manifest 未精確符合核准值 |
| `E_CONFIG_FINGERPRINT`、`E_INPUT_FINGERPRINT` | 設定／輸入指紋格式錯誤或重算不符 |
| `E_BUILD_INCOMPLETE`、`E_BUILD_STALE` | 建置觀察紀錄不完整或綁定舊輸入 |
| `E_BUILD_ID` | ID 不合法、多義、不符或嚴格驗證缺少明確 ID 檔 |
| `E_ARTIFACT_DIGEST`、`E_ARTIFACT_MISSING`、`E_ARTIFACT_CHANGED` | digest 格式錯、缺少產物紀錄／明確檔案或檔案被變更 |
| `E_BUILD_EVIDENCE`、`E_TRUST_CLAIM` | 缺少獨立建置證據，或 manifest 自行宣稱已驗證 |
| `P_MANIFEST_CONSISTENCY` | 只有離線紀錄檢查通過 |
| `N_BUILD_PROVENANCE`、`N_RUNTIME` | 建置來源與執行中服務固定 NOT VERIFIED |

## 信任邊界與尚未驗證事項

Git clean 僅指當下 Git 可見狀態，不包含 ignored 檔案、私人環境、依賴安裝狀態、外部工具、後續變動或檔案讀取的原子快照。v1 只支援兩個獨立根 repository，不用時間戳推論 build；不追溯 Phase 1 未追蹤檔案的歷史身分。

下列事項全部 **NOT VERIFIED**：真正執行過的 production build、建置指令與工具鏈版本、環境載入優先序、私密設定是否安全供應、public 設定是否真正嵌入 bundle、Next.js ID 來源、封裝是否涵蓋全部執行輸入、Web／API 實際來源與產物關係、runtime 環境與 PID、DNS／TLS／tunnel、資料庫隔離／migration、登入／相機／MediaPipe／雙人 PK 與整體 readiness。存在 manifest 或 `BUILD_ID` 均不能改變上述結論。

## Phase 2B 最小建議（未實作、未執行）

另行授權後，在現有主儲存庫使用人工審閱且固定的 clean Web／API revisions 與 public-only 核准值。事先定義所有 build inputs、runtime 封裝邊界與工具鏈／lockfile 身分；處理既有 `.next` 時先保留回復資料，不能把它直接補戳為可信產物。

由獨立可信的建置觀察者記錄實際 production build invocation、來源在建置前後未變、環境供應／優先序與有效公開設定、成功退出、全新 Next.js build identity、完整 Web／API release 封裝 digest，並把這些證據綁定同一次建置。私人輸入透過受保護的內部機制供應，不能放進公開 manifest，也不能對任意 secrets 做公開 hash。

證據必須有外部可驗證的信任來源，例如受控 builder 的簽章 attestation 與明確 verifier trust policy；單純同目錄 JSON 或人工填寫 digest 不足。擴充可信證據格式時另開 schema 版本與驗證實作，不回頭將 v1 的 `NOT VERIFIED` 改成 VERIFIED。Phase 2B 只證明已建置產物，不能因此宣稱服務已使用該產物。

## Phase 2C 最小界線（未實作、未執行）

另行授權後，將實際 PID／可執行檔／工作目錄／載入的封裝與受控 runtime 設定連結至 Phase 2B 的已驗證產物；確認 Web 與 API 都是預期 revisions 與 build identity。health 回應、時間戳或服務自行回傳 manifest 不是充分證據。執行中程式身分、資料庫隔離與實際功能驗收仍各需明確證據。

## 安全回復

保留最後一次**實際驗證過**的完整 release 封裝與其獨立證據；不要以最新 manifest 或資料夾時間挑選回復目標。不覆寫既有來源／產物、不刪除 `.next` 或 Phase 1 檔案來製造 clean 狀態，不混用不同 release 的 Web、API 或公開設定。回復前重新驗證封裝 digest 與證據，回復後由 Phase 2C 查核行程身分。回復應用程式不等於回復資料庫；資料庫操作與停啟服務均須另外授權。本階段未執行任何回復或服務操作。

## 離線測試

```bash
cd /Users/yincheng/development/personai-web
TMPDIR=/Users/yincheng/development/personai-web python3 -B -m unittest discover \
  -s scripts/tests -p 'test_demo_*.py' -v

cd /Users/yincheng/development/personai-api
TMPDIR=/Users/yincheng/development/personai-api python3 -B -m unittest discover \
  -s ../personai-web/scripts/tests -p 'test_demo_*.py' -v
```

測試僅使用合成來源 SHA、公開 example.com URL 與測試產物，不使用真實憑證或現有 `.env`。新測試的暫存 fixture 固定在原 Web 儲存庫，結束即清除；Phase 1 暫存 fixture 由 `TMPDIR` 限定在原儲存庫。socket／DNS 在主測試行程被封鎖；CLI 子行程使用合成 source reader，封鎖 socket，不使用實際 Git checkout、不呼叫網路、不建立另一份來源副本。另以 mock 驗證 Git 讀取介面與診斷遮蔽。測試不證明真實 build 或服務行為。
