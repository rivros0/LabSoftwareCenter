# Installazione e prima configurazione

1. Installare Python 3.10+ per Windows includendo Tcl/Tk, oppure usare una build
   Windows verificata quando disponibile. Eseguire prima `python main.py --demo`.
2. Scaricare PsExec dal [sito ufficiale Microsoft](https://learn.microsoft.com/sysinternals/downloads/psexec).
   Leggere e accettare personalmente la licenza prima dell'uso. Non è redistribuito.
3. Avviare LSC da un terminale elevato con un account autorizzato. In Impostazioni
   scegliere **Individua PsExec**, selezionare PsExec.exe/PsExec64.exe e configurare
   parallelismo, timeout, tema e autenticazione.
4. Account `current`: sessione Windows corrente, nessuna password richiesta.
   `local`: indicare nome computer e utente, oppure COMPUTER\utente.
   `domain`: dominio e utente, oppure DOMINIO\utente / utente@dominio.
   Usare **Credenziali di sessione** per immettere la password mascherata.
5. Aggiungere solo target autorizzati. Preferire FQDN/hostname. Importazione CSV:
   colonne `name,address,hostname,group`, esempio in `examples/`.
6. Diagnosticare una sola VM e verificare tutti i passaggi. Acquisire l'inventario.
7. Configurare il software nel catalogo: installer, versione e parametri silenziosi
   documentati dal produttore. MSI usa /qn /norestart REBOOT=ReallySuppress.
8. Pianificare e simulare; verificare il riepilogo, poi confermare su una VM con snapshot.

Configurazioni personali e database sono fuori dalla repository. Gli esempi non
contengono account, domini o indirizzi dell'istituto. Il percorso installer del
singolo pacchetto prevale sulla directory predefinita. PsExec non è scaricato
automaticamente; il pulsante apre la documentazione Microsoft nel browser.
