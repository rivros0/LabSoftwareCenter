# LabSoftwareCenter (LSC)

Applicazione desktop Python per amministrare i software di postazioni Windows
senza agent permanenti, tramite PsExec, PowerShell e condivisioni SMB.
Interfaccia in italiano con Tkinter/ttk. Versione di sviluppo **0.3.0**.

**Stato:** DEMO verificata su Linux; 57 test superati su Windows e Linux con
Python 3.10/3.12. [Prima build Windows riuscita](https://github.com/rivros0/LabSoftwareCenter/actions/runs/48359071009)
con [artifact scaricabile](https://github.com/rivros0/LabSoftwareCenter/actions/runs/48359071009/artifacts/16309314562).
Le operazioni remote richiedono ancora collaudo con macchine Windows autorizzate.
Questa versione non è ancora una release stabile per il laboratorio.

## Avvio rapido

Python 3.10+ con Tkinter, nessuna dipendenza Python di runtime esterna:

```powershell
python main.py --demo
```

Su Windows, `python main.py` propone esplicitamente REALE oppure DEMO.
Per usare l'ambiente reale servono privilegi amministrativi locali, PsExec
ufficiale scaricato separatamente e accesso amministrativo alle macchine target.
Il programma non esegue scansioni automatiche di sottoreti e non modifica
firewall, UAC, registro o criteri di dominio.

## Funzionalità disponibili

- Dashboard: stato postazioni, inventario, aggiornamenti, operazioni e riavvii.
- Postazioni: CRUD, gruppi, inserimento multiplo, CIDR autorizzato (massimo 256
  indirizzi), CSV, ricerca, ordinamento, checkbox e selezione multipla.
- Inventario da registro HKLM nativo e WOW6432Node, JSON strutturato, viste per
  software, postazione e matrice con colori e stati distinti per assenza,
  errore e inventario sconosciuto/scaduto. CSV e dettagli per software.
- Catalogo SQLite: EXE/MSI, parametri silenziosi, ProductCode, criteri glob
  nome/produttore, alias versioni, strategie, codici validi e timeout.
- Pianificazione installazione/aggiornamento/disinstallazione/reinstallazione;
  riepilogo per macchina, simulazione separata e conferma prima dell'esecuzione.
  Per una versione specifica, configurare la versione desiderata e il relativo
  installer nel catalogo prima di pianificare. Non sono consentiti downgrade.
- ThreadPoolExecutor (3 attività predefinite), serializzazione dei pacchetti
  per postazione, annullamento delle attività in coda, ripetizione degli ultimi errori
  persistenti, avanzamento per fase e verifica inventario successiva.
- Trasferimento SMB in directory dedicate, controllo SHA-256 e pulizia quando
  l'esito è noto. I timeout sospendono ulteriori distribuzioni sulla postazione.
- Diagnostica in 11 passi con timeout separati, output filtrato e suggerimenti.
- Esecuzione di batch e PowerShell con visualizzazione del codice e autorizzazione.
- Registro persistente con ricerca/esportazione, configurazione JSON, temi chiaro/scuro.
- DEMO isolata: versioni vecchie/uguali/nuove, assenza, offline, autenticazione,
  errore installer, timeout e riavvio richiesto.
- WinGet opzionale e sperimentale, eseguito come SYSTEM: richiede disponibilità
  in tale contesto e può accedere a Internet. Per la rete scolastica preferire
  installer condivisi; non abilitarlo senza un collaudo dedicato.

## Interfaccia

La modalità DEMO è segnalata nella barra laterale. Schermata reale dell'applicazione
in modalità DEMO (Linux/Tk 8.6):

![Dashboard DEMO](assets/dashboard-demo.png)

## Configurazione e sicurezza

[Installazione](docs/installation.md) · [Active Directory](docs/active_directory.md)
· [Diagnostica](docs/troubleshooting.md) · [Collaudo KVM/QEMU](docs/testing.md)
· [Stato e limitazioni](docs/status.md)

I dati sono in `%LOCALAPPDATA%/LabSoftwareCenter/{real,demo}` su Windows,
oppure `~/.local/share/LabSoftwareCenter/demo` su Linux; `--data-dir` permette
una directory alternativa. Database e configurazioni DEMO/REALE sono separati.
La password è richiesta per la sola sessione, non è salvata nel JSON o SQLite.

**Limite PsExec:** con credenziali esplicite PsExec necessita di `-u` e `-p`;
la password può essere vista nella riga di comando da amministratori/processi
privilegiati. LSC richiede un consenso di sessione dedicato. Preferire le
credenziali della sessione Windows corrente (avviando LSC con l'account adatto).
SMB usa WNetAddConnection2W, senza password in argomenti di processo.
Le sessioni SMB preesistenti non vengono disconnesse; l'errore Windows 1219
richiede risoluzione manuale. Chiudere LSC non equivale a chiudere le sessioni SMB
mantenute da Windows. Non usare credenziali scolastiche nel collaudo.

Il catalogo e gli script sono codice amministrativo fidato: verificare gli
installer e i comandi silenziosi. QuietUninstallString viene usata solo nel
piano di rimozione confermato; UninstallString non viene eseguita automaticamente.
I comandi sono passati come array o letterali PowerShell, senza concatenare
input dentro una shell. PsExec usa SYSTEM sul destinatario: questo spiega
l'identità remota e limita le applicazioni per utente/WinGet.

## Test e compilazione

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
./scripts/build.ps1
```

La build Windows usa PyInstaller `--onedir`; distribuire tutta la cartella o lo
ZIP, non il solo EXE. PsExec non viene incorporato. Non è possibile generare
un eseguibile Windows con il solo PyInstaller Linux.

GitHub Actions include test su Windows/Linux con Python 3.10/3.12, build Windows,
artifact ZIP e release su tag `v*`. I risultati della prima build e i controlli dell'archivio sono documentati in
[validation.md](docs/validation.md). Nessuna release pubblicata; l'artifact ha
la durata di conservazione configurata da GitHub.

## Roadmap e limiti

0.1: fondamenta, autenticazione, diagnostica e DEMO.
0.2: inventario e viste.
0.3: catalogo e distribuzione (questa versione di sviluppo).
1.0: consolidamento, collaudo Windows/AD reale, validazione WinGet e release stabile.

Futuro: pacchetti multifile, Wake-on-LAN, riavvio/spegnimento, pianificazione,
Windows Update, dashboard web, Linux, FOG e Veyon.

Non usare `Win32_Product`. L'inventario iniziale copre i programmi installati
per macchina: applicazioni portatili o nei profili utente possono non comparire.
Inventari vecchi/in errore non equivalgono a software assente. Installazioni
parallele vengono evidenziate e richiedono intervento manuale, anche quando
intenzionali: non vengono rimosse indiscriminatamente.

## Launcher Windows

Il launcher controlla GitHub Releases all'avvio, ma installa solo su conferma.
Scaricare LabSoftwareCenter-Launcher.exe dagli artifact o dalle release.
La repository privata richiede un token fine-grained limitato a questa repository,
con Contents: Read-only. Inserirlo nella finestra mascherata oppure usare
LSC_GITHUB_TOKEN nella sessione. Non viene salvato dal launcher. Annullare per
avviare offline una versione già installata. Non utilizzare token amministrativi.
I pacchetti sono verificati con SHA256SUMS.txt e installati in directory versionate
sotto LOCALAPPDATA/LabSoftwareCenter/Launcher, separate dai dati real e demo.
Il rollback cambia solo la versione del programma, non il database: verificare
la compatibilità dei dati prima di tornare a una versione precedente.
Le release vengono pubblicate tramite tag vMAJOR.MINOR.PATCH; gli artifact
non sono release e non sono rilevati dal launcher.
