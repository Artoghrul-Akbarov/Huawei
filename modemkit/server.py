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
from . import autostart, connection, extras, stk, voice
from .monitor import Monitor
from .telegram import CONFIG, Service

MGR = Manager()   # bütün proqram üçün bir modem
BOT = Service(MGR)
SHOW = None       # pəncərəni göstərən funksiya (window.py verir)
MON = Monitor(MGR, BOT.notify, CONFIG.parent / "seen.json")
READS = {"/api/ports", "/api/link", "/api/status", "/api/sms", "/api/net", "/api/bot",
         "/api/radio", "/api/contacts", "/api/forward", "/api/settings", "/api/call", "/api/voice"}   # qalan hər şey yalnız POST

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
.send{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}#callbar{display:none;margin-bottom:14px;border-color:#39d98a;justify-content:space-between;align-items:center;gap:10px}
label{font-size:14px;display:flex;gap:6px;align-items:center}#stk .send button{text-align:left}
.send .t{flex:1;min-width:180px}textarea{font-family:Consolas,monospace;resize:vertical}
#simhint{display:none;margin-top:14px;border-color:#ffb020;color:#ffd48a;font-size:14px}
.msg{background:#111a2e;border:1px solid #1e2b45;border-radius:12px;padding:12px;margin-bottom:8px}
.msg .meta{font-size:12px;color:#8aa0c0;display:flex;justify-content:space-between;margin-bottom:6px}
pre{background:#0b1220;border:1px solid #1e2b45;border-radius:10px;padding:12px;white-space:pre-wrap;margin:8px 0 0;font-size:13px}
.hint{color:#8aa0c0;font-size:13px}.err{color:#ff6b6b}h2.sec{font-size:14px;color:#cdd9ee;margin:0 0 8px}
body{background:#05070d}
.phone{max-width:430px;margin:0 auto;min-height:100vh;background:#0b1220;display:flex;flex-direction:column;position:relative}
.topbar{display:flex;align-items:center;gap:8px;padding:10px 14px;background:#111a2e;border-bottom:1px solid #1e2b45;font-size:13px}
.topbar #mode{color:#cdd9ee}.topbar #status{margin-left:auto;color:#8aa0c0}.topbar select{padding:4px 6px;font-size:12px;max-width:130px}
main{padding:14px;max-width:none;margin:0;flex:1;padding-bottom:92px}
.bottomnav{position:fixed;left:50%;transform:translateX(-50%);bottom:0;width:100%;max-width:430px;display:flex;background:#0e1626;border-top:1px solid #1e2b45;z-index:5}
.bottomnav button{flex:1;background:none;border:0;border-radius:0;color:#8aa0c0;font-size:11px;padding:8px 2px;display:flex;flex-direction:column;align-items:center;gap:2px}
.bottomnav button b{font-size:19px;font-weight:400}.bottomnav button.on{color:#4a80ff;background:#111a2e}
#moremenu{display:none;position:fixed;left:50%;transform:translateX(-50%);bottom:62px;width:100%;max-width:430px;background:#0e1626;border-top:1px solid #1e2b45;padding:8px;gap:6px;flex-wrap:wrap;z-index:5}
#moremenu.open{display:flex}#moremenu button{background:#1e2b45;flex:1 1 30%}
.keypad{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;max-width:290px;margin:12px auto}
.key{background:#1a2740;border:0;border-radius:50%;aspect-ratio:1;font-size:26px;color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;cursor:pointer;padding:0}
.key:hover{background:#28395c}.key small{font-size:9px;color:#8aa0c0;margin-top:-2px}
#dialnum{font-size:30px;text-align:center;border:0;background:none;width:100%;letter-spacing:2px;padding:8px 0}
.dialrow{display:flex;align-items:center;justify-content:center;gap:22px;margin-top:4px}
.callbtn{background:#2bb673;width:60px;height:60px;border-radius:50%;font-size:26px;padding:0}
.callbtn:hover{background:#34d98a}.callbtn.hang{background:#e5484d}.callbtn.hang:hover{background:#ff5c61}
.backsp{background:none;color:#8aa0c0;font-size:22px;padding:0;width:48px}.backsp:hover{background:none;color:#fff}
.tabs{display:none}
/* Android telefon görünüşü */
body{background:#070b11;font-family:Roboto,system-ui,Segoe UI,sans-serif}
.phone{background:#0e1522;box-shadow:0 0 0 1px #16233a}
.topbar{background:#15233b;padding:12px 16px;font-size:14px;position:sticky;top:0;z-index:4;box-shadow:0 2px 6px rgba(0,0,0,.35)}
.topbar #mode{font-weight:600;color:#eaf1fb}.topbar #status{font-size:12px}
main{padding:14px 14px 96px}
.card{border-radius:18px;background:#13203a;border-color:#1c2c4d}
button{border-radius:12px}
.bottomnav{background:#101a2c;border-top:1px solid #1c2c4d;box-shadow:0 -2px 10px rgba(0,0,0,.4)}
.bottomnav button{padding:9px 2px;transition:color .15s}.bottomnav button b{font-size:20px}
.bottomnav button.on{color:#5b8cff;background:#15233b}
#moremenu{background:#101a2c;border-top:1px solid #1c2c4d}#moremenu button{background:#1c2c4d;border-radius:12px;padding:10px}
.key{background:#18263f;transition:background .12s}.key:hover,.key:active{background:#243a5e}
.callbtn{box-shadow:0 6px 16px rgba(43,182,115,.45)}.callbtn.hang{box-shadow:0 6px 16px rgba(229,72,77,.45)}
#dialnum{color:#fff}
.msg{border-radius:14px;background:#13203a;border-color:#1c2c4d}
input,select,textarea{border-radius:10px;border-color:#28395c}
/* sabit telefon ekranı: yalnız orta hissə sürüşür */
html,body{height:100%;overflow:hidden}
.phone{height:100vh}
main{overflow-y:auto;min-height:0;padding-bottom:16px}
.topbar{align-items:baseline}
.topbar #screentitle{font-size:19px;font-weight:600;color:#fff}
.topbar #mode{margin-left:auto;font-size:11px;color:#8aa0c0;font-weight:400}
.topbar #status{font-size:11px;color:#6b7fa0;margin-left:8px}
/* SMS söhbət balonları */
.bubble{background:#17263f;border-radius:4px 16px 16px 16px;padding:10px 13px;margin:10px 0;max-width:88%}
.bubble .who{font-size:12px;color:#6ea0ff;font-weight:600;margin-bottom:3px}
.bubble .txt{font-size:14px;white-space:pre-wrap;word-break:break-word;color:#eaf1fb}
.bubble .foot{font-size:11px;color:#8aa0c0;margin-top:6px;display:flex;justify-content:space-between;align-items:center}
.bubble .foot .del{padding:2px 8px;font-size:11px;margin:0}
/* kontakt siyahısı — avatarlı */
.contact{display:flex;align-items:center;gap:12px;padding:10px 2px;border-bottom:1px solid #16223c}
.avatar{width:42px;height:42px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;color:#fff;font-size:16px;font-weight:600}
.cinfo{flex:1;min-width:0}.cname{font-size:15px;color:#fff}.cnum{font-size:12px;color:#8aa0c0}
.compose{position:sticky;bottom:0;background:#0e1522;padding:8px 0 4px;margin-top:6px}
</style></head><body>
<div class="phone">
<div class="topbar"><b id="screentitle">Zəng</b><span id="mode"></span><span id="status">modem axtarılır...</span></div>
<main>
<div class="card" id="callbar"><span id="callnum"></span><button class="del" onclick="rejectCall()">Rədd et</button></div>

<div class="panel">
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
<div class="send">
<button class="sec" id="unlockbtn" style="display:none" onclick="unlock()">Kodla aç</button>
<button class="sec" id="combtn" style="display:none" onclick="toCom()">COM rejiminə keçir</button></div></div>

<div class="panel"><h2 class="sec">SMS
<button class="del" id="delall" style="display:none" onclick="delSms()">Hamısını sil</button></h2>
<div id="sms" class="hint">Modem qoşulanda mesajlar burada görünəcək.</div>
<div class="send compose"><input id="num" placeholder="Nömrə" size="12">
<input id="txt" class="t" placeholder="Mesaj"><button onclick="sendSms()">Göndər</button></div>
<div id="smsmsg" class="hint"></div></div>

<div class="panel"><h2 class="sec">USSD / Balans</h2>
<div class="send"><input id="code" value="*100#" size="12" oninput="codeEdited=true"><button onclick="ussd()">Sorğu göndər</button></div>
<div class="hint" id="ussdnote" style="margin-top:8px"></div><pre id="ussdout">—</pre></div>

<div class="panel"><h2 class="sec">İnternet</h2>
<div class="send"><input id="apn" placeholder="APN (məs. internet)" size="16"><button onclick="setApn()">APN yaz</button></div>
<div class="send"><select id="conns"></select>
<button onclick="netConnect()">Qoşul</button><button class="sec" onclick="netDisc()">Kəs</button></div>
<div id="netstat" class="hint" style="margin-top:8px"></div><pre id="netout">Qeyd: faktiki internet qoşulması Windows-dakı bir şəbəkə bağlantısını (və ya Mobile Partner) tələb edir.</pre></div>

<div class="panel"><h2 class="sec">Şəbəkə</h2>
<div class="grid"><div class="card"><h2>Siqnal</h2><div id="radio" class="hint">—</div></div>
<div class="card"><h2>Trafik (modemin sayğacı)</h2><div id="traffic" class="hint">—</div>
<div class="send"><button class="sec" onclick="clearTraffic()">Sıfırla</button></div></div></div>
<div class="send"><button class="sec" onclick="setMode('auto')">Avtomatik</button><button class="sec" onclick="setMode('3g')">Yalnız 3G</button>
<button class="sec" onclick="setMode('2g')">Yalnız 2G</button></div><div id="radiomsg" class="hint"></div></div>

<div class="panel"><h2 class="sec">SIM kontaktları</h2>
<div id="contacts" class="hint">—</div>
<div class="send"><input id="cname" class="t" maxlength="20" placeholder="Ad"><input id="cnum" placeholder="+994501234567" size="16">
<button onclick="addContact()">Əlavə et</button></div><div id="contactmsg" class="hint"></div></div>

<div class="panel on">
<div id="callstate" class="hint" style="text-align:center;min-height:20px">Zəng yoxdur</div>
<input id="dialnum" placeholder="Nömrə" autocomplete="off">
<div class="keypad">
<button class="key" onclick="key('1')">1</button><button class="key" onclick="key('2')">2<small>ABC</small></button><button class="key" onclick="key('3')">3<small>DEF</small></button>
<button class="key" onclick="key('4')">4<small>GHI</small></button><button class="key" onclick="key('5')">5<small>JKL</small></button><button class="key" onclick="key('6')">6<small>MNO</small></button>
<button class="key" onclick="key('7')">7<small>PQRS</small></button><button class="key" onclick="key('8')">8<small>TUV</small></button><button class="key" onclick="key('9')">9<small>WXYZ</small></button>
<button class="key" onclick="key('*')">*</button><button class="key" onclick="key('0')">0<small>+</small></button><button class="key" onclick="key('#')">#</button></div>
<div class="dialrow">
<button class="sec" id="answerbtn" style="display:none" onclick="answerCall()">Cavab ver</button>
<button class="callbtn" id="dialbtn" onclick="doCall()" title="Zəng et">&#9742;</button>
<button class="backsp" onclick="backsp()" title="Sil">&#9003;</button>
<button class="callbtn hang" id="hangbtn" style="display:none" onclick="hangupCall()" title="Bitir">&#9742;</button></div>
<div class="hint" id="callhint" style="text-align:center;margin-top:10px">Nömrə yığıb yaşıl düyməyə basın. *100# kimi kodlar da işləyir (USSD).</div>
<div class="hint" id="audiorow" style="text-align:center;margin-top:4px">Səs portu: <select id="voiceport" onchange="setVoicePort()" style="font-size:12px;padding:3px 6px"><option value="">avtomatik</option></select> <span id="audiost"></span></div>
<div id="events" style="display:none"></div></div>

<div class="panel"><h2 class="sec">SIM menyusu <button class="sec" onclick="stkClose()">Söndür</button></h2>
<div class="hint">Sınaq funksiyasıdır. Bəzi bəndlər ödənişli xidmət qoşa bilər. PIN sorğusu görünür, amma PIN göndərmək hələ bağlıdır.</div>
<div class="card" id="stk" style="margin-top:10px">Modem qoşulanda menyu burada açılacaq.</div></div>

<div class="panel"><h2 class="sec">AT konsol <span class="hint">(təhlükəli əmrlər bağlıdır)</span></h2>
<div class="hint">Bir neçə əmri birdən yaza bilərsiniz, ardıcıl göndəriləcək. Enter göndərir, Shift+Enter yeni sətir açır.</div>
<div class="send"><textarea id="at" class="t" rows="3" spellcheck="false" placeholder="AT əmri" onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();atrun();}">ATI</textarea><button onclick="atrun()">Göndər</button></div>
<pre id="atout">—</pre></div>

<div class="panel"><h2 class="sec">Telegram bot</h2>
<div class="hint">Token-i @BotFather-dan, chat id-ni @userinfobot-dan alın. Bot yalnız bu chat id-yə cavab verir və proqram açıq olanda işləyir. Token bu kompüterdə saxlanır.</div>
<div class="send"><input id="bottok" class="t" type="password" autocomplete="off" placeholder="Bot token"><input id="botid" placeholder="Chat id" size="14">
<button onclick="botOn()">İşə sal</button><button class="sec" onclick="botOff()">Söndür və sil</button></div>
<div class="send"><label><input type="checkbox" id="optnotify" onchange="botOpt()"> Yeni SMS və zəngləri avtomatik göndər</label>
<label><input type="checkbox" id="optmask" onchange="botOpt()"> Təsdiq kodlarını gizlət (••••)</label></div>
<pre id="botout">—</pre></div>

<div class="panel"><h2 class="sec">Ayarlar</h2>
<div class="card" style="margin-bottom:12px"><label>Modem portu <select id="port" onchange="connect()" style="margin-left:8px"></select></label>
<div class="hint" style="margin-top:6px">Adətən avtomatik tapılır. Problem olsa, portu əllə seçin.</div></div>
<div class="card"><label><input type="checkbox" id="autostart" onchange="setAuto()"> Windows başlayanda proqram da açılsın</label>
<div class="hint" style="margin-top:8px">Seçsəniz, proqram Windows ilə birlikdə saatın yanında gizli açılır. Seçməsəniz, yalnız özünüz açanda işləyir.</div></div>
<div class="hint" style="margin-top:12px">X basanda proqram bağlanmır, saatın yanında işləyir. Tam bağlamaq üçün həmin ikona sağ klik edib "Çıxış" seçin.</div>
<h2 class="sec" style="margin-top:18px">Zəng yönləndirmə</h2>
<div id="forward" class="hint">Bu nömrəyə gələn zənglər başqa nömrəyə keçirilə bilər. Yönlənən zəng üçün operator pul tuta bilər.</div>
<div id="setmsg" class="hint" style="margin-top:8px"></div></div>
</main>
<nav class="bottomnav">
<button class="on" onclick="tab(6,this)"><b>&#9742;</b>Zəng</button>
<button onclick="tab(1,this)"><b>&#9993;</b>Mesaj</button>
<button onclick="tab(5,this)"><b>&#9786;</b>Kontakt</button>
<button onclick="tab(0,this)"><b>&#9707;</b>Cihaz</button>
<button onclick="toggleMore()"><b>&#8943;</b>Daha çox</button></nav>
<div id="moremenu">
<button onclick="tab(2,this)">USSD / Balans</button><button onclick="tab(3,this)">İnternet</button>
<button onclick="tab(4,this)">Şəbəkə</button><button onclick="tab(7,this)">SIM menyusu</button>
<button onclick="tab(8,this)">AT konsol</button><button onclick="tab(9,this);loadBot()">Telegram</button>
<button onclick="tab(10,this);loadSettings();loadForward()">Ayarlar</button></div>
</div>
<script>
const $=id=>document.getElementById(id);
let cur=6;
function st(t,e){$("status").textContent=t;$("status").className=e?"err":"";}
const TITLES={0:"Cihaz",1:"Mesajlar",2:"USSD / Balans",3:"İnternet",4:"Şəbəkə",5:"Kontaktlar",6:"Zəng",7:"SIM menyusu",8:"AT konsol",9:"Telegram",10:"Ayarlar"};
function tab(i,b){document.querySelectorAll('.bottomnav button,#moremenu button').forEach(x=>x.classList.remove('on'));
 cur=i;enter();if(b&&b.closest('.bottomnav'))b.classList.add('on');document.querySelectorAll('.panel').forEach((p,j)=>p.classList.toggle('on',j===i));
 $("screentitle").textContent=TITLES[i]||"";$("moremenu").classList.remove('open');const m=document.querySelector('main');if(m)m.scrollTop=0;}
function toggleMore(){$("moremenu").classList.toggle('open');}
function key(d){const e=$("dialnum");e.value+=d;}
function backsp(){const e=$("dialnum");e.value=e.value.slice(0,-1);}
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
function botShow(d){$("optnotify").checked=d.notify;$("optmask").checked=d.mask;$("botout").textContent="Vəziyyət: "+d.state;}
async function loadBot(){try{botShow(await get("/api/bot"));}catch(e){$("botout").textContent=e.message;}}
async function botOn(){try{botShow(await post("/api/bot/start",{token:$("bottok").value,allowed:$("botid").value}));$("bottok").value="";setTimeout(loadBot,3000);}catch(e){$("botout").textContent=e.message;}}
async function botOff(){try{botShow(await post("/api/bot/remove"));}catch(e){$("botout").textContent=e.message;}}
let portHtml="";
async function refreshPorts(){try{const p=await get("/api/ports");const s=$("port"),v=s.value,h='<option value="auto">Avtomatik tap</option>'+
 p.map(x=>`<option value="${x.id}">${esc(x.id)} — ${esc(x.name)}</option>`).join("")+'<option value="hilink">HiLink (192.168.8.1)</option>';if(h===portHtml)return;portHtml=h;s.innerHTML=h;if([...s.options].some(o=>o.value===v))s.value=v;}catch(e){st(e.message,1);}}
async function connect(){st("qoşulur...");try{show(await post("/api/connect",{target:$("port").value}));st("qoşuldu");}catch(e){st(e.message,1);}}
async function unlock(){const c=prompt("Operatordan aldığın unlock kodu (hər səhv kod bir cəhd aparır):");if(!c)return;
 try{const r=await post("/api/unlock",{code:c});alert(r.text);quietLoad();}catch(e){alert(e.message);}}
let smsList=null,smsBusy=false;
async function loadSms(){if(smsBusy)return;smsBusy=true;const b=$("sms");if(!smsList)b.textContent="oxunur...";
 try{showSms(await get("/api/sms"));}catch(e){if(!smsList){b.className="err";b.textContent=e.message;}}smsBusy=false;}
async function delSms(i){if(smsBusy||!smsList)return;const l=i===undefined?smsList:[smsList[i]];if(!l.length)return;
 if(!confirm(i===undefined?`Göstərilən ${l.length} SMS modemdən silinsin? Geri qaytarmaq olmur.`:`${l[0].sender} — bu SMS silinsin? Geri qaytarmaq olmur.`))return;
 const m=$("smsmsg");m.className="hint";m.textContent="silinir...";smsBusy=true;document.querySelectorAll(".del").forEach(x=>x.disabled=true);
 try{const r=await post("/api/sms/delete",{messages:l});showSms(r.messages);
 m.className=r.failed?"err":"hint";m.textContent=r.failed?r.failed+" SMS silinmədi":"silindi";}
 catch(e){m.className="err";m.textContent=e.message;}
 document.querySelectorAll(".del").forEach(x=>x.disabled=false);smsBusy=false;}
function showSms(l){const b=$("sms");if(l&&smsList&&JSON.stringify(l)===JSON.stringify(smsList))return;smsList=l;l=l||[];const D=$("delall");D.disabled=false;D.style.display=l.length?"inline-block":"none";
 if(!l.length){b.className="hint";b.textContent="SMS yoxdur";return;}b.className="";
 b.innerHTML=l.map((s,i)=>`<div class="bubble"><div class="who">${esc(s.sender)}</div><div class="txt">${esc(s.text)}</div><div class="foot"><span>${esc(s.time)}</span><button class="del" onclick="delSms(${i})">Sil</button></div></div>`).join("");}
async function sendSms(){const m=$("smsmsg");m.className="hint";m.textContent="göndərilir...";
 try{await post("/api/sms/send",{number:$("num").value.trim(),text:$("txt").value});m.textContent="göndərildi";$("txt").value="";}catch(e){m.className="err";m.textContent=e.message;}}
async function ussd(){const o=$("ussdout");o.textContent="Sorğu göndərildi, cavab gözlənilir. Cavab SMS ilə gəlirsə, 1 dəqiqəyə qədər çəkə bilər...";try{o.textContent=await post("/api/ussd",{code:$("code").value.trim()});}catch(e){o.textContent=e.message;}}
async function setApn(){try{await post("/api/apn",{apn:$("apn").value.trim()});$("netout").textContent="APN yazıldı";}catch(e){$("netout").textContent=e.message;}}
let connHtml="";
async function loadNet(){try{const d=await get("/api/net");const h=d.connections.map(n=>`<option>${esc(n)}</option>`).join("")||'<option value="">— bağlantı yoxdur —</option>';
 if(h!==connHtml){connHtml=h;$("conns").innerHTML=h;}
 $("netstat").textContent=`Şəbəkəyə qoşulub: ${d.attached?"hə":"yox"} · İnternet aktivdir: ${d.active?"hə":"yox"} · APN: ${d.apn||"-"}`;}catch(e){if(!$("netstat").textContent)$("netstat").textContent=e.message;}}
async function netConnect(){try{$("netout").textContent=await post("/api/net/connect",{name:$("conns").value});}catch(e){$("netout").textContent=e.message;}}
async function netDisc(){try{$("netout").textContent=await post("/api/net/disconnect",{name:$("conns").value});}catch(e){$("netout").textContent=e.message;}}
async function atrun(){const o=$("atout");o.textContent="...";try{o.textContent=await post("/api/at",{cmd:$("at").value});}catch(e){o.textContent=e.message;}}
async function loadSettings(){const d=await act("setmsg","",()=>get("/api/settings"));if(d){$("autostart").checked=d.autostart;$("autostart").disabled=!d.supported;}}
async function setAuto(){const on=$("autostart").checked;const d=await act("setmsg","...",()=>post("/api/settings/autostart",{on}),on?"Seçildi: Windows ilə açılacaq":"Söndürüldü");$("autostart").checked=d?d.autostart:!on;}
async function botOpt(){try{botShow(await post("/api/bot/options",{notify:$("optnotify").checked,mask:$("optmask").checked}));}catch(e){$("botout").textContent=e.message;}}
function rows(l){return l.map(([a,b])=>`<div class="row"><span>${esc(a)}</span><b>${esc(String(b))}</b></div>`).join("");}
function sz(n){for(const u of ["B","KB","MB"]){if(n<1024)return n.toFixed(u==="B"?0:1)+" "+u;n/=1024;}return n.toFixed(2)+" GB";}
function dur(s){return Math.floor(s/3600)+" saat "+Math.floor(s%3600/60)+" dəq";}
function showRadio(d){$("radio").className=$("traffic").className="";
 $("radio").innerHTML=rows([["Texnologiya",d.tech],["Rejim",d.mode_text],...d.signal,["Baza stansiyası",d.cell]]);
 const t=d.traffic;$("traffic").innerHTML=t?rows([["Yüklənən",sz(t.down)],["Göndərilən",sz(t.up)],["Müddət",dur(t.time)],["Son seans",sz(t.last_down)+" / "+sz(t.last_up)]]):"Modem trafik məlumatı vermir";}
async function act(id,wait,f,done){const m=$(id);m.className="hint";m.textContent=wait;try{const r=await f();m.textContent=done||"";return r;}
 catch(e){m.className="err";m.textContent=e.message;}}
let radioOk=false;
async function loadRadio(){try{showRadio(await get("/api/radio"));radioOk=true;}catch(e){if(!radioOk)$("radio").textContent=e.message;}}
async function setMode(x){const d=await act("radiomsg","rejim dəyişir...",()=>post("/api/radio/mode",{mode:x}),"Dəyişdi. Şəbəkəyə yenidən qoşulmaq 10-30 saniyə çəkə bilər.");if(d)showRadio(d);}
async function clearTraffic(){if(!confirm("Trafik sayğacı sıfırlansın?"))return;const d=await act("radiomsg","...",()=>post("/api/traffic/clear"),"sıfırlandı");if(d)showRadio(d);}
let book=[];
function initials(n){n=(n||"").trim();if(!n)return"#";const p=n.split(/\s+/);return((p[0][0]||"")+(p[1]?p[1][0]:"")).toUpperCase();}
function avcolor(s){let h=0;for(const c of(s||"x"))h=(h*31+c.charCodeAt(0))%360;return`hsl(${h},42%,45%)`;}
function showContacts(l){if(!l)return;book=l;const c=$("contacts");c.className=l.length?"":"hint";
 c.innerHTML=l.length?l.map((x,i)=>`<div class="contact"><div class="avatar" style="background:${avcolor(x.name||x.number)}">${esc(initials(x.name||x.number))}</div><div class="cinfo"><div class="cname">${esc(x.name)||"—"}</div><div class="cnum">${esc(x.number)}</div></div><button class="del" onclick="delContact(${i})">Sil</button></div>`).join(""):"SIM-də kontakt yoxdur";}
async function loadContacts(){showContacts(await act("contactmsg",book.length?"":"oxunur...",()=>get("/api/contacts")));}
async function addContact(){const l=await act("contactmsg","yazılır...",()=>post("/api/contacts/add",{name:$("cname").value,number:$("cnum").value}),"əlavə olundu");if(l){showContacts(l);$("cname").value=$("cnum").value="";}}
async function delContact(i){if(!confirm(`${book[i].name} SIM-dən silinsin?`))return;showContacts(await act("contactmsg","silinir...",()=>post("/api/contacts/delete",{item:book[i]}),"silindi"));}
async function rejectCall(){try{showCall(await post("/api/call/hangup"));}catch(e){st(e.message,1);}}
const CALLNAMES={idle:"Zəng yoxdur",dialing:"Yığılır...",ringing:"Zəng gedir...",active:"Danışıq gedir",incoming:"Gələn zəng",held:"Gözləmədə"};
let callSt={state:"idle"};
let vpInit=false;
async function loadVoicePorts(){try{const d=await get("/api/voice");const s=$("voiceport");if(!vpInit||document.activeElement!==s){vpInit=true;const v=d.port;s.innerHTML='<option value="">avtomatik</option>'+(d.ports||[]).map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');s.value=v;}audioInfo(d);}catch(e){}}
async function setVoicePort(){try{audioInfo(await post("/api/voice/port",{port:$("voiceport").value}));}catch(e){}}
function audioInfo(a){if(!a)return;$("audiost").textContent=!a.supported?"(səs dəstəyi yoxdur)":a.active?"✓ səs açıq":(a.state&&a.state!=="söndürülü"?a.state:"");}
function showCall(c){if(!c)return;callSt=c;if(c.audio)audioInfo(c.audio);const s=$("callstate");s.className="hint";
 s.textContent=c.number?(CALLNAMES[c.state]||c.state)+": "+c.number:(CALLNAMES[c.state]||c.state);
 const idle=c.state==="idle";
 $("dialbtn").style.display=idle?"inline-block":"none";$("dialnum").disabled=!idle;
 $("answerbtn").style.display=c.state==="incoming"?"inline-block":"none";
 $("hangbtn").style.display=idle?"none":"inline-block";
 const b=$("callbar");if(c.state==="incoming"){b.style.display="flex";$("callnum").textContent="📞 Gələn zəng: "+(c.number||"");}else if(idle&&cur===6)b.style.display="none";}
async function loadCall(){try{showCall(await get("/api/call"));}catch(e){}}
async function doCall(){const n=$("dialnum").value.trim();if(!n)return;$("callstate").className="hint";
 if(/[*#]/.test(n)){$("callstate").textContent="USSD sorğusu, gözləyin...";
  try{$("callstate").textContent=await post("/api/ussd",{code:n});}catch(e){$("callstate").className="err";$("callstate").textContent=e.message;}return;}
 $("callstate").textContent="yığılır...";
 try{showCall(await post("/api/call/dial",{number:n}));}catch(e){$("callstate").className="err";$("callstate").textContent=e.message;}}
async function answerCall(){try{showCall(await post("/api/call/answer"));}catch(e){st(e.message,1);}}
async function hangupCall(){try{showCall(await post("/api/call/hangup"));}catch(e){st(e.message,1);}}
let evId=-1;
function showEvents(d){const b=$("callbar");b.style.display=d.call?"flex":"none";$("callnum").textContent=d.call?"📞 Gələn zəng: "+d.call:"";
 if(d.event_id===evId)return;evId=d.event_id;if(!d.events.length)return;$("events").className="";
 $("events").innerHTML=d.events.slice().reverse().map(e=>`<div class="msg"><div class="meta"><span>${esc(e.who)}</span><span>${e.time}</span></div>${esc(e.text)}</div>`).join("");
}
let fwd=[],fwdSeq=-1;
function drawForward(){$("forward").className="";$("forward").innerHTML=fwd.map((f,i)=>`<div class="row" style="align-items:center"><span>${esc(f.text)}</span><span><b>${f.active===null?"oxunmadı":f.active?"→ "+esc(f.number):"söndürülüb"}</b>
 <button class="sec" onclick="setForward(${i},1)">Yönləndir</button>${f.active?` <button class="del" onclick="setForward(${i},0)">Söndür</button>`:""}</span></div>`).join("");}
async function loadForward(){if(fwdSeq===seq)return;fwdSeq=seq;const o=await act("forward","operatordan soruşulur, 1 dəqiqəyə qədər çəkə bilər...",()=>get("/api/forward"));if(o){fwd=o;drawForward();}else fwdSeq=-1;}
async function setForward(i,on){let n="";if(on){n=prompt(fwd[i].text+" hansı nömrəyə yönlənsin?","+994");if(!n)return;
 if(!confirm(fwd[i].text+" → "+n+". Bu nömrəyə gələn zənglər ora gedəcək. Davam edilsin?"))return;}
 st("yönləndirmə dəyişir...");try{fwd[i]=await post("/api/forward/set",{reason:fwd[i].reason,number:n});st("hazır");drawForward();}catch(e){st(e.message,1);}}
let stkS=null,stkBusy=false;
function stkShow(s){stkS=s;const c=$("stk");const X=`<button class="del" onclick="stkAns('cancel')">Ləğv et</button>`;let h=`<b>${esc(s.title)||"SIM"}</b><div class="send">`;
 if(s.kind==="menu")h+=s.items.map(x=>`<button class="sec" onclick="stkAns('ok',${x.id})">${esc(x.text)}</button>`).join("")+(s.cmd===0?"":X);
 else if(s.kind==="text")h+=`<button onclick="stkAns('ok')">Davam</button>`+X;
 else if(s.kind==="input")h+=(s.secret?`<span class="err">PIN sorğusu. Göndərmək hələ bağlıdır.</span>`:`<input id="stkin" maxlength="${s.max}"><button onclick="stkAns('ok',$('stkin').value)">Göndər</button>`)+X;
 else if(s.kind==="call")h+=`<span>SIM zəng etmək istəyir</span>`+X;
 else h+=`<button class="sec" onclick="stkRun('open')">Əsas menyu</button>`;c.innerHTML=h+"</div>";}
async function stkRun(p,b){if(stkBusy)return;stkBusy=true;const c=$("stk");c.textContent="SIM cavabı gözlənilir...";try{stkShow(await post("/api/stk/"+p,b));}
 catch(e){c.innerHTML=`<span class="err">${esc(e.message)}</span>`;}stkBusy=false;}
function stkAns(a,d){stkRun("answer",{cmd:stkS.cmd,idx:stkS.idx,action:a,data:d===undefined?"":d});}
async function stkClose(){try{$("stk").textContent=await post("/api/stk/close");}catch(e){$("stk").textContent=e.message;}}
let smsId=-1,seq=-1,linked=false,quiet=false;
const EMPTY={mode:"qoşulmayıb",model:"—",imei:"—",firmware:"—",hardware:"—",sim:"—",operator:"—",network:"—",signal:"—",lock:"—"};
async function poll(){try{const d=await get("/api/link");showEvents(d);if(d.connected&&!smsBusy&&d.sms_id!==smsId){smsId=d.sms_id;if(smsList)loadSms();}if(d.stk&&!stkBusy)stkRun("next");
 if(d.seq!==seq){const first=seq<0;seq=d.seq;linked=d.connected;refreshPorts();
  if(linked){show(d.snapshot);st("qoşuldu");radioOk=false;loadSms();enter();setTimeout(quietLoad,8000);}
  else if(!first){show(EMPTY);showSms(null);$("netstat").textContent="";stkS=null;$("stk").textContent="Modem qoşulu deyil";}}
 if(!linked)st(d.note||"modem axtarılır...",d.note);}catch(e){st("proqramla əlaqə yoxdur",1);}
 setTimeout(poll,2000);}
async function quietLoad(){if(!linked||quiet)return;quiet=true;const s=seq;try{const d=await get("/api/status");if(s===seq)show(d);}catch(e){}quiet=false;}
// açılan bölmə dərhal, canlı bölmələr 5 saniyədən bir özü yenilənir
function enter(){if(!linked)return;({0:quietLoad,1:loadSms,3:loadNet,4:loadRadio,5:loadContacts,6:()=>{loadCall();loadVoicePorts();},7:()=>{if(!stkS)stkRun("open");}}[cur]||(()=>{}))();}
let liveBusy=false;
setInterval(async()=>{if(!linked||liveBusy)return;const f={0:quietLoad,3:loadNet,4:loadRadio}[cur];if(!f)return;liveBusy=true;await f();liveBusy=false;},5000);
setInterval(refreshPorts,10000);
setInterval(()=>{if(linked&&(cur===6||callSt.state!=="idle"))loadCall();},2000);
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
            return {**MGR.link(), **MON.state()}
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
        if path == "/api/settings":
            return autostart.state()
        if path == "/api/settings/autostart":
            return autostart.set_on(bool(body.get("on")))
        if path == "/api/window/show":
            if not SHOW:
                raise RuntimeError("Pəncərə yoxdur")
            SHOW()
            return "ok"
        if path == "/api/radio":
            return MGR.run(extras.radio)
        if path == "/api/radio/mode":
            return MGR.run(lambda m: extras.set_mode(m, body.get("mode", "")))
        if path == "/api/traffic/clear":
            return MGR.run(extras.clear_traffic)
        if path == "/api/contacts":
            return MGR.run(extras.contacts)
        if path == "/api/contacts/add":
            return MGR.run(lambda m: extras.add_contact(m, body.get("name", ""), body.get("number", "")))
        if path == "/api/contacts/delete":
            return MGR.run(lambda m: extras.delete_contact(m, body.get("item")))
        if path == "/api/call":
            return MGR.run(lambda m: {**extras.call_state(m), "audio": voice.BRIDGE.status()})
        if path == "/api/call/dial":
            s = MGR.run(lambda m: extras.dial(m, body.get("number", "")))
            voice.BRIDGE.start(getattr(MGR.modem, "port", ""))
            return {**s, "audio": voice.BRIDGE.status()}
        if path == "/api/call/answer":
            s = MGR.run(extras.answer_call)
            voice.BRIDGE.start(getattr(MGR.modem, "port", ""))
            return {**s, "audio": voice.BRIDGE.status()}
        if path == "/api/call/hangup":
            s = MGR.run(extras.hangup); voice.BRIDGE.stop()
            return {**s, "audio": voice.BRIDGE.status()}
        if path == "/api/call/reject":
            r = MGR.run(extras.reject); voice.BRIDGE.stop()
            return r
        if path == "/api/voice":
            return voice.BRIDGE.status()
        if path == "/api/voice/port":
            return voice.BRIDGE.set_port(body.get("port", ""))
        if path == "/api/forward":
            return MGR.run(extras.forwarding)
        if path == "/api/forward/set":
            return MGR.run(lambda m: extras.set_forwarding(m, body.get("reason"), body.get("number", "")))
        if path == "/api/stk/open":
            return MGR.run(stk.open_menu)
        if path == "/api/stk/next":
            return MGR.run(stk.pending)
        if path == "/api/stk/answer":
            return MGR.run(lambda m: stk.answer(m, body.get("cmd"), body.get("idx"), body.get("action", ""), body.get("data", "")))
        if path == "/api/stk/close":
            return MGR.run(stk.close_menu)
        if path == "/api/bot/options":
            return BOT.set_options(body.get("notify"), body.get("mask"))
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
    MON.start()
    BOT.load()
    print(f"Modem paneli: {url}  (bağlamaq üçün bu pəncərəni qapadın)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
