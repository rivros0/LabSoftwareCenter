# Verifiche del 9 dicembre 2026

## Test automatici

`python -m pytest -q`: **57 passed** su Linux con Python 3.12.14.
Core privo di dipendenze esterne di runtime; test Pytest con mock PsExec,
PowerShell e SMB. `python -m compileall -q lsc main.py`: superato.
La matrice CI ripete i test su Python 3.10 e 3.12, Windows e Linux.

## Interfaccia DEMO

Verifica visiva sul desktop Linux con Python 3.13.5 e Tk 8.6:

- apertura delle otto sezioni, dashboard e checkbox delle postazioni;
- inventario aggregato e matrice: versione vecchia/uguale/nuova, assenza e sconosciuto;
- diagnostica DEMO: sequenza di 11 passi con esiti e output separati;
- selezione DEMO-04 e Editor DEMO, piano di installazione del software assente;
- simulazione senza esecuzione, conferma esplicita, completamento DEMO;
- risultato `completata`, versione rilevata 2.0, riavvio richiesto e storico persistente.

Screenshot effettivi in `assets/dashboard-demo.png`, `assets/diagnostics-demo.png`
e `assets/deployment-demo.png`. Questi mostrano dati simulati, non una rete reale.
Il runtime Python 3.12 preinstallato nel Cloud usa un Tk 9 con resa grafica ridotta;
la verifica visiva è stata effettuata con il Tk 8.6 del Python di sistema.

## Windows e remoto

Build GitHub Actions da verificare dopo il push. Nessuna prova di integrazione
su postazioni Windows/AD reali è stata eseguita. La compilazione non sostituisce
il collaudo descritto in `testing.md`. Nessuna release è stata pubblicata.
