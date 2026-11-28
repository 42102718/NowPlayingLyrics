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
-- Apple 公開試聽片段 (30 秒) 聽出來在唱什麼、每段幾秒開始 (每個片段只聽一次)
-- 給 Hummi 找「這 30 秒在原曲的哪裡」，再跟正在播的伴奏比和弦，自動對準歌詞時間
CREATE TABLE IF NOT EXISTS hear (
  u    TEXT PRIMARY KEY, -- 試聽片段網址
  segs TEXT NOT NULL,    -- [[開始秒, 結束秒, 文字], ...]
  ts   INTEGER NOT NULL
);
