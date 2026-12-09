# Verifiche del 9 dicembre 2026

## Test automatici

`python -m pytest -q`: **57 passed** su Linux con Python 3.12.14.
Core privo di dipendenze esterne di runtime; test Pytest con mock PsExec,
PowerShell e SMB. `python -m compileall -q lsc main.py`: superato.
La matrice CI ha completato con successo **57 test per ciascuna delle quattro
combinazioni** Python 3.10/3.12 × Windows/Linux.
[Test GitHub Actions](https://github.com/rivros0/LabSoftwareCenter/actions/runs/48359071069).

## Interfaccia DEMO

Verifica visiva sul desktop Linux con Python 3.13.5 e Tk 8.6:

- apertura delle otto sezioni, dashboard e checkbox delle postazioni;
- inventario aggregato e matrice: versione vecchia/uguale/nuova, assenza e sconosciuto;
- diagnostica DEMO: sequenza di 11 passi con esiti e output separati;
- selezione DEMO-04 e Editor DEMO, piano di installazione del software assente;
- simulazione senza esecuzione, conferma esplicita, completamento DEMO;
- risultato `completata`, versione rilevata 2.0, riavvio richiesto e storico persistente.

Screenshot effettivi in `assets/dashboard-demo.png`, `assets/diagnostics-demo.png`
e `assets/deployment-demo.png`; matrice in `assets/inventory-matrix-demo.png`. Questi mostrano dati simulati, non una rete reale.
Il runtime Python 3.12 preinstallato nel Cloud usa un Tk 9 con resa grafica ridotta;
la verifica visiva è stata effettuata con il Tk 8.6 del Python di sistema.

## Windows e remoto

[Build Windows riuscita](https://github.com/rivros0/LabSoftwareCenter/actions/runs/48359071009)
per il commit applicativo `5388b4628beb86469e68f7830bee875146c311a9`.
Il job ha eseguito 57 test e compilato con PyInstaller l'eseguibile Windows.
[Artifact ZIP](https://github.com/rivros0/LabSoftwareCenter/actions/runs/48359071009/artifacts/16309314562).

Artifact scaricato tramite il connettore GitHub e verificato localmente:

- archivio esterno e ZIP Windows integri (`ZipFile.testzip`);
- 999 elementi, incluso `LabSoftwareCenter.exe` con intestazione PE `MZ`;
- script inventario incluso e assenza di PsExec incorporato;
- SHA-256 artifact esterno: `650d08c607458cc2a8e3b2bdfd6c9f1b8587ea980a4c234b20db3f9770b42544`;
- SHA-256 ZIP Windows: `18b3b4f08c0939492dc985e9368e4918a380431f8f1276474fef0d9c3f1a3f74`.

La CLI non ha potuto scaricare direttamente dallo storage degli artifact (HTTP 403);
il download tramite connettore GitHub è riuscito e l'hash coincide con quello
pubblicato dall'API GitHub. Gli artifact seguono il periodo di conservazione GitHub.

Nessuna prova di integrazione su postazioni Windows/AD reali è stata eseguita.
L'EXE non è stato avviato su una macchina Windows: compilazione e controllo
strutturale non sostituiscono il collaudo descritto in `testing.md`.
Nessuna release pubblicata; il workflow la crea quando si pubblica un tag `v*`.
I successivi commit contenenti solo documentazione e screenshot non modificano il
codice della build verificata.
