"""Yerli server: 127.0.0.1-də kiçik HTTP server + JSON API + brauzer paneli.

Veb panel də, Telegram bot da (modemkit/telegram.py) EYNI `Manager`-dən
istifadə edir — ona görə botu sonra əlavə etmək asandır: bütün funksiyalar
artıq bu API-dədir.
"""
from __future__ import annotations
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from .device import Manager, ports
from . import connection
from .telegram import Service

MGR = Manager()   # bütün proqram üçün bir modem
BOT = Service(MGR)
READS = {"/api/ports", "/api/link", "/api/status", "/api/sms", "/api/net", "/api/bot"}   # qalan hər şey yalnız POST

PAGE = """<!doctype html><html lang="az"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Modem Paneli</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Roboto,sans-serif;background:#0b1220;color:#e6edf6}
header{background:#111a2e;padding:14px 20px;border-bottom:1px solid #1e2b45;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0;letter-spacing:.5px}.badge{font-size:12px;color:#8aa0c0;border:1px solid #28395c;border-radius:20px;padding:3px 10px}
.bar{margin-left:auto;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
select,input,textarea{background:#0b1220;border:1px solid #28395c;color:#e6edf6;border-radius:8px;padding:8px 10px;font-size:14px}
button{background:#2f6bff;border:0;color:#fff;border-radius:8px;padding:8px 14px;font-size:14px;cursor:pointer}
button:hover{background:#4a80ff}button.sec{background:#1e2b45}button.sec:hover{background:#28395c}
button.del{background:#3a1d2a;color:#ff9a9a}button.del:hover{background:#5a2636}.msg .del{padding:3px 10px;font-size:12px;margin-left:10px}
#status{font-size:13px;color:#8aa0c0}main{padding:18px;max-width:1000px;margin:0 auto}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:14px}.tabs button{background:#111a2e;border:1px solid #1e2b45}
.tabs button.on{background:#2f6bff;border-color:#2f6bff}.panel{display:none}.panel.on{display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.card{background:#111a2e;border:1px solid #1e2b45;border-radius:14px;padding:16px}
.card h2{font-size:12px;text-transform:uppercase;letter-spacing:1px;color:#8aa0c0;margin:0 0 10px}
.row{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #16223c;font-size:14px;gap:10px}
.row:last-child{border:0}.row b{color:#fff;text-align:right;word-break:break-all}
.sig{display:flex;gap:4px;align-items:flex-end;height:26px}.sig i{width:7px;background:#28395c;border-radius:2px}.sig i.on{background:#39d98a}
.lock-on{color:#ffb020}.lock-off{color:#39d98a}
.send{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}.send .t{flex:1;min-width:180px}textarea{font-family:Consolas,monospace;resize:vertical}
#simhint{display:none;margin-top:14px;border-color:#ffb020;color:#ffd48a;font-size:14px}
.msg{background:#111a2e;border:1px solid #1e2b45;border-radius:12px;padding:12px;margin-bottom:8px}
.msg .meta{font-size:12px;color:#8aa0c0;display:flex;justify-content:space-between;margin-bottom:6px}
pre{background:#0b1220;border:1px solid #1e2b45;border-radius:10px;padding:12px;white-space:pre-wrap;margin:8px 0 0;font-size:13px}
.hint{color:#8aa0c0;font-size:13px}.err{color:#ff6b6b}h2.sec{font-size:14px;color:#cdd9ee;margin:0 0 8px}
</style></head><body>
<header><h1>MODEM PANELİ</h1><span class="badge" id="mode">qoşulmayıb</span>
<div class="bar"><select id="port"></select><button class="sec" onclick="refreshPorts()">Portlar</button>
<button onclick="connect()">Qoşul</button><span id="status">modem axtarılır...</span></div></header>
<main>
<div class="tabs">
<button class="on" onclick="tab(0,this)">Cihaz</button><button onclick="tab(1,this)">SMS</button>
<button onclick="tab(2,this)">USSD / Balans</button><button onclick="tab(3,this)">İnternet</button>
<button onclick="tab(4,this)">AT konsol</button><button onclick="tab(5,this);loadBot()">Telegram</button></div>

<div class="panel on">
<div class="grid">
<div class="card"><h2>Cihaz</h2>
<div class="row"><span>Model</span><b id="model">—</b></div><div class="row"><span>IMEI</span><b id="imei">—</b></div>
<div class="row"><span>Firmware</span><b id="firmware">—</b></div><div class="row"><span>Hardware</span><b id="hardware">—</b></div></div>
<div class="card"><h2>Vəziyyət</h2>
<div class="row"><span>SIM</span><b id="sim">—</b></div><div class="row"><span>Operator</span><b id="operator">—</b></div>
<div class="row"><span>Şəbəkə</span><b id="network">—</b></div>
<div class="row"><span>Siqnal</span><b id="signal">—</b></div>
<div class="row"><span>Güc</span><span class="sig" id="sigbar"></span></div>
<div class="row"><span>Kilid</span><b id="lock">—</b></div></div></div>
<div class="card" id="simhint"></div>
<div class="send"><button class="sec" onclick="load()">Yenilə</button>
<button class="sec" id="unlockbtn" style="display:none" onclick="unlock()">Kodla aç</button>
<button class="sec" id="combtn" style="display:none" onclick="toCom()">COM rejiminə keçir</button></div></div>

<div class="panel"><h2 class="sec">SMS <button class="sec" onclick="loadSms()">Yenilə</button>
<button class="del" id="delall" style="display:none" onclick="delSms()">Hamısını sil</button></h2>
<div id="sms" class="hint">Modem qoşulanda mesajlar burada görünəcək.</div>
<div class="send"><input id="num" placeholder="+994501234567" size="16">
<input id="txt" class="t" placeholder="Mesaj"><button onclick="sendSms()">Göndər</button></div>
<div id="smsmsg" class="hint"></div></div>

<div class="panel"><h2 class="sec">USSD / Balans</h2>
<div class="send"><input id="code" value="*100#" size="12" oninput="codeEdited=true"><button onclick="ussd()">Sorğu göndər</button></div>
<div class="hint" id="ussdnote" style="margin-top:8px"></div><pre id="ussdout">—</pre></div>

<div class="panel"><h2 class="sec">İnternet</h2>
<div class="send"><input id="apn" placeholder="APN (məs. internet)" size="16"><button onclick="setApn()">APN yaz</button></div>
<div class="send"><select id="conns"></select><button class="sec" onclick="loadNet()">Yenilə</button>
<button onclick="netConnect()">Qoşul</button><button class="sec" onclick="netDisc()">Kəs</button></div>
<pre id="netout">Qeyd: faktiki internet qoşulması Windows-dakı bir şəbəkə bağlantısını (və ya Mobile Partner) tələb edir.</pre></div>

<div class="panel"><h2 class="sec">AT konsol <span class="hint">(təhlükəli əmrlər bağlıdır)</span></h2>
<div class="hint">Bir neçə əmri birdən yaza bilərsiniz, ardıcıl göndəriləcək. Enter göndərir, Shift+Enter yeni sətir açır.</div>
<div class="send"><textarea id="at" class="t" rows="3" spellcheck="false" placeholder="AT əmri" onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();atrun();}">ATI</textarea><button onclick="atrun()">Göndər</button></div>
<pre id="atout">—</pre></div>

<div class="panel"><h2 class="sec">Telegram bot</h2>
<div class="hint">Token-i @BotFather-dan, chat id-ni @userinfobot-dan alın. Bot yalnız bu chat id-yə cavab verir və proqram açıq olanda işləyir. Token bu kompüterdə saxlanır.</div>
<div class="send"><input id="bottok" class="t" type="password" autocomplete="off" placeholder="Bot token"><input id="botid" placeholder="Chat id" size="14">
<button onclick="botOn()">İşə sal</button><button class="sec" onclick="botOff()">Söndür və sil</button></div>
<pre id="botout">—</pre></div>
</main>
<script>
const $=id=>document.getElementById(id);
function st(t,e){$("status").textContent=t;$("status").className=e?"err":"";}
function tab(i,b){document.querySelectorAll('.tabs button').forEach(x=>x.classList.remove('on'));
 b.classList.add('on');document.querySelectorAll('.panel').forEach((p,j)=>p.classList.toggle('on',j===i));}
async function get(p){const r=await fetch(p);const j=await r.json();if(!j.ok)throw new Error(j.error||"xəta");return j.data;}
async function post(p,b){const r=await fetch(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});
 const j=await r.json();if(!j.ok)throw new Error(j.error||"xəta");return j.data;}
function esc(s){return(s||"").replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));}
let codeEdited=false;
function show(d){if(d.balance){if(!codeEdited)$("code").value=d.balance.code;$("ussdnote").textContent=d.balance.note;}
 for(const k of ["model","imei","firmware","hardware","sim","operator","network","signal"])if(k in d)$(k).textContent=d[k];
 const H=$("simhint");H.textContent=d.sim_hint?d.sim+": "+d.sim_hint:"";H.style.display=d.sim_hint?"block":"none";
 $("mode").textContent=d.mode||"—";const L=$("lock");if("lock"in d){L.textContent=d.lock;L.className=/AÇIQ|Açıq/.test(d.lock)?"lock-off":"lock-on";}
 const bar=$("sigbar");bar.innerHTML="";for(let i=0;i<5;i++){const x=document.createElement("i");x.style.height=(8+i*4)+"px";if(i<(d.signal_level||0))x.className="on";bar.appendChild(x);}
 $("unlockbtn").style.display=d.locked?"inline-block":"none";$("combtn").style.display=d.kind==="HiLink"?"inline-block":"none";}
async function toCom(){st("keçirilir, 1 dəqiqəyə qədər çəkə bilər...");try{show(await post("/api/to-com"));st("qoşuldu");}catch(e){st(e.message,1);}}
function botShow(d){$("botout").textContent="Vəziyyət: "+d.state;}
async function loadBot(){try{botShow(await get("/api/bot"));}catch(e){$("botout").textContent=e.message;}}
async function botOn(){try{botShow(await post("/api/bot/start",{token:$("bottok").value,allowed:$("botid").value}));$("bottok").value="";setTimeout(loadBot,3000);}catch(e){$("botout").textContent=e.message;}}
async function botOff(){try{botShow(await post("/api/bot/remove"));}catch(e){$("botout").textContent=e.message;}}
async function refreshPorts(){try{const p=await get("/api/ports");const s=$("port"),v=s.value;s.innerHTML='<option value="auto">Avtomatik tap</option>'+
 p.map(x=>`<option value="${x.id}">${esc(x.id)} — ${esc(x.name)}</option>`).join("")+'<option value="hilink">HiLink (192.168.8.1)</option>';if([...s.options].some(o=>o.value===v))s.value=v;}catch(e){st(e.message,1);}}
async function connect(){st("qoşulur...");try{show(await post("/api/connect",{target:$("port").value}));st("qoşuldu");}catch(e){st(e.message,1);}}
async function load(){st("yenilənir...");try{show(await get("/api/status"));st("hazır");}catch(e){st(e.message,1);}}
async function unlock(){const c=prompt("Operatordan aldığın unlock kodu (hər səhv kod bir cəhd aparır):");if(!c)return;
 try{const r=await post("/api/unlock",{code:c});alert(r.text);load();}catch(e){alert(e.message);}}
let smsList=[];
async function loadSms(){const b=$("sms");b.textContent="oxunur...";$("delall").style.display="none";
 try{showSms(await get("/api/sms"));}catch(e){b.className="err";b.textContent=e.message;}}
async function delSms(i){const l=i===undefined?smsList:[smsList[i]];if(!l.length)return;
 if(!confirm(i===undefined?`Göstərilən ${l.length} SMS modemdən silinsin? Geri qaytarmaq olmur.`:`${l[0].sender} — bu SMS silinsin? Geri qaytarmaq olmur.`))return;
 const m=$("smsmsg");m.className="hint";m.textContent="silinir...";document.querySelectorAll(".del").forEach(x=>x.disabled=true);
 try{const r=await post("/api/sms/delete",{messages:l});showSms(r.messages);
 m.className=r.failed?"err":"hint";m.textContent=r.failed?r.failed+" SMS silinmədi":"silindi";}
 catch(e){m.className="err";m.textContent=e.message;document.querySelectorAll(".del").forEach(x=>x.disabled=false);}}
function showSms(l){const b=$("sms");smsList=l;const D=$("delall");D.disabled=false;D.style.display=l.length?"inline-block":"none";
 if(!l.length){b.className="hint";b.textContent="SMS yoxdur";return;}b.className="";
 b.innerHTML=l.map((s,i)=>`<div class="msg"><div class="meta"><span>${esc(s.sender)}</span><span>${esc(s.time)}<button class="del" onclick="delSms(${i})">Sil</button></span></div>${esc(s.text)}</div>`).join("");}
async function sendSms(){const m=$("smsmsg");m.className="hint";m.textContent="göndərilir...";
 try{await post("/api/sms/send",{number:$("num").value.trim(),text:$("txt").value});m.textContent="göndərildi";$("txt").value="";}catch(e){m.className="err";m.textContent=e.message;}}
async function ussd(){const o=$("ussdout");o.textContent="Sorğu göndərildi, cavab gözlənilir. Cavab SMS ilə gəlirsə, 1 dəqiqəyə qədər çəkə bilər...";try{o.textContent=await post("/api/ussd",{code:$("code").value.trim()});}catch(e){o.textContent=e.message;}}
async function setApn(){try{await post("/api/apn",{apn:$("apn").value.trim()});$("netout").textContent="APN yazıldı";}catch(e){$("netout").textContent=e.message;}}
async function loadNet(){try{const d=await get("/api/net");$("conns").innerHTML=d.connections.map(n=>`<option>${esc(n)}</option>`).join("")||'<option value="">— bağlantı yoxdur —</option>';
 $("netout").textContent=`Attach: ${d.attached?"var":"yox"}  Aktiv: ${d.active?"var":"yox"}  APN: ${d.apn||"-"}`;}catch(e){$("netout").textContent=e.message;}}
async function netConnect(){try{$("netout").textContent=await post("/api/net/connect",{name:$("conns").value});}catch(e){$("netout").textContent=e.message;}}
async function netDisc(){try{$("netout").textContent=await post("/api/net/disconnect",{name:$("conns").value});}catch(e){$("netout").textContent=e.message;}}
async function atrun(){const o=$("atout");o.textContent="...";try{o.textContent=await post("/api/at",{cmd:$("at").value});}catch(e){o.textContent=e.message;}}
let seq=-1,linked=false,quiet=false;
const EMPTY={mode:"qoşulmayıb",model:"—",imei:"—",firmware:"—",hardware:"—",sim:"—",operator:"—",network:"—",signal:"—",lock:"—"};
async function poll(){try{const d=await get("/api/link");
 if(d.seq!==seq){const first=seq<0;seq=d.seq;linked=d.connected;refreshPorts();
  if(linked){show(d.snapshot);st("qoşuldu");loadSms();setTimeout(quietLoad,8000);}
  else if(!first){show(EMPTY);showSms([]);}}
 if(!linked)st(d.note||"modem axtarılır...",d.note);}catch(e){st("proqramla əlaqə yoxdur",1);}
 setTimeout(poll,2000);}
async function quietLoad(){if(!linked||quiet)return;quiet=true;const s=seq;try{const d=await get("/api/status");if(s===seq)show(d);}catch(e){}quiet=false;}
setInterval(()=>{if(document.querySelector(".panel").classList.contains("on"))quietLoad();},20000);
refreshPorts();poll();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

    def _ok(self, data):
        self._json({"ok": True, "data": data})

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def _route(self, path, body):
        if path == "/api/ports":
            return ports()
        if path == "/api/link":
            return MGR.link()
        if path == "/api/connect":
            return MGR.connect(body.get("target", "auto"))
        if path == "/api/to-com":
            return MGR.to_com()
        if path == "/api/status":
            return MGR.run(lambda m: m.snapshot())
        if path == "/api/sms":
            return MGR.run(lambda m: m.read_sms())
        if path == "/api/sms/send":
            return MGR.run(lambda m: m.send_sms(body.get("number", ""), body.get("text", "")) or "ok")
        if path == "/api/sms/delete":
            return MGR.run(lambda m: m.delete_sms(body.get("messages")))
        if path == "/api/ussd":
            return MGR.run(lambda m: m.ussd(body.get("code", "")))
        if path == "/api/at":
            return MGR.run(lambda m: m.at(body.get("cmd", "")))
        if path == "/api/unlock":
            return MGR.run(lambda m: m.unlock(body.get("code", "")))
        if path == "/api/apn":
            return MGR.run(lambda m: connection.set_apn(m, body.get("apn", "")) or "ok")
        if path == "/api/bot":
            return BOT.status()
        if path == "/api/bot/start":
            return BOT.start(body.get("token", ""), body.get("allowed", ""))
        if path == "/api/bot/remove":
            return BOT.remove()
        if path == "/api/net":
            ps = MGR.run(lambda m: connection.packet_status(m))
            return {**ps, "connections": connection.dialups()}
        if path == "/api/net/connect":
            return connection.connect(body.get("name", ""))
        if path == "/api/net/disconnect":
            return connection.disconnect(body.get("name", ""))
        return None

    def _trusted(self) -> bool:
        """Başqa saytlar brauzer vasitəsilə modemə əmr göndərə bilməsin."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}") and origin in (None, f"http://{host}")

    def _api(self, path, body):
        try:
            data = self._route(path, body())
            self._json({"ok": False, "error": "tapılmadı"}, 404) if data is None else self._ok(data)
        except Exception as e:
            self._json({"ok": False, "error": str(e)})

    def do_GET(self):
        path = urlparse(self.path).path
        if not self._trusted():
            return self._json({"ok": False, "error": "icazə yoxdur"}, 403)
        if path in ("/", "/index.html"):
            return self._send(PAGE.encode(), "text/html; charset=utf-8")
        if path not in READS:
            return self._json({"ok": False, "error": "tapılmadı"}, 404)
        self._api(path, dict)

    def do_POST(self):
        if not self._trusted() or not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._json({"ok": False, "error": "icazə yoxdur"}, 403)
        self._api(urlparse(self.path).path, self._body)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # Windows-da iki nüsxə eyni portu paylaşmasın


def make_server(port: int = 8700) -> Server:
    return Server(("127.0.0.1", port), Handler)


def serve(port: int = 8700, open_browser: bool = True) -> None:
    import webbrowser
    if sys.stdout:
        sys.stdout.reconfigure(errors="replace")
    url = f"http://127.0.0.1:{port}/"
    try:
        srv = make_server(port)
    except OSError:
        print("Proqram artıq açıqdır, panel brauzerdə göstərilir.")
        webbrowser.open(url)
        return
    MGR.watch()
    BOT.load()
    print(f"Modem paneli: {url}  (bağlamaq üçün bu pəncərəni qapadın)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
