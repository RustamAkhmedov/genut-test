"""Speichergrenze für Kindprozesse, die fremde Inhalte verarbeiten (Prüfer, PDF-Vorprüfung).

    kind = speichergrenze.starten(ziel, (leitung, …), grenze=2 * 1024 ** 3)
    kind.prozess      # multiprocessing-Prozess (spawn): is_alive(), join(), kill(), exitcode
    kind.gestoppt     # True, wenn die Überwachung ihn wegen zu viel Speicher beendet hat

Linux begrenzt den Adressraum (RLIMIT_AS), Windows den zugesagten Speicher über ein Job-Objekt: Dort scheitert das
Belegen, in Python als MemoryError, in einer Bibliothek oft als Absturz. macOS setzt keine solche Grenze verlässlich
durch, deshalb misst dort ein Thread im Elternprozess und beendet das Kind. Dasselbe geschieht unter Linux und Windows,
wenn das System die Grenze nicht annimmt. Gemessen wird im Elternprozess, weil eine lange Rechnung im Kind den GIL hält.

Die Grenze setzt das Kind bei sich selbst und meldet seine eigene PID: Unter Windows kann `Process.pid` der Starter
(`venv\\Scripts\\python.exe`) sein. `ziel` läuft erst, wenn Grenze oder Überwachung stehen.
"""
from __future__ import annotations

import ctypes
import logging
import multiprocessing as mp
import os
import signal
import sys
import threading
from multiprocessing.connection import wait

_log = logging.getLogger("genut.speichergrenze")

TAKT = 0.02        # Sekunden zwischen zwei Messungen; bei 5 GB/s kommen höchstens rund 100 MB dazu
TAKT_RUHE = 1.0    # so oft schaut die Überwachung bei einem ruhenden Kind, ob es noch lebt


# ---------------------------------------------------------------- Strukturen (feste Breiten, auf jedem System prüfbar)

