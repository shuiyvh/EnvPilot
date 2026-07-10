"""Windows 本机敏感配置保护。"""

from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

from service.errors import EnvironmentServiceError


class _DataBlob(ctypes.Structure):
    """Windows DPAPI 的二进制数据结构。"""

    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


class SecretService:
    """使用当前 Windows 用户的 DPAPI 加密 API Key。"""

    _DESCRIPTION = "EnvPilot AI API Key"

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise EnvironmentServiceError("当前系统不支持安全保存 AI API Key")
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        self._crypt32.CryptProtectData.restype = wintypes.BOOL
        self._crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        self._crypt32.CryptUnprotectData.restype = wintypes.BOOL
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.LocalFree.restype = ctypes.c_void_p

    def encrypt(self, value: str) -> str:
        """将密钥加密为适合 JSON 保存的 Base64 文本。"""
        if not value:
            return ""
        data_blob, buffer = self._blob(value.encode("utf-8"))
        result = _DataBlob()
        if not self._crypt32.CryptProtectData(
            ctypes.byref(data_blob),
            self._DESCRIPTION,
            None,
            None,
            None,
            0,
            ctypes.byref(result),
        ):
            raise EnvironmentServiceError("安全保存 AI API Key 失败")
        try:
            encrypted = ctypes.string_at(result.pbData, result.cbData)
            return base64.b64encode(encrypted).decode("ascii")
        finally:
            self._kernel32.LocalFree(result.pbData)

    def decrypt(self, encrypted_value: str) -> str:
        """仅在当前 Windows 用户上下文中解密已保存的密钥。"""
        if not encrypted_value:
            return ""
        try:
            encrypted = base64.b64decode(encrypted_value.encode("ascii"), validate=True)
        except (ValueError, UnicodeEncodeError) as error:
            raise EnvironmentServiceError("已保存的 AI API Key 格式无效") from error
        data_blob, buffer = self._blob(encrypted)
        result = _DataBlob()
        description = wintypes.LPWSTR()
        if not self._crypt32.CryptUnprotectData(
            ctypes.byref(data_blob),
            ctypes.byref(description),
            None,
            None,
            None,
            0,
            ctypes.byref(result),
        ):
            raise EnvironmentServiceError("无法解密已保存的 AI API Key")
        try:
            return ctypes.string_at(result.pbData, result.cbData).decode("utf-8")
        except UnicodeDecodeError as error:
            raise EnvironmentServiceError("已保存的 AI API Key 内容无效") from error
        finally:
            if description:
                self._kernel32.LocalFree(description)
            self._kernel32.LocalFree(result.pbData)

    @staticmethod
    def _blob(value: bytes) -> tuple[_DataBlob, ctypes.Array[ctypes.c_byte]]:
        buffer = (ctypes.c_byte * len(value)).from_buffer_copy(value)
        return (
            _DataBlob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))),
            buffer,
        )
