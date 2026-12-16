#!/usr/bin/env python3
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\
\


import hashlib
import http.server
import socketserver
import socket
import sys
import os
import re
import json
import time
import datetime
import urllib.parse
import queue
import threading

PORT = 1992
if "--port" in sys.argv:
    PORT = int(sys.argv[sys.argv.index("--port") + 1])
ROOT = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(ROOT, "zrm_log.txt")














CMDQ = queue.Queue()



INFLIGHT = None
INFLIGHT_TS = 0.0
INFLIGHT_TTL = 300
INFLIGHT_TRIES = 0
INFLIGHT_MAX = 1




INFLIGHT_LOCK = threading.Lock()




LAST_POLL = 0.0



FEED = []
FEED_CV = threading.Condition()


def feed_add(kind, text):
    with FEED_CV:
        FEED.append({"i": len(FEED), "k": kind, "t": text, "ts": now()})
        FEED_CV.notify_all()















JB_LOCK = threading.Lock()
JB = {"state": "idle", "step": 0, "total": 7, "phase": "", "ok": None,
      "err": None, "steps": [], "started": None}





JB_STAGES = [
    ("kernel chain + .text patches", "stages/01_fire_bh.js", None,
     ('"JLE":true', '"bad":0,"sy_call":true')),
    ("safe-exit gate",   None,
     '(function(){return JSON.stringify({safe:window.__SR_SAFE===true,'
     'verdict:(window.__SR&&window.__SR.VERDICT)||null});})()',
     '"verdict":"SAFE-TO-DIE"'),
    ("HEN loader",       "stages/02_hen_def.js", None, "H4 ready"),
    ("payload allowlist", None, "H4.load()",        '"passed":true'),
    ("map RWX + copy",    None, "H4.mapit()",       '"spotBad":0'),
    ("byte read-back",    None, "H4.check()",       '"ready":true'),
    ("launch",            None, "H4.go('LAUNCH')",  '"started":true'),
]


def jb_wait_result(from_index, timeout):

    deadline = time.time() + timeout
    while True:
        with FEED_CV:
            for e in FEED[from_index:]:
                if e["k"] == "res":
                    return e["t"]
            left = deadline - time.time()
            if left <= 0:
                return None
            FEED_CV.wait(timeout=min(left, 1.0))


def jb_cands(raw):
\
\
\
\
\
\
\
\
\

    out = [raw]
    s = raw
    for _ in range(4):
        t = s.strip()
        if len(t) < 2 or t[0] != '"' or t[-1] != '"':
            break
        try:
            s = json.loads(t)
        except Exception:
            break
        if not isinstance(s, str):
            break
        out.append(s)
    return out


def jb_thread(start=1):
    global JB
    for n, (label, path, lit, gate) in enumerate(JB_STAGES, 1):
        if n < start:
            continue
        if path is not None:
            fp = os.path.join(ROOT, path.replace("/", os.sep))
            try:
                body = open(fp, encoding="utf-8").read()
            except Exception as ex:
                with JB_LOCK:
                    JB["state"] = "failed"
                    JB["err"] = "cannot read %s: %s" % (path, ex)
                    JB["ok"] = False
                return
            sent = body
        else:
            sent = lit
        with JB_LOCK:
            JB["step"] = n
            JB["phase"] = label
            JB["state"] = "running"
        feed_add("log", "JB%d-SEND  %s  (%d B)" % (n, label, len(sent)))
        print("%s  %sJB %d/%d%s  %s" % (now(), C.MAG + C.B, n,
                                        len(JB_STAGES), C.R, label))
        mark = len(FEED)
        CMDQ.put(sent)

        res = jb_wait_result(mark, 600 if path else 180)
        if res is None:
            with JB_LOCK:
                JB["state"] = "failed"
                JB["err"] = "step %d (%s) returned nothing" % (n, label)
                JB["ok"] = False
                JB["steps"].append({"n": n, "label": label, "ok": False,
                                    "res": None})
            feed_add("log", "JB%d-TIMEOUT  %s" % (n, label))
            return
        gates = gate if isinstance(gate, tuple) else (gate,)
        cands = jb_cands(res)
        good = all(any(g in c for c in cands) for g in gates)
        with JB_LOCK:
            JB["steps"].append({"n": n, "label": label, "ok": good,
                                "gate": gate, "res": res[:400]})
        feed_add("log", "JB%d-%s  %s  gate %r %s"
                 % (n, "OK" if good else "GATE-FAILED", label, gate,
                    "present" if good else "ABSENT"))
        print("%s  %sJB %d/%d%s  %s  gate %s"
              % (now(), (C.GRN if good else C.RED) + C.B, n, len(JB_STAGES),
                 C.R, label, "OK" if good else "FAILED"))
        if not good:
            with JB_LOCK:
                JB["state"] = "failed"
                JB["ok"] = False
                JB["err"] = ("step %d (%s): the console's answer does not "
                             "contain %r -- stopping before the next step"
                             % (n, label, gate))
            return
    with JB_LOCK:
        JB["state"] = "done"
        JB["ok"] = True
        JB["phase"] = "HEN launched"
    feed_add("log", "JB-DONE  all 7 gates passed; HEN thread started")
    print("%s  %sJB DONE%s  all 7 gates passed" % (now(), C.GRN + C.B, C.R))