class _JobGrenzen(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION, der Teil JOBOBJECT_BASIC_LIMIT_INFORMATION steckt in einer eigenen Struktur."""

    class _Basis(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]

    _fields_ = [("Basis", _Basis), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _WinSpeicher(ctypes.Structure):
    """PROCESS_MEMORY_COUNTERS_EX"""
    _fields_ = [("cb", ctypes.c_uint32), ("PageFaultCount", ctypes.c_uint32),
                *((feld, ctypes.c_size_t) for feld in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                    "PrivateUsage"))]


class _MacNutzung(ctypes.Structure):
    """rusage_info_v0"""
    _fields_ = [("ri_uuid", ctypes.c_uint8 * 16),
                *((feld, ctypes.c_uint64) for feld in (
                    "ri_user_time", "ri_system_time", "ri_pkg_idle_wkups", "ri_interrupt_wkups", "ri_pageins",
                    "ri_wired_size", "ri_resident_size", "ri_phys_footprint", "ri_proc_start_abstime",
                    "ri_proc_exit_abstime"))]


# ---------------------------------------------------------------- Grenze im eigenen Prozess

_job = None   # Griff des Job-Objekts; bleibt offen, solange der Prozess lebt


def _job_setzen(grenze: int) -> None:
    global _job
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = ctypes.c_void_p
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    k.SetInformationJobObject.restype = ctypes.c_int
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetCurrentProcess.argtypes = []
    k.AssignProcessToJobObject.restype = ctypes.c_int
    k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]

    job = k.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    werte = _JobGrenzen()
    werte.Basis.LimitFlags = 0x100 | 0x200   # JOB_OBJECT_LIMIT_PROCESS_MEMORY, JOB_OBJECT_LIMIT_JOB_MEMORY
    werte.ProcessMemoryLimit = werte.JobMemoryLimit = grenze
    if (not k.SetInformationJobObject(job, 9, ctypes.byref(werte), ctypes.sizeof(werte))   # 9: ExtendedLimitInformation
            or not k.AssignProcessToJobObject(job, k.GetCurrentProcess())):
        fehler = ctypes.WinError(ctypes.get_last_error())
        k.CloseHandle(job)
        raise fehler
    _job = job


def hart_setzen(grenze: int) -> bool:
    """Begrenzt den laufenden Prozess auf `grenze` Bytes. False: Das System nimmt keine Grenze an, es braucht die
    Überwachung."""
    try:
        if sys.platform == "win32":
            _job_setzen(grenze)
        elif sys.platform == "darwin":
            return False
        else:
            import resource
            weich, hart = resource.getrlimit(resource.RLIMIT_AS)
            neu = min(g for g in (grenze, weich, hart) if g != resource.RLIM_INFINITY)
            resource.setrlimit(resource.RLIMIT_AS, (neu, hart))
        return True
    except (ImportError, AttributeError, OSError, ValueError) as e:
        _log.warning("Speichergrenze nicht gesetzt, der Elternprozess überwacht: %s", e)
        return False


# ---------------------------------------------------------------- Messen von außen

_mac_bib = None


def _belegt_mac(pid: int) -> int | None:
    global _mac_bib
    if _mac_bib is None:
        bib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        bib.proc_pid_rusage.restype = ctypes.c_int
        bib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        _mac_bib = bib
    nutzung = _MacNutzung()
    if _mac_bib.proc_pid_rusage(pid, 0, ctypes.byref(nutzung)) != 0:   # 0: RUSAGE_INFO_V0
        return None
    return nutzung.ri_phys_footprint   # wie in der Aktivitätsanzeige, mit komprimiertem Speicher


def _belegt_windows(pid: int) -> int | None:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.K32GetProcessMemoryInfo.restype = ctypes.c_int
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    griff = k.OpenProcess(0x1000, 0, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not griff:
        return None
    try:
        werte = _WinSpeicher(cb=ctypes.sizeof(_WinSpeicher))
        return werte.PrivateUsage if k.K32GetProcessMemoryInfo(griff, ctypes.byref(werte), werte.cb) else None
    finally:
        k.CloseHandle(griff)


def _belegt_linux(pid: int) -> int | None:
    with open(f"/proc/{pid}/status", encoding="utf-8", errors="replace") as f:
        werte = dict(z.split(":", 1) for z in f if z.startswith(("VmRSS:", "VmSwap:")))
    return sum(int(w.split()[0]) * 1024 for w in werte.values()) or None   # ein beendeter Prozess hat keine Werte


def belegt(pid: int) -> int | None:
    """Speicher des Prozesses in Bytes, auch ausgelagerter; None, wenn er sich nicht messen lässt."""
    try:
        return {"darwin": _belegt_mac, "win32": _belegt_windows}.get(sys.platform, _belegt_linux)(pid)
    except (OSError, AttributeError, ValueError):
        return None


# ---------------------------------------------------------------- Kindprozess

def _im_kind(ziel, args, grenze, hart, meldung):
    meldung.send((os.getpid(), hart and hart_setzen(grenze)))
    try:
        meldung.recv()   # „los“, sobald die Überwachung läuft
    except (EOFError, OSError):
        return           # Elternprozess ist weg
    meldung.close()
    ziel(*args)


class Kind:
    """Ein Kindprozess mit Speichergrenze, siehe `starten`."""

    def __init__(self, prozess, grenze: int):
        self.prozess = prozess
        self.grenze = grenze
        self.gestoppt = False           # steht schon fest, bevor die Leitungen des Kindes abreißen
        self.art: str | None = None     # „hart“, „ueberwacht“ oder „ohne“; None, bis das Kind sich gemeldet hat
        self._wach = threading.Event()
        self._wach.set()

    def ruhen(self) -> None:
        """Das Kind wartet nur auf den nächsten Auftrag: nicht messen, damit ein Laptop nicht dauernd aufwacht."""
        self._wach.clear()

    def weiter(self) -> None:
        """Vor jedem Auftrag nach `ruhen()` aufrufen."""
        self._wach.set()

    def _beendet(self, sekunden: float) -> bool:
        return bool(wait([self.prozess.sentinel], sekunden))

    def _ueberwachen(self, leitung) -> None:
        try:
            with leitung:
                wait([leitung, self.prozess.sentinel])
                if not leitung.poll():
                    return
                pid, hart = leitung.recv()
                messbar = hart or belegt(pid) is not None
                self.art = "hart" if hart else "ueberwacht" if messbar else "ohne"
                if not messbar:
                    _log.warning("Speichergrenze: Prozess %s läuft ohne, er lässt sich weder begrenzen noch messen", pid)
                leitung.send("los")
            while self.art == "ueberwacht" and not self._beendet(TAKT if self._wach.is_set() else 0):
                if not self._wach.is_set():
                    self._wach.wait(TAKT_RUHE)
                elif (belegt(pid) or 0) > self.grenze:
                    self.gestoppt = True
                    _log.warning("Speichergrenze: Prozess %s beendet, mehr als %s MB belegt", pid, self.grenze // 1024 ** 2)
                    self.prozess.kill()
                    if pid != self.prozess.pid:   # Windows: dahinter steckt ein Starter
                        os.kill(pid, signal.SIGTERM)
                    return
        except (EOFError, OSError, ValueError):   # Kind schon weg oder Prozess-Objekt geschlossen
            pass


def starten(ziel, args: tuple = (), *, grenze: int, hart: bool = True) -> Kind:
    """Startet `ziel(*args)` in einem eigenen Prozess (spawn, daemon), der höchstens `grenze` Bytes belegen darf.

    `ziel` muss auf Modulebene stehen, `args` dürfen Enden einer `Pipe` enthalten (das eigene Exemplar danach
    schließen, sonst merkt man das Ende des Kindes nicht). hart=False: nur überwachen, für Tests."""
    ktx = mp.get_context("spawn")
    hier, dort = ktx.Pipe()
    prozess = ktx.Process(target=_im_kind, args=(ziel, args, grenze, hart, dort), daemon=True)
    prozess.start()
    dort.close()
    kind = Kind(prozess, grenze)
    threading.Thread(target=kind._ueberwachen, args=(hier,), daemon=True, name="speichergrenze").start()
    return kind
