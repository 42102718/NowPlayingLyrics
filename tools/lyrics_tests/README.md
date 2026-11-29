# 找歌詞的回歸測試

改了找歌詞的程式 (app/server.py 的 Lyrics、title_variants…) 之後跑一次，確認沒有改壞：

```
python tools/lyrics_tests/traps.py      # 98 首「容易找錯」的歌：比對歌詞內容，確認是同一首；純音樂不能硬塞歌詞
python tools/lyrics_tests/world.py      # 46 首各國歌曲 (照 Spotify 顯示的樣子)
python tools/lyrics_tests/traps.py jp-en kr-en   # 只跑某幾類
python tools/lyrics_tests/complete.py   # 約 210 首：找到的歌詞跟所有來源比，漏句、中間空一段、只有半首、時間偏掉都會抓出來 (要 15 分鐘左右)
python tools/lyrics_tests/complete.py zh ja      # 只跑某幾類 (zh / ja / ko / en / traps / world)
python tools/lyrics_tests/complete.py 光 大魚    # 只跑歌名含這些字的歌 (重跑沒過的)
python tools/lyrics_tests/align_test.py # 「按一下對齊」：準時按、手慢、按錯、改速、換版本、微調、重設、記住、300 種隨機情況 (不用網路，幾秒)
python tools/lyrics_tests/intro_test.py # 伴奏「聽片頭自動對齊」：有 / 沒有片頭、不是從頭播、拖進度條、自己對齊過、按過重設 (不用網路)
python tools/lyrics_tests/karaoke_jp.py # 20 個日文伴奏 / 卡拉 OK 影片標題：認得出原曲和原唱、找到同一首、不亂拉長 (要網路)
```

只印 OK / BAD、來源、相似度，不會印出歌詞內容。需要網路 (直接查各歌詞來源)。
