# Test automatici e collaudo Windows su KVM/QEMU

## Test automatici

`python -m pytest -q` verifica versioni, JSON, riconoscimento, pianificazione,
configurazione, SQLite, CSV, filtraggio segreti, codici installer, timeout,
annullamento delle attività in coda e DEMO. PsExec/PowerShell e SMB sono simulati
con mock; non viene effettuata alcuna operazione su computer del laboratorio.
I test di core non richiedono display. La verifica GUI è separata.

## Ambiente Windows reale, da preparare prima del collaudo

Su host Linux con virtualizzazione hardware e KVM/QEMU/libvirt predisporre:

- una VM Windows amministrativa con Python/Tkinter, LSC e PsExec ufficiale;
- una o due VM Windows destinatarie con account amministrativi solo di test;
- rete virtuale isolata, senza bridge verso la rete scolastica; usare indirizzi
  assegnati alla rete di collaudo e non copiare credenziali dell'istituto;
- snapshot puliti prima di ogni prova. Licenze e immagini Windows da fonti autorizzate.

Eseguire prima in workgroup; aggiungere successivamente un dominio di test
separato. Configurare manualmente e documentare le regole necessarie, senza
abbassare indiscriminatamente le protezioni.

## Sequenza di integrazione (non eseguita nell'ambiente Linux)

1. Verificare singolarmente DNS/ICMP/445/135/SMB/ADMIN$/SCM/PsExec/PowerShell,
   hostname e identità; provare credenziali errate, 1219 e una porta bloccata.
2. Installare manualmente software innocuo di test in versioni diverse; acquisire
   inventario e verificare JSON, x86/x64, assenza e inventario indisponibile.
3. Configurare installer EXE/MSI ufficiali con hash e parametri silenziosi noti.
4. Simulare e confrontare il piano con la situazione attesa.
5. Distribuire a una sola VM, poi due/tre; verificare registri, versione, SHA-256,
   fase di pulizia, codice 3010 e nessun riavvio forzato.
6. Provare rimozione, reinstallazione, uninstall_first fallita, versione superiore
   conservata e versioni non confrontabili/multiple bloccate.
7. Provare annullamento coda mentre una attività è attiva. Provare un timeout
   controllato e verificare sospensione persistente e assenza di retry automatico.
8. Ripristinare gli snapshot; verificare accesso da VM fuori dominio e account AD.
9. Provare la build PyInstaller su Windows senza Python, inclusa la diagnostica
   che avvia processi figli, e verificare che PsExec sia ancora esterno.

Conservare evidenze senza credenziali né inventari reali nella repository.
Il successo dei test unitari non costituisce validazione remota Windows.
