# -*- coding: utf-8 -*-
"""
赛博像素鱼缸壁纸 (Cyber Pixel Aquarium Wallpaper for Windows)
—— 水面实时倒影 + 色相偏移水体质感升级版
========================================================================
功能特性：
1. 真正嵌入 Windows 桌面壁纸层 (WorkerW)，自适应铺满整个屏幕，位于桌面图标之后，
   不影响正常桌面操作。(非 Windows 或 --window 模式下以窗口预览)
2. 全屏贴边 3D 一点透视厚玻璃鱼缸（无内部网格线），基于色相偏移（Hue Shifting）
   理论重构全场景多段色板：深阴影向靛紫偏移、中间调沉入深海青蓝、受光面提亮至
   薄荷青绿，配合 4x4 有序抖动与贴合 3D 棱线的环境光遮蔽 (AO)。
3. 实时水面逐行扫描线倒影（Scanline Water Reflection）：参考《王国：两位君主》，
   在顶部 1/4 处的透视水面梯形上，实时映射游近水面的鱼儿上下翻转倒影、顶灯镜面
   反射、水晶与发光水草梢端微光、近水面气泡与鱼食镜像点；每行按正弦波做横向像素
   错位并严格裁剪于梯形水面内；气泡破面与撒食还会触发水面透视涟漪环。
4. 厚玻璃切面（翠青浮法玻璃芯 + 靛暗外框）、穿过水线的折射错位高光、前壁砂床剖面、
   弯月面水线（靠近水面的浅层鱼游过时带柔和色光）、空气区冷凝水珠、渐隐丁达尔
   光束与动态焦散网。
5. 修复 BLEND_RGB_ADD 忽略 Alpha 导致的光晕包裹问题，采用黑底预乘柔光与靛青双档
   水体雾化；桌面单击撒食，右侧卷栏支持自绘像素鱼与鱼群管理。
"""

import colorsys
import ctypes
import json
import math
import os
import random
import sys
import time
import traceback
import uuid

# ---------------------------------------------------------------------------
# 必须在 import pygame / 初始化窗口之前设置 DPI 感知，确保高分屏铺满全屏
# ---------------------------------------------------------------------------
if sys.platform == "win32":
    os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "permonitorv2")
    os.environ.setdefault("SDL_VIDEO_WINDOW_POS", "0,0")
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 依赖检查
# ---------------------------------------------------------------------------
def get_app_dir():
    """返回程序数据目录：源码运行时为脚本所在目录，打包为 exe 后为 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


try:
    import pygame
except ImportError:
    msg = (
        "未检测到 pygame 库。\n\n"
        "请在命令行运行以下命令安装后再启动：\n"
        "    pip install pygame\n"
    )
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(0, msg, "赛博像素鱼缸壁纸 - 缺少依赖", 0x10)
    else:
        print(msg)
    sys.exit(1)


# ---------------------------------------------------------------------------
# DirectComposition 呈现器 (D3D11 + DXGI Flip Model SwapChain)
# ---------------------------------------------------------------------------
class DCompPresenter:
    """使用 D3D11 纹理上传 + DirectComposition Flip-Model 交换链呈现 pygame 画面。"""

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                    ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def _guid(cls, s):
        return cls._GUID.from_buffer_copy(uuid.UUID(s).bytes_le)

    class _DXGI_SAMPLE_DESC(ctypes.Structure):
        _fields_ = [("Count", ctypes.c_uint), ("Quality", ctypes.c_uint)]

    class _DXGI_SWAP_CHAIN_DESC1(ctypes.Structure):
        _fields_ = [("Width", ctypes.c_uint), ("Height", ctypes.c_uint), ("Format", ctypes.c_uint),
                    ("Stereo", ctypes.c_int), ("SampleDesc", ctypes.c_int * 2),
                    ("BufferUsage", ctypes.c_uint), ("BufferCount", ctypes.c_uint),
                    ("Scaling", ctypes.c_uint), ("SwapEffect", ctypes.c_uint),
                    ("AlphaMode", ctypes.c_uint), ("Flags", ctypes.c_uint)]

    class _D3D11_TEXTURE2D_DESC(ctypes.Structure):
        _fields_ = [("Width", ctypes.c_uint), ("Height", ctypes.c_uint), ("MipLevels", ctypes.c_uint),
                    ("ArraySize", ctypes.c_uint), ("Format", ctypes.c_uint),
                    ("SampleDesc", ctypes.c_int * 2), ("Usage", ctypes.c_uint),
                    ("BindFlags", ctypes.c_uint), ("CPUAccessFlags", ctypes.c_uint), ("MiscFlags", ctypes.c_uint)]

    class _SRV_DESC(ctypes.Structure):
        _fields_ = [("Format", ctypes.c_uint), ("ViewDimension", ctypes.c_uint), ("U", ctypes.c_uint * 4)]

    class _SAMPLER_DESC(ctypes.Structure):
        _fields_ = [("Filter", ctypes.c_uint), ("AddressU", ctypes.c_uint), ("AddressV", ctypes.c_uint),
                    ("AddressW", ctypes.c_uint), ("MipLODBias", ctypes.c_float), ("MaxAnisotropy", ctypes.c_uint),
                    ("ComparisonFunc", ctypes.c_uint), ("BorderColor", ctypes.c_float * 4),
                    ("MinLOD", ctypes.c_float), ("MaxLOD", ctypes.c_float)]

    class _VIEWPORT(ctypes.Structure):
        _fields_ = [("TopLeftX", ctypes.c_float), ("TopLeftY", ctypes.c_float), ("Width", ctypes.c_float),
                    ("Height", ctypes.c_float), ("MinDepth", ctypes.c_float), ("MaxDepth", ctypes.c_float)]

    _VP = ctypes.c_void_p

    def __init__(self, hwnd, width, height):
        self.hwnd = hwnd
        self.width = int(width)
        self.height = int(height)
        self._vt_cache = {}
        self._init_graphics()

    def _vcall(self, ptr, idx, restype, argtypes, *args):
        vt = ctypes.c_void_p.from_address(ptr).value
        addr = ctypes.c_void_p.from_address(vt + idx * ctypes.sizeof(ctypes.c_void_p)).value
        key = (addr, restype, tuple(argtypes))
        fn = self._vt_cache.get(key)
        if fn is None:
            fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(addr)
            self._vt_cache[key] = fn
        return fn(ctypes.c_void_p(ptr), *args)

    @staticmethod
    def _check(name, hr):
        if hr < 0:
            raise RuntimeError("%s failed: HRESULT=0x%08X" % (name, hr & 0xffffffff))

    def _init_graphics(self):
        VP = self._VP
        self.device = VP()
        self.ctx = VP()

        d3d11 = ctypes.windll.d3d11
        create_dev = d3d11.D3D11CreateDevice
        create_dev.argtypes = [VP, ctypes.c_uint, VP, ctypes.c_uint, VP, ctypes.c_uint,
                               ctypes.c_uint, ctypes.POINTER(VP), ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(VP)]
        create_dev.restype = ctypes.c_long
        fl = ctypes.c_uint()
        levels = (ctypes.c_uint * 3)(0xb100, 0xb000, 0xa100)
        hr = create_dev(None, 1, None, 0x20, levels, 3, 7,
                        ctypes.byref(self.device), ctypes.byref(fl), ctypes.byref(self.ctx))
        self._check("D3D11CreateDevice", hr)

        iid_idxgi = self._guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
        iid_factory2 = self._guid("50c83a1c-e072-4c48-87b0-3630fa36a6d0")
        iid_tex2d = self._guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c")
        iid_dcdev = self._guid("c37ea93a-e7aa-450d-b16f-9746cb0407f3")

        idxgi = VP()
        adapter = VP()
        factory = VP()
        hr = self._vcall(self.device.value, 0, ctypes.c_long, [ctypes.c_void_p, ctypes.POINTER(VP)],
                         ctypes.byref(iid_idxgi), ctypes.byref(idxgi))
        self._check("QI IDXGIDevice", hr)
        hr = self._vcall(idxgi.value, 7, ctypes.c_long, [ctypes.POINTER(VP)], ctypes.byref(adapter))
        self._check("GetAdapter", hr)
        hr = self._vcall(adapter.value, 6, ctypes.c_long, [ctypes.c_void_p, ctypes.POINTER(VP)],
                         ctypes.byref(iid_factory2), ctypes.byref(factory))
        self._check("GetParent IDXGIFactory2", hr)

        desc = self._DXGI_SWAP_CHAIN_DESC1()
        desc.Width = self.width
        desc.Height = self.height
        desc.Format = 87
        desc.Stereo = 0
        desc.SampleDesc[0] = 1
        desc.SampleDesc[1] = 0
        desc.BufferUsage = 0x20
        desc.BufferCount = 2
        desc.Scaling = 0
        desc.SwapEffect = 3
        desc.AlphaMode = 3
        desc.Flags = 0
        self.swap = VP()
        hr = self._vcall(factory.value, 24, ctypes.c_long, [VP, VP, VP, ctypes.POINTER(VP)],
                         self.device, ctypes.byref(desc), None, ctypes.byref(self.swap))
        self._check("CreateSwapChainForComposition", hr)

        dcomp = ctypes.windll.dcomp
        dcomp_create = dcomp.DCompositionCreateDevice
        dcomp_create.argtypes = [VP, ctypes.POINTER(self._GUID), ctypes.POINTER(VP)]
        dcomp_create.restype = ctypes.c_long
        self.dcdev = VP()
        hr = dcomp_create(idxgi, ctypes.byref(iid_dcdev), ctypes.byref(self.dcdev))
        self._check("DCompositionCreateDevice", hr)

        vs_src = b"""
struct VSOut { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };
VSOut main(uint vid : SV_VertexID) {
    VSOut o;
    float2 uv = float2((vid << 1) & 2, vid & 2);
    o.pos = float4(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0, 0.0, 1.0);
    o.uv = uv;
    return o;
}
"""
        ps_src = b"""
