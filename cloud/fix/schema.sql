-- 每個人對每首歌的修正 (一人一票，再傳一次就是改票)
CREATE TABLE IF NOT EXISTS votes (
  k    TEXT NOT NULL,   -- 歌名 + 歌手的雜湊
  kind TEXT NOT NULL,   -- pick (換版本) / align (對齊)
  who  TEXT NOT NULL,   -- 安裝 ID 的雜湊
  val  TEXT NOT NULL,   -- pick：哪個網站的第幾號 (JSON)；align：歌詞版本的簽名
  a    REAL,
  b    REAL,
  iph  TEXT NOT NULL,   -- IP + 祕密鹽的雜湊 (不存 IP)
  ts   INTEGER NOT NULL,
  PRIMARY KEY (k, kind, who)
);
-- 每個網路每天上傳幾次 (擋濫用；兩天前的會清掉)
CREATE TABLE IF NOT EXISTS rl (
  iph TEXT NOT NULL,
  day INTEGER NOT NULL,
  n   INTEGER NOT NULL,
  PRIMARY KEY (iph, day)
);
