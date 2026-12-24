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
0.20.0: ZIGBEE KATILIM BİLDİRİMİ — zigbee_permit artık HA'nın "zha/devices/permit" aboneliğiyle açılır (HA'nın kendi
        "Cihaz ekle" ekranının yolu); pencere boyunca katılan HER cihaz (yeni ya da zaten kayıtlı olup yeniden bağlanan)
        event/zigbee_join {device_id, name, ts} ile buluta bildirilir → uygulama "X yeniden bağlandı" yazar. Pencere bitince
        abonelik kapatılır (HA'nın hata ayıklama günlüğü açık kalmaz). Abonelik yoksa (eski HA) eskisi gibi zha.permit.
0.19.0: CİHAZ ADI/ODASI + AYARLAR — cmd {domain:j8b, service:device_edit, device_id, name?, area_id?, new_area?} → HA
        config/device_registry/update (name_by_user, area_id). Ayarlar: select.select_option {option} ve number.set_value
        {value}; seçenek durumun options listesinde, sayı min-max arasında olmalı (sirenin sesi/süresi, sensör hassasiyeti).
        Kendi adı olmayan varlık (has_entity_name + ad yok) cihazın adını alır: kayıt yayınında cihazın GÜNCEL adı kullanılır.
0.18.0: KUMANDA DÜĞMESİ TETİĞİ — trigger {type:"button", entity_id:"event.*", press:"single_press"|"multi_press"|"long_press_end"|""}.
        HA event varlığının durumu her basışta yeni zaman damgası olur; attributes.event_type basış türüdür.
        Eski durum yok/unavailable ise (HA açılışı, geri yükleme) TETİKLENMEZ — yalnız gerçek basış.
0.17.0: ZIGBEE CİHAZ EKLEME — cmd {domain:j8b, service:zigbee_permit, duration} → HA zha.permit (30-254 sn; ev yeni
       Zigbee cihazı kabul eder). YALNIZ bu tek servis; genel beyaz liste (ALLOWED) genişlemedi. status'a "zigbee"
       (HA'da ZHA yüklü mü: get_config.components + component_loaded olayı) → bulut düğmeyi yalnız Zigbee'li evde gösterir.
0.14.0: KLİMA KUMANDASI + SES MODU — climate.set_swing_mode / set_swing_horizontal_mode (kanat) ve media_player.select_sound_mode
       (ses çubuğu). Klima ve medya durumuna a.j8b_tam=true eklenir: istemci bu düğmeleri yalnız o zaman gösterir (eski ajan
       servisi reddederdi). Google Cast hoparlörü Cast ile açılamaz; HA'nın ham hatası yerine nedeni yazılır.
0.13.1: ODA ATAMA — HA 2026.10+ adını cihazından alan varlığa (ör. ses çubuğu, TV) kendi odasını yazdırmıyor; HA bu
       nedenle reddederse oda varlığın CİHAZINA yazılır (config/device_registry/update). Ad/gizle aynı istekte yine uygulanır.
0.13.0: TV UYGULAMA İKONLARI — LG TV'de o an açık uygulamanın ikonunu HA verir (entity_picture → media_player_proxy).
       Ajan ikonu uygulama başına BİR kez alır (30 günde bir tazeler), event/tvikon ile buluta yollar; kumanda kutucuklarında
       harf yerine görünür. Yalnız açığa çıkarılmış TV; yalnız PNG/JPEG/WEBP/GIF, en çok 128 KB. Defter: /data/j8b_ikon.json.
0.12.0: TV'Yİ AÇMA (Wake on LAN) — HA'da otomasyon KURMADAN. LG webOS TV (webostv) açıkken ajan ağda SSDP ile LG TV'leri arar
       (urn:lge-com:service:webos-second-screen:1), yanıt veren TV'yi HA kayıt defterindeki unique_id (= TV'nin uuid'i)
       ile eşleştirir, MAC'ini ağ komşu tablosundan (/proc/net/arp; eklenti host_network'te) öğrenip /data/j8b_tv.json'a
       yazar. media_player.turn_on gelince sihirli paketi ajan gönderir, sonra HA'nın turn_on'unu da dener (kurulu WoL
       otomasyonu varsa o da çalışır; "desteklemiyor" hatası yutulur). MAC biliniyorsa öznitelik j8b_wol=true.
0.11.0: TV KUMANDASI — LG webOS TV (HA webostv platformu) için media_player'a iki servis: "button" (yön/OK/geri/ana ekran/
       kanal/renk/rakam tuşları → webostv.button) ve "play_media" (YALNIZ media_content_type=channel, kanal numarası).
       Başka platformdaki media_player'da reddedilir. webostv öğelerinin durumuna a.j8b_kumanda="webostv" eklenir (istemci
       kumanda tuşlarını buna göre gösterir; eski ajan bu alanı göndermez → tuşlar görünmez).
0.10.2: YEREL YANIT İMZASI — her yerel yanıt (X-J8B-RSig) ve canlı akış olayı (id: SIRA.İMZA) isteği imzalayan anahtarla
       imzalanır; PIN ağda şifreli (pin_x). Aynı ağdaki sahte cihaz panel ayarını PIN'siz açtıramaz, sahte durum gösteremez.
0.9.0: İNTERNETSİZ ÇALIŞMA — yerel sunucu :8126 (bulutla aynı uçlar: ev, cihazlar, odalar, sahneler, düzen, komut,
       sahne çalıştır, panel/me, panel/pin). İstek HMAC ile imzalanır (anahtar = sha256(token); token ağa çıkmaz).
       Config (+ 'local' paketi) /data/config_cache.json'a yazılır: internet yokken yeniden başlasa da kurallar ve
       yerel erişim çalışır. Kayıt defteri HA bağlanınca buluttan BAĞIMSIZ kurulur. status.local = {ips, port}.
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
import asyncio, base64, hashlib, json, os, sys, time, signal, ssl, logging
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None
import aiohttp
import paho.mqtt.client as mqtt

AGENT_VERSION = "0.20.0"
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
# 0.15.0 Docker (container) kurulumu: Supervisor yok → HA Core güncellemesini kutudaki j8b-guncelleyici servisi yapar.
# Ajan yalnız durum dosyasını OKUR (:ro) ve istek klasörüne istek.json YAZAR. Docker soketi ajana VERİLMEZ;
# hedef sürümü servis kendisi belirler (en son kararlı sürüm), ajan ele geçse bile başka bir şey yaptıramaz.
KAP_DURUM  = os.environ.get("J8B_GUNCELLEYICI_DURUM") or "/guncelleyici/durum.json"
KAP_ISTEK  = os.environ.get("J8B_GUNCELLEYICI_ISTEK") or "/istek"
KAP_SURUYOR = {"indiriliyor", "durduruluyor", "kopyalaniyor", "baslatiliyor", "bekleniyor", "geri_aliniyor"}
CORE_EID   = "update.home_assistant_core_update"
J8B_EID    = "update.j8b_update"                 # 0.16.0: Docker kurulumunda j8b'nin kendi güncellemesi (HAOS'taki eklenti öğesiyle aynı ad)
KAP_BEKLEYEN = os.path.join(os.path.dirname(STATE_FILE) or ".", "kap_bekleyen.json")   # j8b kendini güncellerken ajan kapanır; istek kimliği burada yaşar

def surum_t(v):
    try: return tuple(int(x) for x in str(v).split("."))
    except ValueError: return ()
STRIP_ATTR = {"friendly_name", "icon", "supported_features", "attribution", "entity_picture"}
# 0.11.0 TV kumandası: webostv.button'un kabul ettiği tuşlar (aiowebostv). Ses/sessiz ayrı servislerle (volume_*) gider.
WEBOS_TUS = {"UP", "DOWN", "LEFT", "RIGHT", "ENTER", "BACK", "HOME", "MENU", "EXIT", "INFO", "DASH", "ASTERISK", "CC",
             "CHANNELUP", "CHANNELDOWN", "RED", "GREEN", "YELLOW", "BLUE", "PLAY", "PAUSE"} | {"NUMBER%d" % i for i in range(10)}
KANAL_RE = r"^[0-9]{1,4}(-[0-9]{1,3})?$"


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
        self.subs = {}                                                 # 0.20.0 abonelik id → kendi işleyicisi (ör. zha/devices/permit)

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

    async def abone(self, msg, isleyici, timeout=20):
        """0.20.0: olayları ayrı işleyiciye giden abonelik; id'yi döndürür. İşleyici istek gitmeden kaydedilir (yarış yok)."""
        self.mid += 1; mid = self.mid; msg = dict(msg, id=mid)
        fut = asyncio.get_event_loop().create_future(); self.pending[mid] = fut; self.subs[mid] = isleyici
        try:
            await self.ws.send_json(msg); await asyncio.wait_for(fut, timeout)
        except BaseException:
            self.subs.pop(mid, None); self.pending.pop(mid, None); raise
        return mid

    async def abonelik_bitir(self, mid):
        if self.subs.pop(mid, None) is None: return
        try: await self.call({"type": "unsubscribe_events", "subscription": mid}, timeout=10)
        except Exception as e: log.debug("abonelik %s kapatılamadı: %s", mid, e)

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
            elif d.get("type") == "event" and d.get("id") in self.subs:
                try: await self.subs[d["id"]](d.get("event"))
                except Exception as e: log.warning("abonelik işleyicisi hata verdi: %s", e)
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


# ---------------------------------------------------------------- 0.9.0 İNTERNETSİZ ÇALIŞMA (yerel sunucu)
# Bulut config'i içinde 'local' paketi gelir (api/kamber/models/yerel.php): oturum/panel anahtarlarının sha256 özeti,
# kapsam, rol, panel PIN'i (sccrypt), sahneler, ev düzeni. Paket /data/config_cache.json'a yazılır → internet yokken
# ajan yeniden başlasa bile yerel sunucu ve otomasyonlar çalışır.
# İstemci isteği imzalar (token AĞA ÇIKMAZ):
#   X-J8B-Kid   = sha256(token)[:16]          X-J8B-Ts = unix saniye          X-J8B-Nonce = rastgele (tek kullanım)
#   X-J8B-Sig   = HMAC-SHA256(anahtar = sha256(token) hex metni, "METHOD\nYOL?SORGU\nTS\nNONCE\nsha256(gövde)")
# Uç adları ve yanıt zarfı bulutla AYNI ({status,data,error}); uygulama yalnız taban adresi değiştirir.
import hashlib, hmac, base64, zlib, re, secrets, socket
from aiohttp import web