Texture2D tex : register(t0);
SamplerState samp : register(s0);
float4 main(float4 pos : SV_POSITION, float2 uv : TEXCOORD0) : SV_TARGET {
    return float4(tex.Sample(samp, uv).rgb, 1.0);
}
"""
        d3dc = ctypes.windll.d3dcompiler_47
        d3d_compile = d3dc.D3DCompile
        d3d_compile.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_void_p,
                                ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint,
                                ctypes.c_uint, ctypes.POINTER(VP), ctypes.POINTER(VP)]
        d3d_compile.restype = ctypes.c_long

        def compile_shader(src, target):
            code = VP()
            err = VP()
            hr = d3d_compile(src, len(src), None, None, None, b"main", target, 0, 0,
                             ctypes.byref(code), ctypes.byref(err))
            if hr < 0 and err.value:
                p = self._vcall(err.value, 3, ctypes.c_void_p, [])
                print("shader error:", ctypes.string_at(p).decode("utf-8", "replace"))
            self._check("D3DCompile " + target.decode(), hr)
            ptr = self._vcall(code.value, 3, ctypes.c_void_p, [])
            size = self._vcall(code.value, 4, ctypes.c_uint, [])
            return ptr, size

        vs_ptr, vs_sz = compile_shader(vs_src, b"vs_4_0")
        ps_ptr, ps_sz = compile_shader(ps_src, b"ps_4_0")
        self.vs = VP()
        self.ps = VP()
        hr = self._vcall(self.device.value, 12, ctypes.c_long, [VP, ctypes.c_size_t, VP, ctypes.POINTER(VP)],
                         ctypes.c_void_p(vs_ptr), vs_sz, None, ctypes.byref(self.vs))
        self._check("CreateVertexShader", hr)
        hr = self._vcall(self.device.value, 15, ctypes.c_long, [VP, ctypes.c_size_t, VP, ctypes.POINTER(VP)],
                         ctypes.c_void_p(ps_ptr), ps_sz, None, ctypes.byref(self.ps))
        self._check("CreatePixelShader", hr)

        td = self._D3D11_TEXTURE2D_DESC()
        td.Width = self.width
        td.Height = self.height
        td.MipLevels = 1
        td.ArraySize = 1
        td.Format = 87
        td.SampleDesc[0] = 1
        td.SampleDesc[1] = 0
        td.Usage = 0
        td.BindFlags = 8
        td.CPUAccessFlags = 0
        td.MiscFlags = 0
        self.tex = VP()
        hr = self._vcall(self.device.value, 5, ctypes.c_long,
                         [ctypes.POINTER(self._D3D11_TEXTURE2D_DESC), VP, ctypes.POINTER(VP)],
                         ctypes.byref(td), None, ctypes.byref(self.tex))
        self._check("CreateTexture2D", hr)
        srv_desc = self._SRV_DESC()
        srv_desc.Format = 87
        srv_desc.ViewDimension = 4
        srv_desc.U[0] = 0
        srv_desc.U[1] = 1
        self.srv = VP()
        hr = self._vcall(self.device.value, 7, ctypes.c_long,
                         [VP, ctypes.POINTER(self._SRV_DESC), ctypes.POINTER(VP)],
                         self.tex, ctypes.byref(srv_desc), ctypes.byref(self.srv))
        self._check("CreateShaderResourceView", hr)
        sd = self._SAMPLER_DESC()
        sd.Filter = 0x15
        sd.AddressU = 3
        sd.AddressV = 3
        sd.AddressW = 3
        sd.MipLODBias = 0.0
        sd.MaxAnisotropy = 1
        sd.ComparisonFunc = 1
        sd.BorderColor = (ctypes.c_float * 4)(0, 0, 0, 0)
        sd.MinLOD = 0.0
        sd.MaxLOD = 3.402823466e38
        self.sampler = VP()
        hr = self._vcall(self.device.value, 23, ctypes.c_long,
                         [ctypes.POINTER(self._SAMPLER_DESC), ctypes.POINTER(VP)],
                         ctypes.byref(sd), ctypes.byref(self.sampler))
        self._check("CreateSamplerState", hr)

        backbuf = VP()
        hr = self._vcall(self.swap.value, 9, ctypes.c_long, [ctypes.c_uint, ctypes.c_void_p, ctypes.POINTER(VP)],
                         0, ctypes.byref(iid_tex2d), ctypes.byref(backbuf))
        self._check("GetBuffer", hr)
        self.rtv = VP()
        hr = self._vcall(self.device.value, 9, ctypes.c_long, [VP, VP, ctypes.POINTER(VP)],
                         backbuf, None, ctypes.byref(self.rtv))
        self._check("CreateRenderTargetView", hr)

        target = VP()
        visual = VP()
        hr = self._vcall(self.dcdev.value, 6, ctypes.c_long, [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(VP)],
                         self.hwnd, 1, ctypes.byref(target))
        self._check("CreateTargetForHwnd", hr)
        self.target = target
        hr = self._vcall(self.dcdev.value, 7, ctypes.c_long, [ctypes.POINTER(VP)], ctypes.byref(visual))
        self._check("CreateVisual", hr)
        self.visual = visual
        hr = self._vcall(self.visual.value, 15, ctypes.c_long, [ctypes.c_void_p], self.swap)
        self._check("visual.SetContent", hr)
        hr = self._vcall(self.target.value, 3, ctypes.c_long, [ctypes.c_void_p], self.visual)
        self._check("target.SetRoot", hr)
        hr = self._vcall(self.dcdev.value, 3, ctypes.c_long, [])
        self._check("dcomp.Commit", hr)

        self._rtv_arr = self._VP(self.rtv.value)
        self._srv_arr = self._VP(self.srv.value)
        self._samp_arr = self._VP(self.sampler.value)
        self._vp = self._VIEWPORT(0.0, 0.0, self.width, self.height, 0.0, 1.0)
        self._present_errors = 0

    def present(self, surface):
        try:
            ptr = surface._pixels_address
            pitch = surface.get_pitch() if hasattr(surface, "get_pitch") else self.width * 4
            self._vcall(self.ctx.value, 48, None,
                        [self._VP, ctypes.c_uint, self._VP, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint],
                        self.tex, 0, None, ptr, pitch, 0)
            self._vcall(self.ctx.value, 33, None, [ctypes.c_uint, ctypes.POINTER(self._VP), self._VP],
                         1, ctypes.byref(self._rtv_arr), None)
            self._vcall(self.ctx.value, 44, None, [ctypes.c_uint, ctypes.POINTER(self._VIEWPORT)],
                         1, ctypes.byref(self._vp))
            self._vcall(self.ctx.value, 11, None, [self._VP, self._VP, ctypes.c_uint], self.vs, None, 0)
            self._vcall(self.ctx.value, 9, None, [self._VP, self._VP, ctypes.c_uint], self.ps, None, 0)
            self._vcall(self.ctx.value, 8, None, [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(self._VP)],
                         0, 1, ctypes.byref(self._srv_arr))
            self._vcall(self.ctx.value, 10, None, [ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(self._VP)],
                         0, 1, ctypes.byref(self._samp_arr))
            self._vcall(self.ctx.value, 24, None, [ctypes.c_uint], 4)
            self._vcall(self.ctx.value, 13, None, [ctypes.c_uint, ctypes.c_uint], 3, 0)
            hr = self._vcall(self.swap.value, 8, ctypes.c_long, [ctypes.c_uint, ctypes.c_uint], 1, 0)
            if hr < 0 and self._present_errors < 3:
                self._present_errors += 1
                print("swapchain Present failed: 0x%08X" % (hr & 0xffffffff))
        except Exception:
            if self._present_errors < 3:
                self._present_errors += 1
                traceback.print_exc()


# ---------------------------------------------------------------------------
# Windows 桌面壁纸层 (WorkerW / Progman) 与全局热键/鼠标辅助
# ---------------------------------------------------------------------------
class Win32DesktopBridge:
    """将 Pygame 窗口嵌入 Windows WorkerW 壁纸层，并支持在壁纸层与编辑层之间安全切换。"""

    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    SWP_FRAMECHANGED = 0x0020
    SWP_SHOWWINDOW = 0x0040

    VK_LBUTTON = 0x01
    VK_F2 = 0x71
    SMTO_NORMAL = 0x0000

    WS_POPUP = 0x80000000
    WS_CHILD = 0x40000000
    WS_EX_NOREDIRECTIONBITMAP = 0x00200000
    GWL_STYLE = -16
    GWL_EXSTYLE = -20

    def __init__(self, force_window=False):
        self.is_windows = (sys.platform == "win32") and (not force_window)
        self.user32 = ctypes.windll.user32 if self.is_windows else None
        self.hwnd = None
        self.workerw = None
        self.defview = None
        self.progman = None
        self.host = None
        self.raised = False
        self.screen_w = 1920
        self.screen_h = 1080
        self.embedded = False
        self._prev_lbutton = False
        self._prev_f2 = False
        self._prev_foreground = None

        if self.is_windows:
            self._setup_win32_types()

    @staticmethod
    def _signed32(v):
        v &= 0xffffffff
        return v - 0x100000000 if v & 0x80000000 else v

    def _setup_win32_types(self):
        from ctypes import wintypes

        u = self.user32
        self.HWND_TOPMOST = wintypes.HWND(-1)
        self.HWND_NOTOPMOST = wintypes.HWND(-2)
        self.HWND_TOP = wintypes.HWND(0)
        self.HWND_BOTTOM = wintypes.HWND(1)

        u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.FindWindowW.restype = wintypes.HWND
        u.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.FindWindowExW.restype = wintypes.HWND
        u.SendMessageTimeoutW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            wintypes.UINT, wintypes.UINT, ctypes.POINTER(wintypes.DWORD),
        ]
        u.SendMessageTimeoutW.restype = wintypes.LPARAM
        u.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
        u.SetParent.restype = wintypes.HWND
        u.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.UINT,
        ]
        u.SetWindowPos.restype = wintypes.BOOL
        u.MoveWindow.argtypes = [
            wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL
        ]
        u.MoveWindow.restype = wintypes.BOOL
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.BringWindowToTop.restype = wintypes.BOOL
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        u.GetCursorPos.restype = wintypes.BOOL
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.WindowFromPoint.restype = wintypes.HWND
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetParent.argtypes = [wintypes.HWND]
        u.GetParent.restype = wintypes.HWND
        u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowLongW.restype = ctypes.c_long
        u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        u.SetWindowLongW.restype = ctypes.c_long
        u.MapWindowPoints.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.POINTER(wintypes.POINT), wintypes.UINT]
        u.MapWindowPoints.restype = ctypes.c_int
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.IsWindow.argtypes = [wintypes.HWND]
        u.IsWindow.restype = wintypes.BOOL

    def get_screen_size(self):
        if sys.platform == "win32":
            u = ctypes.windll.user32
            w = u.GetSystemMetrics(0)
            h = u.GetSystemMetrics(1)
            if w > 0 and h > 0:
                return w, h
        info = pygame.display.Info()
        return info.current_w or 1280, info.current_h or 720

    def _find_desktop_host(self):
        from ctypes import wintypes

        u = self.user32
        progman = u.FindWindowW("Progman", None)
        if not progman:
            return None
        self.progman = progman

        try:
            result = wintypes.DWORD(0)
            u.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, self.SMTO_NORMAL, 1000, ctypes.byref(result))
        except Exception:
            pass

        ex = u.GetWindowLongW(progman, self.GWL_EXSTYLE) & 0xffffffff
        self.raised = bool(ex & self.WS_EX_NOREDIRECTIONBITMAP)

        if self.raised:
            for _ in range(20):
                defview = u.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
                workerw = u.FindWindowExW(progman, None, "WorkerW", None)
                if defview and workerw:
                    self.defview = defview
                    self.workerw = workerw
                    self.host = progman
                    return progman
                time.sleep(0.05)
            self.defview = u.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
            self.workerw = u.FindWindowExW(progman, None, "WorkerW", None)
            if self.defview:
                self.host = progman
                return progman

        found = [None]
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def enum_proc(hwnd, _lparam):
            dv = u.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
            if dv:
                self.defview = dv
                found[0] = u.FindWindowExW(None, hwnd, "WorkerW", None)
                return False
            return True

        cb = WNDENUMPROC(enum_proc)
        u.EnumWindows(cb, 0)
        if found[0]:
            self.workerw = found[0]
            self.host = found[0]
            return found[0]
        return None

    def _screen_to_parent_client(self, x, y):
        from ctypes import wintypes
        pt = wintypes.POINT(x, y)
        self.user32.MapWindowPoints(None, self.host, ctypes.byref(pt), 1)
        return pt.x, pt.y

    def attach(self, hwnd, screen_w, screen_h):
        self.screen_w = screen_w
        self.screen_h = screen_h
        if not self.is_windows or not hwnd:
            return False

        from ctypes import wintypes
        self.hwnd = wintypes.HWND(hwnd)

        try:
            host = self._find_desktop_host()
            if host:
                self.enter_wallpaper_mode()
                return True
        except Exception:
            traceback.print_exc()
        return False

    def _apply_child_style(self):
        style = self.user32.GetWindowLongW(self.hwnd, self.GWL_STYLE) & 0xffffffff
        style = (style & ~self.WS_POPUP) | self.WS_CHILD
        self.user32.SetWindowLongW(self.hwnd, self.GWL_STYLE, self._signed32(style))
        self.user32.SetWindowPos(
            self.hwnd, None, 0, 0, 0, 0,
            self.SWP_NOMOVE | self.SWP_NOSIZE | self.SWP_NOZORDER | self.SWP_NOACTIVATE | self.SWP_FRAMECHANGED,
        )

    def _apply_popup_style(self):
        style = self.user32.GetWindowLongW(self.hwnd, self.GWL_STYLE) & 0xffffffff
        style = (style & ~self.WS_CHILD) | self.WS_POPUP
        self.user32.SetWindowLongW(self.hwnd, self.GWL_STYLE, self._signed32(style))
        self.user32.SetWindowPos(
            self.hwnd, None, 0, 0, 0, 0,
            self.SWP_NOMOVE | self.SWP_NOSIZE | self.SWP_NOZORDER | self.SWP_NOACTIVATE | self.SWP_FRAMECHANGED,
        )

    def enter_wallpaper_mode(self):
        if not (self.is_windows and self.hwnd and self.host):
            return
        try:
            self.user32.SetWindowPos(
                self.hwnd, self.HWND_NOTOPMOST, 0, 0, 0, 0,
                self.SWP_NOMOVE | self.SWP_NOSIZE | self.SWP_NOACTIVATE,
            )
            self._apply_child_style()
            self.user32.SetParent(self.hwnd, self.host)
            x, y = self._screen_to_parent_client(0, 0)
            self.user32.MoveWindow(self.hwnd, x, y, self.screen_w, self.screen_h, True)
            if self.raised and self.defview:
                if self.workerw:
                    self.user32.SetWindowPos(
                        self.hwnd, self.workerw, x, y, self.screen_w, self.screen_h,
                        self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW | self.SWP_FRAMECHANGED,
                    )
                    self.user32.SetWindowPos(
                        self.workerw, self.HWND_BOTTOM, 0, 0, 0, 0,
                        self.SWP_NOMOVE | self.SWP_NOSIZE | self.SWP_NOACTIVATE,
                    )
                else:
                    self.user32.SetWindowPos(
                        self.hwnd, self.defview, x, y, self.screen_w, self.screen_h,
                        self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW | self.SWP_FRAMECHANGED,
                    )
            else:
                self.user32.SetWindowPos(
                    self.hwnd, self.HWND_TOP, x, y, self.screen_w, self.screen_h,
                    self.SWP_NOACTIVATE | self.SWP_SHOWWINDOW | self.SWP_FRAMECHANGED,
                )
            self.embedded = True
            prev = self._prev_foreground
            self._prev_foreground = None
            if prev and self.user32.IsWindow(prev) and prev != self.hwnd:
                try:
                    self.user32.SetForegroundWindow(prev)
                except Exception:
                    pass
        except Exception:
            traceback.print_exc()

    def enter_interactive_mode(self):
        if not (self.is_windows and self.hwnd):
            return
        try:
            if self.embedded:
                self._prev_foreground = self.user32.GetForegroundWindow()
                self._apply_popup_style()
                self.user32.SetParent(self.hwnd, None)
                self.embedded = False
            self.user32.SetWindowPos(
                self.hwnd, self.HWND_TOPMOST, 0, 0, self.screen_w, self.screen_h,
                self.SWP_SHOWWINDOW | self.SWP_FRAMECHANGED,
            )
            self.user32.MoveWindow(self.hwnd, 0, 0, self.screen_w, self.screen_h, True)
            self.user32.BringWindowToTop(self.hwnd)
            self.user32.SetForegroundWindow(self.hwnd)
        except Exception:
            traceback.print_exc()

    def poll_f2_toggle(self):
        if not self.is_windows:
            return False
        pressed = bool(self.user32.GetAsyncKeyState(self.VK_F2) & 0x8000)
        triggered = pressed and (not self._prev_f2)
        self._prev_f2 = pressed
        return triggered

    def poll_desktop_left_click(self):
        if not self.is_windows:
            return None

        from ctypes import wintypes

        pressed = bool(self.user32.GetAsyncKeyState(self.VK_LBUTTON) & 0x8000)
        clicked_pos = None
        if pressed and not self._prev_lbutton:
            pt = wintypes.POINT()
            self.user32.GetCursorPos(ctypes.byref(pt))
            if 0 <= pt.x < self.screen_w and 0 <= pt.y < self.screen_h:
                hit = self.user32.WindowFromPoint(pt)
                if self._is_desktop_window(hit):
                    clicked_pos = (pt.x, pt.y)
        self._prev_lbutton = pressed
        return clicked_pos

    def _is_desktop_window(self, hwnd):
        if not hwnd:
            return False
        if self.hwnd and hwnd == self.hwnd.value:
            return True
        buf = ctypes.create_unicode_buffer(128)
        self.user32.GetClassNameW(hwnd, buf, 128)
        cls = buf.value
        if cls in ("SysListView32", "SHELLDLL_DefView", "WorkerW", "Progman"):
            return True
        parent = self.user32.GetParent(hwnd)
        if parent:
            self.user32.GetClassNameW(parent, buf, 128)
            if buf.value in ("SHELLDLL_DefView", "WorkerW", "Progman"):
                return True
        return False


# ---------------------------------------------------------------------------
# 像素艺术工具函数（4x4 有序抖动、色相偏移多段色带、贴合梯形 AO、安全预乘光晕）
# ---------------------------------------------------------------------------
BAYER_4X4 = (
    (0.0 / 16.0, 8.0 / 16.0, 2.0 / 16.0, 10.0 / 16.0),
    (12.0 / 16.0, 4.0 / 16.0, 14.0 / 16.0, 6.0 / 16.0),
    (3.0 / 16.0, 11.0 / 16.0, 1.0 / 16.0, 9.0 / 16.0),
    (15.0 / 16.0, 7.0 / 16.0, 13.0 / 16.0, 5.0 / 16.0),
)

# 全局色相偏移锚点色（阴影 -> 深靛紫，深水中间调 -> 深海青蓝，水面高光 -> 亮薄荷青绿）
DEEP_INDIGO_SHADOW = (8, 16, 44)
MID_MARINE_TEAL = (14, 58, 96)
AQUA_MINT_HIGHLIGHT = (82, 224, 218)


def lerp_rgb(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return (
        max(0, min(255, int(c1[0] + (c2[0] - c1[0]) * t))),
        max(0, min(255, int(c1[1] + (c2[1] - c1[1]) * t))),
        max(0, min(255, int(c1[2] + (c2[2] - c1[2]) * t))),
    )


def sample_ramp(stops, t):
    """在多段色相偏移色带 stops 中平滑采样（避免两点直连导致中间发灰发闷）。"""
    n = len(stops)
    if n == 1:
        return stops[0]
    t = max(0.0, min(1.0, t))
    pos = t * (n - 1)
    idx = min(n - 2, int(pos))
    frac = pos - idx
    return lerp_rgb(stops[idx], stops[idx + 1], frac)


def dither_fill_poly_ramp(surf, pts, stops, steps=10, corner_ao=0.0, ao_color=DEEP_INDIGO_SHADOW):
    """
    使用 4x4 有序抖动将多边形填充为多段色相偏移渐变。
    当 corner_ao > 0 时，沿当前扫描线实际左右边界叠加深靛紫环境光遮蔽 (AO)，
    让梯形砂床和后壁转角自然沉入暗部，强化 3D 缸体体积感。
    """
    w_s, h_s = surf.get_size()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x_min = max(0, int(min(xs)))
    x_max = min(w_s - 1, int(max(xs)))
    y_min = max(0, int(min(ys)))
    y_max = min(h_s - 1, int(max(ys)))
    if x_max < x_min or y_max < y_min:
        return
    span_y = max(1.0, y_max - y_min)

    mask = pygame.Surface((w_s, h_s), pygame.SRCALPHA)
    pygame.draw.polygon(mask, (255, 255, 255, 255), pts)

    # 计算每一行多边形真实左右边界（用于贴合斜边梯形的角落 AO）
    row_spans = None
    if corner_ao > 0.0:
        row_spans = {}
        n_pts = len(pts)
        for y in range(y_min, y_max + 1):
            hits = []
            yf = y + 0.5
            for i in range(n_pts):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n_pts]
                if (y1 <= yf < y2) or (y2 <= yf < y1):
                    hits.append(x1 + (yf - y1) * (x2 - x1) / (y2 - y1))
            if len(hits) >= 2:
                row_spans[y] = (min(hits), max(hits))
            else:
                row_spans[y] = (float(x_min), float(x_max))

    tmp = pygame.Surface((w_s, h_s), pygame.SRCALPHA)
    denom = max(1, steps - 1)
    for y in range(y_min, y_max + 1):
        t = (y - y_min) / span_y
        scaled = t * denom
        idx = min(denom - 1, int(scaled)) if denom > 0 else 0
        frac = scaled - idx
        c0 = sample_ramp(stops, idx / denom)
        c1 = sample_ramp(stops, min(denom, idx + 1) / denom)
        b_row = BAYER_4X4[y & 3]

        if corner_ao <= 0.0:
            if frac <= 0.04:
                pygame.draw.line(tmp, (*c0, 255), (x_min, y), (x_max, y))
            elif frac >= 0.96:
                pygame.draw.line(tmp, (*c1, 255), (x_min, y), (x_max, y))
            else:
                c0_a = (*c0, 255)
                c1_a = (*c1, 255)
                for x in range(x_min, x_max + 1):
                    tmp.set_at((x, y), c1_a if frac > b_row[x & 3] else c0_a)
        else:
            rl, rr = row_spans[y]
            rspan = max(1.0, rr - rl)
            # 靠近多边形左右斜边时压暗向深靛紫
            for x in range(x_min, x_max + 1):
                base = c1 if frac > b_row[x & 3] else c0
                ux = max(0.0, min(1.0, (x - rl) / rspan))
                edge_dist = min(ux, 1.0 - ux)
                edge_w = max(0.0, 1.0 - edge_dist / 0.24)
                ao_t = corner_ao * (edge_w * edge_w)
                col = lerp_rgb(base, ao_color, ao_t) if ao_t > 0.02 else base
                tmp.set_at((x, y), (*col, 255))

    tmp.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surf.blit(tmp, (0, 0))


def dither_fill_poly(surf, pts, c_top, c_bot, steps=8):
    dither_fill_poly_ramp(surf, pts, [c_top, c_bot], steps=steps)


def make_soft_glow_surface(w, h, color, strength=0.12):
    """
    创建用于 BLEND_RGB_ADD 的安全柔光贴图（纯黑底 RGB + 预乘亮度）。
    Pygame 的 BLEND_RGB_ADD 会忽略源表面的 alpha 通道，因此必须用纯黑 RGB 底
    并按比例压低 RGB 数值，避免出现纯色不透明椭圆包裹物体。
    """
    gw = max(2, int(w))
    gh = max(2, int(h))
    surf = pygame.Surface((gw, gh))
    surf.fill((0, 0, 0))
    c_outer = (
        max(0, min(255, int(color[0] * strength * 0.42))),
        max(0, min(255, int(color[1] * strength * 0.42))),
        max(0, min(255, int(color[2] * strength * 0.42))),
    )
    c_inner = (
        max(0, min(255, int(color[0] * strength))),
        max(0, min(255, int(color[1] * strength))),
        max(0, min(255, int(color[2] * strength))),
    )
    pygame.draw.ellipse(surf, c_outer, (0, 0, gw, gh))
    ix = max(1, gw // 5)
    iy = max(1, gh // 5)
    if gw > ix * 2 and gh > iy * 2:
        pygame.draw.ellipse(surf, c_inner, (ix, iy, gw - ix * 2, gh - iy * 2))
    return surf


def make_fog_sprite(base_sprite, fog_color=(14, 58, 96), fog_mix=0.42, alpha_scale=0.86):
    """按像素将鱼体不透明像素向色相偏移水色融合，严格保留透明像素 alpha=0。"""
    w, h = base_sprite.get_size()
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    inv = 1.0 - fog_mix
    for y in range(h):
        for x in range(w):
            r, g, b, a = base_sprite.get_at((x, y))
            if a == 0:
                continue
            nr = int(r * inv + fog_color[0] * fog_mix)
            ng = int(g * inv + fog_color[1] * fog_mix)
            nb = int(b * inv + fog_color[2] * fog_mix)
            na = max(0, min(255, int(a * alpha_scale)))
            out.set_at((x, y), (nr, ng, nb, na))
    return out


def tint_surface_keep_alpha(surf, rgb, alpha=160):
    """为带透明通道的倒影精灵染上水膜色并调整整体透明度，严格保留 alpha==0 像素。"""
    out = surf.copy()
    mult = pygame.Surface(out.get_size(), pygame.SRCALPHA)
    mult.fill((
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
        max(0, min(255, int(alpha))),
    ))
    out.blit(mult, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


def get_ui_font(size):
    """优先使用微软雅黑/黑体渲染中文 UI，回退默认字体。"""
    if sys.platform == "win32":
        font_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for fname in ("msyh.ttc", "simhei.ttf", "simsun.ttc"):
            fpath = os.path.join(font_dir, fname)
            if os.path.exists(fpath):
                try:
                    return pygame.font.Font(fpath, size)
                except Exception:
                    pass
    candidates = ["Microsoft YaHei", "SimHei", "PingFang SC", "Noto Sans CJK SC", "Arial"]
    for name in candidates:
        try:
            path = pygame.font.match_font(name)
        except Exception:
            path = None
        if path:
            return pygame.font.Font(path, size)
    return pygame.font.Font(None, size)


# ---------------------------------------------------------------------------
# 3D 长方体鱼缸透视投影器 (四边贴合屏幕 + 3/4 水体高度 + 全分辨率适配)
# ---------------------------------------------------------------------------
class Tank3DBox:
    """一点透视长方体鱼缸：前壁四边贴合屏幕，水线位于自上而下 1/4 处（下方 3/4 为水体）。"""

    WATER_LINE_NY = 0.25

    def __init__(self, base_w, base_h):
        self.base_w = float(base_w)
        self.base_h = float(base_h)
        self.front = pygame.Rect(0, 0, base_w, base_h)
        bw = int(round(base_w * 0.62))
        bh = int(round(base_h * 0.56))
        bx = (base_w - bw) // 2
        by = int(round(base_h * 0.20))
        self.back = pygame.Rect(bx, by, bw, bh)

    def depth_rect(self, nz):
        nz = max(0.0, min(1.0, nz))
        t = nz * (0.82 + 0.18 * nz)
        f, b = self.front, self.back
        x = f.x + (b.x - f.x) * t
        y = f.y + (b.y - f.y) * t
        w = f.w + (b.w - f.w) * t
        h = f.h + (b.h - f.h) * t
        return x, y, w, h

    def project(self, nx, ny, nz):
        rx, ry, rw, rh = self.depth_rect(nz)
        sx = rx + nx * rw
        sy = ry + ny * rh
        scale = rw / max(1.0, self.front.w)
        return sx, sy, scale

    def screen_to_tank(self, sx, sy, default_z=0.35):
        if sy > self.back.bottom:
            span = max(1.0, self.front.bottom - self.back.bottom)
            t = max(0.0, min(1.0, (self.front.bottom - sy) / span))
            nz = max(0.08, min(0.92, t))
        elif sy < self.back.top:
            span = max(1.0, self.back.top - self.front.top)
            t = max(0.0, min(1.0, (sy - self.front.top) / span))
            nz = max(0.08, min(0.92, t))
        else:
            nz = default_z

        rx, ry, rw, rh = self.depth_rect(nz)
        nx = max(0.05, min(0.95, (sx - rx) / max(1.0, rw)))
        ny = max(self.WATER_LINE_NY + 0.04, min(0.93, (sy - ry) / max(1.0, rh)))
        return nx, ny, nz


# ---------------------------------------------------------------------------
# 像素鱼种图鉴与调色板
# ---------------------------------------------------------------------------
PALETTE_MAP = {
    ".": None,
    "C": (0, 245, 255),      # 赛博青
    "B": (24, 108, 224),     # 深电蓝
    "R": (255, 58, 98),      # 霓虹红
    "W": (240, 252, 255),    # 亮白
    "K": (18, 22, 46),       # 深靛眼/描边
    "O": (255, 128, 32),     # 锦鲤橙
    "G": (255, 220, 72),     # 金黄
    "P": (198, 72, 255),     # 全息紫
    "V": (98, 32, 168),      # 深靛紫
    "M": (255, 54, 174),     # 霓虹品红
    "D": (118, 16, 98),      # 暗紫品红
    "L": (118, 255, 128),    # 荧光黄绿
    "Y": (246, 255, 102),    # 柠檬黄
    "T": (42, 176, 138),     # 翠青绿
}

FISH_SPECIES = {
    "neon_tetra": {
        "name": "赛博霓虹灯鱼",
        "speed_min": 0.14,
        "speed_max": 0.26,
        "turn_rate": 4.2,
        "schooling": True,
        "glow": (0, 238, 248),
        "y_pref": (0.33, 0.70),
        "sprite": [
            "....BBBB....",
            "..BBCCCCBB..",
            ".BCCCCCCCCB.",
            "BBCCWKCCCCBB",
            ".RRRRRRRRB..",
            "...RRRR.....",
        ],
    },
    "cyber_koi": {
        "name": "像素赛博锦鲤",
        "speed_min": 0.09,
        "speed_max": 0.17,
        "turn_rate": 2.4,
        "schooling": False,
        "glow": (255, 168, 62),
        "y_pref": (0.36, 0.76),
        "sprite": [
            "......OOOO........",
            "....OOWWWWOO......",
            "..OOWWWKKWWWOO....",
            ".OOWWWWWWWWWWWOO..",
            "OOWWOOOWWKWWOWWOO.",
            "GGOOOWWWWWWWOWWGGG",
            ".OOWWWWWWWOOOOOO..",
            "...OOOWWOOOO......",
            ".....OOOO.........",
        ],
    },
    "holo_angelfish": {
        "name": "全息神仙鱼",
        "speed_min": 0.08,
        "speed_max": 0.15,
        "turn_rate": 2.8,
        "schooling": False,
        "glow": (198, 76, 255),
        "y_pref": (0.33, 0.72),
        "sprite": [
            ".....P......",
            "....PPP.....",
            "...PPGPP....",
            "..PPVGPP....",
            ".PPVVGPPPP..",
            "PPPVVGPWKPP.",
            ".PPVVGPPPP..",
            "..PPVGPP....",
            "...PPGPP....",
            "....PPP.....",
            ".....P......",
        ],
    },
    "neon_betta": {
        "name": "霓虹冠尾斗鱼",
        "speed_min": 0.08,
        "speed_max": 0.16,
        "turn_rate": 3.0,
        "schooling": False,
        "glow": (255, 58, 174),
        "y_pref": (0.33, 0.68),
        "sprite": [
            "M...MM........",
            ".MM.MMM..MMMM.",
            "MMM.MMMMMMMMMM",
            ".DMMMMMWKMMMMM",
            "DDDMMMMMMCCCCM",
            ".MM.MMMMMMCCC.",
            "M...MM..MMMM..",
        ],
    },
    "glow_puffer": {
        "name": "荧光纳米河豚",
        "speed_min": 0.07,
        "speed_max": 0.14,
        "turn_rate": 3.4,
        "schooling": False,
        "glow": (110, 255, 138),
        "y_pref": (0.50, 0.86),
        "sprite": [
            "...LLLLL...",
            "..LLLYLLL..",
            ".LLTLLLWKL.",
            "LLLLTLLLLLL",
            ".LLYYYYYLL.",
            "..LLLLLLL..",
        ],
    },
}

SAMPLE_CUSTOM_FISH = [
    "....................",
    ".......CCCCCC.......",
    ".....CCWWWWWWCC.....",
    "...CCWWWWWWWWWWCC...",
    ".CCWWWWWWWWWWKWKWCC.",
    "CCWWWWWWCCCCWWWWWWWC",
    ".CCWWWWWWWWWWCCCC...",
    "...CCWWWWWWWWCC.....",
    ".....CCMMMMCC.......",
    ".......CCCC.........",
    "....................",
    "....................",
    "....................",
    "....................",
]

DRAW_PALETTE = [
    ("赛博青", (0, 245, 255)),
    ("霓虹粉", (255, 50, 170)),
    ("柠檬黄", (255, 230, 70)),
    ("锦鲤橙", (255, 125, 30)),
    ("电光蓝", (40, 130, 255)),
    ("荧光绿", (90, 255, 125)),
    ("全息紫", (190, 75, 255)),
    ("珊瑚红", (255, 65, 85)),
    ("纯白", (245, 252, 255)),
    ("钛银灰", (150, 175, 200)),
    ("金黄", (255, 195, 45)),
    ("深海黑", (18, 22, 46)),
]


def build_sprite_from_ascii(lines):
    h = len(lines)
    w = max(len(r) for r in lines)
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    for y, row in enumerate(lines):
        for x, ch in enumerate(row):
            col = PALETTE_MAP.get(ch)
            if col:
                surf.set_at((x, y), (*col, 255))
    return surf


def build_sprite_from_grid(grid, scale=1):
    rows = len(grid)
    cols = len(grid[0])
    min_x, min_y = cols, rows
    max_x, max_y = -1, -1
    for y in range(rows):
        for x in range(cols):
            if grid[y][x] is not None:
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if max_x < min_x or max_y < min_y:
        return None
    w = max_x - min_x + 1
    h = max_y - min_y + 1
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    for y in range(h):
        for x in range(w):
            c = grid[min_y + y][min_x + x]
            if c is not None:
                surf.set_at((x, y), (c[0], c[1], c[2], 255))
    if scale > 1:
        surf = pygame.transform.scale(surf, (w * scale, h * scale))
    return surf


# ---------------------------------------------------------------------------
# 3D 物理与造景实体：水晶簇、水草、鱼食、气泡、浮游微尘、粒子、鱼类
# ---------------------------------------------------------------------------
class CrystalCluster:
    """多棱面发光数据水晶簇（色相偏移暗面 -> 深靛紫，亮面 -> 冰青/暖粉白）。"""

    def __init__(self, nx, nz, c_light, c_mid, c_dark, height=18, phase=0.0):
        self.nx = nx
        self.nz = nz
        self.c_light = c_light
        self.c_mid = c_mid
        self.c_dark = c_dark
        self.height = height
        self.phase = phase

    def draw(self, surf, box, t):
        cx, cy, sc = box.project(self.nx, 1.0, self.nz)
        cx, cy = int(cx), int(cy)
        fog = self.nz * 0.44
        water_col = lerp_rgb(MID_MARINE_TEAL, DEEP_INDIGO_SHADOW, self.nz * 0.55)
        cl = lerp_rgb(self.c_light, water_col, fog * 0.85)
        cm = lerp_rgb(self.c_mid, water_col, fog)
        cd = lerp_rgb(self.c_dark, DEEP_INDIGO_SHADOW, fog * 0.72)

        mh = max(8, int(self.height * sc))
        mw = max(3, int(4.5 * sc))
        sh = max(5, int(mh * 0.58))
        sw = max(2, int(mw * 0.72))

        pulse = 0.72 + 0.28 * math.sin(t * 2.4 + self.phase)
        glow_w = mw * 5 + 8
        glow_h = mh + 8
        glow_surf = make_soft_glow_surface(glow_w, glow_h, self.c_light, strength=0.15 * pulse * (1.0 - fog * 0.48))
        surf.blit(glow_surf, (cx - glow_w // 2, cy - glow_h + 4), special_flags=pygame.BLEND_RGB_ADD)

        # 深靛紫接触暗影
        pygame.draw.line(surf, (9, 14, 38), (cx - mw - sw, cy), (cx + mw + sw + 1, cy), 1)

        lx = cx - mw - 1
        pygame.draw.polygon(surf, cd, [(lx - 1, cy - sh), (lx + sw, cy), (lx - 1, cy)])
        pygame.draw.polygon(surf, cl, [(lx - sw - 1, cy), (lx - 1, cy - sh), (lx - 1, cy)])

        rx = cx + mw + 1
        sh2 = max(4, int(mh * 0.46))
        pygame.draw.polygon(surf, cd, [(rx + 1, cy - sh2), (rx + sw, cy), (rx, cy)])
        pygame.draw.polygon(surf, cm, [(rx - sw // 2, cy), (rx + 1, cy - sh2), (rx + 1, cy)])

        tip_y = cy - mh
        pygame.draw.polygon(surf, cd, [(cx, tip_y), (cx + mw, cy - mh // 4), (cx + mw - 1, cy), (cx, cy)])
        pygame.draw.polygon(surf, cm, [(cx, tip_y), (cx + 1, cy), (cx - 1, cy)])
        pygame.draw.polygon(surf, cl, [(cx - mw, cy - mh // 3), (cx, tip_y), (cx, cy), (cx - mw + 1, cy)])
        pygame.draw.line(surf, lerp_rgb(cl, (238, 255, 248), 0.55), (cx - mw + 1, cy - mh // 3), (cx, tip_y), 1)
        w_lim, h_lim = surf.get_width() - 1, surf.get_height() - 1
        if 0 <= cx <= w_lim and 0 <= tip_y <= h_lim:
            surf.set_at((cx, tip_y), (236, 255, 250))


class MarineMote:
    """漂浮在 3D 水体中的微尘 / 浮游光点，强化水体厚度与立体感。"""

    def __init__(self):
        self.nx = random.uniform(0.04, 0.96)
        self.ny = random.uniform(Tank3DBox.WATER_LINE_NY + 0.04, 0.95)
        self.nz = random.uniform(0.08, 0.94)
        self.vx = random.uniform(-0.010, 0.010)
        self.vy = random.uniform(-0.006, 0.008)
        self.phase = random.uniform(0, math.tau)
        self.base_col = random.choice([(106, 238, 232), (196, 255, 248), (118, 255, 198)])

    def update(self, dt, t):
        self.nx += (self.vx + math.sin(t * 0.7 + self.phase) * 0.004) * dt
        self.ny += (self.vy + math.cos(t * 0.5 + self.phase) * 0.003) * dt
        if self.nx < 0.03:
            self.nx = 0.97
        elif self.nx > 0.97:
            self.nx = 0.03
        if self.ny < Tank3DBox.WATER_LINE_NY + 0.03:
            self.ny = 0.95
        elif self.ny > 0.96:
            self.ny = Tank3DBox.WATER_LINE_NY + 0.04

    def draw(self, surf, box, t):
        sx, sy, _ = box.project(self.nx, self.ny, self.nz)
        ix, iy = int(sx), int(sy)
        if 0 <= ix < surf.get_width() and 0 <= iy < surf.get_height():
            twinkle = 0.28 + 0.72 * (0.5 + 0.5 * math.sin(t * 2.2 + self.phase))
            depth_dim = 1.0 - self.nz * 0.58
            k = twinkle * depth_dim * 0.48
            bg = surf.get_at((ix, iy))
            r = min(255, int(bg[0] + self.base_col[0] * k))
            g = min(255, int(bg[1] + self.base_col[1] * k))
            b = min(255, int(bg[2] + self.base_col[2] * k))
            surf.set_at((ix, iy), (r, g, b))


class SeaweedStrand:
    """升级版物理水草：色相偏移叶色（暗处向靛青/紫蓝偏移，叶尖向黄绿/冰青提亮）。"""

    def __init__(self, nx, nz, segments, seg_len, color_base, color_tip, glow_tip=False):
        self.nx = nx
        self.nz = nz
        self.segments = segments
        self.seg_len = seg_len
        self.color_base = color_base
        self.color_tip = color_tip
        self.glow_tip = glow_tip
        self.angles = [0.0] * segments
        self.ang_vels = [0.0] * segments
        self.phase = random.uniform(0, math.tau)
        self.points = [(0.0, 0.0)] * (segments + 1)

    def update(self, dt, t, fishes, box):
        bx, by, sc = box.project(self.nx, 1.0, self.nz)
        _, wl_y, _ = box.project(self.nx, box.WATER_LINE_NY + 0.03, self.nz)
        cur_x, cur_y = float(bx), float(by)
        self.points[0] = (cur_x, cur_y)
        step_len = self.seg_len * (0.72 + 0.42 * sc)

        for i in range(self.segments):
            wave = math.sin(t * 1.45 + self.phase + i * 0.48) * 0.34
            rest = wave * (0.30 + i * 0.09)
            stiffness = 14.0 - i * 0.6
            force = -stiffness * (self.angles[i] - rest)
            self.ang_vels[i] += force * dt
            self.ang_vels[i] *= max(0.0, 1.0 - 4.2 * dt)
            self.angles[i] += self.ang_vels[i] * dt
            self.angles[i] = max(-0.92, min(0.92, self.angles[i]))

            ang = -math.pi / 2 + self.angles[i]
            cur_x += math.cos(ang) * step_len
            cur_y = max(wl_y, cur_y + math.sin(ang) * step_len)
            self.points[i + 1] = (cur_x, cur_y)

            for f in fishes:
                if abs(f.nz - self.nz) < 0.16:
                    dx = f.screen_x - cur_x
                    dy = f.screen_y - cur_y
                    if abs(dx) < 16 and abs(dy) < 14:
                        dist_sq = dx * dx + dy * dy + 4.0
                        push = (f.vx * 18.0) / (dist_sq * 0.08)
                        self.ang_vels[i] += max(-2.5, min(2.5, push)) * dt * 12.0

    def draw(self, surf):
        n = self.segments
        w_lim, h_lim = surf.get_width() - 1, surf.get_height() - 1
        fog = self.nz * 0.46
        water_col = lerp_rgb(MID_MARINE_TEAL, DEEP_INDIGO_SHADOW, self.nz * 0.55)

        rx, ry = int(self.points[0][0]), int(self.points[0][1])
        if 3 <= rx < w_lim - 3 and 1 <= ry < h_lim - 1:
            pygame.draw.line(surf, (9, 15, 38), (rx - 3, ry), (rx + 3, ry), 1)

        for i in range(n):
            p1 = self.points[i]
            p2 = self.points[i + 1]
            ratio = i / max(1, n - 1)
            raw_col = lerp_rgb(self.color_base, self.color_tip, ratio)
            col = lerp_rgb(raw_col, water_col, fog)
            lit = lerp_rgb(col, (226, 255, 224), 0.28 * (1.0 - fog))
            dark = lerp_rgb(col, DEEP_INDIGO_SHADOW, 0.42)

            thickness = 2 if (i < n // 2 + 1 and self.nz < 0.70) else 1
            pygame.draw.line(surf, col, (int(p1[0]), int(p1[1])), (int(p2[0]), int(p2[1])), thickness)

            if i >= 1 and i < n:
                side = 1 if (i % 2 == 0) else -1
                blade_len = 2 if self.nz > 0.65 else (4 if i < n - 2 else 3)
                lx = int(p2[0])
                ly = int(p2[1])
                for step in range(1, blade_len + 1):
                    px = lx + side * step
                    py = ly - (1 if step >= 2 else 0)
                    if 0 <= px <= w_lim and 0 <= py <= h_lim:
                        px_col = lit if step == blade_len else (col if step == 1 else dark)
                        surf.set_at((px, py), px_col)
                        if step == 1 and blade_len >= 3 and py + 1 <= h_lim:
                            surf.set_at((px, py + 1), dark)

        if self.glow_tip:
            tx, ty = int(self.points[-1][0]), int(self.points[-1][1])
            if 2 <= tx < w_lim - 2 and 2 <= ty < h_lim - 2:
                glow = make_soft_glow_surface(7, 7, self.color_tip, strength=0.20 * (1.0 - fog * 0.6))
                surf.blit(glow, (tx - 3, ty - 3), special_flags=pygame.BLEND_RGB_ADD)
                surf.set_at((tx, ty), (226, 255, 240))


class FoodPellet:
    """3D 鱼食：在水体 (ny >= WATER_LINE_NY) 内下落至对应深度的砂床上。"""

    def __init__(self, nx, ny, nz):
        self.nx = float(nx)
        self.ny = float(max(Tank3DBox.WATER_LINE_NY + 0.03, ny))
        self.nz = float(nz)
        self.vx = random.uniform(-0.04, 0.04)
        self.vy = random.uniform(-0.01, 0.03)
        self.settled = False
        self.age = 0.0
        self.eaten = False
        self.color = random.choice([(255, 215, 70), (255, 175, 50), (255, 240, 130)])

    def update(self, dt, t):
        self.age += dt
        if not self.settled:
            self.vy += 0.14 * dt
            self.vx += math.sin(t * 3.0 + self.nx * 12.0) * 0.025 * dt
            self.vx *= max(0.0, 1.0 - 2.2 * dt)
            self.vy *= max(0.0, 1.0 - 1.4 * dt)
            self.vy = min(self.vy, 0.13)

            self.nx = max(0.04, min(0.96, self.nx + self.vx * dt))
            self.ny += self.vy * dt

            if self.ny >= 0.982:
                self.ny = 0.982
                self.vx = 0.0
                self.vy = 0.0
                self.settled = True
        return self.age < 32.0 and (not self.eaten)

    def draw(self, surf, box):
        sx, sy, sc = box.project(self.nx, self.ny, self.nz)
        ix, iy = int(sx), int(sy)
        if 0 <= ix < surf.get_width() - 1 and 0 <= iy < surf.get_height() - 1:
            surf.set_at((ix, iy), self.color)
            if sc > 0.72:
                surf.set_at((ix + 1, iy), (255, 255, 210))


class Bubble:
    """3D 气泡：从底面或鱼嘴升起，破面时触发水面透视涟漪环。"""

    def __init__(self, nx, nz, ny=0.98, size=None):
        self.nx = float(nx)
        self.ny = float(ny)
        self.nz = float(nz)
        self.vy = random.uniform(-0.18, -0.10)
        self.phase = random.uniform(0, math.tau)
        self.size = size if size is not None else (2 if (nz < 0.55 and random.random() < 0.45) else 1)

    def update(self, dt, t):
        self.ny += self.vy * dt
        self.nx += math.sin(t * 4.5 + self.phase) * 0.020 * dt
        return self.ny > Tank3DBox.WATER_LINE_NY + 0.015

    def draw(self, surf, box):
        sx, sy, _sc = box.project(self.nx, self.ny, self.nz)
        ix, iy = int(sx), int(sy)
        w, h = surf.get_width(), surf.get_height()
        if 1 <= ix < w - 2 and 1 <= iy < h - 2:
            if self.size == 1:
                surf.set_at((ix, iy), (168, 248, 244))
            else:
                surf.set_at((ix, iy), (110, 224, 238))
                surf.set_at((ix + 1, iy), (234, 255, 250))
                surf.set_at((ix, iy + 1), (54, 152, 198))
                surf.set_at((ix + 1, iy + 1), (132, 228, 242))


class Sparkle:
    def __init__(self, x, y, color, speed=25.0):
        ang = random.uniform(0, math.tau)
        spd = random.uniform(speed * 0.4, speed)
        self.x = float(x)
        self.y = float(y)
        self.vx = math.cos(ang) * spd
        self.vy = math.sin(ang) * spd - 6.0
        self.life = random.uniform(0.35, 0.75)
        self.color = color

    def update(self, dt):
        self.life -= dt
        self.vx *= max(0.0, 1.0 - 3.0 * dt)
        self.vy *= max(0.0, 1.0 - 3.0 * dt)
        self.x += self.vx * dt
        self.y += self.vy * dt
        return self.life > 0

    def draw(self, surf):
        ix, iy = int(self.x), int(self.y)
        if 0 <= ix < surf.get_width() and 0 <= iy < surf.get_height():
            surf.set_at((ix, iy), self.color)


class Fish:
    """真 3D 鱼儿：色相偏移雾化 + 预缓存上下翻转水面镜像贴图。"""

    def __init__(self, species_key, nx, ny, nz, custom_sprite=None, custom_params=None):
        self.species_key = species_key
        cfg = custom_params or FISH_SPECIES[species_key]
        self.speed_min = cfg["speed_min"]
        self.speed_max = cfg["speed_max"]
        self.turn_rate = cfg["turn_rate"]
        self.schooling = cfg.get("schooling", False)
        self.y_pref = cfg.get("y_pref", (0.35, 0.76))
        self.glow_color = cfg.get("glow")

        base_sprite = custom_sprite if custom_sprite is not None else build_sprite_from_ascii(cfg["sprite"])
        self.base_r = base_sprite
        self.base_l = pygame.transform.flip(base_sprite, True, False)

        # 色相偏移两档水体雾化贴图：中景海青蓝 / 远景深靛紫（严格保留 alpha=0 透明通道）
        self.fog1_r = make_fog_sprite(base_sprite, fog_color=(16, 62, 100), fog_mix=0.38, alpha_scale=0.90)
        self.fog1_l = pygame.transform.flip(self.fog1_r, True, False)
        self.fog2_r = make_fog_sprite(base_sprite, fog_color=(12, 26, 64), fog_mix=0.62, alpha_scale=0.76)
        self.fog2_l = pygame.transform.flip(self.fog2_r, True, False)

        # 预缓存上下翻转贴图供水面实时倒影使用
        self.refl_r = pygame.transform.flip(self.base_r, False, True)
        self.refl_l = pygame.transform.flip(self.base_l, False, True)

        self.nx = float(nx)
        self.ny = float(max(Tank3DBox.WATER_LINE_NY + 0.06, min(0.91, ny)))
        self.nz = float(nz)

        ang = random.choice([0.0, math.pi]) + random.uniform(-0.35, 0.35)
        spd = random.uniform(self.speed_min, self.speed_max)
        self.vx = math.cos(ang) * spd
        self.vy = math.sin(ang) * spd * 0.35
        self.vz = random.uniform(-0.08, 0.08)

        self.wander_angle = ang
        self.z_target = random.uniform(0.10, 0.92)
        self.z_timer = random.uniform(2.0, 5.5)
        self.facing = 1 if self.vx >= 0 else -1
        self.tail_phase = random.uniform(0, math.tau)
        self.happy_timer = 0.0
        self.bubble_cd = random.uniform(2.0, 6.0)
        self.record_id = None
        self.screen_x = 0.0
        self.screen_y = 0.0

    def update(self, dt, fishes, foods, box, sparkles, bubbles):
        y_min = box.WATER_LINE_NY + 0.055
        y_max = 0.91

        if self.happy_timer > 0:
            self.happy_timer = max(0.0, self.happy_timer - dt)

        self.bubble_cd -= dt
        if self.bubble_cd <= 0 and len(bubbles) < 55:
            self.bubble_cd = random.uniform(3.5, 9.0) if self.happy_timer <= 0 else random.uniform(0.5, 1.4)
            bx = self.nx + (0.015 if self.facing >= 0 else -0.015)
            bubbles.append(Bubble(max(0.05, min(0.95, bx)), self.nz, ny=self.ny, size=1))

        self.z_timer -= dt
        if self.z_timer <= 0:
            self.z_target = random.uniform(0.08, 0.93)
            self.z_timer = random.uniform(2.5, 6.5)

        target_food = None
        best_dist_sq = 0.55 * 0.55
        for p in foods:
            if p.eaten:
                continue
            dx = p.nx - self.nx
            dy = p.ny - self.ny
            dz = (p.nz - self.nz) * 0.85
            d2 = dx * dx + dy * dy + dz * dz
            if d2 < best_dist_sq:
                best_dist_sq = d2
                target_food = p

        if target_food is not None:
            dx = target_food.nx - self.nx
            dy = target_food.ny - self.ny
            dz = target_food.nz - self.nz
            dist = math.sqrt(dx * dx + dy * dy + dz * dz) + 1e-5
            chase_speed = self.speed_max * 1.55
            desired_vx = (dx / dist) * chase_speed
            desired_vy = (dy / dist) * chase_speed
            desired_vz = (dz / dist) * (chase_speed * 0.85)

            if dist < 0.032:
                target_food.eaten = True
                self.happy_timer = 1.2
                sx, sy, _ = box.project(target_food.nx, target_food.ny, target_food.nz)
                for _ in range(7):
                    sparkles.append(Sparkle(sx, sy, random.choice([(0, 255, 240), (255, 230, 80), (255, 110, 210)])))
        else:
            self.wander_angle += random.uniform(-1.9, 1.9) * dt
            wx = math.cos(self.wander_angle)
            wy = math.sin(self.wander_angle) * 0.42
            wz = (self.z_target - self.nz) * 1.1

            pref_y = (self.y_pref[0] + self.y_pref[1]) * 0.5
            wy += (pref_y - self.ny) * 1.4

            if self.schooling:
                coh_x = coh_y = coh_z = ali_x = ali_y = ali_z = sep_x = sep_y = sep_z = 0.0
                cnt = 0
                for other in fishes:
                    if other is self:
                        continue
                    dx = other.nx - self.nx
                    dy = other.ny - self.ny
                    dz = other.nz - self.nz
                    d2 = dx * dx + dy * dy + dz * dz
                    if d2 < 0.18 * 0.18 and other.species_key == self.species_key:
                        coh_x += other.nx
                        coh_y += other.ny
                        coh_z += other.nz
                        ali_x += other.vx
                        ali_y += other.vy
                        ali_z += other.vz
                        cnt += 1
                    if d2 < 0.065 * 0.065 and d2 > 1e-6:
                        inv = 1.0 / math.sqrt(d2)
                        sep_x -= dx * inv
                        sep_y -= dy * inv
                        sep_z -= dz * inv
                if cnt > 0:
                    wx += ((coh_x / cnt) - self.nx) * 2.2 + (ali_x / cnt) * 1.5
                    wy += ((coh_y / cnt) - self.ny) * 2.2 + (ali_y / cnt) * 1.5
                    wz += ((coh_z / cnt) - self.nz) * 2.2 + (ali_z / cnt) * 1.5
                wx += sep_x * 0.45
                wy += sep_y * 0.45
                wz += sep_z * 0.45

            norm = math.sqrt(wx * wx + wy * wy + wz * wz) + 1e-5
            cruise = (self.speed_min + self.speed_max) * 0.5
            desired_vx = (wx / norm) * cruise
            desired_vy = (wy / norm) * cruise
            desired_vz = (wz / norm) * (cruise * 0.75)

        if self.nx < 0.08:
            desired_vx += (0.08 - self.nx) * 4.5
            self.wander_angle = 0.0
        elif self.nx > 0.92:
            desired_vx -= (self.nx - 0.92) * 4.5
            self.wander_angle = math.pi

        if self.ny < y_min:
            desired_vy += (y_min - self.ny) * 5.0
        elif self.ny > y_max:
            desired_vy -= (self.ny - y_max) * 5.0

        if self.nz < 0.07:
            desired_vz += (0.07 - self.nz) * 4.0
            self.z_target = random.uniform(0.35, 0.88)
        elif self.nz > 0.94:
            desired_vz -= (self.nz - 0.94) * 4.0
            self.z_target = random.uniform(0.12, 0.65)

        steer = min(1.0, self.turn_rate * dt)
        self.vx += (desired_vx - self.vx) * steer
        self.vy += (desired_vy - self.vy) * steer
        self.vz += (desired_vz - self.vz) * steer

        spd = math.sqrt(self.vx * self.vx + self.vy * self.vy + self.vz * self.vz)
        max_allowed = self.speed_max * (1.6 if target_food else 1.0)
        if spd > max_allowed:
            self.vx = (self.vx / spd) * max_allowed
            self.vy = (self.vy / spd) * max_allowed
            self.vz = (self.vz / spd) * max_allowed

        self.nx = max(0.05, min(0.95, self.nx + self.vx * dt))
        self.ny = max(y_min - 0.01, min(y_max + 0.02, self.ny + self.vy * dt))
        self.nz = max(0.05, min(0.95, self.nz + self.vz * dt))

        if abs(self.vx) > 0.012:
            self.facing = 1 if self.vx >= 0 else -1

        self.tail_phase += dt * (5.8 + spd * 40.0 + (7.0 if self.happy_timer > 0 else 0.0))
        self.screen_x, self.screen_y, _ = box.project(self.nx, self.ny, self.nz)

    def draw(self, surf, box):
        sx, sy, _persp = box.project(self.nx, self.ny, self.nz)
        if self.nz > 0.74:
            raw = self.fog2_r if self.facing >= 0 else self.fog2_l
        elif self.nz > 0.46:
            raw = self.fog1_r if self.facing >= 0 else self.fog1_l
        else:
            raw = self.base_r if self.facing >= 0 else self.base_l

        scale_factor = 0.54 + 0.64 * (1.0 - self.nz)
        w = max(4, int(round(raw.get_width() * scale_factor)))
        h = max(3, int(round(raw.get_height() * scale_factor)))
        sprite = pygame.transform.scale(raw, (w, h))

        # 梯形砂床深靛紫接触阴影
        fx, fy, _ = box.project(self.nx, 1.0, self.nz)
        height_ratio = max(0.0, 1.0 - self.ny)
        alpha = max(14, min(80, int((76 - height_ratio * 52) * (1.0 - self.nz * 0.35))))
        sw = max(4, int(w * (0.95 - height_ratio * 0.4)))
        sh = max(2, int(sw * 0.28))
        sh_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
        pygame.draw.ellipse(sh_surf, (7, 11, 32, alpha), (0, 0, sw, sh))
        surf.blit(sh_surf, (int(fx - sw * 0.5), int(fy - sh * 0.5)))

        bob = int(round(math.sin(self.tail_phase * 0.45) * 0.6))
        base_x = int(sx - w * 0.5)
        base_y = int(sy - h * 0.5) + bob

        # 安全轻柔的生物荧光晕（黑底 RGB 预乘相加，贴合鱼身且绝不遮挡鱼儿）
        if self.glow_color and self.nz < 0.62:
            strength = 0.12 * (1.0 - self.nz * 1.1)
            gw, gh = w + 6, h + 4
            glow = make_soft_glow_surface(gw, gh, self.glow_color, strength=strength)
            surf.blit(glow, (int(sx - gw * 0.5), int(sy - gh * 0.5) + bob), special_flags=pygame.BLEND_RGB_ADD)

        # 3 段柔顺正弦摆尾动画
        if w < 8:
            surf.blit(sprite, (base_x, base_y))
        else:
            s1 = max(2, int(w * 0.28))
            s2 = max(s1 + 2, int(w * 0.58))
            wag_tail = int(round(math.sin(self.tail_phase) * 1.15))
            wag_mid = int(round(math.sin(self.tail_phase - 0.8) * 0.55))
            if self.facing >= 0:
                surf.blit(sprite, (base_x, base_y + wag_tail), area=pygame.Rect(0, 0, s1, h))
                surf.blit(sprite, (base_x + s1, base_y + wag_mid), area=pygame.Rect(s1, 0, s2 - s1, h))
                surf.blit(sprite, (base_x + s2, base_y), area=pygame.Rect(s2, 0, w - s2, h))
            else:
                b1 = w - s2
                b2 = w - s1
                surf.blit(sprite, (base_x, base_y), area=pygame.Rect(0, 0, b1, h))
                surf.blit(sprite, (base_x + b1, base_y + wag_mid), area=pygame.Rect(b1, 0, b2 - b1, h))
                surf.blit(sprite, (base_x + b2, base_y + wag_tail), area=pygame.Rect(b2, 0, w - b2, h))

        if self.happy_timer > 0 and int(self.tail_phase * 2) % 2 == 0:
            hx = max(0, min(surf.get_width() - 1, int(sx)))
            hy = max(0, min(surf.get_height() - 1, base_y - 2))
            surf.set_at((hx, hy), (255, 240, 120))


# ---------------------------------------------------------------------------
# 主程序：水面实时倒影 + 色相偏移全屏 3D 赛博鱼缸 + 卷栏画板 / 鱼群管理
# ---------------------------------------------------------------------------
class CyberAquariumApp:
    GRID_W = 20
    GRID_H = 14
    WHEEL_R = 22
    WALL_T = 5       # 前壁左右与底面玻璃厚度（内部像素）
    WALL_TOP = 3     # 前壁顶部玻璃厚度

    def __init__(self, force_window=False):
        pygame.init()
        self.bridge = Win32DesktopBridge(force_window=force_window)
        self.screen_w, self.screen_h = self.bridge.get_screen_size()

        flags = pygame.NOFRAME
        if force_window:
            self.screen_w = min(self.screen_w, 1280)
            self.screen_h = min(self.screen_h, 720)
            flags = 0

        self.base_h = 270
        self.base_w = max(320, int(round(self.base_h * (self.screen_w / max(1, self.screen_h)))))

        self._win_surface = pygame.display.set_mode((self.screen_w, self.screen_h), flags)
        self.display = self._win_surface
        pygame.display.set_caption("赛博像素鱼缸壁纸 (Cyber Pixel Aquarium)")
        self.canvas = pygame.Surface((self.base_w, self.base_h))
        self.fx_layer = pygame.Surface((self.base_w, self.base_h), pygame.SRCALPHA)

        self.dcomp = None
        if not force_window:
            wm_info = pygame.display.get_wm_info()
            hwnd = wm_info.get("window")
            attached = self.bridge.attach(hwnd, self.screen_w, self.screen_h)
            if attached and sys.platform == "win32":
                try:
                    self.dcomp = DCompPresenter(hwnd, self.screen_w, self.screen_h)
                    self.display = pygame.Surface((self.screen_w, self.screen_h), 0, 32)
                except Exception:
                    traceback.print_exc()
                    self.dcomp = None

        self.box = Tank3DBox(self.base_w, self.base_h)
        self._build_water_reflection_buffers()
        self.bg_surface = self._build_3d_tank_background()
        self.substrate_strip = self._build_front_substrate_strip()
        self.glass_overlay = self._build_glass_overlay()

        # 气泵气泡石与静态贴壁微气泡
        self.air_stones = [(0.11, 0.36), (0.87, 0.56)]
        self.air_timer = 0.0
        self.wall_micro_bubbles = self._generate_wall_bubbles()

        self.fishes = []
        self.seaweeds = []
        # 色相偏移水晶：青晶暗面偏靛蓝，品红晶暗面偏深紫靛
        self.crystals = [
            CrystalCluster(0.18, 0.72, (46, 248, 240), (0, 178, 206), (22, 48, 108), height=19, phase=0.0),
            CrystalCluster(0.82, 0.62, (248, 102, 224), (176, 52, 168), (58, 20, 92), height=18, phase=1.9),
            CrystalCluster(0.31, 0.24, (64, 252, 244), (0, 186, 212), (24, 56, 118), height=17, phase=3.4),
        ]
        self.foods = []
        self.bubbles = []
        self.sparkles = []
        self.ripples = []
        self.surface_ripples = []   # [nx, nz, radius_px, life, max_life]
        self.motes = [MarineMote() for _ in range(44)]
        self.custom_fish_records = []

        self._init_ecosystem()

        self.save_path = os.path.join(get_app_dir(), "custom_fish.json")
        self._load_custom_fishes()

        self.drawer_open = False
        self.drawer_anim = 0.0
        self.drawer_width = 176
        self.drawer_tab = "draw"
        self.tab_w = 13
        self.tab_h = 62

        self.grid = [[None for _ in range(self.GRID_W)] for _ in range(self.GRID_H)]
        self._load_sample_to_grid()
        self.selected_color_idx = 0
        self.tool_mode = "brush"
        self.wheel_h = 0.5
        self.wheel_s = 1.0
        self.wheel_v = 1.0
        self.custom_color = (0, 245, 255)
        self.using_custom_color = False
        self.wheel_surface = self._build_wheel_surface()
        self.wheel_dragging = False
        self.vbar_dragging = False
        self.custom_size_idx = 0
        self.last_paint_cell = None
        self.status_hint = ""
        self.status_timer = 0.0

        self.scale_x = self.screen_w / self.base_w
        self.scale_y = self.screen_h / self.base_h
        self.font_sm = get_ui_font(max(12, int(self.screen_h * 0.016)))
        self.font_md = get_ui_font(max(14, int(self.screen_h * 0.020)))

        self.clock = pygame.time.Clock()
        self.running = True
        self.elapsed = 0.0

    def _build_water_reflection_buffers(self):
        """
        构建水面实时倒影专用的紧凑离屏缓冲与精确梯形裁剪遮罩。
        仅覆盖水面梯形所在的高度，保证逐行扫描线正弦偏移轻快且绝不溢出到干墙。
        """
        wl = self.box.WATER_LINE_NY
        wf_l = self.box.project(0.0, wl, 0.0)[:2]
        wf_r = self.box.project(1.0, wl, 0.0)[:2]
        wb_l = self.box.project(0.0, wl, 1.0)[:2]
        wb_r = self.box.project(1.0, wl, 1.0)[:2]

        self.refl_y0 = max(0, int(math.floor(min(wf_l[1], wb_l[1]))))
        self.refl_y1 = min(self.base_h, int(math.ceil(max(wf_l[1], wb_l[1]))) + 2)
        self.refl_h = max(8, self.refl_y1 - self.refl_y0)

        self.water_trap_pts = [
            (int(round(wf_l[0])), int(round(wf_l[1]))),
            (int(round(wf_r[0])), int(round(wf_r[1]))),
            (int(round(wb_r[0])), int(round(wb_r[1]))),
            (int(round(wb_l[0])), int(round(wb_l[1]))),
        ]
        local_pts = [(px, py - self.refl_y0) for px, py in self.water_trap_pts]

        self.water_trap_mask = pygame.Surface((self.base_w, self.refl_h), pygame.SRCALPHA)
        self.water_trap_mask.fill((0, 0, 0, 0))
        pygame.draw.polygon(self.water_trap_mask, (255, 255, 255, 255), local_pts)
        # 剔除左右厚玻璃切面区域
        if self.WALL_T > 0:
            pygame.draw.rect(self.water_trap_mask, (0, 0, 0, 0), (0, 0, self.WALL_T, self.refl_h))
            pygame.draw.rect(self.water_trap_mask, (0, 0, 0, 0), (self.base_w - self.WALL_T, 0, self.WALL_T, self.refl_h))

        self.refl_raw = pygame.Surface((self.base_w, self.refl_h), pygame.SRCALPHA)
        self.refl_distort = pygame.Surface((self.base_w, self.refl_h), pygame.SRCALPHA)

        # 预烘培水面基底色相偏移渐变（前边缘偏深青蓝，中后部斯涅尔窗偏亮薄荷青）
        self.water_base_plane = pygame.Surface((self.base_w, self.refl_h), pygame.SRCALPHA)
        for ry in range(self.refl_h):
            t = ry / max(1.0, self.refl_h - 1)
            col = sample_ramp([(24, 128, 162), (40, 186, 206), (62, 224, 220)], t)
            alpha = int(52 + 34 * (1.0 - abs(t - 0.55)))
            pygame.draw.line(self.water_base_plane, (*col, alpha), (0, ry), (self.base_w - 1, ry))

    def _generate_wall_bubbles(self):
        rng = random.Random(77)
        wl_y = int(self.box.project(0.0, self.box.WATER_LINE_NY, 0.0)[1])
        pts = []
        for _ in range(18):
            side = rng.choice([0, 1])
            x = rng.randint(self.WALL_T + 1, self.WALL_T + 12) if side == 0 else rng.randint(self.base_w - self.WALL_T - 13, self.base_w - self.WALL_T - 2)
            y = rng.randint(wl_y + 6, self.base_h - self.WALL_T - 14)
            pts.append((x, y, rng.uniform(0, math.tau)))
        return pts

    def _build_3d_tank_background(self):
        """基于色相偏移（Hue Shifting）色板 + 4x4 有序抖动 + 斜边贴合 AO 构建 3D 鱼缸六面背景。"""
        bg = pygame.Surface((self.base_w, self.base_h))
        wl = self.box.WATER_LINE_NY

        f_tl = self.box.project(0.0, 0.0, 0.0)[:2]
        f_tr = self.box.project(1.0, 0.0, 0.0)[:2]
        f_br = self.box.project(1.0, 1.0, 0.0)[:2]
        f_bl = self.box.project(0.0, 1.0, 0.0)[:2]

        b_tl = self.box.project(0.0, 0.0, 1.0)[:2]
        b_tr = self.box.project(1.0, 0.0, 1.0)[:2]
        b_br = self.box.project(1.0, 1.0, 1.0)[:2]
        b_bl = self.box.project(0.0, 1.0, 1.0)[:2]

        wf_l = self.box.project(0.0, wl, 0.0)[:2]
        wf_r = self.box.project(1.0, wl, 0.0)[:2]
        wb_l = self.box.project(0.0, wl, 1.0)[:2]
        wb_r = self.box.project(1.0, wl, 1.0)[:2]

        def ip(pt):
            return (int(round(pt[0])), int(round(pt[1])))

        # 1) 顶面天花板：近灯带受青蓝冷光，远端收进深靛紫
        dither_fill_poly_ramp(
            bg,
            [ip(f_tl), ip(f_tr), ip(b_tr), ip(b_tl)],
            [(58, 96, 126), (34, 48, 82), (20, 24, 52)],
            steps=10,
            corner_ao=0.32,
        )
        lamp_l = self.box.project(0.20, 0.0, 0.34)[:2]
        lamp_r = self.box.project(0.80, 0.0, 0.34)[:2]
        pygame.draw.rect(bg, (16, 22, 46), (int(lamp_l[0]) - 3, int(lamp_l[1]) - 2, int(lamp_r[0] - lamp_l[0]) + 6, 5))
        pygame.draw.line(bg, (112, 236, 242), ip(lamp_l), ip(lamp_r), 2)
        pygame.draw.line(bg, (236, 255, 250), (int(lamp_l[0]) + 4, int(lamp_l[1])), (int(lamp_r[0]) - 4, int(lamp_r[1])), 1)

        # 2) 左侧壁（受光面）：水上靛灰 -> 青灰；水下亮青绿 -> 海青蓝 -> 深靛蓝
        dither_fill_poly_ramp(
            bg, [ip(f_tl), ip(b_tl), ip(wb_l), ip(wf_l)],
            [(48, 76, 108), (32, 46, 78), (19, 25, 54)], steps=8,
        )
        dither_fill_poly_ramp(
            bg, [ip(wf_l), ip(wb_l), ip(b_bl), ip(f_bl)],
            [(28, 122, 148), (16, 68, 108), (10, 28, 66)], steps=10,
        )

        # 3) 右侧壁（背光面）：整体向深靛紫压暗，拉开左右明暗对比
        dither_fill_poly_ramp(
            bg, [ip(f_tr), ip(b_tr), ip(wb_r), ip(wf_r)],
            [(26, 38, 68), (18, 25, 50), (11, 14, 34)], steps=8,
        )
        dither_fill_poly_ramp(
            bg, [ip(wf_r), ip(wb_r), ip(b_br), ip(f_br)],
            [(16, 72, 106), (10, 42, 76), (7, 16, 44)], steps=10,
        )

        # 4) 后壁（远景面）：水上暗空靛蓝；水下亮青蓝 -> 海青 -> 深靛紫 + 角落 AO
        dither_fill_poly_ramp(
            bg, [ip(b_tl), ip(b_tr), ip(wb_r), ip(wb_l)],
            [(32, 52, 84), (22, 34, 62), (14, 18, 42)], steps=8, corner_ao=0.35,
        )
        dither_fill_poly_ramp(
            bg, [ip(wb_l), ip(wb_r), ip(b_br), ip(b_bl)],
            [(22, 88, 120), (13, 48, 86), (8, 19, 50)], steps=10, corner_ao=0.45,
        )

        # 后壁水下隐约远景建筑剪影（降低对比度，让前景彩色鱼群清晰跳出）
        rng = random.Random(42)
        b_rect = self.box.back
        bx = b_rect.left + 6
        while bx < b_rect.right - 12:
            bw = rng.randint(14, 26)
            bh = rng.randint(18, int((b_rect.bottom - wb_l[1]) * 0.52))
            by = b_rect.bottom - bh
            pygame.draw.rect(bg, (10, 24, 58), (bx, by, bw, bh))
            bx += bw + rng.randint(2, 8)

        rng = random.Random(99)
        bx = b_rect.left + 8
        while bx < b_rect.right - 14:
            bw = rng.randint(12, 22)
            bh = rng.randint(24, int((b_rect.bottom - wb_l[1]) * 0.72))
            by = b_rect.bottom - bh
            pygame.draw.rect(bg, (12, 30, 68), (bx, by, bw, bh))
            pygame.draw.line(bg, (24, 70, 108), (bx, by), (bx, b_rect.bottom))
            pygame.draw.line(bg, (20, 56, 92), (bx, by), (bx + bw - 1, by))
            for wy in range(by + 6, b_rect.bottom - 8, 8):
                for wx in range(bx + 3, bx + bw - 4, 5):
                    if rng.random() < 0.18:
                        col = (22, 126, 152) if rng.random() < 0.78 else (114, 52, 122)
                        bg.set_at((wx, wy), col)
            bx += bw + rng.randint(5, 13)

        # 5) 底面砂床（深靛紫远端 -> 石油青中段 -> 受光薄荷青近端 + 贴合斜边梯形 AO）
        dither_fill_poly_ramp(
            bg, [ip(b_bl), ip(b_br), ip(f_br), ip(f_bl)],
            [(11, 20, 50), (17, 44, 74), (28, 66, 90)], steps=10, corner_ao=0.40,
        )

        # 轻微弧形沙纹起伏带（明棱偏青绿，暗槽偏靛紫）
        for r_idx, r_nz in enumerate((0.26, 0.48, 0.68, 0.84)):
            p_l = self.box.project(0.06, 1.0, r_nz)[:2]
            p_r = self.box.project(0.94, 1.0, r_nz)[:2]
            x0, x1 = int(p_l[0]), int(p_r[0])
            base_y = int(p_l[1])
            for x in range(x0, x1):
                if (x + r_idx * 7) % 19 > 12:
                    continue
                dy = int(round(math.sin(x * 0.08 + r_idx * 1.9) * 1.0))
                yy = base_y + dy
                if 0 <= x < self.base_w and 0 <= yy < self.base_h - 1:
                    bg.set_at((x, yy), (38, 88, 108))
                    bg.set_at((x, yy + 1), (10, 22, 52))

        # 暖冷点缀矿粒（少量暖砂琥珀与暗紫玫瑰，增加自然层次）
        for _ in range(160):
            gx, gy, sc = self.box.project(random.uniform(0.03, 0.97), 1.0, random.uniform(0.06, 0.94))
            col = rng.choice([(46, 86, 108), (14, 28, 58), (26, 134, 156), (118, 56, 126), (112, 98, 76)])
            ix, iy = int(gx), int(gy)
            if 0 <= ix < self.base_w - 1 and 0 <= iy < self.base_h - 1:
                bg.set_at((ix, iy), col)
                if sc > 0.85 and rng.random() < 0.32:
                    bg.set_at((ix + 1, iy), col)

        # 砂床多层像素礁石块（深靛紫阴影面 + 石油青中间面 + 青绿薄荷亮棱）
        rocks = [(0.16, 0.78, 14, 7), (0.82, 0.70, 15, 7), (0.44, 0.84, 11, 5), (0.64, 0.76, 9, 4)]
        for rnx, rnz, rw, rh in rocks:
            rx, ry, sc = self.box.project(rnx, 1.0, rnz)
            w, h = int(rw * sc), int(rh * sc)
            ix, iy = int(rx), int(ry)
            pygame.draw.line(bg, (8, 13, 36), (ix - w - 1, iy + 1), (ix + w + 1, iy + 1), 1)
            pygame.draw.polygon(bg, (13, 19, 46), [(ix - w, iy), (ix - w // 2, iy - h), (ix + w // 3, iy - h + 1), (ix + w, iy)])
            pygame.draw.polygon(bg, (22, 48, 76), [(ix - w, iy), (ix - w // 2, iy - h), (ix, iy - h + 2), (ix - w // 4, iy)])
            pygame.draw.line(bg, (54, 118, 134), (ix - w // 2, iy - h), (ix + w // 3, iy - h + 1))

        # 气泵气泡石底座
        for anx, anz in ((0.11, 0.36), (0.87, 0.56)):
            ax, ay, sc = self.box.project(anx, 1.0, anz)
            aw = max(5, int(8 * sc))
            ah = max(3, int(4 * sc))
            pygame.draw.rect(bg, (22, 34, 62), (int(ax - aw // 2), int(ay - ah), aw, ah))
            pygame.draw.line(bg, (38, 226, 224), (int(ax - aw // 2) + 1, int(ay - ah)), (int(ax + aw // 2) - 1, int(ay - ah)))

        # 6) 极简玻璃拼缝棱线（深靛胶条 + 翠青内折射折边，无网格）
        silicone = (10, 24, 52)
        refract_l = (56, 178, 186)
        refract_r = (32, 108, 138)
        pygame.draw.polygon(bg, silicone, [ip(b_tl), ip(b_tr), ip(b_br), ip(b_bl)], 1)
        pygame.draw.line(bg, refract_l, (b_rect.left + 1, b_rect.top + 1), (b_rect.left + 1, b_rect.bottom - 1), 1)
        pygame.draw.line(bg, refract_l, (b_rect.left + 1, b_rect.bottom - 1), (b_rect.right - 2, b_rect.bottom - 1), 1)

        for p_f, p_b, rc in (
            (f_tl, b_tl, refract_l),
            (f_tr, b_tr, refract_r),
            (f_bl, b_bl, refract_l),
            (f_br, b_br, refract_r),
        ):
            pygame.draw.line(bg, silicone, ip(p_f), ip(p_b), 2)
            pygame.draw.line(bg, rc, (int(p_f[0]), int(p_f[1])), (int(p_b[0]), int(p_b[1])), 1)

        return bg

    def _build_front_substrate_strip(self):
        """生成紧贴前壁厚玻璃底板的不规则砂床剖面（色相偏移：薄荷青上沿 -> 石油蓝中层 -> 深靛底）。"""
        strip = pygame.Surface((self.base_w, self.base_h), pygame.SRCALPHA)
        t_b = self.WALL_T
        y_bot = self.base_h - t_b - 1
        rng = random.Random(303)
        for x in range(self.WALL_T, self.base_w - self.WALL_T):
            ridge = int(round(4 + 1.8 * math.sin(x * 0.045) + 1.1 * math.cos(x * 0.13)))
            y_top = y_bot - ridge
            strip.set_at((x, y_top), (58, 126, 138, 228))
            if y_top + 1 <= y_bot:
                strip.set_at((x, y_top + 1), (26, 62, 88, 240))
            for y in range(y_top + 2, y_bot + 1):
                depth_t = (y - y_top) / max(1.0, ridge)
                col = sample_ramp([(20, 46, 72), (12, 26, 54), (8, 14, 34)], depth_t)
                if rng.random() < 0.09:
                    col = rng.choice([(48, 92, 114), (24, 138, 152), (112, 96, 74), (110, 48, 118)])
                strip.set_at((x, y), (*col, 248))
        return strip

    def _build_glass_overlay(self):
        """
        构建全屏前壁厚玻璃覆层（色相偏移浮法玻璃）：
          - 水下呈深靛外框 -> 翠青内芯 -> 冰薄荷亮边
          - 水上呈冷靛灰玻璃质感，湿干分明
          - 四角 45° 斜切拼缝 + 穿过水线产生横向折射偏移的超柔斜高光 + 冷凝水珠
        """
        ov = pygame.Surface((self.base_w, self.base_h), pygame.SRCALPHA)
        w, h = self.base_w, self.base_h
        t = self.WALL_T
        tt = self.WALL_TOP
        wl_y = int(round(self.box.project(0.0, self.box.WATER_LINE_NY, 0.0)[1]))

        for y in range(h):
            wet = y >= wl_y
            if wet:
                l_cols = [
                    (6, 10, 26, 242),
                    (18, 92, 116, 198),
                    (38, 176, 178, 188),
                    (74, 222, 212, 188),
                    (195, 255, 248, 198),
                ]
            else:
                l_cols = [
                    (6, 10, 24, 242),
                    (22, 40, 68, 195),
                    (42, 74, 106, 175),
                    (74, 126, 158, 165),
                    (132, 194, 222, 155),
                ]
            for i, col in enumerate(l_cols):
                ov.set_at((i, y), col)

            if wet:
                r_cols = [
                    (152, 236, 232, 180),
                    (58, 184, 188, 174),
                    (22, 108, 138, 184),
                    (12, 62, 92, 196),
                    (5, 10, 26, 242),
                ]
            else:
                r_cols = [
                    (110, 158, 192, 142),
                    (52, 92, 124, 156),
                    (24, 48, 74, 178),
                    (12, 26, 48, 195),
                    (5, 10, 22, 242),
                ]
            for i, col in enumerate(r_cols):
                ov.set_at((w - t + i, y), col)

        l_in = pygame.Surface((2, h), pygame.SRCALPHA)
        l_in.fill((68, 214, 212, 34))
        ov.blit(l_in, (t, 0))
        r_in = pygame.Surface((2, h), pygame.SRCALPHA)
        r_in.fill((34, 136, 174, 32))
        ov.blit(r_in, (w - t - 2, 0))

        b_rows = [
            (168, 250, 244, 180),
            (68, 214, 208, 190),
            (28, 126, 144, 200),
            (14, 62, 92, 212),
            (6, 11, 28, 248),
        ]
        for j, col in enumerate(b_rows):
            pygame.draw.line(ov, col, (t - 1, h - t + j), (w - t, h - t + j), 1)

        t_rows = [
            (8, 14, 34, 232),
            (42, 78, 114, 180),
            (116, 176, 210, 138),
        ]
        for j, col in enumerate(t_rows):
            pygame.draw.line(ov, col, (0, j), (w - 1, j), 1)

        pygame.draw.line(ov, (198, 255, 248, 142), (0, h - 1), (t, h - t), 1)
        pygame.draw.line(ov, (168, 242, 238, 128), (w - 1, h - 1), (w - t - 1, h - t), 1)
        pygame.draw.line(ov, (176, 224, 244, 125), (0, 0), (t, tt), 1)
        pygame.draw.line(ov, (146, 196, 224, 110), (w - 1, 0), (w - t - 1, tt), 1)

        air_pts1 = [(34, tt), (58, tt), (48, wl_y), (24, wl_y)]
        wat_pts1 = [(31, wl_y), (55, wl_y), (18, h - t), (t, h - t)]
        pygame.draw.polygon(ov, (220, 248, 255, 13), air_pts1)
        pygame.draw.polygon(ov, (206, 255, 246, 9), wat_pts1)

        air_pts2 = [(66, tt), (74, tt), (64, wl_y), (56, wl_y)]
        wat_pts2 = [(61, wl_y), (69, wl_y), (34, h - t), (26, h - t)]
        pygame.draw.polygon(ov, (225, 250, 255, 10), air_pts2)
        pygame.draw.polygon(ov, (210, 255, 246, 6), wat_pts2)

        pygame.draw.polygon(ov, (196, 245, 250, 7), [(w - 42, wl_y + 38), (w - 28, wl_y + 38), (w - 62, h - t), (w - 76, h - t)])

        rng = random.Random(2026)
        for _ in range(18):
            if rng.random() < 0.72:
                dx = rng.choice([rng.randint(t + 3, t + 44), rng.randint(w - t - 46, w - t - 4)])
                dy = rng.randint(tt + 6, max(tt + 8, wl_y - 4))
            else:
                dx = rng.randint(t + 30, w - t - 30)
                dy = rng.randint(max(tt + 6, wl_y - 18), max(tt + 7, wl_y - 3))
            ov.set_at((dx, dy), (235, 252, 255, 175))
            if dy + 1 < wl_y:
                ov.set_at((dx, dy + 1), (98, 152, 188, 95))
            if rng.random() < 0.45 and dx + 1 < w - t:
                ov.set_at((dx + 1, dy), (150, 206, 232, 110))
                if dy + 1 < wl_y:
                    ov.set_at((dx + 1, dy + 1), (36, 78, 116, 105))

        return ov

    def _init_ecosystem(self):
        # 色相偏移水草：基部沉入深青蓝/靛紫，梢端偏亮黄绿/薄荷青/桃粉紫
        plant_specs = [
            (0.08, 0.85, 8, 4.2, (14, 96, 108), (112, 255, 172), True),
            (0.14, 0.30, 9, 4.4, (14, 78, 118), (64, 240, 236), False),
            (0.26, 0.65, 9, 4.2, (16, 108, 94), (168, 255, 132), True),
            (0.32, 0.16, 7, 4.0, (66, 26, 116), (248, 102, 212), True),
            (0.50, 0.88, 8, 3.9, (14, 88, 104), (86, 248, 198), False),
            (0.66, 0.45, 9, 4.2, (14, 102, 110), (118, 255, 202), True),
            (0.74, 0.18, 8, 4.1, (18, 84, 132), (96, 242, 246), False),
            (0.86, 0.78, 8, 4.0, (16, 102, 92), (146, 255, 146), False),
            (0.92, 0.25, 7, 3.9, (74, 24, 108), (255, 108, 188), True),
        ]
        for nx, nz, segs, slen, c_base, c_tip, gt in plant_specs:
            self.seaweeds.append(SeaweedStrand(nx, nz, segs, slen, c_base, c_tip, glow_tip=gt))

        for _ in range(6):
            self.fishes.append(Fish("neon_tetra", random.uniform(0.15, 0.85), random.uniform(0.33, 0.64), random.uniform(0.18, 0.88)))
        for _ in range(2):
            self.fishes.append(Fish("cyber_koi", random.uniform(0.20, 0.80), random.uniform(0.36, 0.66), random.uniform(0.25, 0.85)))
        for _ in range(2):
            self.fishes.append(Fish("holo_angelfish", random.uniform(0.20, 0.80), random.uniform(0.33, 0.65), random.uniform(0.25, 0.90)))
        self.fishes.append(Fish("neon_betta", random.uniform(0.25, 0.75), random.uniform(0.34, 0.62), random.uniform(0.22, 0.78)))
        self.fishes.append(Fish("glow_puffer", random.uniform(0.25, 0.75), random.uniform(0.50, 0.82), random.uniform(0.15, 0.80)))

    def _load_sample_to_grid(self):
        for y in range(self.GRID_H):
            row = SAMPLE_CUSTOM_FISH[y]
            for x in range(self.GRID_W):
                self.grid[y][x] = PALETTE_MAP.get(row[x])

    def _save_all_custom_fishes(self):
        try:
            with open(self.save_path, "w", encoding="utf-8") as f:
                json.dump(self.custom_fish_records[-30:], f)
        except Exception:
            pass

    def _load_custom_fishes(self):
        if not os.path.exists(self.save_path):
            return
        try:
            with open(self.save_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.custom_fish_records = []
            for item in data:
                sprite = build_sprite_from_grid(item["grid"], scale=item.get("scale", 1))
                if sprite:
                    rec_id = item.get("id") or uuid.uuid4().hex
                    rec = {"id": rec_id, "scale": item.get("scale", 1), "grid": item["grid"]}
                    self.custom_fish_records.append(rec)
                    self._spawn_custom_fish_entity(sprite, effect=False, record_id=rec_id)
        except Exception:
            pass

    def _spawn_custom_fish_entity(self, sprite, effect=True, record_id=None):
        params = {
            "speed_min": 0.09,
            "speed_max": 0.18,
            "turn_rate": 3.2,
            "schooling": False,
            "glow": (0, 238, 248),
            "y_pref": (0.36, 0.76),
        }
        nx = 0.45 if effect else random.uniform(0.20, 0.80)
        ny = 0.48 if effect else random.uniform(0.36, 0.76)
        nz = 0.30 if effect else random.uniform(0.15, 0.85)
        f = Fish("custom", nx, ny, nz, custom_sprite=sprite, custom_params=params)
        f.record_id = record_id
        self.fishes.append(f)
        if effect:
            sx, sy, _ = self.box.project(nx, ny, nz)
            for _ in range(18):
                self.sparkles.append(Sparkle(sx, sy, random.choice([(0, 245, 255), (255, 80, 210), (255, 235, 90)]), speed=42.0))
            self.ripples.append([sx, sy, 2.0, 0.7])

    def _get_species_stats(self):
        order = ["neon_tetra", "cyber_koi", "holo_angelfish", "neon_betta", "glow_puffer", "custom"]
        name_map = {k: v["name"] for k, v in FISH_SPECIES.items()}
        name_map["custom"] = "自绘鱼"

        counts = {k: 0 for k in order}
        sprites = {}
        for f in self.fishes:
            k = f.species_key if f.species_key in counts else "custom"
            counts[k] += 1
            if k not in sprites:
                sprites[k] = f.base_r

        result = []
        for k in order:
            if counts[k] > 0:
                result.append((k, name_map[k], counts[k], sprites.get(k)))
        return result

    def _remove_one_fish(self, species_key):
        for i in range(len(self.fishes) - 1, -1, -1):
            f = self.fishes[i]
            if f.species_key == species_key:
                removed = self.fishes.pop(i)
                if species_key == "custom" and getattr(removed, "record_id", None):
                    self.custom_fish_records = [
                        r for r in self.custom_fish_records if r.get("id") != removed.record_id
                    ]
                    self._save_all_custom_fishes()
                self._set_status(f"已移除 1 条，剩余 {len(self.fishes)} 条")
                return

    def _remove_all_species(self, species_key):
        before = len(self.fishes)
        self.fishes = [f for f in self.fishes if f.species_key != species_key]
        if species_key == "custom":
            self.custom_fish_records = []
            self._save_all_custom_fishes()
        diff = before - len(self.fishes)
        if diff > 0:
            self._set_status(f"已清空 {diff} 条鱼")

    def spawn_surface_ripple(self, nx, nz, max_life=1.15):
        if len(self.surface_ripples) < 18:
            self.surface_ripples.append([max(0.06, min(0.94, nx)), max(0.08, min(0.92, nz)), 2.0, max_life, max_life])

    def spawn_food_at_canvas(self, cx, cy):
        nx, ny, nz = self.box.screen_to_tank(cx, cy, default_z=random.uniform(0.18, 0.72))
        for _ in range(random.randint(2, 4)):
            self.foods.append(
                FoodPellet(
                    max(0.05, min(0.95, nx + random.uniform(-0.02, 0.02))),
                    ny,
                    max(0.08, min(0.92, nz + random.uniform(-0.04, 0.04))),
                )
            )
        sx, sy, _ = self.box.project(nx, ny, nz)
        self.ripples.append([sx, sy, 1.0, 0.45])
        self.spawn_surface_ripple(nx, nz, max_life=1.25)

    def toggle_drawer(self, open_state=None):
        self.drawer_open = (not self.drawer_open) if open_state is None else open_state
        if self.drawer_open:
            self.bridge.enter_interactive_mode()
        else:
            self.bridge.enter_wallpaper_mode()

    def screen_to_canvas(self, sx, sy):
        return sx / self.scale_x, sy / self.scale_y

    def _get_drawer_layout(self):
        panel_x = self.base_w - int(self.drawer_width * self.drawer_anim)
        tab_x = panel_x - self.tab_w
        tab_y = (self.base_h - self.tab_h) // 2
        tab_rect = pygame.Rect(tab_x, tab_y, self.tab_w, self.tab_h)
        panel_rect = pygame.Rect(panel_x, 0, self.drawer_width, self.base_h)

        cell_sz = 7
        grid_x = panel_x + 18
        grid_y = 35
        grid_rect = pygame.Rect(grid_x, grid_y, self.GRID_W * cell_sz, self.GRID_H * cell_sz)
        return tab_rect, panel_rect, grid_rect, cell_sz

    def _get_drawer_buttons(self, panel_x):
        btns = {}
        btns["tab_draw"] = pygame.Rect(panel_x + 18, 18, 68, 13)
        btns["tab_manage"] = pygame.Rect(panel_x + 90, 18, 69, 13)

        wheel_size = self.WHEEL_R * 2 + 1
        wheel_x = panel_x + 20
        wheel_y = 138
        btns["wheel"] = pygame.Rect(wheel_x, wheel_y, wheel_size, wheel_size)
        btns["vbar"] = pygame.Rect(wheel_x + wheel_size + 10, wheel_y + 12, 81, 10)
        btns["swatch"] = pygame.Rect(wheel_x + wheel_size + 10, wheel_y + 27, 81, 16)

        pal_x0 = panel_x + 18
        pal_y0 = 187
        btns["palette"] = []
        for idx in range(len(DRAW_PALETTE)):
            r, c = divmod(idx, 6)
            btns["palette"].append(pygame.Rect(pal_x0 + c * 24, pal_y0 + r * 12, 20, 9))

        y_tools = 212
        btns["brush"] = pygame.Rect(panel_x + 18, y_tools, 33, 12)
        btns["eraser"] = pygame.Rect(panel_x + 54, y_tools, 33, 12)
        btns["sample"] = pygame.Rect(panel_x + 90, y_tools, 33, 12)
        btns["clear"] = pygame.Rect(panel_x + 126, y_tools, 33, 12)

        y_sz = 226
        btns["size_0"] = pygame.Rect(panel_x + 18, y_sz, 44, 11)
        btns["size_1"] = pygame.Rect(panel_x + 66, y_sz, 44, 11)
        btns["size_2"] = pygame.Rect(panel_x + 114, y_sz, 45, 11)

        btns["launch"] = pygame.Rect(panel_x + 18, 239, 141, 14)

        btns["feed"] = pygame.Rect(panel_x + 18, 255, 45, 12)
        btns["clear_food"] = pygame.Rect(panel_x + 66, 255, 45, 12)
        btns["exit"] = pygame.Rect(panel_x + 114, 255, 45, 12)
        return btns

    def _build_wheel_surface(self):
        size = self.WHEEL_R * 2 + 1
        surf = pygame.Surface((size, size), pygame.SRCALPHA)
        c = self.WHEEL_R
        for y in range(size):
            for x in range(size):
                dx = x - c
                dy = y - c
                d = math.hypot(dx, dy)
                if d > self.WHEEL_R:
                    continue
                hue = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
                sat = min(1.0, d / self.WHEEL_R)
                r, g, b = colorsys.hsv_to_rgb(hue, sat, 1.0)
                surf.set_at((x, y), (int(r * 255), int(g * 255), int(b * 255), 255))
        return surf

    def _sync_custom_color(self):
        r, g, b = colorsys.hsv_to_rgb(self.wheel_h, self.wheel_s, self.wheel_v)
        self.custom_color = (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))

    def _pick_wheel_color(self, cx, cy, wheel_rect):
        dx = cx - wheel_rect.centerx
        dy = cy - wheel_rect.centery
        d = math.hypot(dx, dy)
        self.wheel_h = (math.atan2(dy, dx) / (2 * math.pi)) % 1.0
        self.wheel_s = min(1.0, d / self.WHEEL_R)
        self._sync_custom_color()
        self.using_custom_color = True
        self.tool_mode = "brush"

    def _pick_brightness(self, cx, vbar):
        t = (cx - vbar.x) / max(1, vbar.width - 1)
        self.wheel_v = max(0.08, min(1.0, t))
        self._sync_custom_color()
        self.using_custom_color = True
        self.tool_mode = "brush"

    def _select_palette_color(self, idx):
        self.selected_color_idx = idx
        self.using_custom_color = False
        self.tool_mode = "brush"
        r, g, b = DRAW_PALETTE[idx][1]
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        self.wheel_h, self.wheel_s, self.wheel_v = h, s, v
        self._sync_custom_color()

    def _current_paint_color(self):
        if self.tool_mode == "eraser":
            return None
        if self.using_custom_color:
            return self.custom_color
        return DRAW_PALETTE[self.selected_color_idx][1]

    def _paint_line(self, c0, c1, color):
        x0, y0 = c0
        x1, y1 = c1
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        while True:
            if 0 <= x0 < self.GRID_W and 0 <= y0 < self.GRID_H:
                self.grid[y0][x0] = color
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def handle_events(self):
        f2_global = self.bridge.poll_f2_toggle()
        if f2_global:
            self.toggle_drawer()

        if not self.drawer_open:
            desktop_click = self.bridge.poll_desktop_left_click()
            if desktop_click is not None:
                cx, cy = self.screen_to_canvas(*desktop_click)
                tab_rect, _, _, _ = self._get_drawer_layout()
                if tab_rect.inflate(6, 6).collidepoint(cx, cy):
                    self.toggle_drawer(True)
                else:
                    self.spawn_food_at_canvas(cx, cy)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F2 and not self.bridge.is_windows:
                    self.toggle_drawer()
                elif event.key == pygame.K_ESCAPE:
                    if self.drawer_open:
                        self.toggle_drawer(False)
                    else:
                        self.running = False
            elif event.type == pygame.MOUSEBUTTONDOWN:
                cx, cy = self.screen_to_canvas(*event.pos)
                tab_rect, panel_rect, grid_rect, cell_sz = self._get_drawer_layout()

                if event.button == 1:
                    if tab_rect.inflate(4, 4).collidepoint(cx, cy):
                        self.toggle_drawer()
                        continue

                    if self.drawer_open and panel_rect.collidepoint(cx, cy):
                        self._handle_drawer_click(cx, cy, panel_rect.x, grid_rect, cell_sz)
                    elif not self.bridge.embedded:
                        self.spawn_food_at_canvas(cx, cy)

                elif event.button == 3 and self.drawer_open and self.drawer_tab == "draw" and grid_rect.collidepoint(cx, cy):
                    gx = int((cx - grid_rect.x) // cell_sz)
                    gy = int((cy - grid_rect.y) // cell_sz)
                    self.last_paint_cell = (gx, gy)
                    self._paint_line((gx, gy), (gx, gy), None)

            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button in (1, 3):
                    self.last_paint_cell = None
                    self.wheel_dragging = False
                    self.vbar_dragging = False

        if self.drawer_open and self.drawer_anim > 0.85 and self.drawer_tab == "draw":
            m_btns = pygame.mouse.get_pressed(3)
            if m_btns[0] or m_btns[2]:
                cx, cy = self.screen_to_canvas(*pygame.mouse.get_pos())
                _, panel_rect, grid_rect, cell_sz = self._get_drawer_layout()
                btns = self._get_drawer_buttons(panel_rect.x)
                if m_btns[0] and self.wheel_dragging:
                    self._pick_wheel_color(cx, cy, btns["wheel"])
                elif m_btns[0] and self.vbar_dragging:
                    self._pick_brightness(cx, btns["vbar"])
                elif grid_rect.collidepoint(cx, cy):
                    gx = int((cx - grid_rect.x) // cell_sz)
                    gy = int((cy - grid_rect.y) // cell_sz)
                    paint_col = None if m_btns[2] else self._current_paint_color()
                    prev = self.last_paint_cell or (gx, gy)
                    self._paint_line(prev, (gx, gy), paint_col)
                    self.last_paint_cell = (gx, gy)
                else:
                    self.last_paint_cell = None

    def _handle_drawer_click(self, cx, cy, panel_x, grid_rect, cell_sz):
        btns = self._get_drawer_buttons(panel_x)

        if btns["tab_draw"].collidepoint(cx, cy):
            self.drawer_tab = "draw"
            return
        if btns["tab_manage"].collidepoint(cx, cy):
            self.drawer_tab = "manage"
            self.wheel_dragging = False
            self.vbar_dragging = False
            return

        if self.drawer_tab == "manage":
            stats = self._get_species_stats()
            y0 = 42
            for idx, (sp_key, _name, _cnt, _spr) in enumerate(stats):
                ry = y0 + idx * 28
                btn_del1 = pygame.Rect(panel_x + 104, ry + 5, 22, 14)
                btn_delall = pygame.Rect(panel_x + 129, ry + 5, 30, 14)
                if btn_del1.collidepoint(cx, cy):
                    self._remove_one_fish(sp_key)
                    return
                if btn_delall.collidepoint(cx, cy):
                    self._remove_all_species(sp_key)
                    return

            btn_clear_custom = pygame.Rect(panel_x + 18, 228, 141, 16)
            if btn_clear_custom.collidepoint(cx, cy):
                self._remove_all_species("custom")
                return
            if btns["exit"].collidepoint(cx, cy):
                self.running = False
            return

        if grid_rect.collidepoint(cx, cy):
            gx = int((cx - grid_rect.x) // cell_sz)
            gy = int((cy - grid_rect.y) // cell_sz)
            paint_col = self._current_paint_color()
            self.last_paint_cell = (gx, gy)
            self._paint_line((gx, gy), (gx, gy), paint_col)
            return

        w_rect = btns["wheel"]
        if math.hypot(cx - w_rect.centerx, cy - w_rect.centery) <= self.WHEEL_R + 3:
            self.wheel_dragging = True
            self._pick_wheel_color(cx, cy, w_rect)
            return

        if btns["vbar"].inflate(4, 6).collidepoint(cx, cy):
            self.vbar_dragging = True
            self._pick_brightness(cx, btns["vbar"])
            return

        for idx, rect in enumerate(btns["palette"]):
            if rect.collidepoint(cx, cy):
                self._select_palette_color(idx)
                return

        if btns["brush"].collidepoint(cx, cy):
            self.tool_mode = "brush"
        elif btns["eraser"].collidepoint(cx, cy):
            self.tool_mode = "eraser"
        elif btns["sample"].collidepoint(cx, cy):
            self._load_sample_to_grid()
            self._set_status("已载入示例小鱼模板")
        elif btns["clear"].collidepoint(cx, cy):
            self.grid = [[None for _ in range(self.GRID_W)] for _ in range(self.GRID_H)]
            self._set_status("画板已清空")
        elif btns["size_0"].collidepoint(cx, cy):
            self.custom_size_idx = 0
        elif btns["size_1"].collidepoint(cx, cy):
            self.custom_size_idx = 1
        elif btns["size_2"].collidepoint(cx, cy):
            self.custom_size_idx = 2
        elif btns["launch"].collidepoint(cx, cy):
            scale = 1 if self.custom_size_idx == 0 else 2
            sprite = build_sprite_from_grid(self.grid, scale=scale)
            if sprite is None:
                self._set_status("请先在画板中绘制小鱼！")
            else:
                if self.custom_size_idx == 2:
                    sprite = pygame.transform.scale(
                        sprite, (int(sprite.get_width() * 1.25), int(sprite.get_height() * 1.25))
                    )
                rec_id = uuid.uuid4().hex
                rec = {"id": rec_id, "scale": scale, "grid": [row[:] for row in self.grid]}
                self.custom_fish_records.append(rec)
                self._save_all_custom_fishes()
                self._spawn_custom_fish_entity(sprite, effect=True, record_id=rec_id)
                self._set_status("小鱼已投入赛博鱼缸！")
        elif btns["feed"].collidepoint(cx, cy):
            for _ in range(5):
                nx, nz = random.uniform(0.15, 0.75), random.uniform(0.15, 0.85)
                self.foods.append(FoodPellet(nx, self.box.WATER_LINE_NY + 0.04, nz))
                self.spawn_surface_ripple(nx, nz, max_life=1.1)
        elif btns["clear_food"].collidepoint(cx, cy):
            self.foods.clear()
        elif btns["exit"].collidepoint(cx, cy):
            self.running = False

    def _set_status(self, text):
        self.status_hint = text
        self.status_timer = 2.5

    def update(self, dt):
        self.elapsed += dt
        if self.status_timer > 0:
            self.status_timer = max(0.0, self.status_timer - dt)

        target_anim = 1.0 if self.drawer_open else 0.0
        self.drawer_anim += (target_anim - self.drawer_anim) * min(1.0, dt * 14.0)
        if abs(target_anim - self.drawer_anim) < 0.005:
            self.drawer_anim = target_anim

        self.air_timer -= dt
        if self.air_timer <= 0 and len(self.bubbles) < 55:
            self.air_timer = random.uniform(0.18, 0.34)
            anx, anz = random.choice(self.air_stones)
            self.bubbles.append(Bubble(anx + random.uniform(-0.012, 0.012), anz))

        for m in self.motes:
            m.update(dt, self.elapsed)

        self.foods = [f for f in self.foods if f.update(dt, self.elapsed)]

        # 气泡破面时在水面梯形产生透视涟漪环
        alive_bubbles = []
        for b in self.bubbles:
            if b.update(dt, self.elapsed):
                alive_bubbles.append(b)
            elif random.random() < 0.55:
                self.spawn_surface_ripple(b.nx, b.nz, max_life=0.95)
        self.bubbles = alive_bubbles

        self.sparkles = [s for s in self.sparkles if s.update(dt)]

        new_ripples = []
        for rp in self.ripples:
            rp[2] += 28.0 * dt
            rp[3] -= dt
            if rp[3] > 0:
                new_ripples.append(rp)
        self.ripples = new_ripples

        new_surf_ripples = []
        for sr in self.surface_ripples:
            sr[2] += 19.0 * dt
            sr[3] -= dt
            if sr[3] > 0:
                new_surf_ripples.append(sr)
        self.surface_ripples = new_surf_ripples

        for sw in self.seaweeds:
            sw.update(dt, self.elapsed, self.fishes, self.box)

        for fish in self.fishes:
            fish.update(dt, self.fishes, self.foods, self.box, self.sparkles, self.bubbles)

    # -----------------------------------------------------------------------
    # 分层精致渲染
    # -----------------------------------------------------------------------
    def _draw_bounced_air_caustics(self, surf, wl_y):
        """在水线上方干燥墙壁投射微弱晃动的水波反光条与薄雾水汽。"""
        fx = self.fx_layer
        fx.fill((0, 0, 0, 0))
        wl = self.box.WATER_LINE_NY
        for nz in (0.28, 0.56, 0.84):
            lx, ly, _ = self.box.project(0.0, wl - 0.03, nz)
            rx, ry, _ = self.box.project(1.0, wl - 0.03, nz)
            shift = int(math.sin(self.elapsed * 2.1 + nz * 6.0) * 3)
            pygame.draw.line(fx, (104, 236, 228, 24), (int(lx) + 2, int(ly) + shift), (int(lx) + 12, int(ly) + shift - 2), 1)
            pygame.draw.line(fx, (72, 188, 226, 14), (int(rx) - 10, int(ry) - shift), (int(rx) - 2, int(ry) - shift - 1), 1)
        pygame.draw.rect(fx, (68, 208, 222, 10), (self.WALL_T, max(0, int(wl_y) - 7), self.base_w - self.WALL_T * 2, 7))
        surf.blit(fx, (0, 0))

    def _draw_god_rays(self, surf, wl_y):
        """色相偏移渐隐丁达尔光束：浅水处偏亮薄荷青，深水底部按光谱吸收偏冷青蓝。"""
        fx = self.fx_layer
        fx.fill((0, 0, 0, 0))
        y_start = int(wl_y)
        y_end = self.base_h - self.WALL_T
        bands = 7
        span_y = max(1.0, y_end - y_start)
        for i in range(4):
            base_top_x = self.base_w * (0.14 + i * 0.20) + math.sin(self.elapsed * 0.45 + i * 1.5) * 12
            top_w = 18 + (i % 2) * 12
            skew = 48 + i * 5 + math.sin(self.elapsed * 0.35 + i) * 7
            spread = 32
            core_alpha = 20 if i % 2 == 0 else 14
            for b in range(bands):
                t0 = b / bands
                t1 = (b + 1) / bands
                y0 = int(y_start + t0 * span_y)
                y1 = int(y_start + t1 * span_y)
                fade = (1.0 - t0 * 0.85) ** 1.3
                a = max(1, int(core_alpha * fade))
                ray_col = lerp_rgb((155, 250, 242), (82, 206, 236), t0)
                x0_l = int(base_top_x + skew * t0 - spread * 0.2 * t0)
                x0_r = int(base_top_x + top_w + skew * t0 + spread * 0.8 * t0)
                x1_l = int(base_top_x + skew * t1 - spread * 0.2 * t1)
                x1_r = int(base_top_x + top_w + skew * t1 + spread * 0.8 * t1)
                pygame.draw.polygon(fx, (*ray_col, a), [(x0_l, y0), (x0_r, y0), (x1_r, y1), (x1_l, y1)])
                cx0 = (x0_l + x0_r) // 2
                cx1 = (x1_l + x1_r) // 2
                hw0 = max(2, (x0_r - x0_l) // 4)
                hw1 = max(2, (x1_r - x1_l) // 4)
                core_col = lerp_rgb((210, 255, 248), (140, 230, 245), t0)
                pygame.draw.polygon(
                    fx,
                    (*core_col, max(1, a // 2)),
                    [(cx0 - hw0, y0), (cx0 + hw0, y0), (cx1 + hw1, y1), (cx1 - hw1, y1)],
                )
        surf.blit(fx, (0, 0))

    def _draw_water_surface_plane(self, surf, wl):
        """
        实时水面逐行扫描线倒影（参考《王国：两位君主》）：
          1. 色相偏移水面基底 + 顶灯全反射光池
          2. 水晶与发光水草梢端的柔和色彩光带反射
          3. 游近水面的鱼儿上下翻转倒影（保留彩色辨识度与透明通道）
          4. 近水面气泡与鱼食镜像光点
          5. 逐行正弦波横向像素偏移（Scanline Offset）+ 严格梯形遮罩裁剪
          6. 双向交叉透视波光条纹与精确梯形裁剪的气泡破面涟漪环
        """
        rr = self.refl_raw
        rd = self.refl_distort
        rr.fill((0, 0, 0, 0))
        rd.fill((0, 0, 0, 0))
        y0 = self.refl_y0

        # A) 色相偏移水面基底 + 顶灯镜面亮带
        rr.blit(self.water_base_plane, (0, 0))

        lamp_l = self.box.project(0.22, wl, 0.28)[:2]
        lamp_r = self.box.project(0.78, wl, 0.28)[:2]
        lamp_bl = self.box.project(0.16, wl, 0.66)[:2]
        lamp_br = self.box.project(0.84, wl, 0.66)[:2]
        lamp_pts = [
            (int(lamp_l[0]), int(lamp_l[1]) - y0),
            (int(lamp_r[0]), int(lamp_r[1]) - y0),
            (int(lamp_br[0]), int(lamp_br[1]) - y0),
            (int(lamp_bl[0]), int(lamp_bl[1]) - y0),
        ]
        pygame.draw.polygon(rr, (132, 248, 242, 34), lamp_pts)
        core_l = self.box.project(0.26, wl, 0.44)[:2]
        core_r = self.box.project(0.74, wl, 0.44)[:2]
        cy_core = max(0, min(self.refl_h - 1, int(core_l[1]) - y0))
        pygame.draw.line(rr, (216, 255, 248, 62), (int(core_l[0]), cy_core), (int(core_r[0]), cy_core), 2)

        # B) 水晶与发光水草梢端的柔和色彩反射
        for cr in self.crystals:
            cx, _, sc = self.box.project(cr.nx, wl, cr.nz)
            rx = int(cx)
            rw = max(6, int(14 * sc))
            pulse = 0.65 + 0.35 * math.sin(self.elapsed * 2.4 + cr.phase)
            col_a = (*cr.c_light, int(24 * pulse * (1.0 - cr.nz * 0.28)))
            ry_end = self.refl_h - 1
            ry_start = max(2, ry_end - int(11 * sc))
            pygame.draw.polygon(
                rr,
                col_a,
                [(rx - rw // 2, ry_end), (rx + rw // 2, ry_end), (rx + rw // 4, ry_start), (rx - rw // 4, ry_start)],
            )

        for sw in self.seaweeds:
            if not sw.glow_tip:
                continue
            tx, ty = sw.points[-1]
            _, wl_y_z, _ = self.box.project(sw.nx, wl, sw.nz)
            dist = max(0.0, ty - wl_y_z)
            if dist < 56.0:
                fade = 1.0 - dist / 56.0
                ly = max(1, min(self.refl_h - 2, int(wl_y_z - dist * 0.16) - y0))
                pygame.draw.line(rr, (*sw.color_tip, int(52 * fade)), (int(tx) - 2, ly), (int(tx) + 2, ly), 1)

        # C) 鱼儿实时上下翻转倒影（按深度由远到近排序绘制，保持鱼种配色清晰可读）
        upper_fishes = [f for f in self.fishes if f.ny <= 0.68]
        upper_fishes.sort(key=lambda f: -f.nz)
        for fh in upper_fishes:
            sx, sy, _ = self.box.project(fh.nx, fh.ny, fh.nz)
            _, wl_y_z, _ = self.box.project(fh.nx, wl, fh.nz)
            dist_px = max(0.0, sy - wl_y_z)
            if dist_px > 76.0:
                continue

            fade = (1.0 - dist_px / 76.0) ** 1.25
            ref_alpha = max(22, min(172, int(fade * 168 * (1.0 - fh.nz * 0.20))))
            src = fh.refl_r if fh.facing >= 0 else fh.refl_l
            scale_factor = 0.54 + 0.64 * (1.0 - fh.nz)
            w = max(4, int(round(src.get_width() * scale_factor * 1.05)))
            h = max(3, int(round(src.get_height() * scale_factor * 0.58)))
            scaled = pygame.transform.scale(src, (w, h))
            tinted = tint_surface_keep_alpha(scaled, (212, 246, 250), ref_alpha)

            # 仰视水面全反射投影：鱼越深，倒影在透视梯形内越靠近前上方
            ref_cy = wl_y_z - dist_px * 0.24 - h * 0.28
            if ref_cy < y0 + 1:
                ref_cy = y0 + 1 + h * 0.20
            local_x = int(round(sx - w * 0.5))
            local_y = int(round(ref_cy - y0 - h * 0.5))
            bob = int(round(math.sin(fh.tail_phase * 0.45) * 0.5))
            rr.blit(tinted, (local_x, local_y - bob))

        # D) 近水面气泡与鱼食的镜像微点
        for bb in self.bubbles:
            if bb.ny < 0.48:
                bx, by, _ = self.box.project(bb.nx, bb.ny, bb.nz)
                _, wl_y_z, _ = self.box.project(bb.nx, wl, bb.nz)
                dist = max(0.0, by - wl_y_z)
                ry = int(round(wl_y_z - dist * 0.22)) - y0
                rx = int(round(bx))
                if 0 <= rx < self.base_w - 1 and 0 <= ry < self.refl_h:
                    a = int(130 * (1.0 - (bb.ny - wl) / 0.23))
                    rr.set_at((rx, ry), (218, 255, 250, max(20, min(140, a))))
        for fd in self.foods:
            if fd.ny < 0.44:
                fx_p, fy_p, _ = self.box.project(fd.nx, fd.ny, fd.nz)
                _, wl_y_z, _ = self.box.project(fd.nx, wl, fd.nz)
                dist = max(0.0, fy_p - wl_y_z)
                ry = int(round(wl_y_z - dist * 0.22)) - y0
                rx = int(round(fx_p))
                if 0 <= rx < self.base_w and 0 <= ry < self.refl_h:
                    rr.set_at((rx, ry), (*fd.color, 118))

        # E) 逐行扫描线正弦波横向像素偏移（越靠近前玻璃边界晃动越收敛）
        for ry in range(self.refl_h):
            row_t = ry / max(1.0, self.refl_h - 1)
            amp = 0.75 + 1.55 * math.sin(row_t * math.pi)
            dx = int(round((math.sin(ry * 0.95 + self.elapsed * 3.8) * 0.72
                            + math.cos(ry * 1.45 - self.elapsed * 2.5) * 0.42) * amp))
            rd.blit(rr, (dx, ry), area=pygame.Rect(0, ry, self.base_w, 1))

        # 精确裁剪到水面透视梯形内，绝不泄漏到干墙或厚玻璃切面
        rd.blit(self.water_trap_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surf.blit(rd, (0, y0))

        # F) 双向交叉透视波光条纹与精确梯形裁剪的气泡破面涟漪环
        for nz in (0.14, 0.30, 0.46, 0.64, 0.82):
            p1x, p1y, _ = self.box.project(0.04, wl, nz)
            p2x, _, _ = self.box.project(0.96, wl, nz)
            y_i = int(p1y)
            if not (0 <= y_i < self.base_h):
                continue
            col_hi = lerp_rgb((196, 255, 248), (74, 212, 224), nz * 0.62)
            step = 5 if nz < 0.5 else 6
            for x in range(int(p1x), int(p2x), step):
                w1 = math.sin(x * 0.13 + self.elapsed * 2.1 + nz * 5.2)
                w2 = math.cos(x * 0.09 - self.elapsed * 1.4 + nz * 8.0)
                if w1 + w2 > 0.78:
                    seg = 4 if nz < 0.4 else 3
                    pygame.draw.line(surf, col_hi, (x, y_i), (min(int(p2x), x + seg), y_i), 1)

        if self.surface_ripples:
            rr.fill((0, 0, 0, 0))
            for nx, nz, rad, life, max_life in self.surface_ripples:
                sx, sy, sc = self.box.project(nx, wl, nz)
                rw = max(4, int(rad * sc))
                rh = max(2, int(rw * 0.24))
                alpha = max(14, int(130 * (life / max(0.01, max_life))))
                pygame.draw.ellipse(
                    rr,
                    (206, 255, 248, alpha),
                    (int(sx - rw // 2), int(sy - y0 - rh // 2), rw, rh),
                    1,
                )
            rr.blit(self.water_trap_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            surf.blit(rr, (0, y0))

        # 左右湿壁水线紧下方的全反射亮边
        for nz_a, nz_b in ((0.06, 0.28), (0.38, 0.62), (0.72, 0.94)):
            lx0, ly0, _ = self.box.project(0.0, wl + 0.015, nz_a)
            lx1, ly1, _ = self.box.project(0.0, wl + 0.015, nz_b)
            pygame.draw.line(surf, (132, 244, 242), (int(lx0), int(ly0)), (int(lx1), int(ly1)), 1)
            rx0, ry0, _ = self.box.project(1.0, wl + 0.015, nz_a)
            rx1, ry1, _ = self.box.project(1.0, wl + 0.015, nz_b)
            pygame.draw.line(surf, (58, 174, 206), (int(rx0), int(ry0)), (int(rx1), int(ry1)), 1)

    def _draw_sand_caustics(self, surf):
        """砂床上随时间交织流动的薄荷青/海青像素焦散光网。"""
        fx = self.fx_layer
        fx.fill((0, 0, 0, 0))
        for i in range(9):
            cnx = ((i + 0.5) / 9.0) + math.sin(self.elapsed * 0.72 + i * 1.7) * 0.045
            cnz = 0.22 + (i % 3) * 0.27 + math.cos(self.elapsed * 0.58 + i * 1.3) * 0.06
            cx, cy, sc = self.box.project(cnx, 1.0, cnz)
            cw = max(10, int((24 + math.sin(self.elapsed * 2.0 + i) * 6) * sc))
            ch = max(3, int(4.5 * sc))
            ix, iy = int(cx), int(cy)
            pygame.draw.ellipse(fx, (118, 250, 236, 26), (ix - cw // 2, iy - ch // 2, cw, ch), 1)
            pygame.draw.ellipse(fx, (68, 205, 232, 14), (ix - cw // 3, iy - ch // 4, max(4, cw * 2 // 3), max(2, ch // 2)))
        surf.blit(fx, (0, 0))

    def _draw_front_meniscus(self, surf, wl_y):
        """前壁厚玻璃内侧多层弯月面：两端毛细上翘，且当浅层鱼贴近玻璃游过时带柔和色相透光。"""
        y0 = int(round(wl_y))
        t = self.WALL_T
        w = self.base_w
        h = self.base_h

        local_glints = []
        for fh in self.fishes:
            if fh.ny < 0.44 and fh.nz < 0.50 and fh.glow_color:
                sx, _, _ = self.box.project(fh.nx, self.box.WATER_LINE_NY, fh.nz)
                local_glints.append((int(sx), fh.glow_color))

        for x in range(t, w - t):
            dist_edge = min(x - t, (w - t - 1) - x)
            curl = -2 if dist_edge < 3 else (-1 if dist_edge < 10 else 0)
            wave = math.sin(x * 0.065 + self.elapsed * 2.2) * 0.8 + math.cos(x * 0.14 - self.elapsed * 1.5) * 0.45
            wy = int(round(y0 + curl + wave))
            if 1 <= wy < h - 2:
                top_c = (224, 255, 248) if ((x // 3) % 4 == 0 or dist_edge < 6) else (118, 242, 238)
                for gx, gcol in local_glints:
                    if abs(x - gx) < 9:
                        top_c = lerp_rgb(top_c, gcol, 0.35 * (1.0 - abs(x - gx) / 9.0))
                surf.set_at((x, wy), top_c)
                surf.set_at((x, wy + 1), (36, 186, 206) if (x % 2 == 0) else (62, 218, 224))
                if wy + 2 < h - t:
                    surf.set_at((x, wy + 2), (12, 74, 114))

    def _draw_wet_glass_glints(self, surf, wl_y):
        """左右厚玻璃内壁与底板边缘缓慢移动的全反射高光脉冲，以及贴壁微气泡。"""
        w, h, t = self.base_w, self.base_h, self.WALL_T
        gy_l = int(wl_y + 12 + ((self.elapsed * 24.0) % max(20, h - wl_y - 34)))
        for k in range(10):
            yy = gy_l + k
            if wl_y <= yy < h - t - 2:
                surf.set_at((t - 1, yy), (228, 255, 248))
        gx_b = int(t + 16 + ((self.elapsed * 32.0) % max(30, w - t * 2 - 48)))
        for k in range(18):
            xx = gx_b + k
            if t <= xx < w - t:
                surf.set_at((xx, h - t + 1), (186, 255, 244))
        for bx, by, ph in self.wall_micro_bubbles:
            if 0 <= bx < w - 1 and 0 <= by < h - 1:
                pulse = math.sin(self.elapsed * 1.4 + ph)
                surf.set_at((bx, by), (218, 255, 248) if pulse > 0.2 else (122, 222, 236))

    def render(self):
        c = self.canvas
        c.blit(self.bg_surface, (0, 0))

        wl = self.box.WATER_LINE_NY
        wl_y = self.box.project(0.0, wl, 0.0)[1]

        # 1) 水线上方壁面的晃动反光 + 水汽
        self._draw_bounced_air_caustics(c, wl_y)

        # 2) 色相偏移渐隐丁达尔光束
        self._draw_god_rays(c, wl_y)

        # 3) 水面实时逐行扫描线倒影 + 顶灯反射 + 透视涟漪环
        self._draw_water_surface_plane(c, wl)

        # 4) 砂床动态焦散光网
        self._draw_sand_caustics(c)

        # 5) 按深度 nz 从远(1.0)到近(0.0)排序绘制水下 3D 物体，并插入靛青景深水雾层
        draw_list = []
        for cr in self.crystals:
            draw_list.append((cr.nz, 0, cr))
        for sw in self.seaweeds:
            draw_list.append((sw.nz, 1, sw))
        for fd in self.foods:
            draw_list.append((fd.nz, 2, fd))
        for bb in self.bubbles:
            draw_list.append((bb.nz, 3, bb))
        for fh in self.fishes:
            draw_list.append((fh.nz, 4, fh))
        for mt in self.motes:
            draw_list.append((mt.nz, 5, mt))

        draw_list.sort(key=lambda item: (-item[0], item[1]))
        haze_drawn = False
        for nz, kind, obj in draw_list:
            if (not haze_drawn) and nz < 0.56:
                self.fx_layer.fill((0, 0, 0, 0))
                pygame.draw.rect(
                    self.fx_layer,
                    (14, 44, 86, 18),
                    (self.WALL_T, int(wl_y), self.base_w - self.WALL_T * 2, self.base_h - self.WALL_T - int(wl_y)),
                )
                c.blit(self.fx_layer, (0, 0))
                haze_drawn = True

            if kind == 0:
                obj.draw(c, self.box, self.elapsed)
            elif kind == 1:
                obj.draw(c)
            elif kind in (2, 3, 4):
                obj.draw(c, self.box)
            elif kind == 5:
                obj.draw(c, self.box, self.elapsed)

        for sp in self.sparkles:
            sp.draw(c)
        for rp in self.ripples:
            pygame.draw.circle(c, (64, 240, 238), (int(rp[0]), int(rp[1])), max(1, int(rp[2])), 1)

        # 6) 前壁砂床剖面 + 多层弯月面水线（带浅水鱼贴壁微光）
        c.blit(self.substrate_strip, (0, 0))
        self._draw_front_meniscus(c, wl_y)

        # 7) 全屏色相偏移厚玻璃切面、折射偏移反光带、冷凝水珠 + 动态内壁流动高光
        c.blit(self.glass_overlay, (0, 0))
        self._draw_wet_glass_glints(c, wl_y)

        # 右侧卷栏标签
        tab_rect, panel_rect, grid_rect, cell_sz = self._get_drawer_layout()
        pygame.draw.rect(c, (12, 18, 42), tab_rect)
        pygame.draw.rect(c, (0, 235, 255), tab_rect, 1)
        arrow_x = tab_rect.centerx
        arrow_y = tab_rect.centery
        if self.drawer_open:
            pygame.draw.polygon(c, (0, 245, 255), [(arrow_x - 2, arrow_y - 4), (arrow_x + 3, arrow_y), (arrow_x - 2, arrow_y + 4)])
        else:
            pygame.draw.polygon(c, (0, 245, 255), [(arrow_x + 2, arrow_y - 4), (arrow_x - 3, arrow_y), (arrow_x + 2, arrow_y + 4)])

        if self.drawer_anim > 0.02:
            panel_surf = pygame.Surface((panel_rect.width, panel_rect.height), pygame.SRCALPHA)
            panel_surf.fill((10, 14, 34, 235))
            c.blit(panel_surf, (panel_rect.x, 0))
            pygame.draw.line(c, (0, 235, 255), (panel_rect.x, 0), (panel_rect.x, self.base_h), 1)

            btns = self._get_drawer_buttons(panel_rect.x)
            for tkey, active in (("tab_draw", self.drawer_tab == "draw"), ("tab_manage", self.drawer_tab == "manage")):
                tr = btns[tkey]
                pygame.draw.rect(c, (0, 120, 155) if active else (22, 32, 58), tr)
                pygame.draw.rect(c, (0, 245, 255) if active else (65, 95, 138), tr, 1)

            if self.drawer_tab == "manage":
                stats = self._get_species_stats()
                y0 = 42
                for idx, (_sp_key, _name, _cnt, spr) in enumerate(stats):
                    ry = y0 + idx * 28
                    row_rect = pygame.Rect(panel_rect.x + 18, ry, 141, 24)
                    pygame.draw.rect(c, (16, 24, 48), row_rect)
                    pygame.draw.rect(c, (45, 78, 118), row_rect, 1)
                    if spr is not None:
                        tw = min(18, spr.get_width())
                        th = min(12, spr.get_height())
                        thumb = pygame.transform.scale(spr, (tw, th))
                        c.blit(thumb, (row_rect.x + 4, row_rect.centery - th // 2))
                    btn_del1 = pygame.Rect(panel_rect.x + 104, ry + 5, 22, 14)
                    btn_delall = pygame.Rect(panel_rect.x + 129, ry + 5, 30, 14)
                    pygame.draw.rect(c, (90, 42, 62), btn_del1)
                    pygame.draw.rect(c, (255, 110, 145), btn_del1, 1)
                    pygame.draw.rect(c, (130, 32, 65), btn_delall)
                    pygame.draw.rect(c, (255, 95, 145), btn_delall, 1)

                btn_cc = pygame.Rect(panel_rect.x + 18, 228, 141, 16)
                pygame.draw.rect(c, (125, 32, 72), btn_cc)
                pygame.draw.rect(c, (255, 110, 175), btn_cc, 1)
                pygame.draw.rect(c, (24, 34, 62), btns["exit"])
                pygame.draw.rect(c, (70, 100, 145), btns["exit"], 1)
            else:
                pygame.draw.rect(c, (16, 24, 50), grid_rect)
                for gy in range(self.GRID_H):
                    for gx in range(self.GRID_W):
                        rx = grid_rect.x + gx * cell_sz
                        ry = grid_rect.y + gy * cell_sz
                        col = self.grid[gy][gx]
                        if col is not None:
                            pygame.draw.rect(c, col, (rx, ry, cell_sz, cell_sz))
                        pygame.draw.rect(c, (28, 40, 72), (rx, ry, cell_sz, cell_sz), 1)
                pygame.draw.rect(c, (0, 220, 255), grid_rect, 1)

                w_rect = btns["wheel"]
                c.blit(self.wheel_surface, w_rect.topleft)
                pygame.draw.circle(c, (0, 220, 255), w_rect.center, self.WHEEL_R, 1)
                ind_ang = self.wheel_h * math.tau
                ind_r = self.wheel_s * self.WHEEL_R
                ix = int(round(w_rect.centerx + math.cos(ind_ang) * ind_r))
                iy = int(round(w_rect.centery + math.sin(ind_ang) * ind_r))
                pygame.draw.circle(c, (15, 20, 35), (ix, iy), 3, 1)
                pygame.draw.circle(c, (255, 255, 255), (ix, iy), 2, 1)

                vbar = btns["vbar"]
                for i in range(vbar.width):
                    t = i / max(1, vbar.width - 1)
                    rr, gg, bb = colorsys.hsv_to_rgb(self.wheel_h, self.wheel_s, max(0.08, t))
                    pygame.draw.line(
                        c,
                        (int(rr * 255), int(gg * 255), int(bb * 255)),
                        (vbar.x + i, vbar.y),
                        (vbar.x + i, vbar.bottom - 1),
                    )
                pygame.draw.rect(c, (0, 220, 255), vbar, 1)
                vx = vbar.x + int(round(self.wheel_v * (vbar.width - 1)))
                pygame.draw.line(c, (255, 255, 255), (vx, vbar.y - 1), (vx, vbar.bottom), 1)

                sw = btns["swatch"]
                cur_col = self.custom_color if self.using_custom_color else DRAW_PALETTE[self.selected_color_idx][1]
                pygame.draw.rect(c, cur_col, sw)
                bd_col = (255, 255, 255) if (self.using_custom_color and self.tool_mode == "brush") else (0, 220, 255)
                pygame.draw.rect(c, bd_col, sw, 1)

                for idx, rect in enumerate(btns["palette"]):
                    pygame.draw.rect(c, DRAW_PALETTE[idx][1], rect)
                    if (not self.using_custom_color) and idx == self.selected_color_idx and self.tool_mode == "brush":
                        pygame.draw.rect(c, (255, 255, 255), rect.inflate(2, 2), 1)

                for key in ("brush", "eraser", "sample", "clear", "size_0", "size_1", "size_2", "feed", "clear_food", "exit"):
                    r = btns[key]
                    active = (key == self.tool_mode) or (key == f"size_{self.custom_size_idx}")
                    bg_c = (0, 120, 155) if active else (24, 34, 62)
                    bd_c = (0, 245, 255) if active else (70, 100, 145)
                    pygame.draw.rect(c, bg_c, r)
                    pygame.draw.rect(c, bd_c, r, 1)

                lr = btns["launch"]
                pygame.draw.rect(c, (175, 35, 130), lr)
                pygame.draw.rect(c, (255, 120, 220), lr, 1)

        pygame.transform.scale(c, (self.screen_w, self.screen_h), self.display)
        self._render_hd_labels(tab_rect, panel_rect, grid_rect)
        if self.dcomp is not None:
            self.dcomp.present(self.display)
        else:
            pygame.display.flip()

    def _draw_text(self, text, font, color, cx, cy, center=True):
        surf = font.render(text, True, color)
        rect = surf.get_rect()
        if center:
            rect.center = (int(cx * self.scale_x), int(cy * self.scale_y))
        else:
            rect.topleft = (int(cx * self.scale_x), int(cy * self.scale_y))
        self.display.blit(surf, rect)

    def _render_hd_labels(self, tab_rect, panel_rect, grid_rect):
        self._draw_text("画", self.font_sm, (0, 245, 255), tab_rect.centerx, tab_rect.centery - 14)
        self._draw_text("鱼", self.font_sm, (0, 245, 255), tab_rect.centerx, tab_rect.centery + 14)

        if self.drawer_anim > 0.85:
            px = panel_rect.x
            self._draw_text("赛博鱼缸工坊", self.font_md, (0, 245, 255), px + 88, 9)

            btns = self._get_drawer_buttons(px)
            self._draw_text("绘鱼", self.font_sm, (255, 255, 255), btns["tab_draw"].centerx, btns["tab_draw"].centery)
            self._draw_text(
                f"鱼群 ({len(self.fishes)})",
                self.font_sm,
                (255, 255, 255),
                btns["tab_manage"].centerx,
                btns["tab_manage"].centery,
            )

            if self.drawer_tab == "manage":
                stats = self._get_species_stats()
                y0 = 42
                if not stats:
                    self._draw_text("鱼缸目前空空的", self.font_sm, (145, 185, 220), px + 88, 120)
                for idx, (_sp_key, name, cnt, _spr) in enumerate(stats):
                    ry = y0 + idx * 28
                    short_name = name.replace("赛博", "").replace("像素", "").replace("荧光纳米", "纳米")
                    self._draw_text(f"{short_name} ×{cnt}", self.font_sm, (215, 242, 255), px + 44, ry + 7, center=False)
                    self._draw_text("-1", self.font_sm, (255, 220, 230), px + 115, ry + 12)
                    self._draw_text("清空", self.font_sm, (255, 200, 220), px + 144, ry + 12)

                self._draw_text("清空全部自绘鱼", self.font_sm, (255, 235, 245), px + 88, 236)
                self._draw_text("退出", self.font_sm, (210, 240, 255), btns["exit"].centerx, btns["exit"].centery)
                if self.status_timer > 0 and self.status_hint:
                    self._draw_text(self.status_hint, self.font_sm, (255, 235, 100), px + 88, 212)
                return

            self._draw_text("亮度", self.font_sm, (145, 185, 220), btns["vbar"].centerx, btns["vbar"].y - 5)
            self._draw_text("当前色", self.font_sm, (180, 220, 240), btns["swatch"].centerx, btns["swatch"].centery)

            labels = {
                "brush": "画笔",
                "eraser": "橡皮",
                "sample": "示例",
                "clear": "清空",
                "size_0": "小型",
                "size_1": "中型",
                "size_2": "大型",
                "launch": "✨ 投入赛博鱼缸",
                "feed": "撒鱼食",
                "clear_food": "清鱼食",
                "exit": "退出",
            }
            for k, txt in labels.items():
                r = btns[k]
                col = (255, 255, 255) if k == "launch" else (210, 240, 255)
                self._draw_text(txt, self.font_sm, col, r.centerx, r.centery)

            if self.status_timer > 0 and self.status_hint:
                self._draw_text(self.status_hint, self.font_sm, (255, 235, 100), grid_rect.centerx, grid_rect.y + 8)

    def run(self):
        while self.running:
            dt = min(0.05, self.clock.tick(60) / 1000.0)
            self.handle_events()
            self.update(dt)
            self.render()
        pygame.quit()


if __name__ == "__main__":
    try:
        window_mode = "--window" in sys.argv
        app = CyberAquariumApp(force_window=window_mode)
        app.run()
    except Exception:
        err_log = os.path.join(get_app_dir(), "crash_log.txt")
        with open(err_log, "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(0, f"程序运行出错，详情已写入：\n{err_log}", "赛博像素鱼缸壁纸 - 错误", 0x10)
        raise
