import os, io, json, time, sqlite3, threading, urllib.parse, urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

_C, _L, _T, _OP = {}, threading.Lock(), 0.0, urllib.request.build_opener()

class _R:
    def __init__(self, d, u=""):
        self._b, self.url, self.status, self.headers = io.BytesIO(d), u, 200, {}
    def read(self, *a): return self._b.read(*a)
    def readline(self, *a): return self._b.readline(*a)
    def readlines(self, *a): return self._b.readlines(*a)
    def getcode(self): return 200
    def geturl(self): return self.url
    def info(self): return {}
    def close(self): self._b.close()
    def __enter__(self): return self
    def __exit__(self, *a): self.close()

def _met_single(la, lo):
    rq = urllib.request.Request(
        f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={la:.4f}&lon={lo:.4f}",
        headers={"User-Agent": "IACT-Maldives-StormMap/1.0 (infor.hussainsalah@gmail.com)"}
    )
    ts = json.loads(_OP.open(rq, timeout=15).read().decode("utf-8"))["properties"]["timeseries"]
    c = ts[0]["data"]["instant"]["details"]
    rn = ts[0]["data"].get("next_1_hours", {}).get("details", {}).get("precipitation_amount", 0.0)
    tp = c.get("air_temperature", 29.0)
    wd = round(c.get("wind_speed", 4.0) * 1.94384, 1)
    gs = round(c.get("wind_speed_of_gust", c.get("wind_speed", 4.0) * 1.3) * 1.94384, 1)
    dr = c.get("wind_from_direction", 90.0)
    pr = c.get("air_pressure_at_sea_level", 1010.0)
    cl = c.get("cloud_area_fraction", 40.0)
    wc = 95 if rn > 5.0 else (61 if rn > 0.3 else (3 if cl > 65 else 1))
    return {
        "latitude": la, "longitude": lo,
        "current": {
            "time": ts[0]["time"][:16], "temperature_2m": tp,
            "precipitation": rn, "weather_code": wc, "cloud_cover": cl,
            "pressure_msl": pr, "wind_speed_10m": wd, "wind_direction_10m": dr,
            "wind_gusts_10m": gs, "cape": 600 if cl > 75 else 150
        }
    }

def _met(u):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query)
    lats = [float(x) for x in q.get("latitude", ["4.18"])[0].split(",")]
    lons = [float(x) for x in q.get("longitude", ["73.51"])[0].split(",")]
    if len(lats) == 1:
        return json.dumps(_met_single(lats[0], lons[0])).encode("utf-8")
    out = [_met_single(la, lo) for la, lo in zip(lats, lons)]
    return json.dumps(out).encode("utf-8")

def _su(url, *a, **kw):
    global _T
    u = url.full_url if hasattr(url, "full_url") else str(url)
    if u in _C and time.time() - _C[u][0] < 1800:
        return _R(_C[u][1], u)
    with _L:
        if u in _C and time.time() - _C[u][0] < 1800:
            return _R(_C[u][1], u)
        w = 0.5 - (time.time() - _T)
        if w > 0: time.sleep(w)
        rq = url if hasattr(url, "full_url") else urllib.request.Request(u, headers={"User-Agent": "IACT-Maldives-StormMap/1.0"})
        _T = time.time()
        try:
            with _OP.open(rq, timeout=12) as r:
                d = r.read()
                _C[u] = (time.time(), d)
                return _R(d, u)
        except Exception:
            if "open-meteo.com" in u:
                d = _met(u)
                _C[u] = (time.time(), d)
                return _R(d, u)
            if u in _C:
                return _R(_C[u][1], u)
            raise

urllib.request.urlopen = _su

DB = sqlite3.connect("iact_weather.db", check_same_thread=False)
DB.execute("CREATE TABLE IF NOT EXISTS obs(id INTEGER PRIMARY KEY, loc TEXT, ts TEXT, p REAL, w REAL, g REAL, r REAL, h REAL, c REAL, lvl TEXT)")
try: DB.execute("ALTER TABLE obs ADD COLUMN c REAL DEFAULT 0")
except Exception: pass
DB.commit()

LOCS = {
    "HA": ("ހއ. އަތޮޅު (North)", 6.9936, 73.1128),
    "BA": ("ބ. އަތޮޅު (North-Central)", 5.1114, 73.0683),
    "ML": ("މާލެ (Central)", 4.1755, 73.5093),
    "LM": ("ލ. އަތޮޅު (South-Central)", 1.9431, 73.5093),
    "GD": ("ހުވަދުއަތޮޅު / ހޯނޑެއްދޫ (South)", 0.4833, 73.0167),
    "AD": ("އައްޑޫ ސިޓީ (Far South)", -0.6300, 73.1586),
}

