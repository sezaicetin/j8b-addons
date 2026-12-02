#!/usr/bin/env python3
"""
j8b ajanı — ev tarafı. HA'ya public WebSocket API ile bağlanır, broker'a docs/MQTT-SOZLESME.md sözleşmesiyle konuşur.
Aynı kod: (1) Mac'te geliştirme, (2) HA add-on konteyneri, (3) bağımsız Docker. Fark yalnız ortam değişkenleri.

Ortam:
  HA_URL        http://192.168.1.225:8123        (add-on'da http://supervisor/core)
  HA_TOKEN      uzun ömürlü token                 (add-on'da SUPERVISOR_TOKEN)
  J8B_API       https://api.j8b.net              (lab: http://127.0.0.1:8095)
  PAIR_CODE     ilk çalıştırmada eşleştirme kodu; sonrası STATE_FILE'dan okunur
  STATE_FILE    ./.home.json (uuid + mqtt kimliği)  — add-on'da /data/home.json
  INSTALL_TYPE  os | container | core | dev
İlke: config gelmeden hiçbir state yayınlanmaz; yalnız expose listesindekiler çıkar; attributes'tan kayıt defterinde olanlar atılır.
0.8.0: KAYIT DÜZENLEME — cmd {domain:j8b, service:registry, entity_id, name?, area_id?, new_area?, icon?, hidden?}
       Home Assistant'ın KENDİ kayıt defterine yazılır (config/entity_registry/update; yeni oda: area_registry/create).
       Tek doğru kaynak HA kalır: j8b paneli, HA arayüzü, telefon ve duvar paneli aynı adı/odayı görür. Yalnız bu 4 alan;
       silme/devre dışı bırakma YOK. HA tarafında yapılan kayıt değişiklikleri de (registry_updated olayları) buluta yansır.
0.7.2: güncelleme öğesine 'installable' (HA update.install'ı destekliyor mu); HACS öğeleri entity platform'una göre 'hacs'.
0.7.1: HA'dan silinen varlık (ör. kaldırılan eklentinin update.* öğesi) önbellekten ve güncelleme listesinden düşer.
0.7.0: SİSTEM GÜNCELLEMELERİ — HA'nın update.* öğeleri (Core, OS, Supervisor, eklentiler, HACS, cihaz yazılımı)
       açığa çıkarma listesinden BAĞIMSIZ olarak j8b/<uuid>/updates (retained) konusuna yayınlanır; cmd
       {domain:j8b, service:update_install, entity_id:update.*, backup} ile kurulum başlatılır (yetki bulutta: admin+).
0.6.1: 0.6.0 imajına yanlışlıkla 0.5.0 kodu girmişti (kopya düzenlenmiş, yayın kaynağı agent/ ezmişti); içerik 0.6.0.
0.6.0: BULUT BAĞLANTISI HA'DAN BAĞIMSIZ — HA yeniden başlarken ajan buluttan KOPMAZ (ölçüm: Pi 3'te günde ~54 kopma).
       status'a ha_state + teşhis telemetrisi (uptime, host_uptime, bellek, ha_drops, mq_drops, last_drop);
       HA yokken komuta anında açık hata; temiz kapanış (önce offline yayınla, sonra disconnect, en son loop_stop).
0.5.0: zaman ve güneş tetikleri (config.automations[].trigger.type = time|sun) — evde zamanlanır, internet gerekmez
0.4.0: j8b.weather sanal cihazı — HA koordinatlarıyla Open-Meteo anlık hava (15 dk), kartta + otomasyon tetiğinde; bulut yükü yok
0.2.1 (M8): eylem {notify:"metin"} → event/notify (bulut bildirime çevirir)
0.2.0 (M7): config.automations[] → EVDE çalışan kural motoru (tetik: to|above|below + for_sec; koşul: saat/gün/durum; eylem: call_service);
            cmd {actions:[…]} → sahne (sırayla uygula, tek ack); event/automation → bulutta çalışma kaydı.
"""
import asyncio, json, os, sys, time, signal, ssl, logging
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None
import aiohttp
import paho.mqtt.client as mqtt

AGENT_VERSION = "0.8.0"
START_TS = time.time()
log = logging.getLogger("j8b")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")

# ---- ortam: add-on icinde (SUPERVISOR_TOKEN var) varsayilanlar Supervisor'a gore; options.json okunur
_OPTS = {}
try:
    with open("/data/options.json") as _f: _OPTS = json.load(_f)
except Exception: pass
_SUP = os.environ.get("SUPERVISOR_TOKEN", "")
HA_URL     = os.environ.get("HA_URL") or ("http://supervisor/core" if _SUP else "http://127.0.0.1:8123")
HA_URL     = HA_URL.rstrip("/")
HA_TOKEN   = os.environ.get("HA_TOKEN") or _SUP
J8B_API    = (os.environ.get("J8B_API") or _OPTS.get("api_url") or "https://api.j8b.net").rstrip("/")
PAIR_CODE  = os.environ.get("PAIR_CODE") or str(_OPTS.get("pair_code") or "").strip().upper()
STATE_FILE = os.environ.get("STATE_FILE") or ("/data/home.json" if os.path.isdir("/data") else os.path.join(os.path.dirname(os.path.abspath(__file__)), ".home.json"))
INSTALL    = os.environ.get("INSTALL_TYPE") or ("os" if _SUP else "dev")
HAOS_VERSION = ""
STRIP_ATTR = {"friendly_name", "icon", "supported_features", "attribution", "entity_picture"}


