# Huawei Modem Aləti

Huawei USB modemlər (E3531s-2 və oxşarları) üçün öz idarəetmə alətim —
müasir, açıq, çarpaz-platforma. Cihaz məlumatı, siqnal, SIM, kilid vəziyyəti,
SMS oxu/göndər, USSD/balans, internet və AT konsol — hamısı bir paneldə.

## Hazır exe
`build.bat`-a iki dəfə klik et → `dist\HuaweiModem.exe`.
(GitHub-da hər push-da exe avtomatik yığılıb Releases bölməsinə qoyulur.)

## İşə salma (mənbədən)
```
pip install -r requirements.txt
python run_panel.py        # ayrıca pəncərədə panel (əsas)
python -m modemkit.cli --port list   # portları göstər
```

## Telegramdan idarə
Paneldə "Telegram" bölməsinə bot token-i və öz chat id-nizi yazın. Bot proqram açıq
olanda işləyir, yalnız həmin chat id-yə cavab verir. Token yalnız kompüterinizdə saxlanır.

## Modullar
- engine.py — AT mühərriki, port tapma
- device.py — COM/HiLink modemləri bir interfeysə gətirir (Manager)
- info.py — kimlik, siqnal, SIM, kilid
- messaging.py — SMS, USSD
- connection.py — APN və internet (Windows)
- server.py — yerli server + JSON API
- page.py — telefon interfeysi (ana ekran, tətbiqlər, zəng ekranı)
- store.py — zəng jurnalı, göndərilən və oxunmuş mesajlar, görünüş ayarları
- guard.py — AT konsolunda icazəli əmrlər
- extras.py — şəbəkə rejimi, trafik, SIM kontaktları, zənglər
- stk.py — SIM menyusu (sınaq)
- monitor.py — yeni SMS və zəng izləmə, Telegram bildirişi
- voice.py — zəng səsini modem ilə PC mikrofon/dinamiki arasında körpü
- window.py — ayrıca pəncərə (WebView2) və saatın yanındakı ikon
- autostart.py — Windows ilə başlama seçimi
- telegram.py — Telegram bot (həmin API-ni işlədir)
- hilink.py — HiLink (22.x) modemlər üçün

## Qeyd (unlock)
Alət kilidin **vəziyyətini göstərir** və operatordan aldığın kodu **daxil edə bilir**,
lakin gizli unlock kodunu özü **hesablamır**.
