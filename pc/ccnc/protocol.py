"""Протокол обмена с Android-приложением. Должен совпадать с Protocol.kt."""
import socket
import struct

MAGIC = b"CCNC"
VERSION = 2
PEER_KEY_BYTES = 16
STREAM_PORT = 27183
DISCOVERY_PORT = 27184

FLAG_AUDIO = 1

TYPE_VIDEO_CONFIG = 1
TYPE_VIDEO_FRAME = 2
TYPE_VIDEO_KEYFRAME = 3
TYPE_AUDIO_PCM = 4
TYPE_VIDEO_SIZE = 5
TYPE_END = 6  # телефон закончил трансляцию: u8 причина

END_LOCKED = 1  # телефон заблокировали, и Android остановил показ

AUDIO_SAMPLE_RATE = 48000
AUDIO_CHANNELS = 2

PACKET_HEADER = struct.Struct(">BqI")  # type, ptsUs, len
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
            raise ConnectionError("Телефон закрыл соединение")
        got += r
    return bytes(buf)


def build_hello(name: str, peer_key: bytes) -> bytes:
    """peer_key — постоянный ключ этого ПК: по нему телефон узнаёт, что его уже разрешили."""
    raw = name.encode("utf-8")[:200]
    return MAGIC + struct.pack(">BH", VERSION, len(raw)) + raw + peer_key


def read_hello(sock: socket.socket) -> tuple[str, int]:
    """Возвращает (имя телефона, флаги)."""
    if recv_exact(sock, 4) != MAGIC:
        raise ProtocolError("Это не телефон с CCnC")
    version, name_len = struct.unpack(">BH", recv_exact(sock, 3))
    if version < 1:
        raise ProtocolError("Неподдерживаемая версия протокола")
    name = recv_exact(sock, name_len).decode("utf-8", "replace")
    (flags,) = struct.unpack(">B", recv_exact(sock, 1))
    return name, flags


def read_packet(sock: socket.socket) -> tuple[int, int, bytes]:
    ptype, pts, length = PACKET_HEADER.unpack(recv_exact(sock, PACKET_HEADER.size))
    if length > MAX_PACKET:
        raise ProtocolError(f"Слишком большой пакет: {length}")
    return ptype, pts, recv_exact(sock, length)
