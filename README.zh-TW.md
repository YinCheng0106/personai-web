# PersonAI

**畢業專題已於 2026 年 12 月完成，停止維護。** 線上展示、登入及公開 API 已永久退役。請參閱[作品介紹](https://personai-site.vercel.app)與[本機重現步驟及限制](./docs/FINAL.md)。下方部署說明僅供歷史查考。

[English](./README.md) | **繁體中文**

> 由 AI 驅動的個人健身夥伴 — 將即時姿勢分析、訓練紀錄與身體組成洞察整合於單一流暢的網頁應用程式中。

PersonAI 是 AI 個人教練的網頁前端。它將即時相機姿勢分析流程與訓練歷程儀表板、身體組成工具結合，讓使用者無需離開瀏覽器，即可獲得關於姿勢、次數與進度的可行性回饋。

## 主要功能

- **即時姿勢分析** — 相機影像只在瀏覽器本機處理，透過 WebSocket 傳送 33 個姿勢關鍵點或明確的 `pose_missing` 訊息至 Python 後端，並以 HUD 顯示次數、FSM 狀態、關節角度、卡路里估算與即時姿勢錯誤提示。
- **1v1 動作對戰** — 具身分驗證的雙人房沿用即時姿勢辨識流程，由伺服器管理 10 秒倒數、60 秒對戰與結果，雙方只同步比賽狀態與次數。
- **儀表板** — 一目了然的每日指標卡片、週活動圖表、姿勢品質與當日訓練清單。
- **訓練歷程** — 活動熱力圖、各動作摘要與依時序排列的訓練日誌。
- **身體資料** — 可選填基本身高／體重，並獨立記錄身體組成量測；保留未知值，衍生指標由 API 提供。
- **主題切換** — 採用 `next-themes` 與 OKLCH 設計 token，支援淺色／深色模式。
- **正式身分驗證** — Better Auth 以 HttpOnly Cookie 維持 Email／密碼登入，並以短效 JWKS JWT 保護 FastAPI REST 與 WebSocket。
- **在地化 UI** — 所有面向使用者的文案皆使用繁體中文（zh-TW）；後端 enum 會在邊緣透過正規的標籤對照表翻譯。

## 技術堆疊

- **框架：** [Next.js 16](https://nextjs.org/)（App Router、React Server Components、Turbopack）
- **語言：** [TypeScript](https://www.typescriptlang.org/) 5
- **UI：** [React 19](https://react.dev/)、[Tailwind CSS v4](https://tailwindcss.com/)、[shadcn/ui](https://ui.shadcn.com/)（`radix-luma` 風格）、[HugeIcons](https://hugeicons.com/)
- **驗證：** [better-auth](https://www.better-auth.com/) + PostgreSQL（`pg`）
- **相機與姿勢：** `getUserMedia` + MediaPipe Tasks Vision + 連接 Python 姿勢後端的 WebSocket adapter
- **工具鏈：** [Bun](https://bun.sh/)（套件管理器與執行環境）、ESLint（flat config）、搭配 `prettier-plugin-tailwindcss` 的 Prettier

## 開始使用

### 前置需求

- [Bun](https://bun.sh/) 1.3.14（與 CI 一致；依賴版本以 `bun.lock` 為準）
- 測試工具使用 Node.js 22.12 以上的受支援 LTS 版本
- 執行中的 [PersonAI backend](https://github.com/YinCheng0106/personai-api)，提供即時姿勢分析與 REST 資料
- Better Auth 使用的 PostgreSQL（正式環境使用 Supabase Session Pooler）

### 安裝

```bash
# Clone
git clone https://github.com/YinCheng0106/personai-web.git
cd personai-web

# Install dependencies
bun install --frozen-lockfile
```

### 環境變數

將 `.env.sample` 複製為 `.env.local` 並填入對應值：

```bash
cp .env.sample .env.local
```

| 變數                    | 說明                                                                        | 預設值                   |
| ----------------------- | --------------------------------------------------------------------------- | ------------------------ |
| `NEXT_PUBLIC_API_BASE`  | PersonAI backend 的 REST base URL。                                         | `http://localhost:8000`  |
| `NEXT_PUBLIC_WS_BASE`   | `connectAnalyzeSocket` 用於即時姿勢串流的 WebSocket base URL。              | `ws://localhost:8000`    |
| `DATABASE_URL`          | `better-auth` 使用的 PostgreSQL 連線字串。                                  | —                        |
| `BETTER_AUTH_SECRET`    | 用來簽署驗證 token 的 secret（以 `openssl rand -base64 32` 產生）。         | —                        |
| `BETTER_AUTH_URL`       | 此應用程式的對外 base URL（例如 `http://localhost:3000`）。                 | —                        |
| `AUTH_ISSUER`           | JWT 發行者，必須與 FastAPI 設定一致。                                       | `http://localhost:3000`  |
| `AUTH_AUDIENCE`         | JWT 接收對象，必須與 FastAPI 設定一致。                                     | `personai-api`           |

### 可用的 Scripts

| 指令                 | 說明                                                     |
| -------------------- | -------------------------------------------------------- |
| `bun dev`            | 以 Turbopack 啟動 Next.js 開發伺服器。                   |
| `bun run build`      | 建立 production build。                                  |
| `bun start`          | 提供 production build 服務。                             |
| `bun run lint`       | 執行 ESLint（flat config、`eslint-config-next`）。       |
| `bun run typecheck`  | 以 `tsc --noEmit` 進行型別檢查。                         |
| `bun run format`     | 以 Prettier 格式化 `**/*.{ts,tsx}`。                     |
| `bun run test`       | 執行 Vitest 元件與契約測試。                              |
| `bun run test:coverage` | 執行 V8 覆蓋率檢查並產出 HTML／LCOV／JUnit。 |
| `bun run test:e2e`   | 執行 Playwright 瀏覽器測試。                              |
| `bun run auth:migrate` | 在 `personai_auth` 建立／更新 Better Auth 資料表。       |

開發流程請見 [CONTRIBUTING.md](./CONTRIBUTING.md)；測試設定、Codecov 與 mock／真實整合邊界請見 [docs/TESTING.md](./docs/TESTING.md)。

開發伺服器啟動後，請開啟 [http://localhost:3000](http://localhost:3000)。

### 加入 shadcn/ui 元件

```bash
bunx shadcn@latest add <component>
```

元件會以 `radix-luma` 風格搭配 `neutral` base color 與 HugeIcons，加入到 `src/components/ui/`。

### 登入資料庫設定

1. 在本機開發 PostgreSQL 執行 `scripts/bootstrap-auth-schema.sql`，建立私有的 `personai_auth` schema。
2. 執行 `bun run auth:migrate`，該 schema 內的資料表由 Better Auth 管理。
3. FastAPI 的 issuer、audience 與 `/api/auth/jwks` 網址必須設定成相同值。

REST 與姿勢分析頁使用具身分驗證的 API。測試透過 MSW、可控制的傳輸與瀏覽器 route 隔離 API 及硬體邊界。

### 部署前置條件

NAS API 尚未具備 HTTPS/WSS 前，不公開 Vercel 前端。請依 `.env.production.example` 設定 Secret；資料庫密碼與 Better Auth secret 不可使用 `NEXT_PUBLIC_*`。

## 專案結構

```
personai-web/
├── public/                       # Static assets
├── src/
│   ├── app/                      # Next.js App Router
│   │   ├── layout.tsx            # Root layout (ThemeProvider + Navbar)
│   │   ├── page.tsx              # Dashboard
│   │   ├── analyze/              # Live camera + pose HUD
│   │   ├── pk/                   # 具身分驗證的雙人動作對戰房
│   │   ├── history/              # Heatmap + workout log
│   │   ├── inbody/               # Body composition + calorie tools
│   │   └── globals.css           # Tailwind v4 @theme tokens (OKLCH)
│   ├── components/
│   │   ├── ui/                   # shadcn primitives & wrappers
│   │   ├── layout/               # Navbar, PageContainer
│   │   ├── dashboard/            # Dashboard composites
│   │   ├── fitness/              # Pose HUD (camera, overlay, rep counter, …)
│   │   ├── history/              # History views
│   │   ├── inbody/               # InBody views
│   │   └── theme-provider.tsx    # next-themes wrapper
│   ├── hooks/
│   │   └── use-pose-analysis.ts  # MediaPipe + authenticated Analyze socket
│   ├── lib/
│   │   ├── api.ts                # REST client (request<T>() helper)
│   │   ├── socket.ts             # WebSocket adapter + frame normalization
│   │   ├── auth.ts               # better-auth init
│   │   ├── pose-messages.ts      # Landmark / pose_missing observations
│   │   ├── constants.ts          # Label maps (zh-TW translations)
│   │   ├── format.ts             # Display formatters
│   │   └── utils.ts              # cn() and shared utilities
│   └── types/                    # Domain types: pose, workout, inbody, user
├── components.json               # shadcn/ui config
├── eslint.config.mjs             # ESLint flat config
├── next.config.mjs               # Next.js config
├── postcss.config.mjs            # PostCSS (Tailwind v4)
├── tsconfig.json                 # Path alias: @/* → ./src/*
└── package.json
```

## 慣例

- **格式化：** 不使用分號、使用雙引號、2 空格縮排、`trailingComma: es5`、80 欄寬。Tailwind class 排序由 `prettier-plugin-tailwindcss` 強制執行 — 請在 commit UI 變更前執行 `bun run format`。
- **樣式：** 引用語意化 token（`bg-background`、`text-muted-foreground`、`border-border`、`text-success`、`text-warning`、`text-info`），如此深色模式才會自動運作。
- **在地化：** UI 文案為 zh-TW。後端 enum 請透過 `src/types/pose.ts` 與 `src/lib/constants.ts` 中的標籤對照表翻譯，而非硬編碼字串。
- **Path alias：** `tsconfig.json` 僅配置 `@/* → ./src/*` 一個別名。

## 授權

以 [MIT License](./LICENSE) 釋出。
