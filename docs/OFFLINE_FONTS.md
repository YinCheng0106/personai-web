# PersonAI Phase 2B-1F — pinned offline fonts

Geist 與 Geist Mono 改用 `next/font/local`，不再由 `next/font/google`
在 production build 下載。原 `--font-sans`、`--font-mono`、`font-sans`
以及 `--font-heading` 契約保留；兩者皆為 normal、100–900 variable weight，
保留原 display=swap。不更動 Tailwind 或其他 UI。

## 固定來源與完整性

2026-10-30（Asia/Taipei）在獨立 preparation 步驟，從
[Vercel 官方 Geist repository 的 v1.7.2](https://github.com/vercel/geist-font/tree/v1.7.2)
取得四個檔案。tag 解析為 commit
`a73329da8fc62afc917f796555202e4997f79b7c`，所有下載 URL 使用此完整 SHA，
不接受 redirect。只取得兩個 WOFF2 和兩份授權文件，沒有取得 npm 套件、
沒有執行上游程式、沒有使用既有字型下載 cache。

檔案均位於 `public/fonts/geist/`；`manifest.json` 記錄精確 URL、上游
Git blob SHA-1、大小、SHA-256 與實際字型 metadata。下載後重新計算 Git
blob identity，與該 commit tree 的 blob 比對。此為來源與位元組一致性證據，
不是獨立簽署的 supply-chain attestation。

| 檔案 | SHA-256 |
| --- | --- |
| Geist-Variable.woff2 | `2ffebe993e969069a9789d15164b7715d42491b5835516c5e3b935d5f81b05f1` |
| GeistMono-Variable.woff2 | `afaacc4c5fbba89d2ebf7a02dc4070208540874592a5504d57175782fe893101` |
| LICENSE.txt | `930853ee1daa68554d9e35c8a9175affb74f699fad9a5da6ee5ebe76379d9137` |
| OFL.txt | `c683bfbcc7e087f5d37a54ef628f10387c451a83ddc459b151403a164ac46c90` |

兩個 WOFF2 合計 141,356 bytes，未轉檔、未 subset、未修改。使用固定
Next 16.1.7 隨附 font parser 讀取實際檔案：Geist 內部版本 1.800、
Geist Mono 內部版本 1.700；這與 repository release v1.7.2 是不同欄位。
兩者 wght 軸 min=100、default=400、max=900，italicAngle=0，保有 Latin
字元。未加入 italic 資產；原 Google 字型設定亦未要求 italic。
提供官方完整 glyph set，不能宣稱與之前未取得的 Google subset 位元組
或字型版本相同；本階段沒有瀏覽器視覺驗收。中文仍使用原有 glyph fallback。

## 授權與發佈

兩個字型依上游 SIL Open Font License 1.1（OFL-1.1）使用。保留官方
LICENSE.txt（Vercel／basement.studio copyright）與 OFL.txt（Geist Project
Authors copyright）完整原文；字型內的 copyright／license metadata 亦完整保留。
OFL 允許隨軟體包裝與再散布，須附 copyright／license，不可單獨販售字型。

`public/fonts/geist/LICENSE.txt` 與 `OFL.txt` 隨標準 Next public 資料夾
一併交付；後續若自訂 artifact packager，必須保留 public 資料夾與其授權。
Next 使用本機資產產生同源 `/_next/static/media/` 字型 URL，無 runtime
Google CDN 請求。public 原始檔與 Next 複本皆來自上述固定來源。

## Fail closed 與斷網建置

`next.config.mjs` 每次載入都執行 `scripts/verify_local_fonts.mjs`，涵蓋直接
`next build` invocation，無須依賴 package script pre-hook。字型／授權／
manifest 缺失、不合法、symlink、大小或 SHA-256 不符，皆拋出
`E_LOCAL_FONT_INTEGRITY`。檢查不下載、不修復、不以 system-font 代替缺檔。
這不是防止有權更改原始碼者同時修改 manifest 的信任邊界；clean commit
與既有 source-export digest 負責固定整體來源。

測試：`python3 -B -m unittest discover -s scripts/tests -v`。
新增測試涵蓋資產與摘要、授權、CSS 變數、normal／weight 軸、遠端匯入拒絕、
真實 Next config 的缺檔／損毀拒絕，以及 production 相同 macOS sandbox
中 Google Fonts／官方 raw URL 的 acquisition 失敗。原隔離測試另驗證
實際 loopback／外部 IP network deny，包含子行程寫入邊界。

字型 acquisition 僅在 preparation 發生；production build 繼續使用
[2B-1R ephemeral source export／sandbox](BUILD_ISOLATION_2B1R.md)，
以 clean commit 匯出、全新 frozen/offline install、全新 `.next`、空白 env
與真正 `@next/env` observer。不開放 builder 網路，也不提供 auth secret
或資料庫設定。若遇到新的初始化阻塞，保留實際錯誤並保持 build BLOCKED。

本階段結果另見 `BUILD_OFFLINE_FONTS_2B1F.md`（完成建置觀察後記錄）。
沒有授權 Phase 2C、部署、服務變更或資料庫操作。
