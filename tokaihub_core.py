#!/usr/bin/env python3
"""
tokaihub_core.py — Roblox cookie injector / game launcher for Termux (Android root)
TokaiHub Tool | github.com/longtokaiikari-source/TokaiHub-Tool
No proxy. No hidden API. All network calls: Roblox official API + user-provided Discord webhook only.
"""

import os
import re
import sys
import json
import time
import shutil
import sqlite3
import threading
import subprocess
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone

# ─── constants ────────────────────────────────────────────────────────────────

DEFAULT_PACKAGE = "com.roblox.client"

# Official Roblox endpoints only — no proxy, no middleman
ROBLOX_USERS_API = "https://users.roblox.com"

CONFIG_FILE = Path.home() / ".tokaihub_config.json"

EXECUTOR_DIRS = [
    "/storage/emulated/0/Arceus X/Autoexec/",
    "/storage/emulated/0/Delta/autoexec/",
    "/storage/emulated/0/Fluxus/autoexec/",
    "/storage/emulated/0/Synapse X/autoexec/",
    "/storage/emulated/0/KRNL/autoexec/",
]

COOKIE_RE = re.compile(r'\.ROBLOSECURITY\s*=\s*([^\s\'"]+)')

# ─── config ───────────────────────────────────────────────────────────────────

def _load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass
    return {}

def _save_config(cfg: dict):
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))

# ─── cookie helpers ───────────────────────────────────────────────────────────

def clean_cookie(raw: str) -> str:
    """Strip whitespace và optional .ROBLOSECURITY= prefix."""
    raw = raw.strip()
    m = COOKIE_RE.search(raw)
    if m:
        return m.group(1).strip()
    return raw

