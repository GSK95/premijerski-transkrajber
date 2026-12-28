"""Tekstovi na srpskom i engleskom (tray, prozor, server). Ključ -> (sr, en)."""
from __future__ import annotations

LANG = "sr"

S = {
    # posao
    "job_queued": ("U redu čekanja…", "Queued…"),
    "job_extract": ("Izvlačim zvuk… {pct}%", "Extracting audio… {pct}%"),
    "job_wait": ("Čekam da se završi prethodni posao…", "Waiting for the previous job…"),
    "job_loading": ("Učitavam model {model}…", "Loading model {model}…"),
    "job_language": ("Prepoznajem jezik…", "Detecting the language…"),
    "job_running": ("Transkribujem… {t} / {total}", "Transcribing… {t} / {total}"),
    "job_verify": ("Proveravam nejasan deo na {t}…", "Re-checking an unclear part at {t}…"),
    "job_vote": ("Napredni režim: sluša model {i} od {n}…", "Advanced mode: model {i} of {n} is listening…"),
    "job_align": ("Poravnavam titlove sa govorom…", "Aligning captions with speech…"),
    "job_done": ("Gotovo: {n} titlova za {s} s", "Done: {n} captions in {s} s"),
    "job_nospeech": ("U izabranom delu nema govora.", "No speech was found in the selected part."),
    "job_cancelled": ("Prekinuto.", "Cancelled."),
    # greške
    "err_no_model": ("Nijedan model nije preuzet. Otvori Transkrajber pored sata i izaberi model.",
                     "No model is downloaded. Open Transkrajber next to the clock and choose a model."),
    "err_model_missing": ("Model {model} nije preuzet. Otvori Transkrajber pored sata i preuzmi ga.",
                          "Model {model} is not downloaded. Open Transkrajber next to the clock and download it."),
    "err_no_audio": ("Nema zvuka za transkripciju.", "There is no audio to transcribe."),
    "err_no_audio_stream": ("Izabrani klip nema zvučnu traku.", "The selected clip has no audio track."),
    "err_no_file": ("Fajl ne postoji: {path}", "File does not exist: {path}"),
    "err_ffmpeg": ("Ne mogu da pročitam zvuk iz {name}: {err}", "Cannot read the audio in {name}: {err}"),
    "err_output": ("Ne mogu da pišem u folder {path}", "Cannot write to the folder {path}"),
    "err_port_ours": ("Na portu {port} već radi drugi Transkrajber server (zatvori ga).",
                      "Another Transkrajber server is already running on port {port} (close it)."),
    "err_port_taken": ("Port {port} zauzima drugi program.", "Port {port} is used by another program."),
    "err_http": ("Lokalni server nije mogao da se pokrene.", "The local server could not start."),
    "err_ffmpeg_dead": ("ffmpeg ne radi.", "ffmpeg does not work."),
    "err_prefix": ("Greška: {e}", "Error: {e}"),
    "warn_cpu_fallback": ("Grafička nije dostupna, radim na procesoru (sporo). {err}",
                          "The GPU is not available, using the processor (slow). {err}"),
    # stanje
    "st_checking": ("Proveravam sistem…", "Checking the system…"),
    "st_setup": ("Izaberi model da završiš podešavanje", "Choose a model to finish the setup"),
    "st_ready": ("Spremno", "Ready"),
    "st_ready_on": ("Spremno · {model} · {device}", "Ready · {model} · {device}"),
    "st_no_sr": ("Radi, ali postoji tačniji srpski model. Preuzmi ga u kartici Modeli",
                 "Working, but a more accurate Serbian model is available under Models"),
    "st_no_sr2": ("Spremno. Za napredni režim preuzmi i Srpski 2 u kartici Modeli",
                  "Ready. For advanced mode, also download Serbian 2 under Models"),
    "st_idle": ("Spremno · model se učitava kad zatreba", "Ready · the model loads when needed"),
    "st_busy": ("Radim: {msg}", "Working: {msg}"),
    "st_dl_model": ("Preuzimam {model}… {pct}%", "Downloading {model}… {pct}%"),
    "st_dl_cuda": ("Preuzimam NVIDIA CUDA… {pct}%", "Downloading NVIDIA CUDA… {pct}%"),
    "gpu_none": ("NVIDIA grafička nije nađena - radi procesor (sporo)", "No NVIDIA GPU found - the processor is used (slow)"),
    "gpu_cuda_missing": ("{name} · CUDA biblioteke nisu preuzete", "{name} · CUDA libraries are not downloaded"),
    "gpu_pro": ("{name}\nNapredni režim: tri modela glasaju",
                "{name}\nAdvanced mode: three models vote"),
    "gpu_cpu_forced": ("Procesor (tako je izabrano)", "Processor (chosen in settings)"),
    "pl_checking": ("proveravam…", "checking…"),
    "pl_none": ("Adobe Creative Cloud nije nađen", "Adobe Creative Cloud was not found"),
    "pl_ok": ("instaliran, verzija {v}", "installed, version {v}"),
    "pl_ok_restart": ("instaliran, verzija {v} - restartuj Premiere", "installed, version {v} - restart Premiere"),
    "pl_no_ccx": ("fajl plugina nije nađen", "the plugin file was not found"),
    "pl_installing": ("instaliram…", "installing…"),
    "pl_failed": ("instalacija nije uspela - vidi log", "the installation failed - see the log"),
    "pl_notify": ("Panel je instaliran. Restartuj Premiere, pa otvori Window > UXP Plugins > Transkrajber.",
                  "The panel is installed. Restart Premiere, then open Window > UXP Plugins > Transkrajber."),
    # meni
    "m_open": ("Podešavanja…", "Settings…"),
    "m_folder": ("Otvori titlove", "Open captions folder"),
    "m_autostart": ("Pokreni sa Windowsom", "Start with Windows"),
    "m_quit": ("Izlaz", "Quit"),
    # prozor
    "w_title": ("Transkrajber", "Transkrajber"),
    "tab_engine": ("Modeli", "Models"),
    "tab_options": ("Podešavanja", "Settings"),
    "tab_status": ("Stanje", "Status"),
    "hello": ("Dobro došli", "Welcome"),
    "hello_sub": ("Izaberi šta želiš da preuzmeš. Skida se samo jednom, posle sve radi bez interneta.",
                  "Choose what to download. It downloads only once; after that everything works offline."),
    "models_sub": ("„Automatski“ koristi najbolji preuzeti model za jezik koji čuje.",
                   "“Automatic” uses the best downloaded model for the language it hears."),
    "md_large-v3-sr2": ("Srpski", "Serbian"),
    "ms_large-v3-sr2": ("Najtačniji za srpski", "Most accurate for Serbian"),
    "md_large-v3-sr": ("Srpski 2 (dodatni)", "Serbian 2 (extra)"),
    "ms_large-v3-sr": ("Napredni režim: sva tri velika modela glasaju za svaku reč. Oko 3x sporije",
                        "Advanced mode: all three large models vote on every word. About 3x slower"),
    "md_large-v3": ("Engleski i ostali jezici", "English and other languages"),
    "ms_large-v3": ("I za hrvatski. Potreban za prepoznavanje jezika", "Also for Croatian. Needed to detect the language"),
    "md_large-v3-turbo": ("Brzi", "Fast"),
    "ms_large-v3-turbo": ("Oko 2x brži. Dobar za engleski, za srpski osetno slabiji", "About 2x faster. Good for English, clearly weaker for Serbian"),
    "md_small": ("Mali", "Small"),
    "ms_small": ("Za računare bez NVIDIA grafičke, osetno manje tačan", "For computers without an NVIDIA GPU, much less accurate"),
    "b_download": ("Preuzmi", "Download"),
    "b_setup": ("Preuzmi i pokreni", "Download and start"),
    "b_cancel": ("Prekini", "Cancel"),
    "b_delete": ("Obriši", "Delete"),
    "b_change": ("Promeni…", "Change…"),
    "b_open": ("Otvori", "Open"),
    "b_check": ("Proveri ponovo", "Check again"),
    "b_reinstall": ("Instaliraj ponovo", "Reinstall"),
    "b_add": ("Dodaj", "Add"),
    "downloaded": ("Preuzet", "Downloaded"),
    "ask_delete": ("Obrisati model „{model}“ ({gb} GB) sa diska?\nMožeš ga preuzeti ponovo.",
                   "Delete the model “{model}” ({gb} GB) from disk?\nYou can download it again."),
    "cuda_row": ("NVIDIA CUDA biblioteke", "NVIDIA CUDA libraries"),
    "cuda_sub": ("Potrebne da bi radila grafička kartica", "Needed to use the graphics card"),
    "total": ("Ukupno za preuzimanje: {gb} GB", "Total download: {gb} GB"),
    "nothing_sel": ("Izaberi bar jedan model.", "Choose at least one model."),
    "dl_line": ("{what}  {done} / {total} GB  ·  {speed} MB/s  ·  još {eta}", "{what}  {done} / {total} GB  ·  {speed} MB/s  ·  {eta} left"),
    "dl_ok": ("Sve je spremno. Otvori panel u Premiere-u: Window > UXP Plugins > Transkrajber.",
              "Everything is ready. Open the panel in Premiere: Window > UXP Plugins > Transkrajber."),
    "dl_cancelled": ("Preuzimanje je prekinuto. Sledeći put nastavlja odakle je stalo.",
                     "The download was cancelled. It continues from the same place next time."),
    "dl_failed": ("Preuzimanje nije uspelo: {e}", "The download failed: {e}"),
    "custom": ("Drugi model (Hugging Face „autor/ime“ ili folder)", "Another model (Hugging Face “author/name” or a folder)"),
    "custom_bad": ("Upiši „autor/ime“ sa huggingface.co ili punu putanju foldera u kom je model.bin.",
                   "Enter “author/name” from huggingface.co or the full path of a folder with model.bin."),
    "o_model": ("Model", "Model"),
    "o_auto": ("Automatski", "Automatic"),
    "o_device": ("Izvršavanje", "Run on"),
    "o_dev_auto": ("Grafička kartica (automatski)", "Graphics card (automatic)"),
    "o_dev_cpu": ("Samo procesor", "Processor only"),
    "o_quality": ("Kvalitet", "Quality"),
    "o_q_max": ("Najbolji (proverava nejasne delove)", "Best (re-checks unclear parts)"),
    "o_q_fast": ("Brži", "Faster"),
    "o_unload": ("Oslobodi grafičku posle", "Free the graphics card after"),
    "o_never": ("Nikad", "Never"),
    "o_min": ("{n} min mirovanja", "{n} min idle"),
    "o_folder": ("Folder za titlove", "Captions folder"),
    "o_autostart": ("Pokreni sa Windowsom", "Start with Windows"),
    "o_words": ("Imena i termini", "Names and terms"),
    "o_words_sub": ("Pomaže da se napišu kako treba, npr. gosti i brendovi. Razdvoji zarezom.",
                    "Helps to spell them correctly, e.g. guests and brands. Separate with commas."),
    "o_saved": ("Sačuvano", "Saved"),
    "s_engine": ("Motor", "Engine"),
    "s_gpu": ("Grafička", "Graphics card"),
    "s_plugin": ("Premiere panel", "Premiere panel"),
    "s_version": ("Verzija", "Version"),
    "s_log": ("Dnevnik rada", "Log files"),
    # poruke
    "un_ask": ("Da li želiš da ukloniš {app}?\n\nUklanjaju se program, Premiere panel, preuzeti modeli i CUDA biblioteke.\n"
               "Titlovi u Dokumentima ostaju.",
               "Remove {app}?\n\nThe program, the Premiere panel, the downloaded models and the CUDA libraries are removed.\n"
               "Captions in Documents are kept."),
    "un_done": ("{app} je uklonjen.", "{app} was removed."),
    "cannot_start": ("Transkrajber ne može da se pokrene:\n\n{e}", "Transkrajber cannot start:\n\n{e}"),
    "quit_busy": ("Transkripcija ili preuzimanje je u toku. Ipak ugasiti?", "A transcription or a download is running. Quit anyway?"),
}


def system_lang() -> str:
    """Srpski ako su jezik ili regija Windowsa iz naših krajeva, inače engleski."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        ours = {271, 270, 25, 108}                      # Srbija, Crna Gora, BiH, Hrvatska (GeoID)
        return "sr" if k.GetUserDefaultUILanguage() & 0x3FF == 0x1A or k.GetUserGeoID(16) in ours else "en"
    except Exception:  # noqa: BLE001
        return "en"


def set_lang(lang: str) -> None:
    global LANG
    LANG = "en" if lang == "en" else "sr"


def T(key: str, **kw) -> str:
    t = S[key][1 if LANG == "en" else 0]
    return t.format(**kw) if kw else t
