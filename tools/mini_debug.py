# 開発用: プロセスをデバッガ下で起動し、例外（アドレス・コード）と DLL のロード位置を記録する。
#   python mini_debug.py <exe> <作業フォルダ> <ログ>
import ctypes, sys, struct
from ctypes import wintypes as W

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
DEBUG_ONLY_THIS_PROCESS = 2
DBG_CONTINUE = 0x00010002
DBG_EXCEPTION_NOT_HANDLED = 0x80010001


class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
                ("dwX", W.DWORD), ("dwY", W.DWORD), ("dwXSize", W.DWORD), ("dwYSize", W.DWORD),
                ("dwXCountChars", W.DWORD), ("dwYCountChars", W.DWORD), ("dwFillAttribute", W.DWORD),
                ("dwFlags", W.DWORD), ("wShowWindow", W.WORD), ("cbReserved2", W.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE), ("hStdError", W.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]


class DEBUG_EVENT(ctypes.Structure):
    _fields_ = [("dwDebugEventCode", W.DWORD), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD), ("pad", W.DWORD),
                ("u", ctypes.c_byte * 176)]


class WOW64_CONTEXT(ctypes.Structure):
    _fields_ = [("ContextFlags", W.DWORD), ("Dr", W.DWORD * 6), ("FloatSave", ctypes.c_byte * 112),
                ("SegGs", W.DWORD), ("SegFs", W.DWORD), ("SegEs", W.DWORD), ("SegDs", W.DWORD),
                ("Edi", W.DWORD), ("Esi", W.DWORD), ("Ebx", W.DWORD), ("Edx", W.DWORD), ("Ecx", W.DWORD), ("Eax", W.DWORD),
                ("Ebp", W.DWORD), ("Eip", W.DWORD), ("SegCs", W.DWORD), ("EFlags", W.DWORD), ("Esp", W.DWORD), ("SegSs", W.DWORD),
                ("Ext", ctypes.c_byte * 512)]


def read_mem(hp, addr, n):
    buf = ctypes.create_string_buffer(n)
    got = ctypes.c_size_t()
    k32.ReadProcessMemory(hp, ctypes.c_void_p(addr), buf, n, ctypes.byref(got))
    return buf.raw[:got.value]


def main(exe, cwd, logp):
    log = open(logp, "w", encoding="utf-8")
    si = STARTUPINFO(); si.cb = ctypes.sizeof(si)
    pi = PROCESS_INFORMATION()
    if exe.isdigit():  # 実行中のプロセスにアタッチ
        if not k32.DebugActiveProcess(int(exe)):
            raise SystemExit("attach failed %d" % ctypes.get_last_error())
        k32.DebugSetProcessKillOnExit(False)
        pi.hProcess = k32.OpenProcess(0x1F0FFF, False, int(exe))
    elif not k32.CreateProcessW(exe, None, None, None, False, DEBUG_ONLY_THIS_PROCESS, None, cwd, ctypes.byref(si), ctypes.byref(pi)):
        raise SystemExit("CreateProcess failed %d" % ctypes.get_last_error())
    ev = DEBUG_EVENT()
    threads = {pi.dwThreadId: pi.hThread}
    nexc = 0
    while True:
        k32.WaitForDebugEvent(ctypes.byref(ev), 0xFFFFFFFF)
        code = ev.dwDebugEventCode
        cont = DBG_CONTINUE
        raw = bytes(ev.u)
        if code == 1:  # EXCEPTION
            ecode, eflags = struct.unpack_from("<II", raw, 0)
            eaddr = struct.unpack_from("<Q", raw, 16)[0]
            nparam = struct.unpack_from("<I", raw, 24)[0]
            info = struct.unpack_from("<2Q", raw, 32) if nparam >= 2 else ()
            first = struct.unpack_from("<I", raw, 152)[0]
            if ecode not in (0x80000003, 0x4000001F, 0x406D1388, 0xE06D7363) or nexc < 3:
                line = "EXC %08x at %08x first=%d info=%s" % (ecode, eaddr, first, [hex(x) for x in info])
                ht = threads.get(ev.dwThreadId)
                if ht and ecode not in (0x80000003, 0x4000001F):
                    ctx = WOW64_CONTEXT(); ctx.ContextFlags = 0x10007
                    if k32.Wow64GetThreadContext(ctypes.c_void_p(ht), ctypes.byref(ctx)):
                        line += " eax=%08x ebx=%08x ecx=%08x edx=%08x esi=%08x edi=%08x ebp=%08x esp=%08x" % (
                            ctx.Eax, ctx.Ebx, ctx.Ecx, ctx.Edx, ctx.Esi, ctx.Edi, ctx.Ebp, ctx.Esp)
                        st = read_mem(ctypes.c_void_p(pi.hProcess), ctx.Esp, 64 * 4)
                        line += "\n  stack: " + " ".join("%08x" % v for v in struct.unpack("<%dI" % (len(st) // 4), st))
                print(line, file=log, flush=True)
            if ecode in (0x80000003, 0x4000001F):
                cont = DBG_CONTINUE
            else:
                cont = DBG_EXCEPTION_NOT_HANDLED
                nexc += 1
        elif code == 3:  # CREATE_PROCESS
            threads[ev.dwThreadId] = struct.unpack_from("<Q", raw, 16)[0]
        elif code == 2:  # CREATE_THREAD
            h = struct.unpack_from("<Q", raw, 0)[0]
            threads[ev.dwThreadId] = h
        elif code == 6:  # LOAD_DLL
            hf, base = struct.unpack_from("<QQ", raw, 0)
            namebuf = ctypes.create_unicode_buffer(512)
            name = ""
            if hf and k32.GetFinalPathNameByHandleW(ctypes.c_void_p(hf), namebuf, 512, 0):
                name = namebuf.value
            print("DLL %08x %s" % (base, name), file=log, flush=True)
        elif code == 5:  # EXIT_PROCESS
            print("EXIT %d" % struct.unpack_from("<I", raw, 0)[0], file=log, flush=True)
            k32.ContinueDebugEvent(ev.dwProcessId, ev.dwThreadId, W.DWORD(cont))
            break
        k32.ContinueDebugEvent(ev.dwProcessId, ev.dwThreadId, W.DWORD(cont))


main(*sys.argv[1:4])