# ---------------------------------------------------------------- teşhis (0.6.0)
def _proc_meminfo():
    """Bellek (MB). Add-on konteynerinde /proc/meminfo CİHAZIN belleğini gösterir. Yoksa (Mac) None."""
    try:
        d = {}
        with open("/proc/meminfo") as f:
            for l in f:
                k, v = l.split(":", 1); d[k] = int(v.split()[0])
        return {"total_mb": d["MemTotal"] // 1024, "avail_mb": d.get("MemAvailable", d.get("MemFree", 0)) // 1024}
    except Exception:
        return None

def _host_uptime():
    """Cihazın (çekirdeğin) çalışma süresi, sn. Konteyner çekirdeği paylaşır → küçükse Pi'nin KENDİSİ yeniden başlamıştır."""
    try:
        with open("/proc/uptime") as f: return int(float(f.read().split()[0]))
    except Exception:
        return None


# ---------------------------------------------------------------- eşleştirme
async def supervisor_info(session):
    """Add-on icinde Supervisor /info: HAOS surumu ve kurulum tipi (yoksa sessizce bos)."""
    global HAOS_VERSION, INSTALL
    if not _SUP: return
    try:
        async with session.get("http://supervisor/info", headers={"Authorization": "Bearer " + _SUP}, timeout=aiohttp.ClientTimeout(total=8)) as r:
            d = (await r.json()).get("data", {})
            HAOS_VERSION = d.get("hassos") or ""
            INSTALL = "os" if d.get("hassos") else "supervised"
    except Exception as e:
        log.debug("supervisor info yok: %s", e)

async def ensure_paired(session):
    """STATE_FILE varsa onu kullan; yoksa PAIR_CODE ile /v1/agent/pair → kaydet. Broker parolası yalnız bu dosyada."""
    st = None
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            st = json.load(f)
        if not PAIR_CODE or st.get("code") == PAIR_CODE:
            return st
        log.info("Yeni eşleştirme kodu verildi (%s…) — ev yeniden eşleştiriliyor", PAIR_CODE[:3])
    if not PAIR_CODE:
        log.error("Eşleşme yok: PAIR_CODE verin (web uygulamasında Ev Ekle → kod)."); sys.exit(2)
    ha_ver = ""
    try:
        async with session.get(HA_URL + "/api/config", headers={"Authorization": "Bearer " + HA_TOKEN}) as r:
            ha_ver = (await r.json()).get("version", "")
    except Exception as e:
        log.warning("HA sürümü okunamadı: %s", e)
    body = {"code": PAIR_CODE, "agent": AGENT_VERSION, "ha": ha_ver, "haos": HAOS_VERSION, "install": INSTALL}
    async with session.post(J8B_API + "/v1/agent/pair", json=body) as r:
        j = await r.json()
    if not j.get("status"):
        log.error("Eşleşme reddedildi: %s", j.get("error")); sys.exit(3)
    st = {"uuid": j["data"]["home"]["uuid"], "name": j["data"]["home"]["name"], "mqtt": j["data"]["mqtt"], "paired_at": int(time.time()), "code": PAIR_CODE}
    with open(STATE_FILE, "w") as f:
        json.dump(st, f)
    os.chmod(STATE_FILE, 0o600)
    log.info("Eşleşti: ev %s (%s)", st["name"], st["uuid"])
    return st


# ---------------------------------------------------------------- HA WebSocket istemcisi
class HA:
    def __init__(self, session):
        self.s = session; self.ws = None; self.mid = 0; self.pending = {}; self.on_event = None

    async def connect(self):
        url = HA_URL.replace("http", "ws", 1) + "/api/websocket"
        self.ws = await self.s.ws_connect(url, heartbeat=30)
        first = await self.ws.receive_json()
        if first.get("type") != "auth_required": raise RuntimeError("auth_required bekleniyordu: %r" % first)
        await self.ws.send_json({"type": "auth", "access_token": HA_TOKEN})
        ok = await self.ws.receive_json()
        if ok.get("type") != "auth_ok": raise RuntimeError("HA auth başarısız: %r" % ok)
        log.info("HA bağlı · %s", ok.get("ha_version"))
        return ok.get("ha_version", "")

    async def call(self, msg, timeout=20):
        self.mid += 1; msg = dict(msg, id=self.mid)
        fut = asyncio.get_event_loop().create_future(); self.pending[self.mid] = fut
        await self.ws.send_json(msg)
        return await asyncio.wait_for(fut, timeout)

    async def reader(self):
        async for m in self.ws:
            if m.type != aiohttp.WSMsgType.TEXT: break
            d = json.loads(m.data)
            if d.get("type") == "result":
                fut = self.pending.pop(d["id"], None)
                if fut and not fut.done():
                    if d.get("success"): fut.set_result(d.get("result"))
                    else:                                          # HA hatası {code,message} → okunur metin (kullanıcıya gider)
                        e = d.get("error"); fut.set_exception(RuntimeError(str(e.get("message") or e.get("code")) if isinstance(e, dict) else str(e)))
            elif d.get("type") == "event" and self.on_event:
                await self.on_event(d["event"])
        raise ConnectionError("HA websocket kapandı")

    def fail_pending(self, why):
        for fut in self.pending.values():
            if not fut.done(): fut.set_exception(ConnectionError(why))
        self.pending.clear()


# ---------------------------------------------------------------- ajan
WEATHER_EID = "weather.j8b_hava"
# WMO weather_code → HA weather durumu (kart ve kurallar HA sözlüğünü kullanır)
def wmo_to_state(code, is_day):
    code = int(code or 0)
    if code == 0: return "sunny" if is_day else "clear-night"
    if code in (1, 2): return "partlycloudy"
    if code == 3: return "cloudy"
    if code in (45, 48): return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 80, 81): return "rainy"
    if code in (65, 82): return "pouring"
    if code in (66, 67): return "snowy-rainy"
    if code in (71, 73, 75, 77, 85, 86): return "snowy"
    if code in (95,): return "lightning"
    if code in (96, 99): return "lightning-rainy"
    return "exceptional"

