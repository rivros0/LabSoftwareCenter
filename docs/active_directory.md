# Active Directory, account locali e macchina esterna

LSC non richiede l'appartenenza al dominio. Sono necessarie raggiungibilità,
risoluzione dei nomi e politiche che consentano autenticazione, ADMIN$ e gestione
remota dei servizi. Usare preferibilmente hostname o FQDN per favorire Kerberos;
l'accesso per IP può ricadere su NTLM, eventualmente vietato dalle politiche.
LSC non garantisce Kerberos e non modifica i criteri per forzarlo.

Il portatile esterno al dominio può usare un account esplicito, nei formati
DOMINIO\utente o utente@dominio. Il nome breve del dominio e il suffisso UPN
possono differire: verificare con l'amministratore. Per workgroup o VM senza AD
usare NOMECOMPUTER\utente amministratore. Non presumere che credenziali valide
consentano l'accesso remoto: UAC, ACL, firewall e criteri possono negarlo.

La sessione SMB usa le API Windows; credenziali diverse per lo stesso server
possono causare 1219. LSC segnala il conflitto senza eseguire `net use * /delete`.
PsExec esplicito passa la password negli argomenti solo dopo consenso dedicato.
Preferire l'esecuzione dalla sessione dell'account amministrativo appropriato.
L'esecuzione remota è SYSTEM, non la sessione interattiva dell'utente.
Nessun agent permanente LSC viene installato; PsExec utilizza un servizio remoto
transitorio che può essere rilevato o bloccato dai prodotti di sicurezza.
