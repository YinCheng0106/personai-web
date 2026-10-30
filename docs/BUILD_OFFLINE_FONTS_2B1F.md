# PersonAI Phase 2B-1F — offline font build result

2026-10-30（Asia/Taipei）。**字型離線化已完成；Web production build 仍 BLOCKED。**
本階段停止於 2B-1F，沒有進入 Phase 2C。

## 1. 原始失敗與本機來源

進場 Web 分支為 `chore/demo-reliability-foundation`，HEAD
`86dc4c89419a742dd4870b4a89135fbea086f796`，clean。API 同名分支 HEAD
`3e88c665a045aafd37036e5cccdce7230bc056e6`，clean。沒有查詢或假定 GitHub
main 與本機相同。

核對原 2B-1R `web-confirm-build.log`／receipt：commit
`7420145dd9277ca878c78a584e9dddb82b0b2c64` 的真正斷網 production build
退出 1，直接錯誤為無法取得 Geist／Geist Mono 的 Google Fonts stylesheet：

- `https://fonts.googleapis.com/css2?family=Geist:wght@100..900&display=swap`
- `https://fonts.googleapis.com/css2?family=Geist+Mono:wght@100..900&display=swap`

未取得原 Google WOFF2，因此不宣稱新字型與原 Google subset 的版本／bytes
相同。既有 API wheel PASS 沿用原證據，本次沒有重建 API。

## 2. 離線字型與實作範圍

採方案 A：直接納入官方原始 variable WOFF2，以 `next/font/local` 匯入。
無新增 dependency；`package.json`、`bun.lock`、`globals.css`、隔離 primitives
及 env observer 均未變。完整來源／摘要／授權詳見
[OFFLINE_FONTS.md](OFFLINE_FONTS.md) 與
[manifest.json](../public/fonts/geist/manifest.json)。

來源是 Vercel 官方 `vercel/geist-font` release `v1.7.2`，固定完整 commit
`a73329da8fc62afc917f796555202e4997f79b7c`。在獨立 preparation 中只下載
兩個 WOFF2 與 LICENSE.txt／OFL.txt，拒絕 redirect，重新計算 Git blob
identity 與官方 commit tree 比對；非 transient cache 或 runtime CDN。

| 字型 | 內部版本／支援 | SHA-256 |
| --- | --- | --- |
| Geist | 1.800；normal，wght 100–900，default 400 | `2ffebe993e969069a9789d15164b7715d42491b5835516c5e3b935d5f81b05f1` |
| Geist Mono | 1.700；normal，wght 100–900，default 400 | `afaacc4c5fbba89d2ebf7a02dc4070208540874592a5504d57175782fe893101` |

授權為 OFL-1.1。官方兩份完整授權文字與 copyright 原樣保留並隨 public
資料夾交付；字型內部 copyright／license metadata 亦未修改。
`--font-sans`、`--font-mono`、`--font-heading`、normal weight range 與
display=swap 保留。Next 的正常載入 fallback 不代替缺少／損毀的字型；
Next config 會在該情況拋出 `E_LOCAL_FONT_INTEGRITY`，沒有自動下載途徑。

本機實作提交：`f1fd21e4781e41c2980f68b95539c13081c0e796`，
`fix(build): bundle pinned Geist fonts for offline builds`。
本報告為其後的純文件提交，不改變下面兩次 invocation 身分。

完整變更清單（皆位於 Web repository）：

1. `src/app/layout.tsx`
2. `next.config.mjs`
3. `scripts/verify_local_fonts.mjs`
4. `scripts/tests/test_local_fonts.py`
5. `public/fonts/geist/Geist-Variable.woff2`
6. `public/fonts/geist/GeistMono-Variable.woff2`
7. `public/fonts/geist/LICENSE.txt`
8. `public/fonts/geist/OFL.txt`
9. `public/fonts/geist/manifest.json`
10. `docs/OFFLINE_FONTS.md`
11. `docs/BUILD_OFFLINE_FONTS_2B1F.md`

## 3. 測試與提交前審閱

Web 與 API 工作目錄各執行同一套 Web demo 離線工具測試：
**149 passed = 原 136 + 新增 13**。這不是應用程式 E2E 或 runtime 驗收。
涵蓋兩個真實字型與摘要、Git blob identity、授權完整性、CSS variable
與 weight/style 契約、Next 隨附 parser 的實際字型軸／Latin glyph、沒有
Google 匯入／CDN，以及真實 Next config 對 missing／corrupt／symlink／
不完整 manifest 的 fail-closed 行為。