class Agent:
    def __init__(self, st):
        self.st = st; self.uuid = st["uuid"]; self.root = "j8b/" + self.uuid
        self.expose = set(); self.expose_all = False; self.config_seen = False
        self.rules = []; self.rule_tasks = {}; self.rule_last = {}; self._states = {}; self.tz = None      # M7 kural motoru; tz = HA'nın saat dilimi
        self.lat = None; self.lon = None; self.weather_task = None                                       # 0.4.0 hava (Open-Meteo)
        self.sun = {}; self.sched_fired = {}; self.sched_task = None                                       # 0.5.0 zaman/güneş tetikleri
        self.registry = {}; self.iot_cache = {}; self.ha = None; self.ha_version = ""
        self.loop = None; self.q = asyncio.Queue(); self.session = None
        # 0.6.0: HA ve bulut AYRI izlenir
        self.ha_up = False; self.ha_state = "starting"; self.ha_down_since = None
        self.ha_drops = 0; self.mq_drops = 0; self.mq_connected = False; self._mq_seen = False; self.last_drop = ""
        # 0.7.0: sistem güncellemeleri
        self.dev_info = {}; self.ent_platform = {}; self._upd_sig = None; self._upd_timer = None; self.install_tasks = {}
        m = st["mqtt"]
        self.mq = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=m["user"], protocol=mqtt.MQTTv311, clean_session=True)
        self.mq.username_pw_set(m["user"], m["pass"])
        if m.get("tls"): self.mq.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        self.mq.will_set(self.root + "/status", json.dumps({"online": False, "ts": int(time.time())}), qos=1, retain=True)
        self.mq.on_connect = self._on_connect; self.mq.on_message = self._on_message; self.mq.on_disconnect = self._on_disconnect

    # --- MQTT (paho thread) → asyncio kuyruğu
    def _on_connect(self, c, u, flags, rc, props=None):
        failed = getattr(rc, "is_failure", None)
        if failed is None: failed = (int(rc) != 0) if isinstance(rc, int) else False
        if failed:
            self.auth_fail = getattr(self, "auth_fail", 0) + 1
            log.warning("MQTT reddetti (rc=%s) %d/3", rc, self.auth_fail)
            if self.auth_fail >= 3:
                self.loop.call_soon_threadsafe(self.q.put_nowait, ("revoked", str(rc)))
            return
        self.auth_fail = 0
        if self._mq_seen: self.mq_drops += 1
        self._mq_seen = True
        log.info("MQTT bağlı (rc=%s)", rc)
        c.subscribe([(self.root + "/config", 1), (self.root + "/cmd/#", 1)])
        self.loop.call_soon_threadsafe(self.q.put_nowait, ("connected", None))
    def _on_disconnect(self, c, u, flags, rc, props=None):
        log.warning("MQTT koptu (rc=%s)", rc)
        if self.loop: self.loop.call_soon_threadsafe(self.q.put_nowait, ("disconnected", str(rc)))
    def _on_message(self, c, u, msg):
        self.loop.call_soon_threadsafe(self.q.put_nowait, ("msg", (msg.topic, msg.payload)))

    def pub(self, sub, obj, qos=1, retain=False):
        self.mq.publish(self.root + "/" + sub, json.dumps(obj, ensure_ascii=False, separators=(",", ":")), qos=qos, retain=retain)

    # --- durum / kayıt defteri
    def status_payload(self, online=True):
        return {"online": online, "agent": AGENT_VERSION, "ha": self.ha_version, "haos": HAOS_VERSION, "install": INSTALL, "ts": int(time.time()),
                "ha_state": self.ha_state, "ha_down_since": self.ha_down_since,
                "uptime": int(time.time() - START_TS), "host_uptime": _host_uptime(), "mem": _proc_meminfo(),
                "ha_drops": self.ha_drops, "mq_drops": self.mq_drops, "last_drop": self.last_drop}

    def publish_status(self, online=True):
        self.pub("status", self.status_payload(online), 1, True)

    def set_ha(self, up, why=""):
        """HA durum geçişi. Değişince bulut HEMEN öğrenir (60 sn'lik periyodu beklemez)."""
        if up == self.ha_up and self.ha_state != "starting": return
        if not up and self.ha_up:
            self.ha_drops += 1; self.last_drop = ("ha: " + why)[:120]
        self.ha_up = up; self.ha_state = "up" if up else "down"
        self.ha_down_since = None if up else (self.ha_down_since or int(time.time()))
        if self.mq_connected: self.publish_status(True)

    async def iot_class(self, integration):
        if not integration: return ""
        if integration in self.iot_cache: return self.iot_cache[integration]
        try:
            mf = await self.ha.call({"type": "manifest/get", "integration": integration})
            self.iot_cache[integration] = mf.get("iot_class", "") or ""
        except Exception:
            self.iot_cache[integration] = ""
        return self.iot_cache[integration]

    async def sync_registry(self):
        areas   = await self.ha.call({"type": "config/area_registry/list"})
        devices = await self.ha.call({"type": "config/device_registry/list"})
        ents    = await self.ha.call({"type": "config/entity_registry/list"})
        states  = {s["entity_id"]: s for s in await self.ha.call({"type": "get_states"})}
        dev_area = {}; out_dev = []
        for d in devices:
            integ = ""
            for ident in d.get("identifiers") or []:
                if isinstance(ident, (list, tuple)) and ident: integ = str(ident[0]); break
            dev_area[d["id"]] = d.get("area_id") or ""
            self.dev_info[d["id"]] = {"integration": integ, "name": d.get("name_by_user") or d.get("name") or "", "model": d.get("model") or ""}
            out_dev.append({"device_id": d["id"], "name": d.get("name_by_user") or d.get("name") or "", "manufacturer": d.get("manufacturer") or "",
                            "model": d.get("model") or "", "area_id": d.get("area_id") or "", "integration": integ,
                            "iot_class": await self.iot_class(integ), "sw_version": d.get("sw_version") or ""})
        out_ent = []; self.registry = {}; self.ent_platform = {}
        for e in ents:
            eid = e["entity_id"]; self.ent_platform[eid] = e.get("platform") or ""
            st = states.get(eid, {}); attr = st.get("attributes", {}) if st else {}
            item = {"entity_id": eid, "domain": eid.split(".", 1)[0], "device_class": e.get("device_class") or e.get("original_device_class") or attr.get("device_class", "") or "",
                    "name": e.get("name") or e.get("original_name") or attr.get("friendly_name", "") or eid, "device_id": e.get("device_id") or "",
                    "area_id": e.get("area_id") or dev_area.get(e.get("device_id") or "", ""), "unit": e.get("unit_of_measurement") or attr.get("unit_of_measurement", "") or "",
                    "supported_features": int(e.get("supported_features") or attr.get("supported_features") or 0), "icon": e.get("icon") or e.get("original_icon") or attr.get("icon", "") or "",
                    "disabled": bool(e.get("disabled_by")), "hidden": bool(e.get("hidden_by"))}
            out_ent.append(item); self.registry[eid] = item
        # kayıt defterinde olmayan ama state'i olan entity'ler (ör. otomatik üretilen) de listelensin
        for eid, st in states.items():
            if eid in self.registry: continue
            attr = st.get("attributes", {})
            item = {"entity_id": eid, "domain": eid.split(".", 1)[0], "device_class": attr.get("device_class", ""), "name": attr.get("friendly_name", eid), "device_id": "", "area_id": "",
                    "unit": attr.get("unit_of_measurement", ""), "supported_features": int(attr.get("supported_features") or 0), "icon": attr.get("icon", ""), "disabled": False, "hidden": False}
            out_ent.append(item); self.registry[eid] = item
        # 0.4.0: j8b sanal hava cihazı (HA koordinatları varsa). Varsayılan açığa çıkmış sayılmaz; kullanıcı Cihazlar'dan işaretler (hava özel veri değildir ama kural aynı).
        if self.lat is not None:
            out_dev.append({"device_id": "j8b_cloudless", "name": "j8b Hava", "manufacturer": "j8b", "model": "Open-Meteo", "area_id": "", "integration": "j8b", "iot_class": "cloud_polling", "sw_version": AGENT_VERSION})
            item = {"entity_id": WEATHER_EID, "domain": "weather", "device_class": "", "name": "Hava (j8b)", "device_id": "j8b_cloudless", "area_id": "", "unit": "", "supported_features": 0, "icon": "", "disabled": False, "hidden": False}
            out_ent.append(item); self.registry[WEATHER_EID] = item
            if WEATHER_EID in self._states: states[WEATHER_EID] = self._states[WEATHER_EID]
        payload = {"areas": [{"area_id": a["area_id"], "name": a.get("name", ""), "icon": a.get("icon") or ""} for a in areas], "devices": out_dev, "entities": out_ent, "ts": int(time.time())}
        self.pub("registry", payload, 1, True)
        log.info("Kayıt defteri yayınlandı: %d alan, %d cihaz, %d entity", len(areas), len(out_dev), len(out_ent))
        self._states = states
        self.publish_updates(force=True)

    # --- 0.7.0 sistem güncellemeleri
    # NEDEN açığa çıkarma listesinden bağımsız: güncelleme bir CİHAZ değil evin bakım bilgisidir; kullanıcı onu
    # "Cihazlarını seç" listesinde aramaz. Yetki kapısı bulutta (yalnız ev sahibi/yönetici görür ve başlatır).
    UPD_FEAT_BACKUP = 8; UPD_FEAT_INSTALL = 1
    def update_kind(self, eid):
        if eid == "update.home_assistant_core_update": return "core"
        if eid == "update.home_assistant_operating_system_update": return "os"
        if eid == "update.home_assistant_supervisor_update": return "supervisor"
        plat = self.ent_platform.get(eid, "")                  # 0.7.2: Meross LAN gibi HACS ogeleri cihaza bagli degil → platform'a bak
        if plat in ("hacs", "marketplace"): return "hacs"          # HACS yeni surumde "marketplace" kimligiyle kaydediyor
        if plat == "hassio": return "addon"
        dev = self.dev_info.get((self.registry.get(eid) or {}).get("device_id") or "", {})
        if dev.get("integration") == "hassio": return "addon"
        if dev.get("integration") in ("hacs", "marketplace"): return "hacs"
        return "device"

    def updates_payload(self):
        out = []
        for eid, st in sorted(self._states.items()):
            if not eid.startswith("update.") or not st: continue
            if (self.registry.get(eid) or {}).get("disabled"): continue
            a = st.get("attributes") or {}; ip = a.get("in_progress")
            pct = a.get("update_percentage")
            if pct is None and isinstance(ip, (int, float)) and not isinstance(ip, bool): pct = ip
            kind = self.update_kind(eid)
            dev = self.dev_info.get((self.registry.get(eid) or {}).get("device_id") or "", {})
            out.append({"entity_id": eid, "kind": kind, "title": a.get("title") or a.get("friendly_name") or eid,
                        "installed": a.get("installed_version"), "latest": a.get("latest_version"),
                        "available": st.get("state") == "on", "in_progress": bool(ip), "pct": pct,
                        "release_url": a.get("release_url") or "", "summary": (a.get("release_summary") or "")[:400],
                        "skipped": a.get("skipped_version"), "auto": bool(a.get("auto_update")),
                        "backup": bool(int(a.get("supported_features") or 0) & self.UPD_FEAT_BACKUP),
                        "installable": bool(int(a.get("supported_features") or 0) & self.UPD_FEAT_INSTALL),
                        "self": kind == "addon" and (dev.get("name") or "").strip().lower() == "j8b"})
        return out

    def publish_updates(self, force=False):
        """Değiştiyse yayınla (retained). İlerleme yüzdesi sık değişir → olay başına değil, 2 sn'de bir toplu."""
        if not self.mq_connected: return
        items = self.updates_payload(); sig = json.dumps(items, sort_keys=True)
        if not force and sig == self._upd_sig: return
        self._upd_sig = sig
        self.pub("updates", {"items": items, "ts": int(time.time())}, 1, True)
        log.info("Sistem güncellemeleri yayınlandı: %d öğe, %d hazır", len(items), sum(1 for x in items if x["available"]))

    def schedule_updates(self):
        if self._upd_timer is None:
            self._upd_timer = self.loop.call_later(2, self._fire_updates)
    def _fire_updates(self):
        self._upd_timer = None
        try: self.publish_updates()
        except Exception as e: log.warning("güncelleme listesi yayınlanamadı: %s", e)

    async def install_update(self, c):
        """update.install'ı başlatır. HA ilk 8 sn'de reddederse (sürüm yok, desteklenmiyor…) ack HATA; sürüyorsa ack
        'başladı' — kurulum dakikalar sürer, Core/OS/j8b kurulumu HA'yı (ve ajanı) yeniden başlatır, bu beklenir.
        Sonuç buluta event/update_result ile gider; bağlantı kopması sonucu DEĞİLDİR (yeniden başlama)."""
        eid = str(c.get("entity_id") or "")
        if not eid.startswith("update.") or eid not in self._states: raise ValueError("güncelleme öğesi yok: " + eid)
        if not self.ha_up or self.ha is None: raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        st = self._states[eid]; a = st.get("attributes") or {}
        if st.get("state") != "on": raise RuntimeError("Bu öğe için yüklenecek güncelleme yok")
        if a.get("in_progress"): raise RuntimeError("Bu güncelleme zaten yükleniyor")
        if eid in self.install_tasks and not self.install_tasks[eid].done(): raise RuntimeError("Bu güncelleme zaten yükleniyor")
        data = {}
        if c.get("backup") and int(a.get("supported_features") or 0) & self.UPD_FEAT_BACKUP: data["backup"] = True
        target = a.get("latest_version"); ha = self.ha; acked = [False]   # ack gittikten SONRA gelen hata event ile bildirilir (önceki ack'te)
        async def kur():
            try:
                await ha.call({"type": "call_service", "domain": "update", "service": "install", "service_data": data, "target": {"entity_id": eid}}, timeout=3600)
                log.info("Güncelleme tamam: %s → %s", eid, target)
                if self.mq_connected: self.pub("event/update_result", {"entity_id": eid, "ok": True, "version": target, "ts": int(time.time())}, 1, False)
            except (ConnectionError, aiohttp.ClientError, asyncio.CancelledError):
                log.info("Güncelleme sırasında HA bağlantısı kapandı (%s) — yeniden başlama bekleniyor", eid)
            except asyncio.TimeoutError:
                log.warning("Güncelleme 60 dk'da bitmedi: %s", eid)
            except Exception as e:
                log.warning("Güncelleme başarısız: %s — %s", eid, e)
                if acked[0] and self.mq_connected: self.pub("event/update_result", {"entity_id": eid, "ok": False, "error": str(e)[:200], "ts": int(time.time())}, 1, False)
                return e
        t = asyncio.ensure_future(kur()); self.install_tasks[eid] = t
        done, _ = await asyncio.wait({t}, timeout=8)
        if done and isinstance(t.result(), Exception): raise t.result()
        acked[0] = True
        log.info("Güncelleme başlatıldı: %s → %s%s", eid, target, " (yedekli)" if data else "")

    def exposed(self, eid): return self.expose_all or eid in self.expose

    def publish_state(self, eid, st):
        if not st or not self.exposed(eid): return
        a = {k: v for k, v in (st.get("attributes") or {}).items() if k not in STRIP_ATTR}
        self.pub("state/" + eid, {"s": st.get("state"), "a": a, "lc": _ts(st.get("last_changed")), "lu": _ts(st.get("last_updated"))}, 0, True)

    def publish_all_exposed(self):
        n = 0
        for eid, st in getattr(self, "_states", {}).items():
            if self.exposed(eid): self.publish_state(eid, st); n += 1
        log.info("Açığa çıkarılan %d entity'nin durumu yayınlandı", n)

    # --- gelen mesajlar
    async def handle_config(self, payload):
        try: cfg = json.loads(payload or b"{}")
        except Exception: cfg = {}
        old = set(self.expose); self.expose = set(cfg.get("expose") or []); self.expose_all = bool(cfg.get("expose_all"))
        self.config_seen = True
        for eid in old - self.expose:                      # artık açık olmayanın retained state'i temizlenir
            if not self.expose_all: self.mq.publish(self.root + "/state/" + eid, b"", qos=0, retain=True)
        self.rules = [r for r in (cfg.get("automations") or []) if isinstance(r, dict) and r.get("trigger") and r.get("actions")]
        for t in self.rule_tasks.values(): t.cancel()
        self.rule_tasks = {}
        live = {r.get("id") for r in self.rules}
        self.sched_fired = {k: v for k, v in self.sched_fired.items() if k in live}
        if any((r.get("trigger") or {}).get("type") in ("time", "sun") for r in self.rules) and self.sched_task is None:
            self.sched_task = asyncio.ensure_future(self.scheduler_loop())
        log.info("Config alındı: %d entity açık (expose_all=%s), %d otomasyon", len(self.expose), self.expose_all, len(self.rules))
        self.publish_all_exposed()

    async def call_action(self, a):
        """Tek eylem {entity_id, service, data}: yalnız açığa çıkarılmış entity; domain entity_id'den türetilir."""
        eid = a["entity_id"]; domain = eid.split(".", 1)[0]
        if not self.ha_up or self.ha is None:
            raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        if not self.exposed(eid): raise PermissionError("entity açığa çıkarılmamış: " + eid)
        if a.get("domain") and a["domain"] != domain: raise ValueError("domain uyuşmuyor")
        await self.ha.call({"type": "call_service", "domain": domain, "service": a["service"], "service_data": a.get("data") or {}, "target": {"entity_id": eid}})

    async def run_actions(self, actions):
        """Sahne/otomasyon eylemleri sırayla; hatalar toplanır, kalanlar yine denenir. Döner: hata listesi."""
        errs = []
        for a in actions:
            try:
                if "notify" in a:                                   # M8: bildirim eylemi → bulut (event/notify) → e-posta/push
                    self.pub("event/notify", {"message": str(a["notify"])[:200], "automation_id": a.get("_rid"), "name": a.get("_rname"), "ts": int(time.time())}, 1, False)
                    continue
                await self.call_action(a)
            except Exception as e: errs.append(a.get("entity_id", "?") + ": " + str(e)[:80])
        return errs

    async def handle_cmd(self, topic, payload):
        rid = topic.rsplit("/", 1)[-1]; ok = False; err = None
        try:
            c = json.loads(payload)
            if c.get("domain") == "j8b" and c.get("service") == "update_install":   # 0.7.0 sistem güncellemesi
                await self.install_update(c); ok = True
            elif c.get("domain") == "j8b" and c.get("service") == "registry":       # 0.8.0 ad/oda/simge/gizle
                await self.registry_edit(c); ok = True
            elif isinstance(c.get("actions"), list):                 # M7: sahne — çoklu eylem, tek ack
                errs = await self.run_actions(c["actions"]); ok = not errs; err = "; ".join(errs)[:200] or None
            else:
                await self.call_action(c); ok = True
        except Exception as e:
            err = str(e)[:200]
        self.pub("ack/" + rid, {"ok": ok, "error": err, "ts": int(time.time())}, 1, False)
        log.info("cmd %s → %s %s", rid[:8], "ok" if ok else "HATA", err or "")

    # --- 0.8.0 kayıt düzenleme: HA'nın kendi kayıt defterine yazılır (tek doğru kaynak HA)
    async def registry_edit(self, c):
        if not self.ha_up or self.ha is None:
            raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        eid = str(c.get("entity_id") or "")
        if eid == WEATHER_EID:
            raise ValueError("j8b Hava sanal bir cihaz; Home Assistant kayıt defterinde yok")
        if eid not in self.ent_platform:
            # benzersiz kimliği (unique_id) olmayan varlıklar HA kayıt defterinde değildir → HA da düzenletmez
            raise ValueError("Bu cihaz Home Assistant'ta düzenlenemiyor (benzersiz kimliği yok); adını entegrasyonu belirliyor")
        msg = {"type": "config/entity_registry/update", "entity_id": eid}
        yeni = str(c.get("new_area") or "").strip()[:50]
        if yeni:                                                   # aynı adlı oda varsa onu kullan, yoksa oluştur
            alanlar = await self.ha.call({"type": "config/area_registry/list"})
            var = [a for a in alanlar if str(a.get("name", "")).strip().casefold() == yeni.casefold()]
            msg["area_id"] = var[0]["area_id"] if var else (await self.ha.call({"type": "config/area_registry/create", "name": yeni}))["area_id"]
        elif "area_id" in c:
            msg["area_id"] = str(c["area_id"]) or None              # boş → cihazın odasını miras al
        if "name" in c:
            msg["name"] = str(c["name"]).strip()[:100] or None      # boş → entegrasyonun verdiği özgün ad
        if "icon" in c:
            msg["icon"] = str(c["icon"]).strip()[:60] or None
        if "hidden" in c:
            msg["hidden_by"] = "user" if c["hidden"] else None
        if len(msg) == 2:
            raise ValueError("Değiştirilecek alan yok")
        await self.ha.call(msg)
        await self.sync_registry()                                 # bulut hemen görsün (olayı beklemeden)

    def schedule_registry(self):
        """HA'da kayıt değişti (ad/oda/yeni cihaz): 3 sn toparla, tek kez yeniden yayınla."""
        if getattr(self, "_reg_h", None): self._reg_h.cancel()
        def _fire():
            self._reg_h = None
            if self.ha_up and self.mq_connected: asyncio.ensure_future(self.sync_registry())
        self._reg_h = self.loop.call_later(3, _fire)

    # --- M7 kural motoru (evde çalışır; bulut yalnız tanımı gönderir)
    def _num(self, v):
        try: return float(v)
        except Exception: return None

    def rule_fires(self, r, old, new):
        """Tetik eşleşti mi? to: durum tam o değere DEĞİŞTİ; above/below: eşik GEÇİLDİ (eski diğer tarafta)."""
        t = r["trigger"]; os_ = old.get("state") if old else None; ns = new.get("state")
        if "to" in t:
            if ns != t["to"] or os_ == ns: return False
            if t.get("from") and os_ != t["from"]: return False
            return True
        n = self._num(ns); o = self._num(os_)
        if n is None: return False
        if "above" in t: return n > float(t["above"]) and (o is None or o <= float(t["above"]))
        if "below" in t: return n < float(t["below"]) and (o is None or o >= float(t["below"]))
        return False

    def conditions_ok(self, r):
        c = r.get("conditions") or {}
        if not isinstance(c, dict): return True
        now = datetime.now(self.tz) if self.tz else datetime.now()
        hm = now.strftime("%H:%M"); dow = now.isoweekday()   # Pzt=1
        a, b = c.get("after"), c.get("before")
        if a and b:
            inside = (a <= hm < b) if a <= b else (hm >= a or hm < b)      # gece yarısını aşan aralık (18:00-06:00)
            if not inside: return False
        elif a and hm < a: return False
        elif b and hm >= b: return False
        if c.get("days") and dow not in c["days"]: return False
        for sc in c.get("states") or []:
            st = self._states.get(sc.get("entity_id"))
            if not st or str(st.get("state")) != str(sc.get("state")): return False
        return True

    async def fire_rule(self, r, delay=0):
        rid = r.get("id"); t = r["trigger"]
        try:
            if delay:
                await asyncio.sleep(delay)
                cur = self._states.get(t["entity_id"])               # süre dolunca hâlâ tetik durumunda mı?
                if not cur: return
                if "to" in t and cur.get("state") != t["to"]: return
                n = self._num(cur.get("state"))
                if "above" in t and (n is None or n <= float(t["above"])): return
                if "below" in t and (n is None or n >= float(t["below"])): return
            if not self.conditions_ok(r): log.info("otomasyon %s: koşul tutmadı", r.get("name")); return
            if time.time() - self.rule_last.get(rid, 0) < 2: return  # sektirme
            self.rule_last[rid] = time.time()
            errs = await self.run_actions([dict(a, _rid=rid, _rname=r.get("name")) if "notify" in a else a for a in r["actions"]])
            self.pub("event/automation", {"id": rid, "name": r.get("name"), "ok": not errs, "error": "; ".join(errs)[:200] or None, "ts": int(time.time())}, 1, False)
            log.info("otomasyon %s → %s %s", r.get("name"), "ok" if not errs else "HATA", "; ".join(errs))
        except asyncio.CancelledError:
            pass
        finally:
            self.rule_tasks.pop(rid, None)

    def eval_rules(self, eid, old, new):
        for r in self.rules:
            t = r["trigger"]
            if (t.get("type") or "entity") != "entity": continue
            if t.get("entity_id") != eid: continue
            if self.rule_fires(r, old, new):
                if r.get("id") in self.rule_tasks: continue
                self.rule_tasks[r.get("id")] = asyncio.ensure_future(self.fire_rule(r, int(t.get("for_sec") or 0)))
            elif "to" in t and new.get("state") != t["to"] and r.get("id") in self.rule_tasks:
                self.rule_tasks[r.get("id")].cancel()                 # bekleme sırasında durum bozuldu → iptal

    # --- 0.4.0 hava: Open-Meteo anlık + 3 günlük tahmin, 15 dk'da bir; HA state_changed gibi işlenir (kart, geçmiş, kurallar)
    async def weather_loop(self, session):
        url = ("https://api.open-meteo.com/v1/forecast?latitude=%.4f&longitude=%.4f&current=temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,rain,weather_code,wind_speed_10m,is_day"
               "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset&forecast_days=4&timezone=auto") % (self.lat, self.lon)
        while True:
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as r:
                    d = await r.json()
                cur = d.get("current") or {}; daily = d.get("daily") or {}
                if daily.get("sunrise") and daily.get("sunset"):     # 0.5.0: günün (ve sonraki günlerin) doğuş/batış saatleri — güneş tetikleri için
                    self.sun = {daily["time"][i]: (daily["sunrise"][i], daily["sunset"][i]) for i in range(len(daily["time"]))}
                state = wmo_to_state(cur.get("weather_code"), cur.get("is_day", 1))
                fc = [{"datetime": daily["time"][i], "condition": wmo_to_state(daily["weather_code"][i], 1), "temperature": daily["temperature_2m_max"][i], "templow": daily["temperature_2m_min"][i], "precipitation_probability": (daily.get("precipitation_probability_max") or [None]*9)[i]} for i in range(min(4, len(daily.get("time") or [])))]
                now_iso = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
                old = self._states.get(WEATHER_EID)
                new = {"entity_id": WEATHER_EID, "state": state, "attributes": {"temperature": cur.get("temperature_2m"), "apparent_temperature": cur.get("apparent_temperature"), "humidity": cur.get("relative_humidity_2m"), "precipitation": cur.get("precipitation"), "rain": cur.get("rain"), "wind_speed": cur.get("wind_speed_10m"), "weather_code": cur.get("weather_code"), "is_day": cur.get("is_day"), "temperature_unit": "°C", "wind_speed_unit": "km/h", "precipitation_unit": "mm", "forecast": fc, "attribution": "Open-Meteo.com", "observed": cur.get("time")},
                       "last_changed": now_iso if (not old or old.get("state") != state) else old.get("last_changed", now_iso), "last_updated": now_iso}
                self._states[WEATHER_EID] = new
                if self.exposed(WEATHER_EID): self.publish_state(WEATHER_EID, new)
                if self.rules: self.eval_rules(WEATHER_EID, old, new)
                log.info("Hava: %s %.1f°C yağış %.2f mm (Open-Meteo)", state, float(cur.get("temperature_2m") or 0), float(cur.get("precipitation") or 0))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Hava alınamadı: %s", e)
            await asyncio.sleep(900)

    # --- 0.5.0 zaman/güneş tetikleri: 20 sn'de bir kontrol; her kural günde bir kez (aynı hedef için) çalışır. Saat = evin saat dilimi.
    def _sun_target(self, day_key, event, offset_min, now):
        pair = self.sun.get(day_key)
        if not pair:                                                  # Open-Meteo yoksa HA sun.sun'a düş
            st = self._states.get("sun.sun")
            if not st: return None
            a = st.get("attributes", {}); iso = a.get("next_rising" if event == "sunrise" else "next_setting")
            if not iso: return None
            try: t = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(now.tzinfo)
            except Exception: return None
            return t + timedelta(minutes=offset_min)
        iso = pair[0] if event == "sunrise" else pair[1]
        try: t = datetime.fromisoformat(iso)
        except Exception: return None
        if t.tzinfo is None and now.tzinfo is not None: t = t.replace(tzinfo=now.tzinfo)
        return t + timedelta(minutes=offset_min)

    async def scheduler_loop(self):
        while True:
            try:
                now = datetime.now(self.tz) if self.tz else datetime.now()
                day_key = now.strftime("%Y-%m-%d")
                for r in self.rules:
                    t = r.get("trigger") or {}; typ = t.get("type") or ("entity" if t.get("entity_id") else "")
                    if typ not in ("time", "sun"): continue
                    rid = r.get("id")
                    if typ == "time":
                        target = None
                        try:
                            hh, mm = str(t.get("at", "")).split(":"); target = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
                        except Exception: continue
                        mark = day_key + "T" + t.get("at", "")
                    else:
                        target = self._sun_target(day_key, t.get("event", "sunset"), int(t.get("offset_min") or 0), now)
                        if target is None: continue
                        mark = target.strftime("%Y-%m-%dT%H:%M")
                    delta = (now - target).total_seconds()
                    if 0 <= delta < 90 and self.sched_fired.get(rid) != mark:
                        self.sched_fired[rid] = mark
                        asyncio.ensure_future(self.fire_rule(r, 0))
                        log.info("zamanlı otomasyon tetiklendi: %s (%s)", r.get("name"), mark)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("zamanlayıcı hatası: %s", e)
            await asyncio.sleep(20)

    REG_OLAY = ("entity_registry_updated", "area_registry_updated", "device_registry_updated")
    async def on_ha_event(self, ev):
        if ev.get("event_type") in self.REG_OLAY:            # 0.8.0: HA arayüzünde ad/oda değişti → buluta yansısın
            self.schedule_registry(); return
        if ev.get("event_type") != "state_changed": return
        d = ev.get("data", {}); eid = d.get("entity_id"); new = d.get("new_state"); old = d.get("old_state") or self._states.get(eid)
        if new is None:                                    # varlik HA'dan SILINDI (eklenti kaldirildi vb.)
            # 0.7.1: eskiden yalniz return ediyordu → silinen oge _states'te kalip guncelleme listesinde yasiyordu
            self._states.pop(eid, None)
            if eid.startswith("update."): self.schedule_updates()
            return
        self._states[eid] = new
        if eid.startswith("update."): self.schedule_updates()
        if self.exposed(eid): self.publish_state(eid, new)
        if self.rules: self.eval_rules(eid, old, new)

    # --- ana döngü (0.6.0): BULUT ÖNCE ve HA'dan BAĞIMSIZ
    # ⚠ 0.5.0'da run() önce HA'ya bağlanıyordu, HA soketi düşünce main() MQTT dahil HER ŞEYİ kapatıp baştan
    #   kuruyordu → HA Core her yeniden başladığında (Pi 3'te dakikalar) bulut evi "çevrimdışı" görüyordu.
    #   Artık MQTT ajanın ömrü boyunca TEK bağlantı; HA ayrı döngüde düşer/kalkar, buluta "ha_state" bildirir.
    async def run(self, stop):
        self.loop = asyncio.get_event_loop()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None)) as session:
            self.session = session
            m = self.st["mqtt"]
            self.mq.connect_async(m["host"], int(m["port"]), keepalive=60); self.mq.loop_start()
            ha_task = asyncio.create_task(self.ha_loop())
            try:
                await self.msg_loop(stop)
            finally:
                ha_task.cancel()
                for t in (self.weather_task, self.sched_task):
                    if t: t.cancel()

    async def ha_loop(self):
        """HA bağlantısını sürekli ayakta tutar. Kopunca bulut bağlantısına DOKUNMAZ; yalnız ha_state=down yayınlar."""
        backoff = 2
        while True:
            try:
                self.ha = HA(self.session); self.ha.on_event = self.on_ha_event
                self.ha_version = await self.ha.connect()
                reader = asyncio.create_task(self.ha.reader())
                await self.ha.call({"type": "subscribe_events", "event_type": "state_changed"})
                for olay in self.REG_OLAY:                         # 0.8.0: kayıt değişiklikleri (yetki: yönetici token'ı)
                    try: await self.ha.call({"type": "subscribe_events", "event_type": olay})
                    except Exception as e: log.warning("%s aboneliği alınamadı: %s", olay, e)
                try:                                               # HA'nın saat dilimi → otomasyon saat koşulları
                    cfg = await self.ha.call({"type": "get_config"}); tzname = (cfg or {}).get("time_zone") or ""
                    self.tz = ZoneInfo(tzname) if (tzname and ZoneInfo) else None
                    if (cfg or {}).get("latitude") is not None: self.lat = float(cfg["latitude"]); self.lon = float(cfg["longitude"])
                    log.info("Saat dilimi: %s · konum: %s", tzname or "sistem", ("%.3f,%.3f" % (self.lat, self.lon)) if self.lat is not None else "yok")
                except Exception as e:
                    log.warning("Saat dilimi alınamadı (%s); sistem saati kullanılacak", e)
                if self.lat is not None and self.weather_task is None:
                    self.weather_task = asyncio.create_task(self.weather_loop(self.session))
                self.set_ha(True); backoff = 2
                if self.mq_connected:                              # HA'da kesinti sırasında değişen olabilir
                    await self.sync_registry(); self.publish_all_exposed()
                await reader                                       # HA kapanınca istisna fırlatır
            except asyncio.CancelledError:
                raise
            except Exception as e:
                why = (str(e) or e.__class__.__name__)[:100]
                if self.ha: self.ha.fail_pending(why)
                was_up = self.ha_up
                self.set_ha(False, why)
                if was_up: log.warning("HA bağlantısı koptu (%s) — bulut bağlantısı AÇIK kalıyor; %d sn sonra yeniden", why, backoff)
                else: log.info("HA henüz yanıt vermiyor (%s) — %d sn sonra yeniden", why, backoff)
                await asyncio.sleep(backoff); backoff = min(backoff * 2, 10)   # yerel bağlantı, denemek ucuz; otomasyonlar HA'ya bağlanana kadar KÖR

    async def msg_loop(self, stop):
        """Buluttan gelenler. Bir işleyicinin hatası döngüyü (ve bulut bağlantısını) DÜŞÜRMEZ."""
        last_status = 0
        while not stop.is_set():
            try:
                kind, data = await asyncio.wait_for(self.q.get(), timeout=5)
            except asyncio.TimeoutError:
                kind, data = None, None
            if kind == "revoked":
                log.error("Ev bulutta silinmiş ya da kimliği iptal edilmiş (%s). Eşleşme dosyası kaldırıldı; j8b uygulamasından yeni kod alıp Yapılandırma'ya yazın.", data)
                try: os.remove(STATE_FILE)
                except Exception: pass
                raise SystemExit(4)
            try:
                if kind == "connected":
                    self.mq_connected = True
                    self.publish_status(True); last_status = time.time()
                    if self.ha_up: await self.sync_registry()
                    self.healthy = True
                elif kind == "disconnected":
                    self.mq_connected = False; self.last_drop = ("mqtt: " + str(data))[:120]
                elif kind == "msg":
                    topic, payload = data
                    if topic.endswith("/config"): await self.handle_config(payload)
                    elif "/cmd/" in topic: await self.handle_cmd(topic, payload)
            except Exception as e:
                log.warning("mesaj işlenemedi (%s): %s", kind, e)
            if self.mq_connected and time.time() - last_status >= 60:
                self.publish_status(True); last_status = time.time()

    def shutdown(self):
        """Temiz kapanış. SIRA ÖNEMLİ: önce 'offline' yayınla ve gitmesini bekle, SONRA disconnect (DISCONNECT
        paketi ağ döngüsü çalışırken gider), EN SON loop_stop. 0.5.0'da loop_stop önce çağrılıyordu → DISCONNECT
        hiç gitmiyordu, broker 'unexpected eof' görüp LWT yayınlıyordu."""
        try:
            info = self.mq.publish(self.root + "/status", json.dumps(self.status_payload(False), separators=(",", ":")), qos=1, retain=True)
            info.wait_for_publish(timeout=3)
        except Exception:
            pass
        try: self.mq.disconnect()
        except Exception: pass
        try: self.mq.loop_stop()
        except Exception: pass


