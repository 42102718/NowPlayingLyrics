"""用 Windows 內建的解碼器 (Media Foundation) 把 m4a / mp3 解成 16 kHz 單聲道。

以前用 PyAV (FFmpeg)，光它就讓安裝檔多了 65 MB (大多是用不到的影片編碼器)；
Windows 10 / 11 本來就會解 AAC 和 MP3，直接借用。"""
import asyncio
import io
import wave

import numpy as np


async def _transcode(data, rate):
    from winrt.windows.media.mediaproperties import AudioEncodingQuality, MediaEncodingProfile
    from winrt.windows.media.transcoding import MediaTranscoder
    from winrt.windows.storage.streams import DataReader, DataWriter, InMemoryRandomAccessStream

    src = InMemoryRandomAccessStream()
    w = DataWriter(src)
    w.write_bytes(bytes(data))
    await w.store_async()
    await w.flush_async()
    w.detach_stream()
    src.seek(0)

    prof = MediaEncodingProfile.create_wav(AudioEncodingQuality.LOW)
    prof.audio.sample_rate = rate
    prof.audio.channel_count = 1
    prof.audio.bits_per_sample = 16
    dst = InMemoryRandomAccessStream()
    prep = await MediaTranscoder().prepare_stream_transcode_async(src, dst, prof)
    if not prep.can_transcode:
        raise ValueError(f"Windows 解不了這個音檔 ({prep.failure_reason})")
    await prep.transcode_async()

    n = dst.size
    dst.seek(0)
    r = DataReader(dst.get_input_stream_at(0))
    await r.load_async(n)
    buf = bytearray(n)
    r.read_bytes(buf)
    return bytes(buf)


def _pcm(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as f:
        ch, sw, n = f.getnchannels(), f.getsampwidth(), f.getnframes()
        raw = f.readframes(n)
    if sw != 2:
        raise ValueError(f"意外的取樣格式 {sw}")
    a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(1)
    return a


def decode(data, rate=16000):
    """音檔 bytes → float32 單聲道 (rate Hz)。可以在任何執行緒叫 (自己開一個事件迴圈)。"""
    if not data:
        return np.zeros(0, np.float32)
    a = _pcm(asyncio.run(_transcode(data, rate)))
    if bytes(data[4:8]) == b"ftyp":
        # AAC 開頭有 2112 個取樣的編碼器前導 (iTunes 試聽是 44.1 kHz)：FFmpeg 會丟掉、Windows 不會，扣掉才對得準時間
        a = a[round(2112 / 44100 * rate):]
    return a
