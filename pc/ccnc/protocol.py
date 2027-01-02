"""Protocol shared with the Android app. Must match Protocol.kt."""
import hashlib
import hmac
import socket
import ssl
import struct

from .i18n import tr

MAGIC = b"CCNC"
VERSION = 4
PEER_KEY_BYTES = 16
STREAM_PORT = 27183
DISCOVERY_PORT = 27184

FLAG_AUDIO = 1

TYPE_VIDEO_CONFIG = 1
TYPE_VIDEO_FRAME = 2
TYPE_VIDEO_KEYFRAME = 3
TYPE_AUDIO_PCM = 4
TYPE_VIDEO_SIZE = 5
TYPE_END = 6  # the phone ended the cast: u8 reason
TYPE_AUDIO_OPUS = 7
TYPE_PHONE_STATS = 8  # see ClientSession.sendStats

PC_BITRATE_LIMIT = 1  # PC -> phone: kbps, 0 = no limit
PC_SCREEN_RATE = 2  # PC -> phone: refresh rate of the PC's screen, Hz

END_LOCKED = 1  # the phone was locked and Android stopped the cast

AUDIO_SAMPLE_RATE = 48000
AUDIO_CHANNELS = 2

PACKET_HEADER = struct.Struct(">IBqI")  # number, type, ptsUs, len
PHONE_STATS = struct.Struct(">6i")  # Wi-Fi MHz (0: no Wi-Fi), dBm, link Mbps, encoder fps, kbps, % waiting
MAX_PACKET = 16 * 1024 * 1024


class ProtocolError(Exception):
    pass


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray(n)
    view = memoryview(buf)
    got = 0
    while got < n:
        r = sock.recv_into(view[got:], n - got)
        if r == 0:
            raise ConnectionError(tr("err_closed"))
        got += r
    return bytes(buf)


def tls_wrap(sock: socket.socket) -> ssl.SSLSocket:
    """Wraps a connected socket in TLS 1.3; the caller runs do_handshake().

    Phones have self-signed certificates, so there is no authority to check them against.
    peer_key() ties the PC's key to the certificate instead.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx.wrap_socket(sock, do_handshake_on_connect=False)


def peer_key(pc_key: bytes, phone_cert: bytes) -> bytes:
    """The key this PC shows to one particular phone.

    It differs for every certificate, so a device posing as the phone gets a key that the real
    phone does not know, and the real phone asks its owner before letting it in.
    """
    return hmac.new(pc_key, hashlib.sha256(phone_cert).digest(), hashlib.sha256).digest()[:PEER_KEY_BYTES]


def build_hello(name: str, peer_key: bytes, lane: int = 0) -> bytes:
    """peer_key is this PC's permanent key: the phone uses it to recognise a PC it already allowed.

    lane 1 is a second connection that gets the same packets as the first one; the phone does not answer it.
    """
    raw = name.encode("utf-8")[:200]
    return MAGIC + struct.pack(">BH", VERSION, len(raw)) + raw + peer_key + bytes([lane])


def build_message(kind: int, value: int) -> bytes:
    """A message to the phone, kind is PC_*. Phones skip the kinds they do not know."""
    return struct.pack(">Bi", kind, value)


def read_hello(sock: socket.socket, start: bytes = b"") -> tuple[str, int]:
    """Returns (phone name, flags). start holds the bytes that have already been read."""
    if start + recv_exact(sock, 4 - len(start)) != MAGIC:
        raise ProtocolError(tr("err_not_ccnc"))
    version, name_len = struct.unpack(">BH", recv_exact(sock, 3))
    if version != VERSION:
        raise ProtocolError(tr("err_version"))
    name = recv_exact(sock, name_len).decode("utf-8", "replace")
    (flags,) = struct.unpack(">B", recv_exact(sock, 1))
    return name, flags


def read_packet(sock: socket.socket) -> tuple[int, int, int, bytes]:
    """Returns (number, type, ptsUs, payload). The packets of both lanes have the same numbers."""
    number, ptype, pts, length = PACKET_HEADER.unpack(recv_exact(sock, PACKET_HEADER.size))
    if length > MAX_PACKET:
        raise ProtocolError(tr("err_data"))
    return number, ptype, pts, recv_exact(sock, length)
