# Premijerski Transkrajber

UXP panel za **Adobe Premiere Pro 25.6+ / 26.x / 27.x**. Transkribuje **srpski** govor na lokalnom NVIDIA GPU-u i pravi **single-line titlove** (SRT).

```
Premiere (UXP panel)  ──HTTP 127.0.0.1:18765──►  Python backend
  selekcija / In-Out                                ffmpeg: izvlači + miksuje audio poravnat sa sekvencom
  dijalog trake                                     VAD (Silero) / opciono Demucs: samo glas
  lista titlova, uvoz SRT                           faster-whisper large-v3 (CUDA float16, batched)
                                                    single-line sečenje po word-timestampovima → SRT
```

## Instalacija (za korisnike)

Preuzmi **`PremijerskiTranskrajber_Setup_<verzija>.exe`** sa stranice [Releases](../../releases) i pokreni ga. Admin prava **nisu potrebna**: sve se instalira samo za trenutnog korisnika.

Installer:
- kopira aplikaciju u `%LOCALAPPDATA%\Programs\Premijerski Transkrajber`; Python i ffmpeg su unutra, ništa ne treba instalirati posebno,
- instalira **Premiere Pro plugin** (preko Adobe UPIA),
- po izboru dodaje **autostart** sa Windowsom (HKCU, bez admin prava) i ikonicu na desktopu,
- pokreće **Transkrajber** (tray aplikacija pored sata, bez cmd prozora).

Pri prvom pokretanju Transkrajber skida:
- **NVIDIA CUDA biblioteke** (cuBLAS, cuDNN, NVRTC, ~1.3 GB), ali samo ako računar ima NVIDIA grafičku. To su zvanični NVIDIA paketi sa PyPI-ja (proverava se SHA-256). Nisu u installeru jer nisu open-source.
- **Whisper model** (~3 GB) sa Hugging Face-a.

### Tray aplikacija (`Transkrajber.exe`)
Pri svakom pokretanju sama proverava sve što joj treba, pa tek onda kreće server:

| Provera | Šta radi |
|---|---|
| ffmpeg | koristi ugrađeni |
| GPU / CUDA | NVIDIA → prvi put skine CUDA biblioteke, pa radi float16 na GPU; bez NVIDIA radi na CPU (sporo) |
| Port 18765 | javlja ako ga zauzima drugi program |
| Premiere plugin | ako nedostaje ili je starija verzija, instalira ga ponovo |
| Model | prvi put ga skida (~3 GB, procenat u tooltip-u), pa ga učitava na GPU |

Boja tačke na ikonici: **siva** = pokretanje, **žuta** = skidanje/učitavanje, **zelena** = spremno, **plava** = transkribuje, **crvena** = greška (piše u meniju).

Desni klik na ikonicu: status, izbor modela (large-v3 / turbo), folder sa titlovima, log, „Ponovo proveri sve", reinstalacija plugina, „Pokreni sa Windowsom", Izlaz.

