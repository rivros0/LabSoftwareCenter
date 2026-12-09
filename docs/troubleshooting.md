# Diagnostica

La sezione esegue verifiche indipendenti di DNS, ICMP, TCP 445/135,
autenticazione SMB, ADMIN$, SCM, PsExec, PowerShell, hostname e identità.
Ogni passo ha il proprio timeout in Impostazioni. I fallimenti non interrompono
la sequenza. Ping negativo non determina da solo l'accesso amministrativo.
Doppio clic sulla riga mostra l'output completo filtrato.

- DNS: controllare DNS della rete e FQDN; non cambiare automaticamente i resolver.
- TCP 445: verificare routing/ACL e regole SMB con il responsabile della rete.
- TCP 135/SCM: verificare RPC e gestione servizi; 135 aperta da sola non prova SCM.
- 1326: credenziali o formato account non validi, account bloccato o policy.
- Accesso negato: privilegi, UAC remoto, restrizioni amministrative o EDR.
- ADMIN$ mancante: controllare condivisione amministrativa e permessi.
- 1219: connessione SMB esistente con altro account; risolvere manualmente.
- PsExec: percorso ufficiale, elevazione, licenza già letta, EDR e policy servizi.
- PowerShell: policy/endpoint e output JSON; non usare Win32_Product.
- WinGet: spesso assente nel PATH di SYSTEM; usare installer EXE/MSI.

Dopo un timeout di distribuzione il client locale può terminare mentre l'installer
remoto continua. LSC registra **indeterminata**, conserva i file di staging per
non disturbare l'installer e sospende altre distribuzioni sulla macchina.
Controllare manualmente i processi remoti; solo dopo, in Postazioni usare
**Rimuovi sospensione**, poi acquisire nuovamente l'inventario. Nessuna ripetizione
cieca di questi esiti. Dopo un'interruzione di LSC, attività rimaste "in corso"
vengono riconciliate come indeterminate all'avvio.

I codici 3010/1641 indicano riavvio; LSC non riavvia le macchine. Il rilevamento
riavvii considera i codici LSC e le chiavi CBS, Windows Update e PendingFileRenameOperations
lette durante l’inventario; non copre tutti i possibili installer Windows. File residui: directory Windows/Temp/LSC-<id> sul target;
rimuovere solo quando nessun installer è più attivo.
