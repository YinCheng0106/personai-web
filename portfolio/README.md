# The PersonAI Experience

這是靜宜大學資訊工程學系畢業專題的[作品介紹頁](https://personai-site.vercel.app)。線上展示已永久關閉。動作圖解與介面截圖保留了展覽時的操作流程，畫面中的訓練紀錄為合成資料。

在這個目錄使用 Node.js 22 以上版本執行 `node tools/serve.mjs`，開啟 <http://127.0.0.1:47638>。以 `node --test tests/archive.mjs` 檢查退役公告、連結及連線限制。原創人體線網可用 `node tools/figure.mjs` 重建。字型授權隨附於 `public/assets/`。

只需靜態提供 `public/`。頁面不使用後端、Cookie、資料庫、相機或環境變數。停用 JavaScript 仍可閱讀各章節與動作說明。

作品頁與 Next.js 應用程式分開發布。只從已合併的版本選用本目錄的 `public/` 及 `vercel.json`，並核對既有 Vercel 專案 personai-site。不可將應用程式根目錄、環境設定或連線憑證上傳。