def _ts(iso):
    if not iso: return None
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())
    except Exception: return None


async def main():
    """Üst döngü. HA kopmaları artık Agent İÇİNDE karşılanır (bulut bağlantısı açık kalır); buraya yalnız
    beklenmeyen bir hata düşer — o zaman temiz kapanıp artan beklemeyle baştan kurulur."""
    if not HA_TOKEN: log.error("HA_TOKEN yok"); sys.exit(2)
    async with aiohttp.ClientSession() as s:
        await supervisor_info(s)
        st = await ensure_paired(s)
    stop = asyncio.Event()
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    backoff = 2
    while not stop.is_set():
        agent = Agent(st)
        task = asyncio.create_task(agent.run(stop))
        stopper = asyncio.create_task(stop.wait())
        await asyncio.wait({task, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if stop.is_set():
            try: await asyncio.wait_for(task, timeout=8)               # msg_loop stop'u görüp çıkar
            except Exception: task.cancel()
        agent.shutdown()
        stopper.cancel()
        if stop.is_set(): break
        err = task.exception() if task.done() and not task.cancelled() else None
        if isinstance(err, SystemExit):
            raise err
        log.warning("Ajan döngüsü düştü (%s) — %d sn sonra baştan kurulacak", err, backoff)
        try:
            await asyncio.wait_for(stop.wait(), timeout=backoff)
        except asyncio.TimeoutError:
            pass
        backoff = 2 if getattr(agent, 'healthy', False) else min(backoff * 2, 60)

if __name__ == "__main__":
    asyncio.run(main())
