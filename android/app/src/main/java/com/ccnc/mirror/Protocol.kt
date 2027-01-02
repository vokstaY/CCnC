package com.ccnc.mirror

/**
 * A simple binary protocol (big-endian) over TCP with TLS 1.3.
 *
 * The phone is the TLS server with its own certificate, see [PhoneIdentity]. The PC's key is
 * HMAC-SHA256(secret of the PC, SHA-256 of the certificate), so another phone cannot reuse it.
 *
 * PC -> phone (handshake): "CCNC" | u8 version | u16 nameLen | name(UTF-8) | 16-byte PC key | u8 lane
 * Phone -> PC (reply):     "CCNC" | u8 version | u16 nameLen | name(UTF-8) | u8 flags
 * The phone replies only after "Allow this PC?" is accepted; a refusal is a closed connection.
 * Then the phone sends packets: u32 number | u8 type | i64 ptsUs | i32 len | payload
 * The PC may send messages:     u8 type | i32 value
 *
 * Lane 0 is the cast itself. If the network keeps pausing, the PC opens a second connection, lane 1. It gets
 * no reply, just the same packets as lane 0 from then on, and the PC uses whichever copy comes first.
 *
 * Discovery: the PC sends UDP "CCNC?" to port [DISCOVERY_PORT],
 * the phone answers "CCNC!|<name>|<tcpPort>|<0/1 busy>".
 */
object Protocol {
    const val MAGIC = "CCNC"
    const val VERSION = 4
    const val PEER_KEY_BYTES = 16
    const val STREAM_PORT = 27183
    const val DISCOVERY_PORT = 27184

    const val FLAG_AUDIO = 1

    const val TYPE_VIDEO_CONFIG = 1   // SPS/PPS (Annex-B)
    const val TYPE_VIDEO_FRAME = 2    // regular H.264 frame
    const val TYPE_VIDEO_KEYFRAME = 3 // H.264 keyframe
    const val TYPE_AUDIO_PCM = 4      // PCM s16le, 48 kHz, stereo; only if the phone has no Opus encoder
    const val TYPE_VIDEO_SIZE = 5     // i32 width, i32 height
    const val TYPE_END = 6            // u8 reason: the phone ended the cast itself
    const val TYPE_AUDIO_OPUS = 7     // one Opus packet, 48 kHz, stereo
    const val TYPE_PHONE_STATS = 8    // see [ClientSession.sendStats]

    const val PC_BITRATE_LIMIT = 1    // from the PC: the most the network can carry, kbps; 0 = no limit
    const val PC_SCREEN_RATE = 2      // from the PC: refresh rate of its screen, Hz

    const val END_LOCKED = 1          // the phone was locked and Android stopped the cast

    const val AUDIO_SAMPLE_RATE = 48000
    const val AUDIO_CHANNELS = 2
}