class C:
    if sys.platform == "win32":
        os.system("")
    R, B, D = "\033[0m", "\033[1m", "\033[2m"
    RED, GRN, YEL, BLU, CYN, MAG = ("\033[91m", "\033[92m", "\033[93m",
                                    "\033[94m", "\033[96m", "\033[95m")


def now():
    return datetime.datetime.now().strftime("%H:%M:%S")


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"




def colour_for(tag, detail):
    t = (str(tag) + " " + str(detail)).lower()
    if re.search(r"\bfail|error|abort|refus|denied|bad\b|not found|missing", t):
        return C.RED
    if re.search(r"\bok\b|success|done|achieved|jailbroken|escalat|root|patched", t):
        return C.GRN
    if re.search(r"\bwarn|retry|attempt|slow|skip", t):
        return C.YEL
    return C.CYN


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):


        msg = fmt % args
        if "POST" in msg:
            return
        sys.stdout.write("%s%s  %s%s\n" % (C.D, now(), msg, C.R))

    def guess_type(self, path):
        if path.endswith(".appcache"):
            return "text/cache-manifest"
        return super().guess_type(path)












    NO_STORE = ("h.html", "h1_webprocess.html", "repl.html", "go.html",
                "chain_afunix.js", "ps4_offsets.js",


                "index.html", "core.js",
                "01_fire_bh.js", "02_hen_def.js")

    def end_headers(self):


        if self.path.endswith(".appcache"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        else:
            name = self.path.split("?", 1)[0].rsplit("/", 1)[-1]


            if name == "":
                name = "index.html"
            if name in self.NO_STORE:
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
        super().end_headers()

    def send_json(self, obj):
        b = json.dumps(obj).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        try:
            self.wfile.write(b)
        except Exception:
            pass

    def do_GET(self):
        route = self.path.split("?", 1)[0].lstrip("/")



        if route == "out":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                since = int((q.get("since") or ["0"])[0])
            except ValueError:
                since = 0
            deadline = time.time() + 20
            with FEED_CV:


                if since > len(FEED):
                    since = 0
                while len(FEED) <= since and time.time() < deadline:
                    FEED_CV.wait(timeout=1.0)
                items = FEED[since:]
            self.send_json({"n": since + len(items), "items": items,
                            "pending": CMDQ.qsize()})
            return



        if route == "cmd":











            global INFLIGHT, INFLIGHT_TS, INFLIGHT_TRIES, LAST_POLL
            now_s = time.time()
            LAST_POLL = now_s
            with INFLIGHT_LOCK:
                if (INFLIGHT is not None and now_s - INFLIGHT_TS > INFLIGHT_TTL
                        and INFLIGHT_TRIES >= INFLIGHT_MAX):
                    print("%s  %sdrop%s after %d attempts: %s"
                          % (now(), C.RED + C.B, C.R, INFLIGHT_TRIES, INFLIGHT[:60]))
                    feed_add("log", "CMD-DROPPED  killed the page %d times, not resent"
                             % INFLIGHT_TRIES)
                    INFLIGHT = None
                    INFLIGHT_TRIES = 0
                if INFLIGHT is not None and now_s - INFLIGHT_TS > INFLIGHT_TTL:
                    cmd = INFLIGHT
                    INFLIGHT_TS = now_s
                    INFLIGHT_TRIES += 1
                    print("%s  %sre-deliver%s (no result in %ds) %s"
                          % (now(), C.YEL + C.B, C.R, INFLIGHT_TTL, cmd[:70]))
                    feed_add("log", "CMD-REDELIVERED           %s" % cmd[:120])
                    b = cmd.encode("utf-8", "replace")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    try:
                        self.wfile.write(b)
                    except Exception:
                        pass
                    return
                busy = INFLIGHT is not None
            if busy:


                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            try:
                cmd = CMDQ.get(timeout=25)
            except queue.Empty:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            with INFLIGHT_LOCK:
                INFLIGHT = cmd
                INFLIGHT_TS = time.time()
                INFLIGHT_TRIES = 1
            b = cmd.encode("utf-8", "replace")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            try:
                self.wfile.write(b)
            except Exception:
                pass
            return








        if route == "jb":
            with JB_LOCK:
                busy = JB["state"] == "running"
                done = JB["state"] == "done"
            if busy or done:
                self.send_json({"ok": False, "state": JB["state"],
                                "why": "already " + JB["state"]})
                return
            with JB_LOCK:
                JB["state"] = "running"
                JB["step"] = 0
                JB["phase"] = "starting"
                JB["ok"] = None
                JB["err"] = None
                JB["steps"] = []
                JB["started"] = now()
            start = 1
            q = self.path.split("?", 1)[1] if "?" in self.path else ""
            m = re.search(r"(?:^|&)from=(\d+)", q)
            if m:
                start = max(1, min(len(JB_STAGES), int(m.group(1))))
            with JB_LOCK:
                JB["from"] = start
            threading.Thread(target=jb_thread, args=(start,),
                             daemon=True).start()
            self.send_json({"ok": True, "state": "running", "from": start,
                            "total": len(JB_STAGES)})
            return



        if route == "jbstat":
            with JB_LOCK:
                j = dict(JB)
                j["steps"] = list(JB["steps"])
            with FEED_CV:
                tail = [e["t"] for e in FEED[-14:] if e["k"] == "log"]
            age = (time.time() - LAST_POLL) if LAST_POLL else None
            j["page_alive"] = bool(age is not None and age < 32)
            j["tail"] = tail
            self.send_json(j)
            return

        if route == "stat":
            age = (time.time() - LAST_POLL) if LAST_POLL else None
            self.send_json({"ok": True,
                            "last_poll_age": age,
                            "page_alive": bool(age is not None and age < 32),
                            "queued": CMDQ.qsize(),
                            "inflight": INFLIGHT[:120] if INFLIGHT else None,
                            "inflight_tries": INFLIGHT_TRIES,
                            "feed_len": len(FEED)})
            return

        if route == "flush":
            n = 0
            while True:
                try:
                    CMDQ.get_nowait()
                    n += 1
                except Exception:
                    break
            with INFLIGHT_LOCK:
                had = INFLIGHT
                INFLIGHT = None
                INFLIGHT_TRIES = 0
            print("%s  %sflush%s dropped %d queued, inflight=%s"
                  % (now(), C.RED + C.B, C.R, n, "yes" if had else "no"))
            feed_add("log", "CMD-FLUSHED  %d queued dropped, inflight %s"
                     % (n, "dropped" if had else "none"))
            self.send_json({"ok": True, "dropped": n,
                            "inflight_cleared": bool(had)})
            return

        return super().do_GET()

    def body(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
        except ValueError:
            n = 0
        return self.rfile.read(n).decode("utf-8", "replace") if n > 0 else ""

    def do_POST(self):
        route = self.path.split("?", 1)[0].lstrip("/")



        if route == "send":
            cmd = self.body().strip()
            if cmd:
                CMDQ.put(cmd)
                feed_add("cmd", cmd)
                print("%s  %s>>%s %s" % (now(), C.CYN + C.B, C.R, cmd))
            self.send_json({"ok": bool(cmd), "pending": CMDQ.qsize()})
            return

        if route == "result":
            raw = self.body()
            global INFLIGHT, INFLIGHT_TRIES
            with INFLIGHT_LOCK:
                INFLIGHT = None
                INFLIGHT_TRIES = 0
            print("%s  %s<<%s %s" % (now(), C.MAG + C.B, C.R, raw))
            feed_add("res", raw)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            try:
                self.wfile.write(b"ok")
            except Exception:
                pass
            return
        if route != "t":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        raw = self.body()

        q = urllib.parse.parse_qs(raw, keep_blank_values=True)
        tag = (q.get("tag") or [""])[0]
        detail = (q.get("detail") or [""])[0]

        col = colour_for(tag, detail)
        line = "%s  %s%-28s%s %s" % (now(), col + C.B, tag[:28], C.R, detail)
        print(line)
        feed_add("log", "%-24s %s" % (tag, detail))

        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write("%s\t%s\t%s\n" % (now(), tag, detail))

        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "2")
        self.end_headers()
        try:
            self.wfile.write(b"ok")
        except Exception:
            pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def bump_manifest():
\
\
\
\
\
\
\
\
\
\
\
\

    p = os.path.join(ROOT, "cache.appcache")
    if not os.path.isfile(p):
        print(C.RED + "  no cache.appcache here" + C.R)
        return
    txt = open(p, encoding="utf-8").read()

    changed, missing, same = [], [], 0
    out = []
    for line in txt.split("\n"):
        m = re.match(r"^(\S+?)(?:\s+#([0-9a-f]{64}))?\s*$", line)
        if (not m or not line.strip() or line.lstrip().startswith("#")
                or line.rstrip().endswith(":") or line.strip() == "*"
                or "CACHE MANIFEST" in line):
            out.append(line)
            continue
        entry, was = m.group(1), m.group(2)

        fp = os.path.join(ROOT, entry.split("?")[0].replace("/", os.sep))
        if not os.path.isfile(fp):
            missing.append(entry)
            out.append(line)
            continue
        h = hashlib.sha256(open(fp, "rb").read()).hexdigest()
        if was and was != h:
            changed.append(entry)
        elif was:
            same += 1
        out.append("%s #%s" % (entry, h))
    txt = "\n".join(out)

    stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    if re.search(r"^# build .*$", txt, re.M):
        txt = re.sub(r"^# build .*$", "# build local-" + stamp, txt, count=1, flags=re.M)
    else:
        txt = txt.replace("CACHE MANIFEST", "CACHE MANIFEST\n# build local-" + stamp, 1)
    open(p, "w", encoding="utf-8").write(txt)
    print(C.GRN + "  manifest bumped -> local-%s" % stamp + C.R)
    print("  %d file(s) unchanged" % same)
    for e in changed:
        print(C.YEL + "  CHANGED  " + e + C.R)
    for e in missing:
        print(C.RED + "  MISSING  " + e + "   listed but not on disk" + C.R)
    if changed:
        print()
        print("  The console is holding an old copy of each CHANGED file. On the")
        print("  next load they must come back 200, not 304. If you still see 304,")
        print("  the console did not re-read the manifest - reload the page again.")


def main():
    if "--bump" in sys.argv:
        bump_manifest()

    ip = lan_ip()
    if "--ip" in sys.argv:
        pos = sys.argv.index("--ip")
        if pos + 1 >= len(sys.argv):
            raise SystemExit("--ip requires the PC LAN address reachable from the PS4")
        ip = sys.argv[pos + 1]
    print()
    print(C.CYN + C.B + "=" * 74 + C.R)
    print(C.CYN + C.B + "  zrm chain server" + C.R)
    print(C.CYN + "=" * 74 + C.R)
    print()
    print("  Open this short link on the PS4 browser:")
    print("      " + C.GRN + C.B + "http://%s:%d/index.html" % (ip, PORT) + C.R)
    print()
    print("  " + C.D + "?verbose=1 stops the chain truncating its log lines" + C.R)
    print("  " + C.D + "If VPN auto-detection is wrong, restart with --ip <PC-LAN-IP>." + C.R)
    print("  " + C.D + "root: " + ROOT + C.R)
    print("  " + C.D + "log:  " + LOG + C.R)



    proof_files = ("h.html", "h1_webprocess.html", "a.html", "repl.html",
                   "chain_afunix.js", "core.js", "mem.js",
                   "int64.js", "ps4_offsets.js", "patches/1400.bin",
                   "patches/hen.bin", "payload.bin")
    proof_hashes = []
    for name in proof_files:
        path = os.path.join(ROOT, name)
        if os.path.isfile(path):
            with open(path, "rb") as pf:
                digest = hashlib.sha256(pf.read()).hexdigest()
            proof_hashes.append((name, digest))



    try:
        _txt = open(os.path.join(ROOT, "ps4_offsets.js"), encoding="utf-8").read()
        _rows = sorted(set(re.findall(r'PS4\["(\d+\.\d+)"\]', _txt))
                       | set(re.findall(r'^\s*"(\d+\.\d+)":', _txt, re.M)))
        print("  " + C.D + "offset rows on disk: " + " ".join(_rows) + C.R)
    except Exception as _e:
        print("  " + C.RED + "could not read ps4_offsets.js: %s" % _e + C.R)
    print("  " + C.D + "chain evidence SHA-256:" + C.R)
    for name, digest in proof_hashes:
        print("  " + C.D + "  " + name + "  " + digest + C.R)
    print()
    print("  " + C.D + "Edited a chain file? Run with --bump, or the console"
          + " keeps serving" + C.R)
    print("  " + C.D + "the copy it already cached." + C.R)
    print()
    print(C.D + "  Ctrl+C to stop" + C.R)
    print(C.CYN + "=" * 74 + C.R)
    print()

    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write("\n=== run %s ===\n" % datetime.datetime.now().isoformat(timespec="seconds"))
        for name, digest in proof_hashes:
            fh.write("ARTIFACT-SHA256\t%s\t%s\n" % (name, digest))

    print("  " + C.MAG + C.B + "OPTIONAL LIVE REPL" + C.R)
    print("      1. on the PS4 browser open   " + C.B + "http://%s:%d/h1_webprocess.html?repl=1&verbose=1&h1=1&slots=5000000&primattempts=1" % (ip, PORT) + C.R)
    print("      2. on THIS machine's browser open   "
          + C.GRN + C.B + "http://%s:%d/repl.html?v=fw1400-lowmem1" % (ip, PORT) + C.R)
    print("  " + C.D + "Type JS in that page; it is eval'd in the PS4 WebProcess and the"
          + " result comes back." + C.R)
    print("  " + C.GRN + C.B + "safe HackerOne command: h1Proof()" + C.R)
    print("  " + C.D + "in scope: h1Proof,sc,scRaw,callAddr,p,alloc,int64,SYS,off,libkernelBase,"
          + "dceopen(),dceop(op,id),r8,r4," + C.R)
    print("  " + C.D + "          routeLeakProof(), routeAioImageAnchor(rounds)," + C.R)
    print("  " + C.D + "          raceDce(id,preSpin), rOpen(n), rSpray(lo,hi), rFree(),"
          + " reclaimLeak(id,preSpin,lo,hi)" + C.R)
    print("  " + C.D + "          u512Open(n), u512Spray(len,lo,hi), u512Hole(start,step),"
          + " u512Status(), u512Close()  [device-confirmed normal groom; not UAF]" + C.R)
    print("  " + C.D + "stdin still works but the terminal truncates long lines - use the"
          + " page." + C.R)
    print()

    def stdin_feeder():


        try:
            for line in sys.stdin:
                line = line.rstrip("\n")
                if line != "":
                    CMDQ.put(line)
                    feed_add("cmd", line)
        except Exception:
            pass
    threading.Thread(target=stdin_feeder, daemon=True).start()

    try:
        with Server(("0.0.0.0", PORT), Handler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        print()
        print(C.YEL + "  Stopped. Log saved to %s" % LOG + C.R)
        print()
    except OSError as e:
        print(C.RED + "  Could not listen on %d: %s" % (PORT, e) + C.R)
        print(C.D + "  Port is busy - stop the other http.server first." + C.R)
        sys.exit(1)


if __name__ == "__main__":
    main()
