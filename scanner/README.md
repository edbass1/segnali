# Segnali live (cartella da copiare in edbass1/segnali)

- `live/index.html` – pagina storico (https://edbass1.github.io/segnali/live/)
- `live/data/signals.json` – storico segnali (scritto dallo scanner)
- `live/data/state.json` – ultima scansione, regole, partite già notificate
- `live/data/today.json` – "📅 Partite del giorno": partite di campionato di oggi che soddisfano già i requisiti prematch di almeno un segnale (generato ogni notte a mezzanotte italiana)
- `scanner/scan.py` – scanner live 365Scores (solo stdlib). Config in cima al file.
- `.github/workflows/scan.yml` – cron ogni 5 minuti + avvio manuale
- `.github/workflows/daily.yml` – partite del giorno: cron 22:00 e 23:00 UTC, lavora solo quando a Roma è mezzanotte (gestisce ora legale/solare) + avvio manuale (opzionale una data YYYYMMDD). Calcolo senza bloccare lo scanner, commit nello stesso concurrency group dello scanner. Niente Telegram, niente The Odds API.

Regola 🚫 Mai 0-0 (solo campionato in corso, minimo 9 partite per squadra): una squadra con over 0.5 gol totali (nessuno 0-0) nel 100% delle partite e l'altra in almeno il 90%; inoltre una squadra deve aver segnato almeno 1 gol nel 100% delle partite e l'altra deve aver subito almeno 1 gol nel 100% delle partite (vale in entrambi i versi: casa segna sempre e ospite subisce sempre, oppure ospite segna sempre e casa subisce sempre). I segnali già salvati in `signals.json` restano invariati.

Segreti del repo: `TELEGRAM_BOT_TOKEN` (obbligatorio), `TELEGRAM_CHAT_ID` (facoltativo, default 621551511). `ODDS_API_KEY` (facoltativo: quota live Over 0.5 al momento del segnale, 1 credito The Odds API per partita segnalata; senza chiave la riga mostra "non disponibile").
In Settings > Actions > General > Workflow permissions: "Read and write permissions".

Test locali:
    python3 scanner/scan.py --dry-run            # scansione senza Telegram né salvataggi
    python3 scanner/scan.py --daily              # genera live/data/today.json per oggi (ora italiana)
    python3 scanner/scan.py --daily --date 20261028 --out /tmp/domani.json   # altra data / altro file
    python3 scanner/scan.py --test 5781783       # valuta forzatamente una partita
    python3 scanner/scan.py --test 5781783 --send  # + invia 1 messaggio 🧪 TEST

## Migrazione a 365Scores

365Scores è la fonte per ricerca delle squadre, calendario, risultati, partite live e dettagli delle nuove partite. Il workflow "Archivio completo" aggiorna ogni 30 minuti:
- `data/s365/<lid>.json`: risultati e dettagli delle partite nuove, inclusi i minuti dei gol quando verificati.
- `data/s365/map.json`: abbinamenti tra identificativi 365Scores e identificativi storici usati dall'archivio.
- `js/app.js` cerca le squadre nell'indice 365Scores e non interroga più API FotMob.

Per non perdere i dati già raccolti, `data/fotmob/` e `frozen_cache.json.gz` restano conservati come archivio storico statico: non vengono interrogati online né aggiornati da FotMob. Gli ID storici restano temporaneamente come chiavi di compatibilità per unire le partite vecchie con quelle nuove; non sono la fonte dei dati correnti.

Gli abbinamenti manuali sono in `scanner/aliases_365.json` (`comps`: id competizione 365 -> id storico; `teams`: id squadra 365 -> id storico). `python scanner/s365.py report` mostra la copertura.

Limiti da verificare nei test: la migrazione mantiene solo i campionati già rappresentati nell'archivio e associati in `map.json`; gli xG forniti da 365Scores non sono disponibili in tutti i campionati. Per le partite nuove, i minuti dei gol vengono usati solo quando il dettaglio 365Scores è coerente con il punteggio finale.
