# PersonAI v4 explicit-profile build admission

Phase 2C-1 僅驗證本機 unsigned build evidence。Runtime／E2E 固定為
`NOT VERIFIED`，不構成 deployment、provisioning 或 start authorization。

## 契約與版本

v1、v2、v3 程式／schema、既有公開 candidate／approval／receipts 全部保留。
v4 是獨立版本；不 monkey-patch 舊 verifier 的 globals，也不把 local values
送入歷史 public-only checker。沿用 v3 的 source-manifest、archive、wheel RECORD
驗證函式與 exact command allowlist，新的嚴格 schema 加入必填 `profile`、
`server_contract`、`planned_database`。Web receipt format 為 `web-2c1`；
API 維持 `api-2b1r`，可跨 invocation 引用原始 API packaging evidence。

`config/demo-build-profiles.v4.json` 明定 `demo-local`／`demo-public` 的精確值。
CLI 必須明確 `--profile`，沒有預設。Candidate、獨立 approval、Web receipt、
每筆實際 Next loader observation 均須與選定 profile 一致。Public config 精確
符合版本化 policy 與 approval，fingerprint 以該 profile 實際三值重算。
Issuer、audience、JWKS、CORS 與 planned DB 同時固定；DB `provisioned: false`
只是計畫的契約，沒有執行 DB 狀態查詢。Local 特別拒絕既有公開 BUILD_ID／digest。
Unknown schema/profile、不同 origins/ports/schemes、Quick Tunnel 都拒絕。

Approval 固定整份 candidate 原始 bytes 的 SHA-256、Web/API sources、獨立
`tooling_revision`、profile、public config、server contract、planned DB 與
明確允許的 commands。這是授權範圍內經 agent 審閱的本機 approval，沒有使用者
數位簽章／外部 builder attestation。Digest 並不能抵抗所有本機證據與 approval
被一起重寫；核准檔必須獨立保留。工具不會自動從候選產生核准，也沒有忽略檢查開關。

Verifier 將載入的 v4 工具／schema／observer／collector／profile config 及其依賴
逐一對上 tooling Git revision；Web/API source manifests 各自對上完整 Git tree。
Web BUILD_ID、完整 tar output manifest、artifact digest、install lock、原始 receipts、
dependency/toolchain/log sidecars 與每筆實際環境 observation 均核對。
API wheel 獨立驗證其原始 source、package identity、完整 RECORD 與 packaged Python
source；這只建立 build-evidence 相容性，沒有安裝或驗證 API runtime dependencies。

## 受控建置

`demo_local_build.py` 只接收明確 repo/source/tooling/profile/private evidence root。
要求乾淨的 committed HEAD，透過既有 `export_source` 建立 0700 disposable export；
完整比對 Git blobs，拒絕 active dotenv、symlinks、舊 `.next`／node_modules。
不建立 worktree 或永久 source checkout。

沿用 `demo_build_isolation.py` 的所有隔離 primitive，從空環境建立非秘密設定，
不繼承 caller env；frozen offline Bun install 從固定 package cache 取得依賴，
`--ignore-scripts --backend=copyfile --no-env-file`，固定 lock hash。
建置固定 `/opt/homebrew/bin/node node_modules/next/dist/bin/next build --webpack`。
從 install 到 build 所有 child network 全拒絕（含 localhost），只能寫 disposable
root；原 home/repositories 禁讀，不使用原 `.env` 或原開發 `.next`。
Pinned Geist bytes 與 emitted fonts 核對；Next generated types 留在 export。
不供應 DATABASE_URL、Better Auth secrets 或其他 runtime credentials。

新的 preload 從 exact exported policy 取得選定 profile，攔截真正 `@next/env`
loader；只記 approved non-secret values 與固定 flags，不輸出未知值／secret hashes。
任何 dotenv/private input/extra public input/JWT drift/Quick Tunnel 立即拒絕。
建置失敗先存 exit、log、receipt，再做產物檢查；不補秘密、不繞過檢查。
原 checkout tracked bytes/metadata、development `.next` 與 type config 前後核對。

產物是完整 `.next` archive，不是包含 public assets、Node/Python runtime、
DB、秘密與監督程序的可部署 bundle。一次成功建置代表輸入定義與證據可重建，
不宣稱 byte-for-byte reproducibility；Next BUILD_ID 與封存 metadata 可不同。

## 使用方式

```text
python3 -B scripts/demo_local_build.py \
  --repo /Users/yincheng/development/personai-web \
  --source <clean-committed-source-sha> --tooling-revision <reviewed-tooling-sha> \
  --profile demo-local --evidence-root <empty-private-0700-absolute-directory>

python3 -B scripts/demo_release_admission_v4.py --profile demo-local \
  --candidate <candidate.v4.json> --approval <separately-reviewed-approval.v4.json> \
  --web-evidence-root <web-evidence> --api-evidence-root <original-api-evidence> \
  --web-repo /Users/yincheng/development/personai-web \
  --api-repo /Users/yincheng/development/personai-api
```

CLI 拒絕只輸出固定錯誤碼，非零退出；不回顯 paths、argv、secret 或 exception
payload。沒有 start、stop、migrate、provision、install-runtime、deploy 子命令。