LOCAL_PORT   = int(os.environ.get("J8B_LOCAL_PORT") or 8126)
MQ_SINIR     = 4 * 1024 * 1024   # broker message_size_limit (scripts/mosquitto_kur.sh) ile aynı
CONFIG_CACHE = os.path.join(os.path.dirname(STATE_FILE) or ".", "config_cache.json")
ROLE_RANK    = {"guest": 1, "member": 2, "admin": 3, "owner": 4}
# bulut beyaz listesiyle AYNI (api/kamber/models/commands.php $allowed / $data_keys)
# ---- 0.12.0 TV'yi açma: SSDP ile LG TV bul → ARP'tan MAC → Wake on LAN
TV_FILE = os.environ.get("J8B_TV_FILE") or ("/data/j8b_tv.json" if os.path.isdir("/data") else os.path.join(os.path.dirname(os.path.abspath(__file__)), ".j8b_tv.json"))
ARP_FILE = os.environ.get("J8B_ARP_FILE") or "/proc/net/arp"
LG_ST = "urn:lge-com:service:webos-second-screen:1"
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")

def tv_oku():
    try:
        with open(TV_FILE) as f: d = json.load(f)
        return {k: v for k, v in d.items() if isinstance(v, dict) and MAC_RE.match(str(v.get("mac", "")))}
    except Exception: return {}

# ---- 0.13.0 TV uygulama ikonları
IKON_FILE = os.environ.get("J8B_IKON_FILE") or os.path.join(os.path.dirname(TV_FILE), "j8b_ikon.json" if os.path.isdir("/data") else ".j8b_ikon.json")
IKON_SINIR = 128 * 1024          # API ile aynı (models/tvicons.php)
IKON_TAZE  = 30 * 86400
TV_KAPALI  = (None, "off", "unavailable", "unknown", "standby")

def ikon_tur(b):
    """Görsel türü ilk baytlardan ('' = kabul edilmez; SVG bilerek yok)."""
    if b[:8] == b"\x89PNG\r\n\x1a\n": return "image/png"
    if b[:3] == b"\xff\xd8\xff": return "image/jpeg"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP": return "image/webp"
    if b[:6] in (b"GIF87a", b"GIF89a"): return "image/gif"
    return ""

def ikon_oku(uuid):
    """{anahtar: zaman} — başka eve ait defter (yeniden eşleştirme) yok sayılır ki ikonlar yeni eve de gitsin."""
    try:
        with open(IKON_FILE) as f: d = json.load(f)
        return {str(k): int(v) for k, v in d["gitti"].items()} if d.get("uuid") == uuid else {}
    except Exception: return {}

def ssdp_ara(st=LG_ST, bekle=3.0):
    """SSDP M-SEARCH → {ip: uuid}. Engelleyici; executor'da çalıştırılır."""
    out = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2); s.settimeout(0.5)
        msg = ('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: %s\r\n\r\n' % st).encode()
        for _ in range(2): s.sendto(msg, ("239.255.255.250", 1900))
        son = time.time() + bekle
        while time.time() < son:
            try: veri, adr = s.recvfrom(4096)
            except socket.timeout: continue
            u = ssdp_uuid(veri.decode("utf-8", "replace"))
            if u: out[adr[0]] = u
    finally: s.close()
    return out

def ssdp_uuid(yanit):
    """SSDP yanıtından cihaz uuid'i (USN: uuid:XXXX::urn:...) — küçük harf, tiresiz karşılaştırılır."""
    m = re.search(r"(?im)^usn:\s*uuid:([0-9a-f-]{8,})", yanit)
    return m.group(1).lower() if m else ""

def arp_mac(ip, yol=None):
    """Ağ komşu tablosundan ip → MAC ('' bilinmiyor). Linux /proc/net/arp; tamamlanmamış (00:00..) kayıt yok sayılır."""
    try:
        with open(yol or ARP_FILE) as f:
            for satir in f.read().splitlines()[1:]:
                p = satir.split()
                if len(p) >= 4 and p[0] == ip:
                    mac = p[3].lower()
                    if MAC_RE.match(mac) and mac != "00:00:00:00:00:00": return mac
    except OSError: pass
    return ""

def wol_paket(mac):
    b = bytes.fromhex(mac.replace(":", ""))
    if len(b) != 6: raise ValueError("geçersiz MAC")
    return b"\xff" * 6 + b * 16

def wol_gonder(mac, ipler=(), son_ip=""):
    """Sihirli paket: genel yayın + her yerel /24 yayın adresi + TV'nin son IP'si; 3 kez (Wi-Fi'de paket kaybı olur)."""
    pk = wol_paket(mac); hedef = {"255.255.255.255"}
    for ip in ipler or ():
        q = str(ip).split(".")
        if len(q) == 4: hedef.add(".".join(q[:3]) + ".255")
    if son_ip: hedef.add(son_ip)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1); n = 0
        for _ in range(3):
            for h in sorted(hedef):
                try: s.sendto(pk, (h, 9)); n += 1
                except OSError: pass
        return n
    finally: s.close()

ALLOWED = {
    "switch": ["turn_on", "turn_off", "toggle"], "light": ["turn_on", "turn_off", "toggle"], "input_boolean": ["turn_on", "turn_off", "toggle"],
    "fan": ["turn_on", "turn_off", "toggle", "set_percentage", "set_preset_mode", "oscillate"],
    "cover": ["open_cover", "close_cover", "stop_cover", "set_cover_position", "set_cover_tilt_position"], "lock": ["lock", "unlock"],
    "climate": ["set_temperature", "set_hvac_mode", "set_fan_mode", "set_preset_mode", "set_swing_mode", "set_swing_horizontal_mode", "turn_on", "turn_off"],
    "media_player": ["turn_on", "turn_off", "media_play", "media_pause", "media_play_pause", "media_stop", "media_next_track",
                     "media_previous_track", "volume_set", "volume_mute", "volume_up", "volume_down", "select_source", "select_sound_mode",
                     "button", "play_media"],                       # 0.11.0: button/play_media yalnız webostv (call_action)
    "humidifier": ["turn_on", "turn_off", "set_humidity"], "scene": ["turn_on"], "script": ["turn_on"], "button": ["press"],
    "select": ["select_option"], "number": ["set_value"],          # 0.19.0 cihaz ayarları (değer call_action'da durumla sınanır)
}
DATA_KEYS = {
    "light": ["brightness", "brightness_pct", "color_temp_kelvin", "rgb_color", "hs_color", "transition", "effect"],
    "fan": ["percentage", "preset_mode", "oscillating"], "cover": ["position", "tilt_position"],
    "climate": ["temperature", "target_temp_high", "target_temp_low", "hvac_mode", "fan_mode", "preset_mode", "swing_mode", "swing_horizontal_mode"],
    "media_player": ["volume_level", "is_volume_muted", "source", "sound_mode", "button", "media_content_id", "media_content_type"], "humidifier": ["humidity"], "lock": ["code"],
    "select": ["option"], "number": ["value"],
}

# --- sccrypt 1.1 çözücü (kamber/server/3dparty/sccrypt/1.1) — panel PIN'i bulutta sccrypt::create_password ile saklanır
_SC_TAB  = ["akv8=HS;", "bly9*IT:", "cmz0-JU#", "dn1!AKV_", "eo2+BLY}", "fp3%CMZ{", "gr4&DN<]", "hs5/EO>[", "it6(FP.$", "ju7)GR,"]
_SC_FULL = "abcdefghijklmnoprstuvyzqwxABCDEFGHIJKLMNOPRSTUVYZQWX=0123456789/"

def sccrypt_decrypt(text, password):
    text = (text or "").replace("\n", "")
    if len(text) < 4: return None
    t = ""
    for ch in text:
        for i, row in enumerate(_SC_TAB):
            if ch in row: t += str(i); break
    pw = str(password)
    if t[-10:] != str(zlib.crc32(pw.encode()) & 0xffffffff).rjust(10, "0"): return None
    t = t[:-10]
    if len(t) < 4: return None
    key = [int(c) for c in pw]; rkey = int(t[-2:]); cc = (len(t) - 2) / 2
    out = []; pos = 0; kc = len(key); i = 0
    while i < cc:
        if kc >= len(key): kc = 0
        ind = int(t[pos:pos + 2] or 0) - key[kc] - rkey; pos += 2
        if 0 <= ind < len(_SC_FULL): out.append(_SC_FULL[ind])
        kc += 1; i += 1
    s = re.sub(r"[^A-Za-z0-9+/]", "", "".join(out))
    try: return base64.b64decode(s + "=" * (-len(s) % 4)).decode("utf-8", "replace")
    except Exception: return None

def sccrypt_check_password(current, password):
    return sccrypt_decrypt(current, 1579) == password

def yerel_ipler():
    """Bu cihazın yerel IPv4 adresleri (add-on host_network: true → evin ağı). İnternet gerekmez (UDP connect paket göndermez)."""
    ips = []
    for hedef in ("10.255.255.255", "192.168.255.255", "172.31.255.255"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect((hedef, 1)); ip = s.getsockname()[0]; s.close()
            if ip and not ip.startswith("127.") and ip not in ips: ips.append(ip)
        except Exception: pass
    return ips

def _ozel(ip):
    p = [int(x) for x in ip.split(".")] if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip or "") else []
    return bool(p) and (p[0] == 10 or (p[0] == 172 and 16 <= p[1] <= 31) or (p[0] == 192 and p[1] == 168))


def pin_coz(key, nonce, x):
    """0.10.2: PIN ağda düz gitmez. pin_x = hex(PIN XOR HMAC(anahtar, "pin|NONCE")) — NONCE isteğinki (tek kullanım),
    gövde zaten imzalı. Çözülemezse boş döner → PIN_REQUIRED/PIN_WRONG."""
    try:
        b = bytes.fromhex(str(x))
        if not 1 <= len(b) <= 16: return ""
        ks = hmac.new(key.encode(), ("pin|" + nonce).encode(), hashlib.sha256).digest()
        return bytes(c ^ ks[i] for i, c in enumerate(b)).decode("ascii")
    except Exception:
        return ""


