package com.ccnc.mirror

/**
 * A simple binary protocol (big-endian) over TCP with TLS 1.3 (since version 3).
 *
 * The phone is the TLS server with its own certificate, see [PhoneIdentity]. The PC's key is
 * HMAC-SHA256(secret of the PC, SHA-256 of the certificate), so another phone cannot reuse it.
 *
 * ПК -> телефон (рукопожатие): "CCNC" | u8 version | u16 nameLen | name(UTF-8) | 16 байт ключа ПК
 * Телефон -> ПК (ответ):       "CCNC" | u8 version | u16 nameLen | name(UTF-8) | u8 flags
 * Телефон отвечает только после «Разрешить этому ПК?», отказ — закрытое соединение.
 * Затем телефон шлёт пакеты:   u8 type | i64 ptsUs | i32 len | payload
 *
 * Поиск по сети: ПК шлёт UDP "CCNC?" на порт [DISCOVERY_PORT],
 * телефон отвечает "CCNC!|<имя>|<tcpPort>|<0/1 занят>".
 */
object Protocol {
    const val MAGIC = "CCNC"
    const val VERSION = 3
    const val PEER_KEY_BYTES = 16
    const val STREAM_PORT = 27183
    const val DISCOVERY_PORT = 27184

    const val FLAG_AUDIO = 1

    const val TYPE_VIDEO_CONFIG = 1   // SPS/PPS (Annex-B)
    const val TYPE_VIDEO_FRAME = 2    // обычный кадр H.264
    const val TYPE_VIDEO_KEYFRAME = 3 // ключевой кадр H.264
    const val TYPE_AUDIO_PCM = 4      // PCM s16le, 48 кГц, стерео
    const val TYPE_VIDEO_SIZE = 5     // i32 width, i32 height
    const val TYPE_END = 6            // u8 причина: телефон сам закончил трансляцию

    const val END_LOCKED = 1          // телефон заблокировали, и Android остановил показ

    const val AUDIO_SAMPLE_RATE = 48000
    const val AUDIO_CHANNELS = 2
}
