"""Минимальная обёртка над Direct3D 11 (ctypes): поверхность, в которую Windows кладёт
кадр видео, и чтение этого кадра в QImage. Нужна только для приёма Miracast (miracast.py)."""
import ctypes
import uuid
from ctypes import POINTER, byref, c_int, c_uint, c_void_p

import numpy as np
from PySide6.QtGui import QImage

_IID_DXGI_DEVICE = uuid.UUID("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
_IID_DXGI_SURFACE = uuid.UUID("cafcb56c-6ac3-4889-bf47-9e23bbd260ec")
_IID_MULTITHREAD = uuid.UUID("9b7e4e00-342c-4106-a19f-4f2704f689f0")

_DRIVER_HARDWARE, _DRIVER_WARP = 1, 5
_CREATE_BGRA, _CREATE_VIDEO = 0x20, 0x800
_SDK_VERSION = 7
_FORMAT_BGRA8 = 87
_USAGE_DEFAULT, _USAGE_STAGING = 0, 3
_BIND_SHADER, _BIND_TARGET = 0x8, 0x20
_CPU_READ = 0x20000
_MAP_READ = 1

# номера методов в таблицах COM-интерфейсов (d3d11.h)
_QUERY_INTERFACE, _RELEASE = 0, 2
_DEVICE_CREATE_TEXTURE2D = 5
_CONTEXT_MAP, _CONTEXT_UNMAP, _CONTEXT_COPY_RESOURCE = 14, 15, 47
_MT_SET_PROTECTED = 5


class _TextureDesc(ctypes.Structure):
    _fields_ = [(n, c_uint) for n in (
        "width", "height", "mips", "array", "format", "samples", "quality",
        "usage", "bind", "cpu", "misc")]


class _Mapped(ctypes.Structure):
    _fields_ = [("data", c_void_p), ("row_pitch", c_uint), ("depth_pitch", c_uint)]


def _check(hr: int, what: str):
    if hr < 0:
        raise OSError(f"{what}: 0x{hr & 0xFFFFFFFF:08X}")


def _method(ptr: c_void_p, index: int, restype, *argtypes):
    vtable = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    return lambda *args: proto(vtable[index])(ptr, *args)


def _release(ptr: c_void_p):
    if ptr:
        _method(ptr, _RELEASE, c_uint)()


def _query(ptr: c_void_p, iid: uuid.UUID) -> c_void_p:
    out = c_void_p()
    raw = (ctypes.c_ubyte * 16).from_buffer_copy(iid.bytes_le)
    hr = _method(ptr, _QUERY_INTERFACE, c_int, c_void_p, POINTER(c_void_p))(
        ctypes.cast(raw, c_void_p), byref(out))
    _check(hr, "QueryInterface")
    return out


class FrameGrabber:
    """Держит D3D-устройство и поверхность нужного размера. Вызывать из одного потока за раз."""

    def __init__(self):
        self._device, self._context = c_void_p(), c_void_p()
        self._texture, self._staging = c_void_p(), c_void_p()
        self._size = (0, 0)
        self.surface = None  # IDirect3DSurface для MediaPlayer.copy_frame_to_video_surface
        create = ctypes.WinDLL("d3d11").D3D11CreateDevice
        create.restype = c_int
        create.argtypes = [c_void_p, c_int, c_void_p, c_uint, c_void_p, c_uint, c_uint,
                           POINTER(c_void_p), c_void_p, POINTER(c_void_p)]
        hr = -1
        for driver, flags in ((_DRIVER_HARDWARE, _CREATE_BGRA | _CREATE_VIDEO),
                              (_DRIVER_HARDWARE, _CREATE_BGRA), (_DRIVER_WARP, _CREATE_BGRA)):
            hr = create(None, driver, None, flags, None, 0, _SDK_VERSION,
                        byref(self._device), None, byref(self._context))
            if hr >= 0:
                break
        _check(hr, "D3D11CreateDevice")
        mt = _query(self._context, _IID_MULTITHREAD)
        _method(mt, _MT_SET_PROTECTED, c_int, c_int)(1)
        _release(mt)

    def _create_texture(self, w: int, h: int, usage: int, bind: int, cpu: int) -> c_void_p:
        desc = _TextureDesc(w, h, 1, 1, _FORMAT_BGRA8, 1, 0, usage, bind, cpu, 0)
        out = c_void_p()
        hr = _method(self._device, _DEVICE_CREATE_TEXTURE2D, c_int,
                     POINTER(_TextureDesc), c_void_p, POINTER(c_void_p))(byref(desc), None, byref(out))
        _check(hr, "CreateTexture2D")
        return out

    def _free_textures(self):
        self.surface = None
        for ptr in (self._texture, self._staging):
            _release(ptr)
        self._texture, self._staging = c_void_p(), c_void_p()
        self._size = (0, 0)

    def ensure_size(self, w: int, h: int):
        if self._size == (w, h):
            return
        from winrt.windows.graphics.directx.direct3d11.interop import create_direct3d11_surface_from_dxgi_surface

        self._free_textures()
        self._texture = self._create_texture(w, h, _USAGE_DEFAULT, _BIND_SHADER | _BIND_TARGET, 0)
        self._staging = self._create_texture(w, h, _USAGE_STAGING, 0, _CPU_READ)
        dxgi = _query(self._texture, _IID_DXGI_SURFACE)
        try:
            self.surface = create_direct3d11_surface_from_dxgi_surface(dxgi.value)
        finally:
            _release(dxgi)
        self._size = (w, h)

    def read(self) -> QImage:
        """Копирует текущее содержимое поверхности в новую картинку."""
        w, h = self._size
        _method(self._context, _CONTEXT_COPY_RESOURCE, None, c_void_p, c_void_p)(self._staging, self._texture)
        mapped = _Mapped()
        hr = _method(self._context, _CONTEXT_MAP, c_int, c_void_p, c_uint, c_uint, c_uint, POINTER(_Mapped))(
            self._staging, 0, _MAP_READ, 0, byref(mapped))
        _check(hr, "Map")
        try:
            raw = (ctypes.c_ubyte * (mapped.row_pitch * h)).from_address(mapped.data)
            src = np.frombuffer(raw, np.uint8).reshape(h, mapped.row_pitch)
            img = QImage(w, h, QImage.Format.Format_RGB32)
            dst = np.frombuffer(img.bits(), np.uint8).reshape(h, img.bytesPerLine())
            dst[:, :w * 4] = src[:, :w * 4]
            return img
        finally:
            _method(self._context, _CONTEXT_UNMAP, None, c_void_p, c_uint)(self._staging, 0)

    def close(self):
        self._free_textures()
        _release(self._context)
        _release(self._device)
        self._context, self._device = c_void_p(), c_void_p()