class Yerel:
    """Evdeki yerel sunucu. Ajanın HA bağlantısını ve kural motorunu kullanır; buluta HİÇ ihtiyaç duymaz."""
    def __init__(self, agent):
        self.a = agent; self.pkt = {}; self.keys = {}; self.nonces = {}; self.cmds = {}; self.pin_fail = {}; self.runner = None
        self.ips = []; self.ok_say = 0; self.red_say = 0
        self.akislar = []   # 0.10.0: açık canlı akışlar (SSE) [{k, q}]

    def yukle(self, pkt):
        self.pkt = pkt if isinstance(pkt, dict) else {}
        self.keys = {k.get("kid"): k for k in (self.pkt.get("keys") or []) if isinstance(k, dict) and k.get("kid") and k.get("key")}
        for a in list(self.akislar):                        # iptal edilen oturum/panel: açık akışı da kapanır
            yeni = self.keys.get(a["k"].get("kid"))
            if not yeni or yeni.get("key") != a["k"].get("key"): self._kapat(a)
            else: a["k"] = yeni                             # kapsam/rol değiştiyse süzgeç hemen güncel
        log.info("Yerel paket: %d anahtar, %d sahne", len(self.keys), len(self.pkt.get("scenes") or []))

    async def baslat(self):
        app = web.Application(client_max_size=64 * 1024, middlewares=[self._zarf])
        r = app.router
        r.add_get("/v1/local/ping", self.ping)
        r.add_get("/v1/homes/{u}", self.ev); r.add_get("/v1/homes/{u}/entities", self.varliklar); r.add_get("/v1/homes/{u}/areas", self.alanlar)
        r.add_get("/v1/homes/{u}/scenes", self.sahneler); r.add_get("/v1/homes/{u}/layout", self.duzen)
        r.add_post("/v1/homes/{u}/command", self.komut); r.add_post("/v1/homes/{u}/scenes/run", self.sahne_calistir)
        r.add_get("/v1/commands/{rid}", self.komut_durum)
        r.add_get("/v1/panel/me", self.panel_me); r.add_post("/v1/panel/pin", self.panel_pin)
        r.add_get("/v1/homes/{u}/events", self.olaylar)    # 0.10.0: canlı durum (SSE)
        self.runner = web.AppRunner(app, access_log=None); await self.runner.setup()
        await web.TCPSite(self.runner, "0.0.0.0", LOCAL_PORT, reuse_address=True).start()
        self.ips = [ip for ip in yerel_ipler() if _ozel(ip)]
        log.info("Yerel sunucu açık: %s (internetsiz çalışma)", ", ".join("%s:%d" % (ip, LOCAL_PORT) for ip in self.ips) or ("0.0.0.0:%d" % LOCAL_PORT))

    async def durdur(self):
        if self.runner: await self.runner.cleanup()

    # --- zarf / hata
    @staticmethod
    def _ok(data): return web.json_response({"status": True, "data": data, "error": None, "meta": {"version": "v1", "local": True}})
    @staticmethod
    def _hata(code, msg, http=400, **ek):
        return web.json_response({"status": False, "data": None, "error": dict({"code": code, "message": msg}, **ek), "meta": {"version": "v1", "local": True}}, status=http)

    @web.middleware
    async def _zarf(self, req, handler):
        try:
            r = await handler(req)
        except web.HTTPNotFound:
            r = self._hata("LOCAL_UNAVAILABLE", "Bu işlem internet bağlantısı gerektirir.", 503)
        except web.HTTPException as e:
            r = self._hata("HTTP_%d" % e.status, e.reason, e.status)
        except _Red as e:
            r = self._hata(e.code, e.msg, e.http, **e.ek)
        except Exception as e:
            log.warning("yerel istek hatası %s: %s", req.path, e)
            r = self._hata("LOCAL_ERROR", str(e)[:200], 500)
        return self._imzala(req, r)

    # 0.10.2: YANIT İMZASI. İstemci yalnız bu imzayı taşıyan yanıta güvenir → aynı ağdaki sahte bir cihaz
    # (ARP/DHCP ile adresi kapan) panel ayarlarını PIN'siz açtıramaz, sahte durum/başarı gösteremez.
    #   X-J8B-RSig = HMAC(anahtar, "resp\nNONCE\nHTTP_KODU\nsha256(gövde)") — anahtar isteği imzalayanınki, NONCE isteğinki.
    # Kimlik doğrulanamadan dönen hatalar (AUTH_INVALID, LOCAL_UNAVAILABLE…) imzasız kalır; istemci bunları "yerel yok" sayar.
    @staticmethod
    def _imzala(req, r):
        kn = req.get("j8b")
        if kn and type(r) is web.Response:
            k, nonce = kn
            msg = "resp\n%s\n%d\n%s" % (nonce, r.status, hashlib.sha256(r.body or b"").hexdigest())
            r.headers["X-J8B-RSig"] = hmac.new(k["key"].encode(), msg.encode(), hashlib.sha256).hexdigest()
        return r

    # --- kimlik: imza doğrulama
    async def kim(self, req):
        kid = req.headers.get("X-J8B-Kid", ""); ts = req.headers.get("X-J8B-Ts", ""); nonce = req.headers.get("X-J8B-Nonce", ""); sig = req.headers.get("X-J8B-Sig", "")
        k = self.keys.get(kid)
        if not k or not ts.isdigit() or not (8 <= len(nonce) <= 64) or len(sig) != 64:
            self.red_say += 1; raise _Red("AUTH_INVALID", "Yerel bağlantı için kimlik tanınmadı. İnternet gelince uygulama anahtarı tazeler.", 401)
        if abs(time.time() - int(ts)) > 600: raise _Red("AUTH_CLOCK", "Cihaz saati evdeki sunucudan çok farklı.", 401)
        if k.get("exp") and int(k["exp"]) < time.time(): raise _Red("AUTH_EXPIRED", "Oturum süresi dolmuş.", 401)
        body = await req.read()
        msg = "\n".join([req.method, req.path_qs, ts, nonce, hashlib.sha256(body).hexdigest()]).encode()
        if not hmac.compare_digest(hmac.new(k["key"].encode(), msg, hashlib.sha256).hexdigest(), sig.lower()):
            self.red_say += 1; raise _Red("AUTH_INVALID", "İmza doğrulanamadı.", 401)
        now = time.time()
        if nonce in self.nonces: raise _Red("AUTH_REPLAY", "Bu istek zaten işlendi.", 401)
        self.nonces[nonce] = now
        if len(self.nonces) > 5000: self.nonces = {n: t for n, t in self.nonces.items() if now - t < 900}
        self.ok_say += 1
        req["j8b"] = (k, nonce)
        b = json.loads(body) if body else {}
        if isinstance(b, dict) and "pin_x" in b: b["pin"] = pin_coz(k["key"], nonce, b.pop("pin_x"))
        return k, b

    def ev_kontrol(self, req, k, min_rol="guest"):
        u = req.match_info.get("u", "")
        if u != self.a.uuid: raise _Red("HOME_NOT_FOUND", "Ev bulunamadi.", 404)
        if ROLE_RANK.get(k.get("role"), 0) < ROLE_RANK[min_rol]: raise _Red("HOME_NOT_FOUND", "Ev bulunamadi.", 404)

    @staticmethod
    def kapsam_ok(k, domain, area):
        sc = k.get("scope") or None
        if not sc: return True
        if domain in (sc.get("deny") or []): return False
        if sc.get("areas") and domain != "weather" and (area or "") not in sc["areas"]: return False
        return True

    def pin_kapisi(self, k, domainler, pin):
        pd = set(k.get("pin_domains") or [])
        if k.get("t") != "panel" or not pd or not (pd & set(domainler)): return
        if not pin: raise _Red("PIN_REQUIRED", "Bu cihaz icin PIN gerekli.", 403)
        self.pin_dogrula(k, pin)

    def pin_dogrula(self, k, pin):
        if not k.get("pin"): raise _Red("PIN_NOT_SET", "Bu panelde PIN tanimli degil.", 409)
        f = self.pin_fail.get(k["kid"], [0, 0])
        if f[1] > time.time(): raise _Red("PIN_LOCKED", "Cok fazla yanlis deneme. Biraz sonra tekrar dene.", 423)
        pin = str(pin).strip()
        if re.match(r"^[0-9]{4,8}$", pin) and sccrypt_check_password(k["pin"], pin):
            self.pin_fail.pop(k["kid"], None); return
        f[0] += 1
        if f[0] >= 5: f = [0, time.time() + 300]
        self.pin_fail[k["kid"]] = f
        raise _Red("PIN_WRONG", "PIN yanlis.", 403, left=max(0, 5 - f[0]))

    # --- veri
    def satir(self, eid):
        r = self.a.registry.get(eid)
        if not r or r.get("disabled"): return None
        acik = self.a.exposed(eid); st = self.a._states.get(eid) if acik else None
        at = self.a.attr_disari(eid, st) if st else None
        return {"entity_id": eid, "domain": r["domain"], "device_class": r.get("device_class") or None, "name": r.get("name") or eid,
                "device_id": r.get("device_id") or None, "area_id": r.get("area_id") or None, "unit": r.get("unit") or None,
                "supported_features": int(r.get("supported_features") or 0), "icon": r.get("icon") or None, "exposed": acik, "hidden": bool(r.get("hidden")),
                "state": (st or {}).get("state"), "attributes": at,
                "last_changed": (st or {}).get("last_changed"), "last_updated": (st or {}).get("last_updated")}

    def sahne_kapsamda(self, k, s):
        for a in s.get("actions") or []:
            eid = a.get("entity_id") if isinstance(a, dict) else None
            if not eid: continue
            r = self.a.registry.get(eid) or {}
            if not self.kapsam_ok(k, eid.split(".", 1)[0], r.get("area_id")): return False
        return True

    # --- uçlar
    async def ping(self, req):
        return self._ok({"home": self.a.uuid, "agent": AGENT_VERSION, "ha": self.a.ha_up, "keys": len(self.keys) > 0, "ts": int(time.time())})

    async def ev(self, req):
        k, _ = await self.kim(req); self.ev_kontrol(req, k)
        h = self.pkt.get("home") or {}
        return self._ok({"uuid": self.a.uuid, "name": h.get("name") or self.a.st.get("name") or "", "timezone": h.get("timezone") or "", "energy_price": 0,
                         "energy": None, "role": k.get("role") if k.get("t") == "user" else "member", "online": True, "local": True,
                         "ha_state": "up" if self.a.ha_up else "down", "versions": {"agent": AGENT_VERSION, "ha": self.a.ha_version}, "counts": {}, "events": [], "sys_updates": None})

    async def varliklar(self, req):
        k, _ = await self.kim(req); self.ev_kontrol(req, k)
        q = req.query; out = []
        for eid in sorted(self.a.registry, key=lambda x: (x.split(".", 1)[0], (self.a.registry[x].get("name") or "").lower())):
            r = self.satir(eid)
            if not r: continue
            if q.get("exposed") == "1" and not r["exposed"]: continue
            if q.get("exposed") == "0" and r["exposed"]: continue
            if q.get("domain") and r["domain"] != q["domain"]: continue
            if q.get("area") and (r["area_id"] or "") != q["area"]: continue
            if not self.kapsam_ok(k, r["domain"], r["area_id"]): continue
            out.append(r)
        return self._ok(out)

    async def alanlar(self, req):
        k, _ = await self.kim(req); self.ev_kontrol(req, k)
        sc = (k.get("scope") or {}).get("areas") or []
        l = [a for a in (self.a.areas or []) if not sc or a.get("area_id") in sc]
        return self._ok(sorted(l, key=lambda a: (a.get("name") or "").lower()))

    async def sahneler(self, req):
        k, _ = await self.kim(req); self.ev_kontrol(req, k)
        return self._ok([s for s in (self.pkt.get("scenes") or []) if self.sahne_kapsamda(k, s)])

    async def duzen(self, req):
        k, _ = await self.kim(req); self.ev_kontrol(req, k)
        d = dict(self.pkt.get("layout") or {"rooms": [], "devices": {}, "favorites": []}); d["updated_at"] = None
        return self._ok(d)

    def kayit(self, ok, err):
        rid = "L-" + secrets.token_hex(12)
        self.cmds[rid] = {"request_id": rid, "status": "acked" if ok else "failed", "result": err, "local": True, "ts": int(time.time())}
        if len(self.cmds) > 300:
            for x in sorted(self.cmds, key=lambda r: self.cmds[r]["ts"])[:100]: self.cmds.pop(x, None)
        return rid

    async def komut(self, req):
        k, b = await self.kim(req); self.ev_kontrol(req, k, "member")
        eid = str(b.get("entity_id") or ""); svc = str(b.get("service") or ""); data = b.get("data") if isinstance(b.get("data"), dict) else {}
        m = re.match(r"^([a-z_]+)\.[a-z0-9_]+$", eid)
        if not m: raise _Red("ENTITY_INVALID", "entity_id bicimi gecersiz.")
        dom = m.group(1)
        if dom not in ALLOWED: raise _Red("DOMAIN_UNSUPPORTED", "Bu cihaz turu henuz komut almiyor: " + dom)
        if svc not in ALLOWED[dom]: raise _Red("SERVICE_INVALID", "Gecersiz servis: " + svc)
        r = self.a.registry.get(eid)
        if not r or r.get("disabled") or not self.a.exposed(eid): raise _Red("ENTITY_NOT_FOUND", "Cihaz bulunamadi ya da aciga cikarilmamis.", 404)
        if not self.kapsam_ok(k, dom, r.get("area_id")): raise _Red("OUT_OF_SCOPE", "Bu cihaz yetkin disinda.", 403)
        self.pin_kapisi(k, [dom], b.get("pin"))
        temiz = {x: data[x] for x in DATA_KEYS.get(dom, []) if x in data}
        ok, err = True, None
        try: await asyncio.wait_for(self.a.call_action({"entity_id": eid, "service": svc, "data": temiz}), 10)
        except Exception as e: ok, err = False, (str(e) or e.__class__.__name__)[:200]
        rid = self.kayit(ok, err)
        log.info("yerel komut %s %s → %s %s", eid, svc, "ok" if ok else "HATA", err or "")
        return self._ok({"request_id": rid, "status": "acked" if ok else "failed", "error": err})

    async def sahne_calistir(self, req):
        k, b = await self.kim(req); self.ev_kontrol(req, k, "member")
        sid = int(b.get("id") or 0); s = next((x for x in (self.pkt.get("scenes") or []) if int(x.get("id") or 0) == sid), None)
        if not s: raise _Red("SCENE_NOT_FOUND", "Sahne bulunamadi.", 404)
        if not self.sahne_kapsamda(k, s): raise _Red("OUT_OF_SCOPE", "Bu sahne yetkin disindaki bir cihaza dokunuyor.", 403)
        acts = [a for a in (s.get("actions") or []) if isinstance(a, dict) and a.get("entity_id")]
        self.pin_kapisi(k, [a["entity_id"].split(".", 1)[0] for a in acts], b.get("pin"))
        for a in acts:
            if not self.a.exposed(a["entity_id"]): raise _Red("SCENE_STALE", "Cihaz aciga cikarilmamis: " + a["entity_id"], 409)
        errs = await self.a.run_actions(acts)
        rid = self.kayit(not errs, "; ".join(errs)[:200] or None)
        return self._ok({"request_id": rid, "status": "acked" if not errs else "failed", "error": "; ".join(errs)[:200] or None})

    async def komut_durum(self, req):
        await self.kim(req)
        r = self.cmds.get(req.match_info["rid"])
        if not r: raise _Red("COMMAND_NOT_FOUND", "Komut bulunamadi.", 404)
        return self._ok(r)

    async def panel_me(self, req):
        k, _ = await self.kim(req)
        if k.get("t") != "panel": raise _Red("PANEL_ONLY", "Yalniz duvar paneli.", 403)
        p = (self.pkt.get("panels") or {}).get(str(k.get("id"))) or {"id": k.get("id"), "name": "", "pin_set": bool(k.get("pin"))}
        h = self.pkt.get("home") or {}
        return self._ok({"panel": p, "home": {"uuid": self.a.uuid, "name": h.get("name") or "", "online": True, "timezone": h.get("timezone") or ""},
                         "sensitive_domains": k.get("pin_domains") or [], "local": True})

    async def panel_pin(self, req):
        k, b = await self.kim(req)
        if k.get("t") != "panel": raise _Red("PANEL_ONLY", "Yalniz duvar paneli.", 403)
        self.pin_dogrula(k, b.get("pin"))
        return self._ok({"ok": True})


    # --- 0.10.0 CANLI DURUM (SSE): duvar paneli/telefon yerel ağda HA olayını ANINDA görür (yoklama yok, internet gerekmez).
    #   Kimlik diğer uçlarla aynı imza (GET, boş gövde). Kapsam süzgeci kapsam_ok — /entities ile AYNI kural.
    #   Satır biçimi satir() = /entities satırı; istemci listeyi yerinde yamar. Yavaş istemci beklenmez: kuyruğu dolarsa
    #   akışı kapanır, yeniden bağlanınca tam liste çeker.
    MAX_AKIS = 20

    @staticmethod
    def _olay(ad, d): return (ad, json.dumps(d, ensure_ascii=False, separators=(",", ":")))

    @staticmethod
    def _sse(a, ol):
        """0.10.2: her olay akışa özel sıra + imza taşır: id: SIRA.HMAC(anahtar, "sse\nNONCE\nSIRA\nOLAY\nVERI").
        İstemci imzasız/yanlış/sırası geri giden olayda akışı bırakır (sahte cihaz durum uyduramaz, eski olayı tekrar oynatamaz)."""
        a["sira"] += 1; ad, veri = ol
        m = "sse\n%s\n%d\n%s\n%s" % (a["nonce"], a["sira"], ad, veri)
        sig = hmac.new(a["k"]["key"].encode(), m.encode(), hashlib.sha256).hexdigest()
        return ("id: %d.%s\nevent: %s\ndata: %s\n\n" % (a["sira"], sig, ad, veri)).encode()

    def _kapat(self, a):
        q = a["q"]
        while not q.empty():
            try: q.get_nowait()
            except Exception: break
        q.put_nowait(None)

    def _koy(self, a, b):
        try: a["q"].put_nowait(b)
        except asyncio.QueueFull: self._kapat(a)

    def yayinla(self, eid):
        if not self.akislar: return
        r = self.satir(eid)
        if not r or not r["exposed"]: return
        b = self._olay("state", r)
        for a in list(self.akislar):
            if self.kapsam_ok(a["k"], r["domain"], r["area_id"]): self._koy(a, b)

    def herkese(self, ad, d):
        if not self.akislar: return
        b = self._olay(ad, d)
        for a in list(self.akislar): self._koy(a, b)

    async def olaylar(self, req):
        k, _ = await self.kim(req); self.ev_kontrol(req, k)
        if len(self.akislar) >= self.MAX_AKIS: raise _Red("LIVE_BUSY", "Canli baglanti siniri dolu.", 503)
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store"})
        await resp.prepare(req)
        a = {"k": k, "q": asyncio.Queue(maxsize=256), "nonce": req["j8b"][1], "sira": 0}; self.akislar.append(a)
        try:
            await resp.write(b"retry: 3000\n" + self._sse(a, self._olay("hello", {"home": self.a.uuid, "local": True, "ha_state": "up" if self.a.ha_up else "down"})))
            while True:
                try: p = await asyncio.wait_for(a["q"].get(), 20)
                except asyncio.TimeoutError: p = b": ping\n\n"
                if p is None: break
                if a["k"].get("exp") and int(a["k"]["exp"]) < time.time(): break
                await resp.write(p if isinstance(p, bytes) else self._sse(a, p))
        except (ConnectionResetError, ConnectionError, RuntimeError): pass
        finally:
            if a in self.akislar: self.akislar.remove(a)
        return resp


