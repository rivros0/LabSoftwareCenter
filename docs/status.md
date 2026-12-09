# Stato verificato e limitazioni

Questa implementazione è una versione di sviluppo candidata al perimetro 0.3.0,
non una versione 1.0 validata su un laboratorio.

## Verifiche

- Account GitHub autenticato: rivros0.
- Ricerca repository accessibili: nessun progetto LSC individuato.
- Creazione privata via GitHub CLI inizialmente negata (`createRepository`);
  repository privata creata dall'utente, accesso ADMIN verificato.
- Repository effettiva: https://github.com/rivros0/LabSoftwareCenter, branch main.
- Test e verifica GUI: vedere `validation.md` per risultati effettivi.
- Build Windows: workflow predisposto; risultato aggiornato in `validation.md`.
  Nessuna validazione di esecuzione remota deriva dal solo successo della build.
- Nessuna macchina scolastica o Windows remota è stata contattata.

## Limiti da consolidare

- WinGet sperimentale nel contesto SYSTEM; non è requisito per EXE/MSI.
- Installazioni parallele intenzionali vengono mostrate, ma la distribuzione
  automatica resta bloccata: selezione/versione manuale da sviluppare.
- La ripetizione ripianifica gli ultimi errori noti, anche dopo un riavvio;
  gli esiti indeterminati restano esclusi e richiedono verifica manuale.
- L'annullamento salta le operazioni non iniziate, anche nella coda di una
  macchina già attiva; non interrompe l'installer in corso.
- Nessun rollback transazionale degli installer. Dopo disinstallazione riuscita
  e installazione fallita il software resta assente e l'errore è registrato.
- Non sono gestiti pacchetti multifile, programmi per utente o portatili.
- Stato amministrativo non equivale al solo ping; gli esiti diagnostici rimangono
  indipendenti e il riepilogo riassume i passi di amministrazione richiesti.
- OS e riavvio pendente sono acquisiti dal registro insieme all'inventario;
  copertura dei diversi indicatori Windows da validare nel collaudo.
- Nessuna conservazione password con Credential Manager in questa versione;
  credenziali esplicite PsExec visibili agli amministratori nella command line.
- I percorsi log e installer predefiniti sono configurabili; gli installer sono
  selezionati per pacchetto e non viene eseguito un download generalizzato.
- Impostazioni e catalogo usano un editor a campi; assistenti dedicati e ulteriori
  miglioramenti di accessibilità/usabilità restano da realizzare.