Podaci: `%LOCALAPPDATA%\PremijerskiTranskrajber` (modeli, `config.json`, `logs\`). Titlovi: `Dokumenti\Premijerski Transkrajber`.
Deinstalacija: **Settings → Apps → Premijerski Transkrajber → Uninstall** (ili Start meni → *Premijerski Transkrajber - deinstaliraj*). Gasi tray, uklanja Premiere plugin, model i CUDA biblioteke. Titlovi u Dokumentima ostaju.

## Build (za razvoj)

```
build.bat                 → dist\PremijerskiTranskrajber_Setup_<verzija>.exe
build.bat exe             → samo build\dist\Transkrajber\ (PyInstaller)
build.bat installer       → samo Inno Setup iz postojećeg build-a
```
Potrebno: `backend\.venv` (napravi ga `install.bat`) i Inno Setup 6. Tačne verzije paketa za build su u `backend\requirements-lock.txt`.

**Zvanični build** radi GitHub Actions ([.github/workflows/release.yml](.github/workflows/release.yml)) na svaki tag `v<verzija>`: napravi exe i installer, pošalje ih SignPath-u na potpis i objavi Release.
Verzija se čita iz `plugin\manifest.json`.

### Potpisivanje koda (da SmartScreen ne blokira)

Bez potpisa Windows SmartScreen prikazuje „Windows je zaštitio računar" svakome ko installer preuzme.
Kad nabaviš sertifikat:

**Najlakše:** pokreni **`podesi_potpis.bat`** (za .pfx: `podesi_potpis.bat -Pfx C:\putanja\sertifikat.pfx`). Skripta nađe sertifikat, preskoči samopotpisane, upiše `signing.json` i probno potpiše jedan fajl. Ako napiše **„SVE RADI“**, pokreni `build.bat`.

Ručno:

1. Kopiraj `signing.example.json` u **`signing.json`** (u git ne ide) i ostavi jedan način:
   - **`store`**: sertifikat u Windows store-u, npr. **Certum Open Source** preko SimplySign aplikacije ili USB tokena. Thumbprint dobiješ ovom komandom:
     `Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-List Subject, Thumbprint`
   - **`pfx`**: `.pfx` fajl. Lozinka ide u env promenljivu: `$env:SIGN_PFX_PASSWORD = "..."`
   - **`azure`**: Azure Artifact Signing. Treba ti `Azure.CodeSigning.Dlib.dll` i `metadata.json` (Endpoint, CodeSigningAccountName, CertificateProfileName); prijava ide preko `az login`.
2. Pokreni `build.bat`. Potpisuju se `Transkrajber.exe`, **svi nepotpisani `.dll`/`.pyd` fajlovi u paketu** (~110), i installer, sa SHA-256 potpisom i vremenskim pečatom, pa potpis važi i kad sertifikat istekne. Fajlovi koje su već potpisali drugi (NVIDIA, Python, Microsoft) ostaju kakvi jesu. Na kraju build proverava potpise.
   Ovo je potrebno zbog **Smart App Control**-a: on proverava svaki DLL koji program učita, pa bi jedan nepotpisan `.pyd` bio dovoljan da se Transkrajber blokira. Samopotpisani sertifikat SAC ne prihvata.
3. `build.bat --no-sign` pravi build bez potpisa i kad postoji `signing.json`.

signtool se uzima iz Windows SDK. Ako SDK nije instaliran, build ga sam skine sa NuGet-a u `build\tools` (bez admin prava).
SmartScreen reputacija za novi sertifikat raste sa brojem preuzimanja: prvih dana upozorenje i dalje može da se pojavi, a kasnije nestaje.

Dev režim bez build-a: `backend\.venv\Scripts\python.exe backend\tray.py` (ili `start_server.bat` za server sa konzolom).

## Upotreba

- **Klikni klip** na timeline-u ili **postavi In/Out**. Panel uživo pokazuje šta će transkribovati.
  - *Auto*: ako je selektovan klip, uzima njega. Ako nije, uzima In/Out sa označenih dijalog traka. Ako ni In/Out nije postavljen, uzima celu sekvencu.
  - Kad selektuješ video klip, zvuk se uzima iz njegovog media fajla. Kad je selektovan i audio (linked), koriste se samo audio klipovi na dijalog trakama.
  - **Dijalog trake**: trake sa imenom *Dialog / DX / VO / Govor / Mic / Lav / Boom* same se čekiraju. Muzika i efekti na ostalim trakama se ignorišu. Mute-ovane i disable-ovane stavke se preskaču.
- **▶ Transkribuj**. Kada je uključen **Auto-transkribuj na klik**, transkripcija kreće čim klikneš novi klip.
- U listi titlova: klik na vreme pomera playhead, a tekst se ispravlja direktno u polju. Broj desno je dužina linije; crven je kad je preko limita.
- **↻ Preseci ponovo**: promeni *Max karaktera* ili *trajanje* i titlovi se ponovo iseku bez ponovne transkripcije.
- **⇩ Uvezi SRT**: SRT ide u projekat (u trenutno aktivni bin). **Prevuci ga na timeline na 00:00:00:00**, pošto su sva vremena već poravnata sa sekvencom. Premiere od njega pravi caption traku sa single-line titlovima. Ista vremena važe i za *Text panel → Import captions from file*.
- SRT i TXT se čuvaju u `Dokumenti\Premijerski Transkrajber`.

## Modeli

| Model | Brzina (RTX 4060) | Tačnost za srpski |
|---|---|---|
| `large-v3` (podrazumevan) | brz | najbolja od Whisper modela |
| `large-v3-turbo` | ~2–3x brži | malo slabiji na imenima i padežima |
| Custom | — | bilo koji CTranslate2 Whisper model sa HuggingFace-a ili lokalna putanja (npr. srpski fine-tune konvertovan sa `ct2-transformers-converter`) |

Polje **Rečnik / imena** (initial prompt) pomaže kod imena, mesta i stručnih termina.

## Podešavanja servera
`backend\config.json` (opciono) menja podrazumevane vrednosti, npr.:
```json
{ "port": 18765, "model": "large-v3-turbo", "output_dir": "D:/Titlovi" }
```
Ako menjaš port, promeni i `SERVER` na vrhu `plugin\main.js`.

## Ograničenja (Premiere UXP API)
- Adobe-ov UXP API **još nema** funkciju za pravljenje caption traka (do 26.x). Zato plugin uvozi SRT, a jedno prevlačenje na timeline ostaje ručno. Kad Adobe doda Caption API, to se može automatizovati.
- Nested sekvence i multicam se preskaču, jer nemaju direktan media fajl. Transkribuj izvorne klipove ili ih stavi na dijalog traku.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

- Potpisuju se samo fajlovi napravljeni iz ovog repozitorijuma: `Transkrajber.exe` i `PremijerskiTranskrajber_Setup_<verzija>.exe`. Build radi isključivo GitHub Actions iz javnog koda ([release.yml](.github/workflows/release.yml)), a podešavanja SignPath artefakata su u [.signpath/](.signpath/artifact-configurations).
- Biblioteke drugih open-source projekata u paketu (Python, ctranslate2, numpy, onnxruntime, ffmpeg…) ostaju kakve su došle od svojih autora; neke su potpisane njihovim potpisom, a neke nisu potpisane.
- **Tim**
  - Committers and reviewers: [članovi repozitorijuma](../../graphs/contributors)
  - Approvers: [vlasnik repozitorijuma](../../)
- Svako potpisivanje vlasnik ručno odobrava u SignPath-u.

## Privatnost

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

Konkretno:
- Transkripcija se radi **lokalno**. Audio i tekst ne napuštaju računar.
- HTTP server sluša samo na `127.0.0.1`, pa je dostupan samo Premiere panelu na istom računaru.
- Program se na internet povezuje samo radi preuzimanja:
  - Whisper modela sa [Hugging Face](https://huggingface.co), bez telemetrije;
  - NVIDIA CUDA paketa sa [PyPI](https://pypi.org).

  Pri tome se šalje samo zahtev za fajl.

## Licenca

[MIT](LICENSE). Delovi drugih projekata zadržavaju svoje licence: faster-whisper i ctranslate2 (MIT), ffmpeg (LGPL/GPL), Python (PSF). NVIDIA CUDA biblioteke nisu deo ovog projekta; skidaju se sa PyPI-ja pod NVIDIA licencom.
