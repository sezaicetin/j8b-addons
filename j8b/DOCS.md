# j8b

Connects the Home Assistant in your home to the **j8b** app (web + mobile). Your home opens no port to the outside; the add-on itself establishes a secure connection to the cloud.

## Setup (English)
1. Install the add-on and **Start** it (it waits for pairing on first run).
2. In the j8b app choose **Add home** → get the 8-character code (valid 15 minutes).
3. In this add-on's **Configuration** tab enter the code in `pair_code`, **Save**, then **Restart** the add-on.
4. Within seconds your home shows as "online" in the app. Then **Choose devices**: only the state of the devices you tick goes to the cloud.
5. Turn on the **Watchdog** switch on the add-on page so Home Assistant restarts it automatically if it ever stops (important on memory-constrained devices such as a Raspberry Pi 3).

## Works without internet (0.9.0)
If your internet connection drops, the j8b app and wall panel connect directly to this add-on over your home Wi-Fi (port 8126, local network only) and keep controlling your devices; automations keep running at home. Requests are signed — your login token never travels on the local network. Nothing is opened to the internet.

## Live updates on the local network (0.10.0)
The wall panel and the app see device changes instantly over the same local connection (no more polling every few seconds), with or without internet.

## Safer and more resilient (0.10.1)
- If the cloud temporarily rejects the add-on's login, the add-on no longer deletes its pairing and stops. It keeps retrying every few minutes and reconnects on its own; local control and automations keep working meanwhile.
- Commands from the cloud are limited to the same device actions as the app (on/off, brightness, lock, cover…); other Home Assistant services cannot be called through j8b.
- A command older than one minute (for example, one that waited while Home Assistant was busy) is not executed.

## Signed local replies (0.10.2)
On the local network the app and the wall panel now accept only replies signed by this add-on. Another device on the same Wi-Fi cannot pretend to be your home to show fake device states or open the panel settings without the PIN. The panel PIN no longer travels in plain text.

## TV remote (0.11.0 · turn on 0.12.0)
For an LG webOS TV added to Home Assistant (LG webOS TV integration), the j8b app shows a full remote: arrows, OK, Back, Home, channel up/down and channel number. Volume, mute, play/pause and input selection work with any TV or media player. Turning the TV **on** (0.12.0) needs no setup: while the TV is on, the add-on finds it on your network and learns its network (MAC) address; after that j8b wakes it with Wake on LAN. Turn the TV on once with its own remote after installing. On the TV, the "Turn on via Wi-Fi" / "Mobile TV On" setting must be enabled.

App icons (0.13.0): when an app is open on the TV, the add-on takes its icon from Home Assistant once and the remote shows it. Apps that have not been opened yet show a letter tile.

## Privacy
Only the current state of the devices you **expose**, your home's online status and the commands you send reach the cloud. Sensor history, cameras, automations and credentials stay at home. Details: https://j8b.net/en/privacy

---

Evindeki Home Assistant'ı **j8b** uygulamasına (web + mobil) bağlar. Ev dışarıya hiçbir port açmaz; eklenti buluta kendisi güvenli bağlantı kurar.

## Kurulum (Türkçe)
1. Eklentiyi kur ve **Başlat** (ilk açılışta eşleşme bekler).
2. j8b uygulamasında **Ev ekle** → 8 haneli kodu al (15 dk geçerli).
3. Bu eklentinin **Yapılandırma** sekmesinde `pair_code` alanına kodu yaz, **Kaydet**, eklentiyi **Yeniden başlat**.
4. Ev birkaç saniye içinde uygulamada "çevrimiçi" görünür. Sonra **Cihazları seç**: yalnız işaretlediklerinin durumu buluta gider.
5. Eklenti sayfasında **Gözetim (Watchdog)** anahtarını açın: eklenti herhangi bir sebeple durursa Home Assistant onu kendiliğinden yeniden başlatır. Belleği kısıtlı cihazlarda (Raspberry Pi 3 gibi) bu önemlidir.

## İnternetsiz çalışma (0.9.0)
İnternet kesilirse j8b uygulaması ve duvar paneli evdeki Wi-Fi üzerinden doğrudan bu eklentiye bağlanır (port 8126, yalnız yerel ağ) ve cihazlarını kontrol etmeye devam eder; otomasyonlar evde çalışmayı sürdürür. İstekler imzalıdır, oturum anahtarın yerel ağda dolaşmaz. İnternete hiçbir port açılmaz.

## Yerel ağda anlık güncelleme (0.10.0)
Duvar paneli ve uygulama, cihazdaki değişikliği aynı yerel bağlantı üzerinden anında görür (birkaç saniyede bir sorma biter); internet olsa da olmasa da.

## Daha güvenli ve dayanıklı (0.10.1)
- Bulut eklentinin girişini geçici olarak reddederse eklenti artık eşleşmesini silip durmaz; birkaç dakikada bir yeniden dener ve kendiliğinden bağlanır. Bu sürede yerel kontrol ve otomasyonlar çalışmaya devam eder.
- Buluttan gelen komutlar uygulamadaki cihaz işlemleriyle sınırlıdır (aç/kapa, parlaklık, kilit, perde…); j8b üzerinden başka Home Assistant servisleri çağrılamaz.
- Bir dakikadan eski bir komut (örneğin Home Assistant meşgulken bekleyen) çalıştırılmaz.

## İmzalı yerel yanıtlar (0.10.2)
Yerel ağda uygulama ve duvar paneli artık yalnız bu eklentinin imzaladığı yanıtları kabul eder. Aynı Wi-Fi'daki başka bir cihaz kendini eviniz gibi gösterip sahte cihaz durumu gösteremez ya da panel ayarlarını PIN'siz açtıramaz. Panel PIN'i ağda düz metin olarak gitmez.

## TV kumandası (0.11.0 · açma 0.12.0)
Home Assistant'a eklenmiş LG webOS TV'lerde (LG webOS TV entegrasyonu) j8b uygulaması tam kumanda gösterir: yön tuşları, OK, Geri, Ana ekran, kanal +/− ve kanal numarası. Ses, sessiz, oynat/duraklat ve kaynak seçimi her TV ve medya oynatıcıda çalışır. TV'yi **açmak** (0.12.0) kurulum gerektirmez: TV açıkken eklenti onu ağda bulur ve ağ (MAC) adresini öğrenir; sonra j8b TV'yi Wake on LAN ile uyandırır. Kurulumdan sonra TV'yi bir kez kendi kumandasıyla açman yeterli. TV'de "Wi-Fi ile aç" / "Mobil ile TV'yi aç" ayarı açık olmalı.

Uygulama ikonları (0.13.0): TV'de bir uygulama açıldığında eklenti ikonunu Home Assistant'tan bir kez alır ve kumandada gösterir. Henüz açılmamış uygulamalar harfli kutucukla görünür.

## Gizlilik
Buluta yalnız **açığa çıkardığın** cihazların anlık durumu, evin çevrimiçi bilgisi ve verdiğin komutlar gider. Sensör geçmişi, kamera, otomasyonlar, kimlik bilgileri evde kalır. Ayrıntı: https://j8b.net/guvenlik

## Seçenekler
- `pair_code` — yalnız ilk eşleşmede; sonrası `/data/home.json`'da saklanır (silinirse yeni kod gerekir).
- `api_url` — varsayılan `https://api.j8b.net`.
- `log_level` — `info` (varsayılan) / `debug` / `warning`.
