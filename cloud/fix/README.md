# Hummi 雲端共用修正 (Cloudflare Worker + D1)

大家手動換的歌詞版本、按「對齊」調好的時間，分享給其他使用者。很多人 (不同網路) 修得差不多才算數。
不存歌詞內容、不存 IP (只存加鹽的雜湊)、歌名在 Hummi 那邊就變成雜湊。

- 網址：https://hummi-fix.hummi-fix.workers.dev
- 部署：`npm install`，`npx wrangler login`，`npx wrangler deploy`
- 祕密：`ADMIN` (管理密碼，開發者的 Hummi 設定 `cloud.admin`；一個人修就算數)、`SALT` (IP / ID 雜湊用)。
  本機存在 `.admin` / `.salt` (不 commit)。換：`cat .admin | npx wrangler secret put ADMIN`
- 資料表：`schema.sql` (`npx wrangler d1 execute hummi-fix --remote --file=schema.sql`)
- 測試：`tools/lyrics_tests/cloud_test.py` (預設測本機 `wrangler dev --local --port 8788 --var ADMIN:testadmin --var SALT:s`；
  設 `CLOUD_URL`、`CLOUD_ADMIN` 測真的伺服器)