def verify_cookie(cookie: str) -> dict | None:
    """
    Xác thực cookie qua users.roblox.com/v1/users/authenticated (Roblox official).
    Trả về user dict nếu hợp lệ, None nếu không.
    Không có proxy, không forward cookie đi đâu khác.
    """
    url = f"{ROBLOX_USERS_API}/v1/users/authenticated"
    req = urllib.request.Request(url, headers={
        "Cookie": f".ROBLOSECURITY={cookie}",
        "User-Agent": "Roblox/WinInet",
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())
    except Exception:
        return None

# ─── DB / injection ───────────────────────────────────────────────────────────

def _find_cookies_db(package: str) -> Path | None:
    # File nằm trong /data/data, cần root để check — dùng su test -f
    candidate = f"/data/data/{package}/app_webview/Default/Cookies"
    try:
        result = subprocess.run(
            ["su", "-c", f"test -f {candidate} && echo yes || echo no"],
            capture_output=True, text=True, timeout=5
        )
        if result.stdout.strip() == "yes":
            return Path(candidate)
    except Exception:
        pass
    return None

def replace_cookie_in_db(db_path: Path, cookie: str) -> bool:
    """
    Ghi .ROBLOSECURITY vào Chromium Cookies SQLite DB.
    Backup trước, rollback nếu lỗi.
    """
    backup = Path(str(db_path) + ".tokaihub_backup")
    try:
        shutil.copy2(db_path, backup)
        con = sqlite3.connect(str(db_path))
        cur = con.cursor()
        cur.execute(
            "DELETE FROM cookies WHERE name=? AND host_key LIKE ?",
            (".ROBLOSECURITY", "%roblox.com")
        )
        now_us = int(time.time() * 1_000_000) + 11_644_473_600_000_000
        # Query actual columns to stay compatible across WebView versions
        cur.execute("PRAGMA table_info(cookies)")
        cols = {row[1] for row in cur.fetchall()}

        base_data = {
            "creation_utc":  now_us,
            "host_key":      ".roblox.com",
            "name":          ".ROBLOSECURITY",
            "value":         cookie,
            "encrypted_value": b"",
            "path":          "/",
            "expires_utc":   now_us + 60 * 24 * 3600 * 1_000_000,
            "is_secure":     1,
            "is_httponly":   1,
            "last_access_utc": now_us,
            "has_expires":   1,
            "is_persistent": 1,
            "priority":      1,
            "samesite":      -1,
            "source_scheme": 2,
            "source_port":   443,
            "last_update_utc": now_us,
        }
        # optional columns — only insert if present in this WebView build
        optional = {
            "top_frame_site_key": "",
            "is_same_party":      0,
            "source_type":        0,
            "has_cross_site_ancestor": 0,
        }
        for k, v in optional.items():
            if k in cols:
                base_data[k] = v

        insert_cols = [c for c in base_data if c in cols or c in base_data]
        # keep only cols that actually exist
        insert_cols = [c for c in base_data if c in cols]
        placeholders = ", ".join("?" * len(insert_cols))
        col_str = ", ".join(insert_cols)
        values = [base_data[c] for c in insert_cols]
        cur.execute(
            f"INSERT INTO cookies ({col_str}) VALUES ({placeholders})",
            values
        )
        con.commit()
        con.close()
        return True
    except Exception as e:
        print(f"  [!] DB lỗi: {e} — đang rollback")
        try:
            shutil.copy2(backup, db_path)
        except Exception:
            pass
        return False
    finally:
        if backup.exists():
            backup.unlink()

def inject_cookie(cookie: str, package: str = DEFAULT_PACKAGE) -> bool:
    """Kill app → inject cookie vào WebView Cookies DB → done."""
    db = _find_cookies_db(package)
    if db is None:
        print("  [!] Không tìm thấy Cookies DB — hãy mở Roblox 1 lần rồi thử lại.")
        return False

    # kill Roblox trước để tránh DB bị overwrite lại bởi app đang chạy
    print("  [*] Đang kill Roblox…")
    subprocess.run(["su", "-c", f"am force-stop {package}"], capture_output=True)
    time.sleep(1)

    tmp_dir = Path(os.environ.get("TMPDIR", "/data/local/tmp"))
    tmp_db = tmp_dir / f"tokaihub_cookies_{int(time.time())}"
    try:
        subprocess.run(["su", "-c", f"cp -f {db} {tmp_db}"], check=True)
        subprocess.run(["su", "-c", f"chmod 666 {tmp_db}"], check=True)
        ok = replace_cookie_in_db(tmp_db, cookie)
        if ok:
            subprocess.run(["su", "-c", f"cp -f {tmp_db} {db}"], check=True)
            subprocess.run(["su", "-c", f"chmod 600 {db}"], check=True)
        return ok
    except subprocess.CalledProcessError as e:
        print(f"  [!] su lỗi: {e}")
        return False
    finally:
        if tmp_db.exists():
            tmp_db.unlink()

def do_cookie_login(package: str = DEFAULT_PACKAGE) -> bool:
    """Nhập cookie, verify qua Roblox API, inject, lưu local."""
    raw = input("  Dán .ROBLOSECURITY cookie:\n  > ").strip()
    cookie = clean_cookie(raw)
    if not cookie:
        print("  [!] Cookie rỗng.")
        return False
    print("  [*] Đang xác thực cookie qua Roblox API…")
    user = verify_cookie(cookie)
    if user is None:
        print("  [!] Cookie không hợp lệ hoặc hết hạn.")
        return False
    print(f"  [+] OK — {user.get('name', '?')} (uid {user.get('id', '?')})")
    cfg = _load_config()
    cfg["cookie"] = cookie          # lưu local, không gửi đi đâu
    cfg["username"] = user.get("name", "")
    cfg["user_id"] = user.get("id", "")
    _save_config(cfg)
    print("  [*] Đang nạp cookie vào app…")
    ok = inject_cookie(cookie, package)
    if ok:
        print("  [+] Nạp cookie thành công.")
    return ok

# ─── game launcher ────────────────────────────────────────────────────────────

def _parse_place_target(raw: str) -> tuple[str | None, str | None]:
    """Trả về (place_id, link_code) từ PlaceID thô, link Roblox, hoặc server VIP."""
    raw = raw.strip()
    m = re.search(r'roblox\.com/games/(\d+)', raw)
    if m:
        pid = m.group(1)
        lc  = re.search(r'privateServerLinkCode=([^&\s]+)', raw)
        return pid, (lc.group(1) if lc else None)
    if re.fullmatch(r'\d+', raw):
        return raw, None
    return None, None

def prompt_game_target() -> tuple[str | None, str | None]:
    raw = input("  PlaceID hoặc link Roblox / server VIP:\n  > ").strip()
    pid, lc = _parse_place_target(raw)
    if pid is None:
        print("  [!] Không nhận ra định dạng.")
    return pid, lc

def open_game(place_id: str, link_code: str | None = None,
              package: str = DEFAULT_PACKAGE):
    uri = (f"roblox://placeId={place_id}&privateServerLinkCode={link_code}"
           if link_code else f"roblox://placeId={place_id}")
    cmd = ["am", "start", "-a", "android.intent.action.VIEW",
           "-d", uri, "-p", package]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        print(f"  [+] Đã mở game — PlaceID {place_id}")
    except subprocess.CalledProcessError as e:
        print(f"  [!] am start lỗi: {e.stderr.decode(errors='replace')}")

# ─── process stats ────────────────────────────────────────────────────────────

def get_roblox_process_stats(package: str = DEFAULT_PACKAGE) -> dict:
    result = {"pid": None, "rss_mb": 0.0}
    try:
        out = subprocess.check_output(
            ["pidof", package], stderr=subprocess.DEVNULL
        ).decode().strip()
        if not out:
            return result
        pid = out.split()[0]
        result["pid"] = pid
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmRSS"):
                kb = int(re.search(r'\d+', line).group())
                result["rss_mb"] = round(kb / 1024, 1)
                break
    except Exception:
        pass
    return result

# ─── webhook (user-supplied Discord URL only) ─────────────────────────────────

_webhook_stop   = threading.Event()
_webhook_thread: threading.Thread | None = None

def _validate_webhook_url(url: str) -> bool:
    return bool(re.match(
        r'https://discord(?:app)?\.com/api/webhooks/\d+/[\w-]+', url
    ))

def send_webhook_embed(url: str, title: str, description: str,
                       color: int = 0x5865f2, fields: list | None = None):
    if not _validate_webhook_url(url):
        print("  [!] Webhook URL không hợp lệ.")
        return
    embed: dict = {
        "title": title,
        "description": description,
        "color": color,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "footer": {"text": "TokaiHub Tool"},
    }
    if fields:
        embed["fields"] = fields
    payload = json.dumps({"embeds": [embed]}).encode()
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        urllib.request.urlopen(req, timeout=8)
    except Exception as e:
        print(f"  [!] Webhook lỗi: {e}")

def send_monitor_webhook(url: str, package: str = DEFAULT_PACKAGE):
    stats = get_roblox_process_stats(package)
    cfg   = _load_config()
    fields = [
        {"name": "Tài khoản", "value": cfg.get("username", "?"), "inline": True},
        {"name": "RAM",        "value": f"{stats['rss_mb']} MB",  "inline": True},
        {"name": "PID",        "value": str(stats["pid"] or "offline"), "inline": True},
    ]
    send_webhook_embed(url, "TokaiHub Monitor", "Ping định kỳ", fields=fields)

def start_webhook_loop(url: str, interval_s: int = 60,
                       package: str = DEFAULT_PACKAGE):
    global _webhook_thread, _webhook_stop
    if interval_s < 20:
        interval_s = 20
    _webhook_stop.clear()

    def _worker():
        while not _webhook_stop.is_set():
            send_monitor_webhook(url, package)
            _webhook_stop.wait(interval_s)

    _webhook_thread = threading.Thread(target=_worker, daemon=True)
    _webhook_thread.start()
    print(f"  [+] Webhook loop bắt đầu — mỗi {interval_s}s")

def stop_webhook_loop():
    global _webhook_thread
    _webhook_stop.set()
    if _webhook_thread:
        _webhook_thread.join(timeout=5)
        _webhook_thread = None
    print("  [+] Webhook loop đã dừng.")

def handle_webhook_menu():
    cfg = _load_config()
    print("\n  ── Cài đặt Webhook Discord ──")
    print(f"  URL hiện tại: {cfg.get('webhook_url', '(chưa đặt)')}")
    url = input("  Nhập Discord Webhook URL (Enter để giữ nguyên):\n  > ").strip()
    if url:
        if not _validate_webhook_url(url):
            print("  [!] URL không hợp lệ.")
            return
        cfg["webhook_url"] = url
        _save_config(cfg)
    url = cfg.get("webhook_url", "")
    if not url:
        print("  [!] Chưa có webhook URL.")
        return
    raw_int = input("  Interval giây (mặc định 60, tối thiểu 20):\n  > ").strip()
    interval = int(raw_int) if raw_int.isdigit() else 60
    if input("  Gửi test ngay? (y/n): ").strip().lower() == "y":
        send_webhook_embed(url, "TokaiHub Tool", "Test webhook thành công ✅")
    pkg = cfg.get("package", DEFAULT_PACKAGE)
    start_webhook_loop(url, interval, pkg)

# ─── autoexec ─────────────────────────────────────────────────────────────────

def handle_autoexec_menu():
    print("\n  ── Cài đặt Autoexec Script ──")
    fname = input("  Tên file (.lua hoặc .txt):\n  > ").strip()
    if not fname.endswith((".lua", ".txt")):
        fname += ".lua"
    print("  Dán script (kết thúc bằng dòng END trên 1 dòng riêng):")
    lines = []
    while True:
        ln = input()
        if ln.strip() == "END":
            break
        lines.append(ln)
    target_dir = next(
        (d for d in EXECUTOR_DIRS if os.path.isdir(d)),
        EXECUTOR_DIRS[0]
    )
    os.makedirs(target_dir, exist_ok=True)
    out_path = os.path.join(target_dir, fname)
    if os.path.exists(out_path):
        os.remove(out_path)
    with open(out_path, "w") as f:
        f.write("\n".join(lines))
    print(f"  [+] Đã ghi script vào {out_path}")

# ─── main ─────────────────────────────────────────────────────────────────────

BANNER = r"""
  ████████╗ ██████╗ ██╗  ██╗ █████╗ ██╗    ██╗  ██╗██╗   ██╗██████╗
     ██╔══╝██╔═══██╗██║ ██╔╝██╔══██╗██║    ██║  ██║██║   ██║██╔══██╗
     ██║   ██║   ██║█████╔╝ ███████║██║    ███████║██║   ██║██████╔╝
     ██║   ██║   ██║██╔═██╗ ██╔══██║██║    ██╔══██║██║   ██║██╔══██╗
     ██║   ╚██████╔╝██║  ██╗██║  ██║██║    ██║  ██║╚██████╔╝██████╔╝
     ╚═╝    ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝    ╚═╝  ╚═╝ ╚═════╝ ╚═════╝
  Roblox Cookie Tool for Termux  |  github.com/longtokaiikari-source
  No proxy. No hidden API. Open source.
"""

MENU = """
  [1] Nạp Cookie (.ROBLOSECURITY) + mở Roblox
  [2] Mở game theo PlaceID / Link
  [3] Nạp Cookie + vào game luôn
  [4] Mở Roblox (đăng nhập thủ công / Quick Login)
  [5] Cài đặt Webhook Discord
  [6] Cài đặt Autoexec Script
  [0] Thoát
"""

def _get_package(args: list[str]) -> str:
    if "--package" in args:
        idx = args.index("--package")
        if idx + 1 < len(args):
            return args[idx + 1]
    return _load_config().get("package", DEFAULT_PACKAGE)

def _launch_app(package: str):
    subprocess.run([
        "am", "start", "-n",
        f"{package}/com.roblox.client.startup.ActivitySplash"
    ], capture_output=True)

def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]

    pkg = _get_package(argv)

    # CLI shortcuts
    if argv and argv[0] not in ("--cookie", "--login") and re.fullmatch(r'\d+', argv[0]):
        pid, lc = _parse_place_target(argv[0])
        if pid:
            open_game(pid, lc, pkg)
            return 0

    if "--login" in argv:
        _launch_app(pkg)
        return 0

    if "--cookie" in argv:
        ok = do_cookie_login(pkg)
        if not ok:
            return 1
        rest = [a for a in argv if a != "--cookie"]
        if rest:
            pid, lc = _parse_place_target(rest[0])
            if pid:
                time.sleep(1)
                open_game(pid, lc, pkg)
        return 0

    # Interactive menu
    print(BANNER)
    while True:
        print(MENU)
        choice = input("  Chọn > ").strip()

        if choice == "1":
            ok = do_cookie_login(pkg)
            if ok:
                time.sleep(0.5)
                _launch_app(pkg)

        elif choice == "2":
            pid, lc = prompt_game_target()
            if pid:
                open_game(pid, lc, pkg)

        elif choice == "3":
            ok = do_cookie_login(pkg)
            if ok:
                pid, lc = prompt_game_target()
                if pid:
                    time.sleep(0.5)
                    open_game(pid, lc, pkg)

        elif choice == "4":
            _launch_app(pkg)
            print("  [+] Đã mở Roblox.")

        elif choice == "5":
            handle_webhook_menu()

        elif choice == "6":
            handle_autoexec_menu()

        elif choice == "0":
            stop_webhook_loop()
            print("  Thoát.")
            return 0

        else:
            print("  [?] Lựa chọn không hợp lệ.")