class _Red(Exception):
    def __init__(self, code, msg, http=400, **ek):
        super().__init__(msg); self.code = code; self.msg = msg; self.http = http; self.ek = ek


class Agent:
    def __init__(self, st):
        self.st = st; self.uuid = st["uuid"]; self.root = "j8b/" + self.uuid
        self.expose = set(); self.expose_all = False; self.config_seen = False
        self.rules = []; self.rule_tasks = {}; self.rule_last = {}; self._states = {}; self.tz = None      # M7 kural motoru; tz = HA'nın saat dilimi
        self.lat = None; self.lon = None; self.weather_task = None                                       # 0.4.0 hava (Open-Meteo)
        self.sun = {}; self.sched_fired = {}; self.sched_task = None                                       # 0.5.0 zaman/güneş tetikleri
        self.registry = {}; self.iot_cache = {}; self.ha = None; self.ha_version = ""
        self.zigbee = False                                                                              # 0.17.0 HA'da ZHA yüklü mü
        self.zb_pencere = None; self.zb_bildirilen = set()                                               # 0.20.0 açık eşleştirme penceresi
        self.loop = None; self.q = asyncio.Queue(); self.session = None
        # 0.6.0: HA ve bulut AYRI izlenir
        self.ha_up = False; self.ha_state = "starting"; self.ha_down_since = None
        self.ha_drops = 0; self.mq_drops = 0; self.mq_connected = False; self._mq_seen = False; self.last_drop = ""
        # 0.7.0: sistem güncellemeleri
        self.ent_uid = {}; self.tv = tv_oku(); self.tv_task = None                                          # 0.12.0 TV'yi açma
        self.ikon = ikon_oku(self.uuid); self.ikon_is = set(); self.ikon_bekle = {}                         # 0.13.0 TV ikonları
        self.dev_info = {}; self.ent_platform = {}; self._upd_sig = None; self._upd_timer = None; self.install_tasks = {}
        self.kap = None; self.kap_yedek = False; self.kap_bekleyen = self.kap_bekleyen_oku(); self.kap_task = None                  # 0.15.0 Docker kurulumu Core güncellemesi
        self.areas = []; self.yerel = Yerel(self)                                                         # 0.9.0 internetsiz çalışma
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
            log.warning("MQTT reddetti (rc=%s) %d", rc, self.auth_fail)
            if self.auth_fail == 3:
                # 0.10.1: eşleşme dosyası SİLİNMEZ. 2026-12-10'da bulut broker'ı kimlikleri geçici olarak kaybetti; eski sürüm
                # 3 retten sonra dosyayı silip durdu, ev elle yeniden eşleştirilmek zorunda kaldı. Artık seyrek denenir
                # (1-10 dk): bulut düzelince kendiliğinden bağlanır; yerel mod ve otomasyonlar bu sürede çalışmaya devam eder.
                try: c.reconnect_delay_set(min_delay=60, max_delay=600)
                except Exception: pass
                self.loop.call_soon_threadsafe(self.q.put_nowait, ("revoked", str(rc)))
            return
        if getattr(self, "auth_fail", 0) >= 3:
            try: c.reconnect_delay_set(min_delay=1, max_delay=120)
            except Exception: pass
            log.info("MQTT kimliği yeniden kabul edildi")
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
        if not self.mq_connected: return              # 0.9.0: buluttan kopukken yerel iş sürer; yayın bağlanınca yeniden yapılır
        yuk = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        if len(yuk) > MQ_SINIR:                       # 0.10.2: broker sınırını aşan ileti SESSİZCE düşer → en azından günlükte görünsün
            log.error("%s iletisi %d KB, broker sınırı %d KB: buluta ULAŞMAZ (çok fazla cihaz/varlık?)", sub, len(yuk) // 1024, MQ_SINIR // 1024)
        self.mq.publish(self.root + "/" + sub, yuk, qos=qos, retain=retain)

    # --- durum / kayıt defteri
    def status_payload(self, online=True):
        return {"online": online, "agent": AGENT_VERSION, "ha": self.ha_version, "haos": HAOS_VERSION, "install": INSTALL, "ts": int(time.time()),
                "ha_state": self.ha_state, "ha_down_since": self.ha_down_since,
                "uptime": int(time.time() - START_TS), "host_uptime": _host_uptime(), "mem": _proc_meminfo(),
                "ha_drops": self.ha_drops, "mq_drops": self.mq_drops, "last_drop": self.last_drop,
                "local": {"ips": self.yerel.ips, "port": LOCAL_PORT}, "zigbee": self.zigbee}

    def publish_status(self, online=True):
        self.pub("status", self.status_payload(online), 1, True)

    def set_ha(self, up, why=""):
        """HA durum geçişi. Değişince bulut HEMEN öğrenir (60 sn'lik periyodu beklemez)."""
        if up == self.ha_up and self.ha_state != "starting": return
        if not up and self.ha_up:
            self.ha_drops += 1; self.last_drop = ("ha: " + why)[:120]
        self.ha_up = up; self.ha_state = "up" if up else "down"
        self.yerel.herkese("status", {"online": True, "ha_state": self.ha_state})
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
        out_ent = []; self.registry = {}; self.ent_platform = {}; self.ent_uid = {}
        for e in ents:
            eid = e["entity_id"]; self.ent_platform[eid] = e.get("platform") or ""; self.ent_uid[eid] = str(e.get("unique_id") or "")
            st = states.get(eid, {}); attr = st.get("attributes", {}) if st else {}
            # 0.19.0: kendi adı olmayan varlık cihazın adını taşır; friendly_name cihaz yeni adlandırılınca bir an eski kalabilir
            dev_ad = (self.dev_info.get(e.get("device_id") or "") or {}).get("name", "") if e.get("has_entity_name") else ""
            item = {"entity_id": eid, "domain": eid.split(".", 1)[0], "device_class": e.get("device_class") or e.get("original_device_class") or attr.get("device_class", "") or "",
                    "name": e.get("name") or e.get("original_name") or dev_ad or attr.get("friendly_name", "") or eid, "device_id": e.get("device_id") or "",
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
        self.areas = [{"area_id": a["area_id"], "name": a.get("name", ""), "icon": a.get("icon") or ""} for a in areas]
        payload = {"areas": self.areas, "devices": out_dev, "entities": out_ent, "ts": int(time.time())}
        self.pub("registry", payload, 1, True)
        self.yerel.herkese("refetch", {"why": "registry"})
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
        for k in (self.kap_item(), self.kap_j8b_item()):
            if k: out = [x for x in out if x["entity_id"] != k["entity_id"]] + [k]
        return out

    # --- 0.15.0 Docker kurulumunda HA Core güncellemesi (kutudaki j8b-guncelleyici ile)
    def kap_aktif(self):
        return INSTALL == "container" and self.kap is not None

    def kap_item(self):
        """Durum dosyasından sanal "Home Assistant Core" öğesi. Uygulama ve bulut onu HAOS'taki öğeyle AYNI görür."""
        if not self.kap_aktif(): return None
        d = self.kap; is_ = d.get("is") or {}
        kurulu = str(d.get("kurulu") or self.ha_version or ""); son = str(d.get("son") or "")
        b = self.kap_bekleyen or {}
        suruyor = self.kap_yedek or b.get("is", "core") == "core" and bool(b) or (is_.get("is") or "core") == "core" and is_.get("asama") in KAP_SURUYOR
        return {"entity_id": CORE_EID, "kind": "core", "title": "Home Assistant Core", "installed": kurulu or None, "latest": son or kurulu or None,
                "available": bool(son and kurulu and son != kurulu), "in_progress": suruyor, "pct": None,
                "release_url": ("https://www.home-assistant.io/blog/" if son else ""), "summary": "", "skipped": None, "auto": False,
                "backup": True, "installable": True, "self": False}

    def kap_j8b_item(self):
        """0.16.0: j8b'nin kendisi. Kurulu = çalışan ajan; son = güncelleyicinin okuduğu yayınlanmış sürüm (eklenti mağazasıyla aynı)."""
        if not self.kap_aktif(): return None
        j = self.kap.get("j8b") or {}
        if not j.get("kurulu"): return None                       # eski güncelleyici: j8b işini bilmiyor
        son = str(j.get("son") or ""); is_ = self.kap.get("is") or {}; b = self.kap_bekleyen or {}
        suruyor = b.get("is") == "j8b" or is_.get("is") == "j8b" and is_.get("asama") in KAP_SURUYOR
        return {"entity_id": J8B_EID, "kind": "addon", "title": "j8b", "installed": AGENT_VERSION, "latest": son or AGENT_VERSION,
                "available": bool(son) and surum_t(son) > surum_t(AGENT_VERSION), "in_progress": suruyor, "pct": None,
                "release_url": "https://github.com/sezaicetin/j8b-addons", "summary": "", "skipped": None, "auto": False,
                "backup": False, "installable": True, "self": True}

    @staticmethod
    def kap_bekleyen_oku():
        try:
            with open(KAP_BEKLEYEN) as f: b = json.load(f)
            return b if isinstance(b, dict) and b.get("id") and time.time() - float(b.get("t") or 0) < 3600 else None
        except (OSError, ValueError, TypeError): return None

    def kap_bekleyen_yaz(self, b):
        self.kap_bekleyen = b
        try:
            if b is None:
                if os.path.exists(KAP_BEKLEYEN): os.unlink(KAP_BEKLEYEN)
            else:
                with open(KAP_BEKLEYEN + ".tmp", "w") as f: json.dump(b, f)
                os.replace(KAP_BEKLEYEN + ".tmp", KAP_BEKLEYEN)
        except OSError as e: log.warning("bekleyen istek kaydedilemedi: %s", e)

    @staticmethod
    def kap_oku():
        try:
            with open(KAP_DURUM, encoding="utf-8") as f: d = json.load(f)
            return d if isinstance(d, dict) else None
        except (OSError, ValueError): return None

    def kap_tazele(self):
        """Durum dosyasını oku; değiştiyse listeyi yayınla, bizim isteğimiz bittiyse sonucu buluta bildir."""
        d = self.kap_oku()
        if d == self.kap: return
        eski = self.kap; self.kap = d
        is_ = (d or {}).get("is") or {}; b = self.kap_bekleyen
        if b and is_.get("id") == b["id"]:
            a = is_.get("asama")
            if a in KAP_SURUYOR: b["goruldu"] = True
            elif a in ("tamam", "geri_alindi", "hata"):
                self.kap_bekleyen_yaz(None); ok = a == "tamam"
                eid = J8B_EID if b.get("is") == "j8b" else CORE_EID
                log.info("%s güncellemesi bitti: %s — %s", "j8b" if eid == J8B_EID else "Core", a, is_.get("mesaj") or "")
                if self.mq_connected:
                    r = {"entity_id": eid, "ok": ok, "ts": int(time.time())}
                    if ok: r["version"] = is_.get("hedef")
                    else: r["error"] = str(is_.get("mesaj") or a)[:200]
                    self.pub("event/update_result", r, 1, False)
        if eski is None and d is not None: log.info("Docker kurulumu: Core güncellemesi kutudaki güncelleyiciyle (kurulu %s, son %s)", d.get("kurulu"), d.get("son"))
        self.schedule_updates()

    async def kap_loop(self):
        while True:
            try:
                self.kap_tazele()
                b = self.kap_bekleyen
                if b and not b.get("goruldu") and time.time() - b["t"] > 120:    # servis isteği 2 dk'da almadıysa (kapalı/kurulu değil)
                    self.kap_bekleyen_yaz(None); self.schedule_updates()
                    if self.mq_connected: self.pub("event/update_result", {"entity_id": J8B_EID if b.get("is") == "j8b" else CORE_EID, "ok": False, "error": "Kutudaki güncelleyici isteği almadı (servis çalışmıyor olabilir)", "ts": int(time.time())}, 1, False)
            except Exception as e: log.warning("güncelleyici durumu okunamadı: %s", e)
            await asyncio.sleep(3 if (self.kap_bekleyen or self.kap_yedek) else 15)

    async def kap_yedekle(self, ha):
        """HA'nın kendi yedeğini (otomatik yedek ayarlarıyla: konumlar, şifreleme) al ve bitmesini bekle."""
        once = {b.get("backup_id") for b in ((await ha.call({"type": "backup/info"}, timeout=30)) or {}).get("backups", [])}
        await ha.call({"type": "backup/generate_with_automatic_settings"}, timeout=60)
        son = time.time() + 1800
        while time.time() < son:
            await asyncio.sleep(5)
            i = (await ha.call({"type": "backup/info"}, timeout=30)) or {}
            if i.get("state") not in (None, "idle"): continue
            ev = i.get("last_action_event") or {}
            if ev.get("manager_state") == "create_backup" and ev.get("state") == "failed": raise RuntimeError("Yedek alınamadı: " + str(ev.get("reason") or "bilinmeyen neden"))
            if any(b.get("backup_id") not in once for b in i.get("backups", [])): return
            if ev.get("manager_state") == "create_backup" and ev.get("state") == "completed": return
        raise RuntimeError("Yedek 30 dakikada bitmedi; güncelleme başlatılmadı")

    def kap_istek_yaz(self, rid, hedef, is_="core"):
        os.makedirs(KAP_ISTEK, exist_ok=True)
        yol = os.path.join(KAP_ISTEK, "istek.json"); tmp = yol + ".tmp"
        with open(tmp, "w") as f: json.dump({"id": rid, "is": is_, "hedef": hedef}, f)
        os.replace(tmp, yol)

    async def kap_kur_j8b(self):
        """j8b kendini günceller: istek yazılır, ack hemen döner. Güncelleyici bu kapsayıcıyı yeniden kurar;
        sonucu (kimlik diskte) yeni sürümdeki ajan, başarısızsa geri dönen eski ajan bildirir."""
        k = self.kap_j8b_item()
        if not k["available"]: raise RuntimeError("Bu öğe için yüklenecek güncelleme yok")
        if k["in_progress"] or (self.kap_item() or {}).get("in_progress"): raise RuntimeError("Bir güncelleme zaten sürüyor")
        rid = secrets.token_hex(8)
        self.kap_bekleyen_yaz({"id": rid, "t": time.time(), "hedef": k["latest"], "is": "j8b"})
        try: self.kap_istek_yaz(rid, k["latest"], "j8b")
        except OSError as e:
            self.kap_bekleyen_yaz(None); raise RuntimeError("Güncelleme isteği yazılamadı: " + str(e)[:100])
        log.info("j8b güncelleme isteği kutuya verildi: %s → %s", AGENT_VERSION, k["latest"])
        self.schedule_updates()

    async def kap_kur(self, c):
        k = self.kap_item()
        if not k["available"]: raise RuntimeError("Bu öğe için yüklenecek güncelleme yok")
        if k["in_progress"]: raise RuntimeError("Bu güncelleme zaten yükleniyor")
        if (self.kap_j8b_item() or {}).get("in_progress"): raise RuntimeError("Bir güncelleme zaten sürüyor")
        if not self.ha_up or self.ha is None: raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        hedef = k["latest"]; ha = self.ha; yedek = bool(c.get("backup")); acked = [False]
        rid = secrets.token_hex(8)
        async def kur():
            try:
                if yedek:
                    self.kap_yedek = True; self.schedule_updates()
                    await self.kap_yedekle(ha)
                    log.info("Core güncellemesi öncesi yedek alındı")
                self.kap_bekleyen_yaz({"id": rid, "t": time.time(), "hedef": hedef, "is": "core"})
                self.kap_istek_yaz(rid, hedef)
                log.info("Core güncelleme isteği kutuya verildi: %s → %s", k["installed"], hedef)
            except Exception as e:
                self.kap_bekleyen_yaz(None)
                log.warning("Core güncellemesi başlatılamadı: %s", e)
                if acked[0] and self.mq_connected: self.pub("event/update_result", {"entity_id": CORE_EID, "ok": False, "error": str(e)[:200], "ts": int(time.time())}, 1, False)
                return e
            finally:
                self.kap_yedek = False; self.schedule_updates()
        t = asyncio.ensure_future(kur()); self.install_tasks[CORE_EID] = t
        done, _ = await asyncio.wait({t}, timeout=8)
        if done and isinstance(t.result(), Exception): raise t.result()
        acked[0] = True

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
        if eid == CORE_EID and self.kap_aktif(): return await self.kap_kur(c)
        if eid == J8B_EID and self.kap_j8b_item(): return await self.kap_kur_j8b()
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

    def attr_disari(self, eid, st):
        """Buluta/yerele giden öznitelikler: kayıt defterindekiler atılır; 0.11.0 webostv TV'ye kumanda işareti eklenir."""
        a = {k: v for k, v in ((st or {}).get("attributes") or {}).items() if k not in STRIP_ATTR}
        if eid.startswith(("climate.", "media_player.")): a["j8b_tam"] = True      # 0.14.0: kanat / ses modu servisleri var
        if eid.startswith("media_player.") and self.ent_platform.get(eid) == "webostv":
            a["j8b_kumanda"] = "webostv"
            if eid in self.tv: a["j8b_wol"] = True                 # 0.12.0: ajan bu TV'yi kendisi açabilir
        return a

    def publish_state(self, eid, st):
        if not st or not self.exposed(eid): return
        a = self.attr_disari(eid, st)
        self.pub("state/" + eid, {"s": st.get("state"), "a": a, "lc": _ts(st.get("last_changed")), "lu": _ts(st.get("last_updated"))}, 0, True)
        self.ikon_bak(eid, st)

    # --- 0.13.0 TV uygulama ikonları
    @staticmethod
    def ikon_anahtar(st):
        a = (st or {}).get("attributes") or {}
        return str(a.get("source") or a.get("app_id") or "").strip()[:120]

    def ikon_bak(self, eid, st):
        """TV'de açık uygulamanın ikonu daha önce gitmediyse arka planda al. Durum yayınının her yolundan çağrılır; ucuz kalmalı."""
        if not self.mq_connected or self.ent_platform.get(eid) != "webostv" or not eid.startswith("media_player."): return
        if st.get("state") in TV_KAPALI: return
        yol = str((st.get("attributes") or {}).get("entity_picture") or ""); k = self.ikon_anahtar(st); t = time.time()
        if not k or not yol.startswith("/api/media_player_proxy/"): return     # HA token'ı yalnız HA'nın kendi ucuna gider
        if k in self.ikon_is or t < self.ikon_bekle.get(k, 0) or t - self.ikon.get(k, 0) < IKON_TAZE: return
        self.ikon_is.add(k)
        asyncio.ensure_future(self._ikon_al(eid, k, yol))

    async def _ikon_al(self, eid, k, yol):
        try:
            await asyncio.sleep(2)                                # uygulamalar arasında hızlı geçişte yanlış ikon alınmasın
            async with self.session.get(HA_URL + yol, headers={"Authorization": "Bearer " + HA_TOKEN}, allow_redirects=False,
                                        timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status != 200: raise RuntimeError("HA %d" % r.status)
                b = bytearray()
                async for p in r.content.iter_chunked(16384):
                    b += p
                    if len(b) > IKON_SINIR: raise RuntimeError("%d KB'tan büyük" % (IKON_SINIR // 1024))
            b = bytes(b); tur = ikon_tur(b)
            if not tur: raise RuntimeError("görsel türü tanınmadı")
            st = self._states.get(eid) or {}                      # HA ucu ŞU ANKİ uygulamanın ikonunu verir: arada değiştiyse at
            if self.ikon_anahtar(st) != k or st.get("state") in TV_KAPALI or not self.exposed(eid): return
            if not self.mq_connected: return
            self.pub("event/tvikon", {"key": k, "app_id": str((st.get("attributes") or {}).get("app_id") or "")[:120], "mime": tur,
                                      "sha": hashlib.sha256(b).hexdigest(), "data": base64.b64encode(b).decode()}, 1, False)
            self.ikon[k] = int(time.time())
            log.info("TV ikonu gönderildi: %s (%d KB)", k, len(b) // 1024 + 1)
            try:
                with open(IKON_FILE, "w") as f: json.dump({"uuid": self.uuid, "gitti": self.ikon}, f)
            except OSError as e: log.warning("ikon defteri yazılamadı: %s", e)
        except Exception as e:
            self.ikon_bekle[k] = time.time() + 3600               # ikonsuz uygulama her durum değişiminde yeniden denenmesin
            log.info("TV ikonu alınamadı (%s): %s", k, (str(e) or e.__class__.__name__)[:80])
        finally: self.ikon_is.discard(k)

    def publish_all_exposed(self):
        n = 0
        for eid, st in getattr(self, "_states", {}).items():
            if self.exposed(eid): self.publish_state(eid, st); n += 1
        log.info("Açığa çıkarılan %d entity'nin durumu yayınlandı", n)

    # --- gelen mesajlar
    async def handle_config(self, payload, onbellekten=False):
        try: cfg = json.loads(payload or b"{}")
        except Exception: cfg = {}
        if not onbellekten and cfg:                        # 0.9.0: internetsiz yeniden başlamada da kurallar/yerel erişim çalışsın
            try:
                tmp = CONFIG_CACHE + ".tmp"
                with open(tmp, "wb") as f: f.write(payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode())
                os.chmod(tmp, 0o600); os.replace(tmp, CONFIG_CACHE)
            except Exception as e: log.warning("config önbelleğe yazılamadı: %s", e)
        if isinstance(cfg.get("local"), dict):
            self.yerel.yukle(cfg["local"])
            if not onbellekten: self.yerel.herkese("refetch", {"why": "config"})   # düzen/sahne/panel ekranı değişti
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
        log.info("Config %s: %d entity açık (expose_all=%s), %d otomasyon", "önbellekten" if onbellekten else "alındı", len(self.expose), self.expose_all, len(self.rules))
        self.publish_all_exposed()

    async def call_action(self, a):
        """Tek eylem {entity_id, service, data}: yalnız açığa çıkarılmış entity; domain entity_id'den türetilir."""
        eid = a["entity_id"]; domain = eid.split(".", 1)[0]
        if not self.ha_up or self.ha is None:
            raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        if not self.exposed(eid): raise PermissionError("entity açığa çıkarılmamış: " + eid)
        if a.get("domain") and a["domain"] != domain: raise ValueError("domain uyuşmuyor")
        # 0.10.1: bulut yolunda da AYNI beyaz liste (önceden yalnız yerel yolda vardı). Bulut ya da broker ele geçse bile
        # HA'da shell_command / hassio / homeassistant gibi servisler çağrılamaz; veri yalnız izinli anahtarlarla geçer.
        svc = str(a.get("service") or "")
        if domain not in ALLOWED: raise PermissionError("bu cihaz türü komut almıyor: " + domain)
        if svc not in ALLOWED[domain]: raise PermissionError("geçersiz servis: " + svc)
        data = a.get("data") if isinstance(a.get("data"), dict) else {}
        data = {k: data[k] for k in DATA_KEYS.get(domain, []) if k in data}
        if domain == "media_player" and svc in ("button", "play_media"):           # 0.11.0 TV kumandası
            if self.ent_platform.get(eid) != "webostv": raise PermissionError("bu TV kumanda tuşlarını desteklemiyor (yalnız LG webOS)")
            if svc == "button":
                tus = str(data.get("button") or "")
                if tus not in WEBOS_TUS: raise ValueError("geçersiz tuş: " + tus[:20])
                await self.ha.call({"type": "call_service", "domain": "webostv", "service": "button", "service_data": {"button": tus}, "target": {"entity_id": eid}})
                return
            kanal = str(data.get("media_content_id") or "")
            if data.get("media_content_type") != "channel" or not re.match(KANAL_RE, kanal): raise ValueError("yalnız kanal numarası açılabilir")
            data = {"media_content_type": "channel", "media_content_id": kanal}
        elif domain in ("select", "number"):
            data = self.ayar_dogrula(eid, domain, data)
        elif domain == "media_player":
            data = {k: v for k, v in data.items() if k in ("volume_level", "is_volume_muted", "source", "sound_mode")}
            if svc == "turn_on" and self.ent_platform.get(eid) == "webostv":      # 0.12.0: TV'yi ajan uyandırır
                return await self.tv_ac(eid)
            if svc == "turn_on" and self.ent_platform.get(eid) == "cast":         # 0.14.0: Cast'te "aç" = uygulama başlat; çoğu hoparlörde düşer
                try:
                    return await self.ha.call({"type": "call_service", "domain": domain, "service": svc, "service_data": data, "target": {"entity_id": eid}})
                except RuntimeError as e:
                    log.info("cast turn_on: %s", str(e)[:120])
                    raise RuntimeError("Bu cihaz Google Cast ile bağlı ve Cast üzerinden açılamıyor. Home Assistant'a cihazın kendi entegrasyonunu ekle.")
        await self.ha.call({"type": "call_service", "domain": domain, "service": svc, "service_data": data, "target": {"entity_id": eid}})

    def ayar_dogrula(self, eid, domain, data):
        """0.19.0 cihaz ayarı: seçenek HA'nın verdiği listede, sayı HA'nın verdiği aralıkta olmalı (bozuk/eski istemci cihaza saçma değer yazamaz)."""
        a = ((self._states.get(eid) or {}).get("attributes") or {})
        if domain == "select":
            op = str(data.get("option") if data.get("option") is not None else "")
            if op not in [str(x) for x in (a.get("options") or [])]: raise ValueError("geçersiz seçenek: " + op[:40])
            return {"option": op}
        v = data.get("value")
        if isinstance(v, bool) or not isinstance(v, (int, float, str)): raise ValueError("sayı bekleniyordu")
        try: v = float(v)
        except ValueError: raise ValueError("sayı bekleniyordu")
        if v != v or v in (float("inf"), float("-inf")): raise ValueError("sayı bekleniyordu")
        lo, hi = a.get("min"), a.get("max")
        if isinstance(lo, (int, float)) and v < lo: raise ValueError("en az %s olabilir" % lo)
        if isinstance(hi, (int, float)) and v > hi: raise ValueError("en çok %s olabilir" % hi)
        return {"value": int(v) if v == int(v) else v}

    # --- 0.12.0 TV'yi açma (Wake on LAN) ---------------------------------------------------------------------------
    async def tv_ac(self, eid):
        k = self.tv.get(eid); gonderildi = 0
        if k:
            gonderildi = await asyncio.get_running_loop().run_in_executor(None, wol_gonder, k["mac"], list(self.yerel.ips or []), k.get("ip", ""))
            log.info("TV uyandırma paketi: %s → %s (%d paket)", eid, k["mac"], gonderildi)
        try:
            await self.ha.call({"type": "call_service", "domain": "media_player", "service": "turn_on", "service_data": {}, "target": {"entity_id": eid}})
        except Exception as e:
            if not gonderildi:
                raise RuntimeError("TV'yi açmak için j8b'nin TV'yi bir kez açıkken görmesi gerekir: TV'yi kendi kumandasıyla bir kez "
                                   "açın, birkaç dakika sonra buradan açılır. (" + str(e)[:60] + ")")
            log.info("HA turn_on desteklemiyor (%s) — uyandırma paketi gönderildi", str(e)[:60])

    async def _tv_gec(self, eid):
        await asyncio.sleep(15)                                  # TV ağa tam çıksın
        try: await self.tv_kesif()
        except Exception as e: log.warning("TV keşfi: %s", e)

    def tv_varliklar(self):
        return [e for e, p in self.ent_platform.items() if p == "webostv" and e.startswith("media_player.")]

    async def tv_kesif(self):
        """Açık LG TV'leri SSDP ile bul, HA varlığıyla eşleştir, MAC'i öğren. Döner: öğrenilen/güncellenen varlıklar."""
        tvler = self.tv_varliklar()
        if not tvler: return []
        bulunan = await asyncio.get_running_loop().run_in_executor(None, ssdp_ara)
        if not bulunan: return []
        norm = lambda u: re.sub(r"[^0-9a-f]", "", str(u).lower())
        yeni = []
        canli = [e for e in tvler if (self._states.get(e) or {}).get("state") not in (None, "off", "unavailable", "unknown", "standby")]
        for ip, uuid in bulunan.items():
            eslesen = [e for e in tvler if norm(self.ent_uid.get(e, "")) and norm(self.ent_uid.get(e, "")) == norm(uuid)]
            if not eslesen and len(bulunan) == 1:
                # kimlik biçimi uymadı: tek TV varlığı ya da ŞU AN AÇIK tek TV varlığı (yanıt veren TV açık olandır).
                # Birden fazla aday varsa TAHMİN EDİLMEZ (yanlış TV'ye paket gitmesin).
                if len(tvler) == 1: eslesen = tvler
                elif len(canli) == 1: eslesen = canli
            mac = arp_mac(ip) if eslesen else ""
            if eslesen and not mac:                               # komşu tablosunda yoksa TV'ye tek UDP paketi → çekirdek ARP sorar
                try:
                    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.sendto(b"\0", (ip, 9)); u.close()
                except OSError: pass
                await asyncio.sleep(1.5); mac = arp_mac(ip)
            if not mac: continue
            for eid in eslesen:
                eski = self.tv.get(eid) or {}
                if eski.get("mac") != mac or eski.get("ip") != ip:
                    self.tv[eid] = {"mac": mac, "ip": ip, "ts": int(time.time())}; yeni.append(eid)
                    log.info("TV öğrenildi: %s → %s (%s)", eid, mac, ip)
        if yeni:
            try:
                with open(TV_FILE, "w") as f: json.dump(self.tv, f)
            except OSError as e: log.warning("TV bilgisi yazılamadı: %s", e)
            for eid in yeni:
                st = self._states.get(eid)
                if st and self.exposed(eid): self.publish_state(eid, st); self.yerel.yayinla(eid)
        return yeni

    async def tv_loop(self):
        """TV varsa: MAC bilinmiyorsa 5 dk'da bir, biliniyorsa 6 saatte bir (IP/MAC değişmiş olabilir) ara. TV kapalıyken yanıt gelmez, zararsız."""
        await asyncio.sleep(20)
        while True:
            try:
                tvler = self.tv_varliklar()
                eksik = [e for e in tvler if e not in self.tv]
                if tvler: await self.tv_kesif()
                await asyncio.sleep(300 if eksik or not tvler else 6 * 3600)
            except asyncio.CancelledError: raise
            except Exception as e:
                log.warning("TV keşfi: %s", e); await asyncio.sleep(300)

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
            # 0.10.1: bayat komut çalıştırılmaz (bulut 15 sn'de "zaman aşımı" der; HA takılınca kuyrukta bekleyen bir
            # "kilidi aç" dakikalar sonra çalışmasın). Saat farkı payı 60 sn.
            yas = time.time() - float(c.get("ts") or 0)
            if c.get("ts") and yas > 60: raise TimeoutError("komut bayat (%d sn önce gönderildi), çalıştırılmadı" % int(yas))
            if c.get("domain") == "j8b" and c.get("service") == "update_install":   # 0.7.0 sistem güncellemesi
                await self.install_update(c); ok = True
            elif c.get("domain") == "j8b" and c.get("service") == "registry":       # 0.8.0 ad/oda/simge/gizle
                await self.registry_edit(c); ok = True
            elif c.get("domain") == "j8b" and c.get("service") == "device_edit":    # 0.19.0 cihaz adı/odası
                await self.device_edit(c); ok = True
            elif c.get("domain") == "j8b" and c.get("service") == "zigbee_permit":  # 0.17.0 Zigbee cihaz ekleme
                await self.zigbee_permit(c); ok = True
            elif isinstance(c.get("actions"), list):                 # M7: sahne — çoklu eylem, tek ack
                errs = await self.run_actions(c["actions"]); ok = not errs; err = "; ".join(errs)[:200] or None
            else:
                await self.call_action(c); ok = True
        except Exception as e:
            err = str(e)[:200]
        self.pub("ack/" + rid, {"ok": ok, "error": err, "ts": int(time.time())}, 1, False)
        log.info("cmd %s → %s %s", rid[:8], "ok" if ok else "HATA", err or "")

    # --- 0.17.0 Zigbee cihaz ekleme: ev belirli süre yeni cihaz kabul eder (HA zha.permit). Yetki bulutta (admin+).
    ZIGBEE_SURE = (30, 254)                                        # zha.permit en çok 254 sn kabul eder
    async def zigbee_permit(self, c):
        if not self.ha_up or self.ha is None:
            raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        if not self.zigbee:
            raise ValueError("Bu evde Zigbee kurulu değil (Home Assistant'ta Zigbee Home Automation yok)")
        try: sure = int(c.get("duration") or 180)
        except (TypeError, ValueError): sure = 180
        sure = max(self.ZIGBEE_SURE[0], min(self.ZIGBEE_SURE[1], sure))
        await self.zigbee_pencere_kapat()                          # üst üste basış: eski abonelik kapanır, tek pencere
        self.zb_bildirilen = set()
        ha = self.ha
        try:                                                       # 0.20.0: katılanları da görmek için HA'nın kendi ekleme yolu
            mid = await ha.abone({"type": "zha/devices/permit", "duration": sure}, self.zigbee_katilim)
        except Exception as e:
            log.warning("zha/devices/permit kullanılamadı (%s); zha.permit ile açılıyor (katılım bildirilmez)", e)
            await ha.call({"type": "call_service", "domain": "zha", "service": "permit", "service_data": {"duration": sure}})
        else:
            async def bitir():
                await asyncio.sleep(sure + 10)                     # son cihazın yapılandırması pencereden biraz uzun sürebilir
                self.zb_pencere = None; await ha.abonelik_bitir(mid)
            self.zb_pencere = (ha, mid, asyncio.create_task(bitir()))
        log.info("Zigbee: %d sn yeni cihaz kabul ediliyor", sure)

    async def zigbee_pencere_kapat(self):
        p, self.zb_pencere = self.zb_pencere, None
        if not p: return
        ha, mid, gorev = p; gorev.cancel()
        await ha.abonelik_bitir(mid)

    async def zigbee_katilim(self, ev):
        """0.20.0: HA ZHA ağ geçidi iletisi. Yalnız 'device_fully_initialized' (cihaz katıldı ve hazır) buluta gider;
        günlük satırları (log_output) ve diğerleri yok sayılır, YAZDIRILMAZ (ağ ayrıntısı taşıyabilir)."""
        if not isinstance(ev, dict) or ev.get("type") != "device_fully_initialized": return
        i = ev.get("device_info") or {}
        did = str(i.get("device_reg_id") or "")[:64]
        if not did or did in self.zb_bildirilen: return               # yeni cihazda bu ileti iki kez gelir
        self.zb_bildirilen.add(did)
        ad = str(i.get("user_given_name") or i.get("name") or "")[:100]
        self.pub("event/zigbee_join", {"device_id": did, "name": ad, "ts": int(time.time())}, 1, False)
        log.info("Zigbee: cihaz katıldı (%s…)", did[:8])

    def zigbee_gor(self, var):
        """ZHA durumu değişti → bulut hemen öğrensin (düğme görünsün/gizlensin)."""
        var = bool(var)
        if var == self.zigbee: return
        self.zigbee = var; log.info("Zigbee (ZHA) %s", "bulundu" if var else "yok")
        if self.mq_connected: self.publish_status(True)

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
        try:
            await self.ha.call(msg)
        except RuntimeError as e:
            # 0.13.1: HA 2026.10+ "An entity without a name of its own cannot have an area of its own, set the area on its device instead"
            if not msg.get("area_id") or "area of its own" not in str(e): raise
            dev = (self.registry.get(eid) or {}).get("device_id")
            if not dev: raise ValueError("Bu cihazın odası Home Assistant'ta değiştirilemiyor; önce cihaza bir ad ver")
            await self.ha.call({"type": "config/device_registry/update", "device_id": dev, "area_id": msg.pop("area_id")})
            if len(msg) > 2: await self.ha.call(msg)               # ad/simge/gizle aynı istekte geldiyse
        await self.sync_registry()                                 # bulut hemen görsün (olayı beklemeden)

    async def device_edit(self, c):
        """0.19.0 cihazın kendi adı/odası → HA cihaz kayıt defteri (name_by_user, area_id). Boş ad → üreticinin verdiği ad."""
        if not self.ha_up or self.ha is None:
            raise RuntimeError("Home Assistant şu an yanıt vermiyor (yeniden başlıyor olabilir)")
        dev = str(c.get("device_id") or "")
        if dev == "j8b_cloudless": raise ValueError("j8b Hava sanal bir cihaz; Home Assistant kayıt defterinde yok")
        if dev not in self.dev_info: raise ValueError("Bu cihaz Home Assistant'ta bulunamadı")
        msg = {"type": "config/device_registry/update", "device_id": dev}
        if "name" in c: msg["name_by_user"] = str(c["name"]).strip()[:100] or None
        yeni = str(c.get("new_area") or "").strip()[:50]
        if yeni:
            alanlar = await self.ha.call({"type": "config/area_registry/list"})
            var = [a for a in alanlar if str(a.get("name", "")).strip().casefold() == yeni.casefold()]
            msg["area_id"] = var[0]["area_id"] if var else (await self.ha.call({"type": "config/area_registry/create", "name": yeni}))["area_id"]
        elif "area_id" in c:
            msg["area_id"] = str(c["area_id"]) or None
        if len(msg) == 2: raise ValueError("Değiştirilecek alan yok")
        await self.ha.call(msg)
        await self.sync_registry()

    def schedule_registry(self):
        """HA'da kayıt değişti (ad/oda/yeni cihaz): 3 sn toparla, tek kez yeniden yayınla."""
        if getattr(self, "_reg_h", None): self._reg_h.cancel()
        def _fire():
            self._reg_h = None
            if self.ha_up: asyncio.ensure_future(self.sync_registry())     # 0.9.0: yerel sunucu da güncel ad/oda görsün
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

    def button_fires(self, t, old, new):
        """0.18.0 kumanda: event.* durumu yeni zaman damgasına geçti mi + basış türü uydu mu?
        old yok / unavailable / aynı damga → HA açılışı ya da geri yükleme, basış DEĞİL."""
        ns = (new or {}).get("state"); os_ = (old or {}).get("state")
        if not old or ns in (None, "unavailable", "unknown") or os_ in (None, "unavailable") or ns == os_: return False
        want = t.get("press") or ""
        return not want or ((new.get("attributes") or {}).get("event_type") == want)

    def eval_rules(self, eid, old, new):
        for r in self.rules:
            t = r["trigger"]
            if t.get("type") == "button":
                if t.get("entity_id") == eid and self.button_fires(t, old, new) and r.get("id") not in self.rule_tasks:
                    self.rule_tasks[r.get("id")] = asyncio.ensure_future(self.fire_rule(r, 0))
                continue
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
                if self.exposed(WEATHER_EID): self.publish_state(WEATHER_EID, new); self.yerel.yayinla(WEATHER_EID)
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

    REG_OLAY = ("entity_registry_updated", "area_registry_updated", "device_registry_updated", "component_loaded")
    async def on_ha_event(self, ev):
        if ev.get("event_type") == "component_loaded":     # 0.17.0: ZHA HA yeniden başlamadan sonradan kurulabilir
            if (ev.get("data") or {}).get("component") == "zha": self.zigbee_gor(True)
            return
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
        if (new.get("state") not in ("off", "unavailable", "unknown", "standby") and (old or {}).get("state") in ("off", "unavailable", "standby")
                and self.ent_platform.get(eid) == "webostv" and eid not in self.tv):
            asyncio.ensure_future(self._tv_gec(eid))
        if self.exposed(eid):
            self.publish_state(eid, new); self.yerel.yayinla(eid)
        if self.rules: self.eval_rules(eid, old, new)

    # --- ana döngü (0.6.0): BULUT ÖNCE ve HA'dan BAĞIMSIZ
    # ⚠ 0.5.0'da run() önce HA'ya bağlanıyordu, HA soketi düşünce main() MQTT dahil HER ŞEYİ kapatıp baştan
    #   kuruyordu → HA Core her yeniden başladığında (Pi 3'te dakikalar) bulut evi "çevrimdışı" görüyordu.
    #   Artık MQTT ajanın ömrü boyunca TEK bağlantı; HA ayrı döngüde düşer/kalkar, buluta "ha_state" bildirir.
    async def run(self, stop):
        self.loop = asyncio.get_event_loop()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None)) as session:
            self.session = session
            try:                                           # 0.9.0: son bilinen config (internet yokken de kurallar + yerel anahtarlar)
                with open(CONFIG_CACHE, "rb") as f: await self.handle_config(f.read(), onbellekten=True)
            except FileNotFoundError: pass
            except Exception as e: log.warning("config önbelleği okunamadı: %s", e)
            try: await self.yerel.baslat()
            except Exception as e: log.error("Yerel sunucu açılamadı (port %d): %s — internetsiz çalışma kapalı", LOCAL_PORT, e)
            m = self.st["mqtt"]
            self.mq.connect_async(m["host"], int(m["port"]), keepalive=60); self.mq.loop_start()
            ha_task = asyncio.create_task(self.ha_loop())
            if INSTALL == "container": self.kap_task = asyncio.create_task(self.kap_loop())
            try:
                await self.msg_loop(stop)
            finally:
                ha_task.cancel()
                try: await self.yerel.durdur()
                except Exception: pass
                for t in (self.weather_task, self.sched_task, self.kap_task):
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
                    self.zigbee_gor("zha" in ((cfg or {}).get("components") or []))            # 0.17.0
                    self.tz = ZoneInfo(tzname) if (tzname and ZoneInfo) else None
                    if (cfg or {}).get("latitude") is not None: self.lat = float(cfg["latitude"]); self.lon = float(cfg["longitude"])
                    log.info("Saat dilimi: %s · konum: %s", tzname or "sistem", ("%.3f,%.3f" % (self.lat, self.lon)) if self.lat is not None else "yok")
                except Exception as e:
                    log.warning("Saat dilimi alınamadı (%s); sistem saati kullanılacak", e)
                if self.tv_task is None: self.tv_task = asyncio.create_task(self.tv_loop())   # 0.12.0
                if self.lat is not None and self.weather_task is None:
                    self.weather_task = asyncio.create_task(self.weather_loop(self.session))
                self.set_ha(True); backoff = 2
                await self.sync_registry()                         # 0.9.0: bulut olmasa da (yerel sunucu için) kayıt defteri kurulur
                if self.mq_connected: self.publish_all_exposed()   # HA'da kesinti sırasında değişen olabilir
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
                log.error("Bulut bağlantı kimliğini reddediyor (%s). Seyrek denenmeye devam ediliyor; yerel mod ve otomasyonlar çalışıyor. "
                          "Sorun sürerse j8b uygulamasında Ev ayarları → Yeniden eşleştirme kodu ile yeni kod alıp Yapılandırma'daki pair_code alanına yazın.", data)
                continue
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
