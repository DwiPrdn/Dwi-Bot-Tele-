"""Runtime bootstrap: uvloop, cryptg safety probe, audioop shim, UTF-8 streams, .env loader."""
import faulthandler
import os
import sys
import subprocess
import warnings

HAS_SHAZAM = False
Shazam = None
HAS_PROMPT_TOOLKIT = False


def init_runtime():
    """Must be called at the very top of main.py before importing Telethon."""
    global HAS_SHAZAM, Shazam, HAS_PROMPT_TOOLKIT
    faulthandler.enable()

    # Gunakan uvloop jika tersedia untuk throughput I/O jaringan & MTProto maksimum
    try:
        import uvloop
        uvloop.install()
        import asyncio
        _uv_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_uv_loop)
    except Exception:
        pass

    # Cegah Segmentation Fault (exit code 139) di Python 3.13+ akibat modul C cryptg lama.
    if sys.version_info >= (3, 13):
        _cryptg_ok = False
        try:
            _probe = subprocess.run(
                [sys.executable, "-c",
                 "import cryptg, os; k=os.urandom(32); iv=os.urandom(32); d=os.urandom(1<<20); "
                 "e=cryptg.encrypt_ige(d,k,iv); assert cryptg.decrypt_ige(e,k,iv)==d"],
                capture_output=True, timeout=20
            )
            _cryptg_ok = (_probe.returncode == 0)
        except Exception:
            _cryptg_ok = False
        if not _cryptg_ok:
            sys.modules['cryptg'] = None

    # Kompatibilitas Python 3.13+ (audioop di-remove dari stdlib di Python 3.13+)
    warnings.filterwarnings("ignore", category=DeprecationWarning, message=".*audioop.*")
    try:
        import audioop  # noqa: F401
    except ImportError:
        try:
            import audioop_lts as audioop
            sys.modules['audioop'] = audioop
        except ImportError:
            try:
                import pyaudioop as audioop
                sys.modules['audioop'] = audioop
            except ImportError:
                import types
                mock_audioop = types.ModuleType('audioop')
                mock_audioop.error = Exception
                mock_audioop.__file__ = '<mock_audioop>'
                sys.modules['audioop'] = mock_audioop
                sys.modules['pyaudioop'] = mock_audioop

    try:
        from shazamio import Shazam as _Shazam
        Shazam = _Shazam
        HAS_SHAZAM = True
    except Exception:
        Shazam = None
        HAS_SHAZAM = False

    for _stream in [sys.stdin, sys.stdout, sys.stderr]:
        if hasattr(_stream, 'reconfigure'):
            try:
                _stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass

    _py_ver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    _user_site = os.path.expanduser(f'~/.local/lib/{_py_ver}/site-packages')
    if os.path.exists(_user_site) and _user_site not in sys.path:
        sys.path.append(_user_site)

    try:
        import prompt_toolkit  # noqa: F401
        HAS_PROMPT_TOOLKIT = True
    except ImportError:
        HAS_PROMPT_TOOLKIT = False

    # Load .env from project root
    _project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _env_file = os.path.join(_project_root, ".env")
    try:
        from dotenv import load_dotenv
        if os.path.exists(_env_file):
            load_dotenv(dotenv_path=_env_file, override=True)
        else:
            load_dotenv()
    except ImportError:
        if os.path.exists(_env_file):
            with open(_env_file, "r", encoding="utf-8") as _f:
                for _line in _f:
                    _line = _line.strip()
                    if _line and not _line.startswith("#") and "=" in _line:
                        _k, _v = _line.split("=", 1)
                        _k = _k.strip()
                        _v = _v.strip().strip("'\"")
                        if _k not in os.environ:
                            os.environ[_k] = _v
