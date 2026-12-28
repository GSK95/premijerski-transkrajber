# Premijerski Transkrajber

Panel za **Adobe Premiere Pro 25.6+ / 26.x / 27.x** koji od govora na timeline-u pravi titlove. Podešen je pre svega za **srpski**, a radi i na engleskom, hrvatskom i drugim jezicima, a jezik prepoznaje sam. Sve se računa na tvom računaru.

*English: a Premiere Pro panel that turns speech on the timeline into captions, locally on your GPU. Tuned for Serbian; also handles English, Croatian and other languages with automatic detection. The interface is available in Serbian and English.*

## Instalacija

1. Preuzmi **`PremijerskiTranskrajber_Setup_<verzija>.exe`** sa stranice [Releases](../../releases) i pokreni ga. Admin prava **nisu potrebna**.
2. Otvara se prozor programa. Izaberi modele i klikni **Preuzmi i pokreni**. Ništa se ne preuzima dok to ne potvrdiš.
3. Restartuj Premiere i otvori **Window > UXP Plugins > Transkrajber**.

| Preuzimanje | Veličina | Čemu služi |
|---|---|---|
| Srpski (`large-v3-sr2`) | 3.1 GB | najtačniji pojedinačni model za srpski |
| Srpski 2 (`large-v3-sr`) | 3.1 GB | samo za napredni režim |
| Engleski i ostali (`large-v3`) | 3.1 GB | najtačniji za engleski i hrvatski, potreban i za prepoznavanje jezika |
| Brzi (`large-v3-turbo`) | 1.6 GB | oko 2x brži, za srpski osetno slabiji |
| Mali (`small`) | 0.5 GB | za računare bez NVIDIA grafičke |
| NVIDIA CUDA biblioteke | 1.3 GB | potrebne da bi radila grafička kartica |

Ako je preuzet samo srpski model, podrazumeva se da je govor srpski.

Automatsko prepoznavanje ne razlikuje pouzdano srpski, hrvatski i bosanski, pa ih sve tretira kao srpski. Za hrvatski snimak izaberi **Hrvatski** u panelu.

## Upotreba

1. **Klikni na klip** ili obeleži **In/Out**. Panel pokazuje šta će transkribovati. Za In/Out koriste se trake označene u kartici *Izvor* (trake sa imenom Dialog, VO, Govor, Mic… označe se same). Bez izbora i bez In/Out uzima se cela sekvenca.
2. **Transkribuj**. Isto dugme prekida posao.
3. Tekst ispravljaš direktno u listi. Klik na vreme pomera playhead.
4. **Prevuci uvezeni SRT na početak sekvence (00:00:00:00)**. Vremena su već poravnata.

Kartica **Titlovi** ima ista polja i vrednosti kao „Create captions“: preset, Single/Double, maksimalna dužina, minimalno trajanje, razmak u frejmovima, pauza, ulazak ranije, ostajanje posle reči. Promene se odmah vide na gotovim titlovima, bez nove transkripcije. Frame rate se čita iz sekvence.

Ikonica pored sata otvara prozor sa modelima, podešavanjima i stanjem. Boja tačke: siva = pokretanje, žuta = preuzimanje ili čeka podešavanje, zelena = spremno, plava = radi, crvena = greška. Model se učitava kad zatreba i posle 15 minuta mirovanja oslobađa grafičku (menja se u podešavanjima).

Podaci su u `%LOCALAPPDATA%\PremijerskiTranskrajber`, a titlovi u `Dokumenti\Premijerski Transkrajber`. Deinstalacija: **Settings > Apps > Premijerski Transkrajber**. Uklanja program, panel i modele; titlovi ostaju.

## Tačnost

Procenat pogrešnih reči (WER, manje je bolje) na 62 minuta srpskog govora koji nijedan srpski model nije video u treningu:

| | Podkasti i YouTube | Skupština Srbije | Ukupno |
|---|---|---|---|
| **Napredni režim** (sva tri glasaju) | **11.3** | **7.9** | **9.2** |
| Srpski (`large-v3-sr2`) | 13.6 | 8.1 | 10.2 |
| Opšti (`large-v3`) | 11.2 | 11.4 | 11.3 |
| Srpski 2 (`large-v3-sr`, glavni u 1.2.0) | 16.7 | 9.5 | 12.4 |

Snimci: [balkan-broadcast-speech](https://huggingface.co/datasets/stevyhacker/balkan-broadcast-speech) (110 isečaka) i [ParlaSpeech-RS](https://huggingface.co/datasets/classla/ParlaSpeech-RS) (158 isečaka). Reference za podkaste su napravljene slaganjem drugih modela, a kod četvrtine je jedan od njih bio baš `large-v3`, pa mu je tu rezultat ulepšan. Na čitanom govoru iz [FLEURS](https://huggingface.co/datasets/google/fleurs) `large-v3` ima 3.8% na engleskom i 9.9% na hrvatskom.

*Ispravka: uz verziju 1.2.0 je pisalo da srpski model ima 13.2% na intervjuima „Južnih vesti“. Taj model je dotreniran i na tom skupu, pa broj nije bio pošten.*

### Napredni režim (RTX 5090 i druge kartice sa 20+ GB)

Program sam prepozna karticu i predloži i model *Srpski 2*. Kad su preuzeta sva tri velika modela, stoje zajedno u memoriji i glasaju za svaku reč ([ROVER](https://www.nist.gov/node/643126)), a paketi su veći. Sa manje memorije radi isto, ali se modeli smenjuju, pa traje oko 3x duže; uključuje se preuzimanjem modela *Srpski 2*, a isključuje podešavanjem **Kvalitet: Brži**.

Kako radi: Silero VAD nalazi govor i seče ga na pauzama, jezik se određuje za svaki isečak i glasanjem za ceo snimak, isečci se dekoduju nezavisno, a sumnjivi (rupe, ponavljanje, nisko poverenje) još jednom pažljivije.

## Ograničenja

- Premiere UXP API (proverena dokumentacija do 27.0) nema funkciju za pravljenje caption trake, pa ostaje jedno ručno prevlačenje SRT-a.
- Ugnežđene sekvence nemaju svoj fajl. Otvori ih i transkribuj u njima.
- Nijedan model nije bez greške. Imena upiši u *Imena i termini* i pročitaj titlove pre objave.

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

Razvoj bez build-a: `start.bat`, ili `start_server.bat` za server sa konzolom. Test titlova: `backend\.venv\Scripts\python.exe tests\test_captions.py`.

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
- HTTP server sluša samo na `127.0.0.1`, i odbija zahteve sa veb sajtova.
- Program se na internet povezuje samo kad u prozoru klikneš na preuzimanje:
  - Whisper modela sa [Hugging Face](https://huggingface.co), bez telemetrije;
  - NVIDIA CUDA paketa sa [PyPI](https://pypi.org).

  Pri tome se šalje samo zahtev za fajl.

## Licenca

[MIT](LICENSE). Delovi drugih projekata zadržavaju svoje licence: faster-whisper i ctranslate2 (MIT), srpski modeli [Sagicc/faster-whisper-large-sr-v2](https://huggingface.co/Sagicc/faster-whisper-large-sr-v2) i [Sagicc/faster-whisper-large-v3-sr](https://huggingface.co/Sagicc/faster-whisper-large-v3-sr) (MIT, dotreniran Whisper large-v3), ffmpeg (LGPL/GPL), Python (PSF). NVIDIA CUDA biblioteke nisu deo ovog projekta; skidaju se sa PyPI-ja pod NVIDIA licencom.