新增實際 sandbox font-acquisition 負例：Google Fonts 與官方 raw URL
請求皆不能成功；原有 OS 負例亦確認外部 IP／loopback／外部寫入被拒絕。
ESLint 檢查 layout、Next config、verifier 通過；Node syntax 檢查通過。
patch whitespace 檢查除上游 OFL.txt 第 21 行原有尾端空白外通過，
該授權檔刻意原樣保存，沒有為格式檢查修改官方 bytes。

提交前已審閱 staged patch、字型 metadata／摘要、測試結果與修改範圍。
兩次 build 開始前都是上述完整 commit 且來源 clean；整個 invocation
期間沒有修改原始碼、加入診斷來源檔或平行編輯來源樹。

## 4. 兩次全新、全程斷網的建置

沿用 2B-1R source-export pipeline：Git archive 與 ls-tree／blob 交叉核對，
每次建立不同 0700 ephemeral root，全新 node_modules／`.next`，
無 active dotenv，空白環境建立輸入。沒有永久 checkout／Git worktree。
macOS sandbox 對整個子行程樹 `(deny network*)`，沒有 localhost 例外；
原使用者 home 不可讀，除明確唯讀的既有 Bun binary／cache；檔案寫入
只允許當次 root 與 `/dev/null`。

工具鏈：Node v26.12.1、Bun 1.4.4、Next 16.1.7。兩次分別執行：

```text
/Users/yincheng/.bun/bin/bun install --frozen-lockfile --offline --ignore-scripts --backend=copyfile --no-env-file --cache-dir=/Users/yincheng/.bun/install/cache
```

兩次退出 0，各 888 packages installed。未借用原 development node_modules。
原與安裝後 bun.lock SHA-256 均為
`dde8024ee2439b03d9e408cd4de084bcffdc7b2c1bd8f5adbc9af36d16e2fa22`。

| 項目 | 預設 production invocation | 補充診斷 invocation |
| --- | --- | --- |
| 命令 | `/opt/homebrew/bin/node node_modules/next/dist/bin/next build` | `/opt/homebrew/bin/node node_modules/next/dist/bin/next build --webpack` |
| 來源 commit | `f1fd21e4781e41c2980f68b95539c13081c0e796` | 相同完整 SHA |
| 開始（台灣時間） | 2026-10-30 18:39:24 | 2026-10-30 18:42:10 |
| 編譯結果 | Turbopack compile 失敗 | Compiled successfully in 3.7s |
| 退出碼 | 1 | 1 |
| 實際阻塞 | globals.css／PostCSS 子程序嘗試 binding to a port，被 sandbox 拒絕，os error 1 | Next Page type check 拒絕 register/page.tsx 的 validateName export |
| 字型產出 | 無 emitted font，該 invocation 的字型階段 NOT VERIFIED | 兩個 emitted WOFF2 均與固定來源完整 SHA-256 相符 |
| BUILD_ID | 無 | 無 |
| 可部署 artifact／release digest | 無 | 無 |

Webpack 是獨立補充診斷；未變更 package scripts 預設 bundler、未放寬安全
檢查、未設定 ignoreBuildErrors，不能將其編譯成功當作預設 build PASS。

Webpack 實際 emitted font：

- Geist：`.next/static/media/739f45a8b71a2bd5-s.p.woff2`
- Geist Mono：`.next/static/media/690f6d3b44e8cbb9-s.p.woff2`

兩者摘要分別與第 2 節相同。保留的 emitted CSS 包含同源字型 URL、
normal、100–900 與兩個 CSS variables，無 Google 字型 CDN URL。
CSS `.next/static/css/55375393b8239749.css` 的 SHA-256 是
`b67ae3dbbc508e455e2b599eb548e0e30f08bd7da607d5221cfae8b651f3a5e5`；
這只是失敗建置的診斷輸出摘要，不是成功 production artifact digest。

## 5. 有效公開設定與下一個阻塞

兩次真正 `@next/env` loader observations 分別 4／6 次，全部 valid；
dotenvFilesLoaded=0，沒有 secret 或 DB URL。