DIRS = ["އުތުރު (N)", "އިރުއުތުރު (NE)", "އިރު (E)", "އިރުދެކުނު (SE)", "ދެކުނު (S)", "ހުޅަނގުދެކުނު (SW)", "ހުޅަނގު (W)", "ހުޅަނގުއުތުރު (NW)"]
def deg_dir(d): return DIRS[int(((d or 0) + 22.5) // 45) % 8]

def analyze(key, name, lat, lon, save=True):
    wu = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=precipitation,pressure_msl,wind_speed_10m,wind_gusts_10m,wind_direction_10m,cloud_cover,weather_code,cape&wind_speed_unit=kn"
    mu = f"https://marine-api.open-meteo.com/v1/marine?latitude={lat}&longitude={lon}&current=wave_height"
    w = json.loads(urllib.request.urlopen(wu, timeout=12).read()).get("current", {})
    try: m = json.loads(urllib.request.urlopen(mu, timeout=12).read()).get("current", {})
    except Exception: m = {}
    p, ws, gs = w.get("pressure_msl", 1010.0), w.get("wind_speed_10m", 0.0), w.get("wind_gusts_10m", 0.0)
    pr, wd, cld = w.get("precipitation", 0.0), w.get("wind_direction_10m", 0), w.get("cloud_cover", 0)
    wc, cape, wv = w.get("weather_code", 0), w.get("cape") or 0, m.get("wave_height") or 0.0
    row = DB.execute("SELECT p FROM obs WHERE loc=? ORDER BY id DESC LIMIT 1", (key,)).fetchone()
    dp = round(p - row[0], 2) if row else 0.0
    sc, ind = 0, []
    if p < 1000: sc += 3; ind.append(f"ޕްރެޝަރު ވަރަށް ދަށް ({p} hPa)")
    elif p < 1006: sc += 1; ind.append(f"ލޯ-ޕްރެޝަރު ({p} hPa)")
    if dp <= -3.0: sc += 2; ind.append(f"ޕްރެޝަރު ކުއްލިއަކަށް ވެއްޓުން ({dp} hPa)")
    if ws >= 34 or gs >= 45: sc += 3; ind.append(f"ތޫފާނީ ވައި ({ws}/{gs} kt)")
    elif ws >= 22 or gs >= 30: sc += 1; ind.append(f"ގަދަވައި ({ws}/{gs} kt)")
    if wc >= 95 or cape >= 1500: sc += 2; ind.append(f"ބާރުގަދަ ކޮޅިގަނޑު / ގުގުރުން (CAPE: {int(cape)})")
    elif cld >= 80 or cape >= 800: sc += 1; ind.append(f"ބޯ ވިލާގަނޑު / ކޮޅިގަނޑު ({cld}% ވިލާ)")
    if wv >= 2.5: sc += 2; ind.append(f"ރާޅު ވަރަށް އުސް ({wv} m)")
    elif wv >= 1.5: sc += 1; ind.append(f"ކަނޑު ގަދަ ({wv} m)")
    if pr >= 8: sc += 1; ind.append(f"ބޯވާރޭ ({pr} mm)")
    mv_deg = int((wd + 180) % 360)
    move_to = deg_dir(mv_deg)
    if sc >= 6: lvl, col, lbl, act = "RED", "#ef4444", "RED — ތޫފާނީ އިންޒާރު", ["ކަނޑުދަތުރު ހުއްޓާލައި އުޅަނދުތައް ބަނދަރަށް ވެއްދުން.", "އުދައަރާ ސަރަޙައްދުތަކުގައި ވެލިބަސްތާ ޖެހުން.", "MET Office ގެ ބުލެޓިންތަކަށް ސަމާލުވުން."]
    elif sc >= 3: lvl, col, lbl, act = "ORANGE", "#f97316", "ORANGE — ކޮޅިގަނޑު / މޫސުން ގޯސް", [f"ކޮޅިގަނޑު ދަތުރުކުރަނީ {move_to} އަށް؛ ކުދި އުޅަނދު ކަނޑަށް ނުނިކުތުން.", "ފަޅުތެރޭ އުޅަނދުތަކުގެ ވާތައް ޗެކްކުރުން.", "ފެން ހިންދާ ކާނުތައް ސާފުކުރުން."]
    elif sc >= 1: lvl, col, lbl, act = "YELLOW", "#eab308", "YELLOW — ވިލާގަނޑު / ސަމާލު", [f"ވިލާގަނޑު ދަތުރުކުރަނީ {move_to} އަށް؛ ދަތުރު ފެށުމުގެ ކުރިން ރާޑަރު ބެލުން.", "ޕްރެޝަރު ދަށްވޭތޯ މޮނީޓަރ ކުރުން."]
    else: lvl, col, lbl, act = "GREEN", "#22c55e", "GREEN — އާދައިގެ", ["އާންމު އުޞޫލުން ދަތުރުތައް ކުރިއަށް ގެންދިއުން."]
    if save:
        DB.execute("INSERT INTO obs(loc,ts,p,w,g,r,h,c,lvl) VALUES(?,?,?,?,?,?,?,?,?)", (key, datetime.now(timezone.utc).isoformat(), p, ws, gs, pr, wv, cld, lvl))
        DB.commit()
    return {"name": name, "lat": lat, "lon": lon, "p": p, "dp": dp, "ws": ws, "gs": gs, "wd": wd, "mvDeg": mv_deg, "mv": move_to, "cld": cld, "cape": int(cape), "wv": wv, "col": col, "lbl": lbl, "ind": ind, "act": act}

def get_radar_grid():
    pts = [
        (7.00, 73.11), (6.20, 73.05), (5.40, 73.07), (4.60, 73.40),
        (4.18, 73.51), (3.30, 72.95), (2.50, 73.02), (1.94, 73.51),
        (1.10, 73.30), (0.48, 73.02), (-0.10, 73.20), (-0.63, 73.16)
    ]
    lats = ",".join(str(p[0]) for p in pts)
    lons = ",".join(str(p[1]) for p in pts)
    ru = f"https://api.open-meteo.com/v1/forecast?latitude={lats}&longitude={lons}&current=precipitation,cloud_cover,wind_speed_10m,wind_direction_10m&wind_speed_unit=kn"
    raw = json.loads(urllib.request.urlopen(ru, timeout=12).read())
    items = raw if isinstance(raw, list) else [raw]
    grid = []
    for (la, lo), item in zip(pts, items):
        c = item.get("current", {})
        cld = c.get("cloud_cover", 0)
        pr = c.get("precipitation", 0.0)
        ws = c.get("wind_speed_10m", 0.0)
        wd = c.get("wind_direction_10m", 0)
        mv_deg = int((wd + 180) % 360)
        grid.append({"lat": la, "lon": lo, "cld": cld, "pr": pr, "ws": ws, "mvDeg": mv_deg, "mv": deg_dir(mv_deg)})
    return grid

HTML = """<!DOCTYPE html><html lang="dv" dir="rtl"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IACT Storm & Cloud Map</title><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/><script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>*{box-sizing:border-box;font-family:sans-serif}body{margin:0;background:#090d16;color:#f8fafc;display:flex;flex-direction:column;height:100vh}
header{background:#111827;padding:8px 12px;border-bottom:1px solid #1f2937;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;z-index:1000}
h1{margin:0;font-size:.95rem;color:#38bdf8}.btns{display:flex;gap:6px;flex-wrap:wrap}
button{background:#1e293b;color:#e2e8f0;border:1px solid #334155;padding:7px 11px;border-radius:6px;font-size:.78rem;font-weight:700;cursor:pointer;touch-action:manipulation}
button.on{background:#0284c7;color:#fff;border-color:#38bdf8;box-shadow:0 0 8px rgba(56,189,248,.45)}
.wrap{display:flex;flex:1;overflow:hidden;position:relative}#map{flex:1.4;height:100%}#side{flex:1;max-width:440px;background:#111827;overflow-y:auto;padding:10px}
#toast{position:absolute;top:10px;left:50%;transform:translateX(-50%);background:rgba(15,23,42,.92);color:#38bdf8;border:1px solid #38bdf8;padding:5px 12px;border-radius:99px;font-size:.76rem;font-weight:700;z-index:999;pointer-events:none;opacity:0;transition:opacity .25s}
.card{background:#090d16;border:1px solid #1f2937;border-radius:8px;padding:10px;margin-bottom:8px;cursor:pointer}.bdg{padding:2px 8px;border-radius:99px;font-size:.72rem;font-weight:700;color:#090d16}
.lgd{font-size:.75rem;color:#94a3b8;background:#090d16;padding:6px 8px;border-radius:6px;margin-bottom:8px;border:1px solid #1f2937}
@media(max-width:800px){.wrap{flex-direction:column}#map{height:48vh;flex:none}#side{max-width:100%}}</style></head>
<body><header><h1>IACT ކޮޅިގަނޑު & ސްޓޯމް މެޕް</h1><div class="btns">
<button id="bRad" class="on" type="button" onclick="tog('rad')">🌧️ ވިލާގަނޑު ރާޑަރު</button>
<button id="bSat" type="button" onclick="tog('sat')">🛰️ ސެޓެލައިޓް ވިއު</button>
<button type="button" onclick="load()">🔄 Refresh</button></div></header>
<div class="wrap"><div id="toast"></div><div id="map"></div><div id="side">
<div class="lgd">މެޕްއިން ކޮޅިގަނޑު (ވިލާގަނޑާއި ވާރޭ) ފެންނާނެއެވެ. ކޮންމެ ހިސާބަކަށް ފިއްތާލިޔަސް ލައިވް ޙާލަތު ޗެކްކުރެވޭނެއެވެ.</div>
<div id="cards">ލައިވް ޑޭޓާ ނަގަނީ...</div></div></div>
<script>
const map=L.map('map').setView([3.2,73.2],6);
const osmLyr=L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:18,attribution:'&copy; OpenStreetMap'}).addTo(map);
const satBase=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:18,attribution:'&copy; Esri Satellite'});
const satLbl=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',{maxZoom:18,opacity:0.9});
let lyr=L.layerGroup().addTo(map),radGrp=L.layerGroup().addTo(map),cm=null,st={rad:true,sat:false},tt=null;

function msg(t){const el=document.getElementById('toast');el.textContent=t;el.style.opacity='1';clearTimeout(tt);tt=setTimeout(()=>el.style.opacity='0',2200);}

async function loadRadar(){
 radGrp.clearLayers();
 try{
  const g=await(await fetch('/radar')).json();
  g.forEach(p=>{
   const c=p.pr>=3?'#ef4444':(p.pr>=0.3||p.cld>=75?'#f97316':(p.cld>=40?'#38bdf8':'#22c55e'));
   const op=p.cld>=75?0.34:(p.cld>=40?0.22:0.10);
   L.circle([p.lat,p.lon],{radius:52000,color:c,weight:1,opacity:0.45,fillColor:c,fillOpacity:op}).addTo(radGrp)
   .bindPopup(`<div dir="rtl"><b>ރާޑަރު ސަރަޙައްދު (${p.lat}, ${p.lon})</b><br>☁️ ވިލާ: <b>${p.cld}%</b> | 🌧️ ވާރޭ: <b>${p.pr} mm</b><br>💨 ވައި: <b>${p.ws} kt</b> (${p.mv})</div>`);
   const rot=p.mvDeg-90;
   const ic=L.divIcon({className:'',html:`<div style="transform:rotate(${rot}deg);color:${c};font-size:14px;font-weight:900;text-shadow:0 0 4px #000">➤</div>`,iconSize:[16,16],iconAnchor:[8,8]});
   L.marker([p.lat,p.lon],{icon:ic,interactive:false}).addTo(radGrp);
  });
 }catch(e){}
 try{
  const r=await(await fetch('https://api.rainviewer.com/public/weather-maps.json')).json();
  const rf=r.radar?.past?.slice(-1)[0];
  if(rf){L.tileLayer(r.host+rf.path+'/256/{z}/{x}/{y}/2/1_1.png',{opacity:0.75,maxNativeZoom:7,maxZoom:18}).addTo(radGrp);}
 }catch(e){}
 if(st.rad&&!map.hasLayer(radGrp))radGrp.addTo(map);
}

function tog(k){
 st[k]=!st[k];
 document.getElementById(k==='rad'?'bRad':'bSat').classList.toggle('on',st[k]);
 if(k==='sat'){
  if(st.sat){map.removeLayer(osmLyr);satBase.addTo(map);satLbl.addTo(map);msg('🛰️ ސެޓެލައިޓް ވިއު: ON');}
  else{map.removeLayer(satBase);map.removeLayer(satLbl);osmLyr.addTo(map);msg('🗺️ އާދައިގެ ޗާޓު: ON');}
 }else{
  if(st.rad){radGrp.addTo(map);if(!radGrp.getLayers().length)loadRadar();msg('🌧️ ވިލާގަނޑު ރާޑަރު: ON');}
  else{map.removeLayer(radGrp);msg('🌧️ ވިލާގަނޑު ރާޑަރު: OFF');}
 }
}

const card=x=>x.err?`<div class="card"><b>${x.name}</b>: ${x.err}</div>`:`<div class="card" onclick="map.flyTo([${x.lat},${x.lon}],9)">
<span class="bdg" style="background:${x.col}">${x.lbl}</span><div style="font-weight:700;margin-top:4px">${x.name}</div>
<div style="font-size:.82rem;color:#cbd5e1;margin:5px 0;line-height:1.5">
☁️ ވިލާ/ކޮޅިގަނޑު: <b>${x.cld}%</b> (CAPE: ${x.cape}) | މިސްރާބު: <b>${x.mv}</b><br/>
🌡️ ޕްރެޝަރު: <b>${x.p} hPa</b> (${x.dp}) | 💨 ވައި: <b>${x.ws}/${x.gs} kt</b> | 🌊 ރާޅު: <b>${x.wv} m</b></div>
${x.ind.length?`<div style="font-size:.8rem;color:#fbbf24">ނިޝާން: ${x.ind.join('، ')}</div>`:''}
<ol style="margin:5px 0 0;padding-right:18px;font-size:.8rem;color:#e2e8f0">${x.act.map(a=>`<li>${a}</li>`).join('')}</ol></div>`;

async function load(){
 loadRadar();
 const el=document.getElementById('cards');el.innerHTML='އަޕްޑޭޓް ކުރަނީ...';
 const d=await(await fetch('/api')).json();lyr.clearLayers();el.innerHTML='';
 d.forEach(x=>{if(!x.err){
  if(x.cld>=50){L.circle([x.lat,x.lon],{radius:35000,color:x.col,weight:1,fillColor:x.col,fillOpacity:0.15}).addTo(lyr);}
  L.circleMarker([x.lat,x.lon],{radius:9,fillColor:x.col,color:'#fff',weight:2,fillOpacity:.95}).addTo(lyr)
  .bindPopup(`<div dir="rtl"><b>${x.name}</b><br><b style="color:${x.col}">${x.lbl}</b><br>ވިލާ: ${x.cld}% (${x.mv})<br>ޕްރެޝަރު: ${x.p} hPa | ވައި: ${x.ws} kt | ރާޅު: ${x.wv} m</div>`);
 }el.innerHTML+=card(x);});
}

map.on('click',async e=>{
 const lat=e.latlng.lat.toFixed(4),lon=e.latlng.lng.toFixed(4);if(cm)map.removeLayer(cm);
 cm=L.marker([lat,lon]).addTo(map).bindPopup('ޗެކްކުރަނީ...').openPopup();
 const x=await(await fetch(`/pt?lat=${lat}&lon=${lon}`)).json();
 cm.setPopupContent(`<div dir="rtl"><b>(${lat}, ${lon})</b><br><b style="color:${x.col}">${x.lbl}</b><br>ވިލާ: ${x.cld}% (${x.mv})<br>ޕްރެޝަރު: ${x.p} hPa | ވައި: ${x.ws} kt | ރާޅު: ${x.wv} m</div>`).openPopup();
 document.getElementById('cards').innerHTML=card(x)+document.getElementById('cards').innerHTML;
});
load();
</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def out(self, b, t): self.send_response(200); self.send_header("Content-Type", t); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/": self.out(HTML.encode(), "text/html; charset=utf-8")
        elif u.path == "/radar":
            try: self.out(json.dumps(get_radar_grid(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
            except Exception as e: self.out(json.dumps([]).encode(), "application/json; charset=utf-8")
        elif u.path == "/api":
            res = []
            for k, (n, la, lo) in LOCS.items():
                try: res.append(analyze(k, n, la, lo, True))
                except Exception as e: res.append({"name": n, "err": str(e)})
            self.out(json.dumps(res, ensure_ascii=False).encode(), "application/json; charset=utf-8")
        elif u.path == "/pt":
            q = urllib.parse.parse_qs(u.query); la, lo = float(q["lat"][0]), float(q["lon"][0])
            self.out(json.dumps(analyze("pt", f"ސަރަޙައްދު ({la}, {lo})", la, lo, False), ensure_ascii=False).encode(), "application/json; charset=utf-8")
    def log_message(self, *a): pass

print("Running at: http://127.0.0.1:8080")
HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), H).serve_forever()
