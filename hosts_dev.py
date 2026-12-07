import ctypes
import http.server
import os
import shutil
import sys


HOSTS_WIN = r"C:\Windows\System32\drivers\etc\hosts"
HOSTS_UNIX = "/etc/hosts"
PROFILES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "profiles")

MARK_START = "# >>> hosts-dev:"
MARK_END = "# <<< hosts-dev"


def is_admin():
    if os.name != "nt":
        return os.geteuid() == 0
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def system_hosts_path():
    return HOSTS_WIN if os.name == "nt" else HOSTS_UNIX


def strip_managed_block(text):
    lines = text.splitlines()
    out = []
    skip = False
    for ln in lines:
        if ln.startswith(MARK_START):
            skip = True
            continue
        if ln.startswith(MARK_END):
            skip = False
            continue
        if not skip:
            out.append(ln)
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def apply_profile(hosts_path, profile_name, rules_text):
    if os.path.exists(hosts_path):
        shutil.copy2(hosts_path, hosts_path + ".bak")
        with open(hosts_path, encoding="utf-8", errors="replace") as f:
            cur = f.read()
    else:
        cur = ""

    clean = strip_managed_block(cur)
    entries = []
    for raw in rules_text.splitlines():
        ln = raw.strip()
        if ln and not ln.startswith("#"):
            entries.append(ln)

    parts = [clean] if clean else []
    if entries:
        parts.append(f"\n{MARK_START}{profile_name}")
        parts.extend(entries)
        parts.append(MARK_END)

    with open(hosts_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(parts) + "\n")
    return len(entries)


class SinkholeHandler(http.server.BaseHTTPRequestHandler):
    def _handle(self):
        host = self.headers.get("Host", "-")
        clen = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(clen, 4096)).decode("utf-8", "replace") if clen else ""
        print(f"[sinkhole] {self.command} http://{host}{self.path} body={body[:120]!r}")
        resp = f"hosts-dev sinkhole ok: {host}{self.path}\n".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def log_message(self, *args):
        pass


def ensure_sample_profiles():
    os.makedirs(PROFILES_DIR, exist_ok=True)
    dev_file = os.path.join(PROFILES_DIR, "dev.txt")
    if not os.path.exists(dev_file):
        with open(dev_file, "w", encoding="utf-8") as f:
            f.write("127.0.0.1 api.local.test\n127.0.0.1 panel.local.test\n")


def main():
    ensure_sample_profiles()
    if len(sys.argv) < 2:
        print("команды: list | use <profile> | clear | sinkhole [port]")
        print("профили лежат в:", PROFILES_DIR)
        return 0

    cmd = sys.argv[1]
    if cmd == "list":
        for fn in sorted(os.listdir(PROFILES_DIR)):
            print(" ", fn.removesuffix(".txt"))
        return 0

    if cmd == "sinkhole":
        port = int(sys.argv[2]) if len(sys.argv) > 2 else 8081
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), SinkholeHandler)
        print(f"sinkhole слушает на 127.0.0.1:{port}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            srv.server_close()
        return 0

    if not is_admin():
        print("для правки системного hosts нужен запуск от администратора")
        return 1

    if cmd == "clear":
        apply_profile(system_hosts_path(), "none", "")
        print("блок hosts-dev удален (резервная копия .bak)")
        return 0

    if cmd == "use" and len(sys.argv) > 2:
        name = sys.argv[2]
        pfile = os.path.join(PROFILES_DIR, f"{name}.txt")
        if not os.path.isfile(pfile):
            print("нет такого профиля:", pfile)
            return 1
        with open(pfile, encoding="utf-8") as f:
            n = apply_profile(system_hosts_path(), name, f.read())
        print(f"применен профиль {name} ({n} записей)")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