| 設定 | 有效值 |
| --- | --- |
| NEXT_PUBLIC_BETTER_AUTH_URL | https://demo.yincheng.app |
| NEXT_PUBLIC_API_BASE | https://api-demo.yincheng.app |
| NEXT_PUBLIC_WS_BASE | wss://api-demo.yincheng.app |
| BETTER_AUTH_URL／BETTER_AUTH_TRUSTED_ORIGINS／AUTH_ISSUER／CORS_ORIGINS | https://demo.yincheng.app |
| AUTH_AUDIENCE | personai-api |
| AUTH_JWKS_URL | https://demo.yincheng.app/api/auth/jwks |

DATABASE_URL、BETTER_AUTH_SECRET、BETTER_AUTH_SECRETS、AUTH_SECRET、PG*
均不提供。沒有複製 Supabase／emergency demo credentials，沒有 synthetic
或正式 secret，沒有資料庫佈建、migration 或連線操作。

Webpack 的原始錯誤：

```text
src/app/register/page.tsx
Type error: Page "src/app/register/page.tsx" does not match the required types of a Next.js Page.
  "validateName" is not a valid Page export field.
```

此 export 已存在於進場來源，不是此次字型修改；該檔另有其他 validation
exports，但此次 compiler 明確列出的第一個是 validateName。未在本階段
修正不相關表單。沒有關閉型別檢查或修改 auth 以強迫 build 成功。

先前獨立 auth probe 證明 production 初始化的 secret 要求仍成立，
但本次完整建置尚未到達該步，**不能宣稱這是本次 Next build 的實際失敗**。
完整 build-time DB requirements 仍 UNKNOWN；不能因本次編譯成功就推論
runtime／後續 prerender 不需 DB，也沒有理由先佈建資料庫。

## 6. 保留與證據

建置前後，原 Web 全部 tracked files 的 bytes／metadata 完全一致；
兩次 exported tracked changes 亦為空。保護快照共 3,821 entries，兩次
比較皆零差異，涵蓋原 development `.next`、env files、Next TypeScript
設定、demo configurations、API 非依賴來源與 emergency demo 非依賴來源。
API HEAD 與 Git status 未變；沒有寫入 emergency demo。實作變更僅為
上述 Web 提交，建置沒有寫入原 source checkout。

本次前後 process inventory 都沒有 cloudflared／next-server／hatch／
uvicorn／Bun／PersonAI 服務候選；原 2B-1R 列出的 14 個歷史 PIDs 在本次
進場時就已不存在，**不能沿用「14 個服務仍運作」的歷史結論**。沒有
start／stop／restart 或 health probe；不宣稱現有 demo 可用。全系統
794 個進場候選中 772 個 PID／start／executable 相同，22 個其他工具等
候選已結束或改變；沒有把自然程序變化誤稱為全部服務均 unchanged。

私有證據根（0700，內檔 0600）：

`/Users/yincheng/.codex/backups/personai-phase2b1f-20261030-0dscnxpr`

預設 invocation 在根目錄，補充 invocation 在 `webpack-supplemental/`。
保留 source manifests、原始 logs／exit receipt、sandbox profile、有效 env
observations、依賴檔案摘要、actual-fonts.json、CSS、測試 logs、patch review、
保護快照、process inventory 與 external observer scripts。

預設建置的外部 collector 曾錯把「失敗 build 必須存在 emitted fonts」
當成斷言，在 Next 已退出 1 之後中止收集；原始 log／來源仍完整保留。
另行從原 log、完整 source 與前後快照補存 receipt，再執行既有摘要清理
閘門。receipt 明確記錄 collector issue；沒有把 collector 失敗當成
Next 的退出原因，也沒有為此重寫建置來源。補充 collector 已容許失敗
建置無輸出。兩個自有 root 均在證據摘要逐一驗證後移除，沒有殘留來源副本。

沒有部署、GitHub push／merge／PR、Cloudflare 變更、DB 操作或服務重啟。
既有 build admission／provenance 合約沒有放寬，沒有產生 PRODUCED combined
manifest。完成 bundle 的 public config／Web build identity 仍 NOT VERIFIED。

## 7. 驗收

- 離線 Geist／Geist Mono 來源、完整性、授權、fail-closed 與測試：PASS。
- Webpack 補充斷網 compile 與實際 emitted font identity：PASS。
- 預設 Turbopack production build：BLOCKED（PostCSS port binding）。
- 補充 Webpack 完整 production build：BLOCKED（既有 register Page exports）。
- Web BUILD_ID、成功 production artifact、runtime／DB requirements：NOT VERIFIED。

**整體 Acceptance：BLOCKED。** 僅解除 remote font acquisition 依賴，誠實保留
新阻塞；此結論不授權後續修改或 Phase 2C。
