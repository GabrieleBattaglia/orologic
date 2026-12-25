# Orologic, modulo rete: chiamate HTTP con timeout e messaggi parlanti.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import http.client
import json
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from GBUtils import contesto_ssl

from .config import _

# Attesa massima per una richiesta normale. Oltre questa soglia si rinuncia e
# si avvisa l'utente, invece di lasciare il programma muto a tempo indefinito.
TIMEOUT = 15.0
# Gli stream restano aperti a lungo: il timeout qui vale per la singola
# lettura, non per la durata complessiva, e serve ad accorgersi che la
# connessione e' caduta in silenzio. Non tutti mandano righe di presenza: lo
# stream degli spettatori scrive solo a ogni mossa, e chi lo legge deve
# ricollegarsi dopo il silenzio (issue 83).
TIMEOUT_STREAM = 30.0

INTESTAZIONE_AGENTE = "Orologic"


# I caratteri che restano com'erano nell'indirizzo: la sua struttura, e i
# % delle parti gia' codificate.
STRUTTURA_DELL_INDIRIZZO = ":/?&=%#@+,;~!$'()*[]"


def prepara(url, token=None, metodo="GET", accetta=None):
    """Costruisce la richiesta con le intestazioni d'uso. Spazi e lettere
    accentate dei nomi scritti dall'utente si codificano: prima entravano
    nell'indirizzo cosi' com'erano, e la richiesta cadeva (R34)."""
    richiesta = urllib.request.Request(urllib.parse.quote(url, safe=STRUTTURA_DELL_INDIRIZZO), method=metodo)
    richiesta.add_header("User-Agent", INTESTAZIONE_AGENTE)
    if token:
        richiesta.add_header("Authorization", f"Bearer {token}")
    if accetta:
        richiesta.add_header("Accept", accetta)
    return richiesta


def _dettaglio_lichess(errore):
    """La spiegazione che Lichess mette nel corpo della risposta, come coppia
    di testo e campi. I campi ci sono quando il rifiuto e' quello di un
    modulo, {"password": ["..."]}: chi chiama ci riconosce il campo
    sbagliato, senza leggere un testo che Lichess traduce (issue 57)."""
    try:
        corpo = errore.read().decode("utf-8", errors="replace")
    except (OSError, AttributeError):
        return "", {}
    if not corpo:
        return "", {}
    try:
        dati = json.loads(corpo)
    except ValueError:
        return "", {}
    testo = dati.get("error") if isinstance(dati, dict) else None
    if testo is None and isinstance(dati, dict) and dati and all(isinstance(v, list) for v in dati.values()):
        # Certi indirizzi del sito danno i campi rifiutati senza la chiave
        # error, come il messaggio ai membri di una squadra.
        testo = dati
    if isinstance(testo, dict):
        campi = {str(k): ", ".join(str(m) for m in v) if isinstance(v, (list, tuple)) else str(v) for k, v in testo.items()}
        return ", ".join(f"{k}: {v}" for k, v in campi.items()), campi
    return str(testo) if testo else "", {}


# Dopo un 429 Lichess chiede di rallentare: fino a questo istante non si
# manda nulla. La specifica dice che di norma basta aspettare un minuto.
_riprendere_dopo = 0.0
ATTESA_PREDEFINITA = 60.0


def attesa_residua():
    """Secondi che mancano prima di poter tornare a interrogare Lichess."""
    return max(0.0, _riprendere_dopo - time.time())


def _segna_limite_raggiunto(errore):
    """Registra quanto aspettare, seguendo l'indicazione del server."""
    global _riprendere_dopo
    secondi = ATTESA_PREDEFINITA
    intestazioni = getattr(errore, "headers", None)
    if intestazioni:
        indicazione = intestazioni.get("Retry-After")
        try:
            if indicazione:
                secondi = max(1.0, float(indicazione))
        except (TypeError, ValueError):
            pass
    _riprendere_dopo = time.time() + secondi


def azzera_limite():
    """Toglie il freno: serve alle prove e dopo un cambio di credenziali."""
    global _riprendere_dopo
    _riprendere_dopo = 0.0


def e_di_lichess(indirizzo, solo_https=True):
    """Vero per un indirizzo di lichess.org o di un suo sottodominio, e con
    solo_https soltanto in https: e' la regola per mandare il token. Prima
    in pgn_search bastava la scritta lichess.org in un punto qualunque, e il
    token arrivava anche a https://lichess.org.altro.example (R39). Un
    indirizzo malformato non e' di Lichess: prima sollevava, fuori dal try
    di apri (R163)."""
    try:
        parti = urllib.parse.urlsplit((indirizzo or "").strip())
        host = (parti.hostname or "").lower()
    except ValueError:
        return False
    if solo_https and parti.scheme.lower() != "https":
        return False
    return host == "lichess.org" or host.endswith(".lichess.org")


class _RinviiSenzaToken(urllib.request.HTTPRedirectHandler):
    """I rinvii seguiti da urllib si portavano l'intestazione Authorization
    anche verso un host che non e' Lichess: il token si decideva solo
    sull'indirizzo di partenza. Qui un rinvio fuori da Lichess, in https, la
    lascia indietro (R137)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        nuova = super().redirect_request(req, fp, code, msg, headers, newurl)
        if nuova is not None and not e_di_lichess(newurl):
            nuova.remove_header("Authorization")
        return nuova


def apri_richiesta(richiesta, dati=None, timeout=TIMEOUT):
    """Il punto da cui Orologic apre gli indirizzi di Lichess e di GitHub:
    col contesto dei certificati di GBUtils, e coi rinvii che non portano il
    token fuori da Lichess (R137). Dalla 9.8.0 non e' l'unico: i file delle
    aperture di Lichess si scaricano con scarica di GBUtils, e le prove
    chiudono la rete anche alla radice (R226)."""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=contesto_ssl()), _RinviiSenzaToken())
    return opener.open(richiesta, data=dati, timeout=timeout)


class ErroreDiRete(str):
    """Il messaggio di un errore di rete, gia' pronto per l'utente, che porta
    anche il codice HTTP, se c'e': chi segue un flusso distingue cosi' gli
    errori che passano riprovando da quelli che non passano (R120). Con la
    issue 57 porta anche il motivo scritto da Lichess, com'e' arrivato, e i
    campi del modulo rifiutato, se il rifiuto e' quello di un modulo.
    non_partita e' vero quando la richiesta non e' arrivata di sicuro: chi
    crea qualcosa puo' riprovare senza paura di crearlo due volte. Per tutti
    gli altri resta il testo di sempre."""

    def __new__(cls, messaggio, codice=None, motivo="", campi=None, non_partita=False):
        errore = super().__new__(cls, messaggio)
        errore.codice = codice
        errore.motivo = motivo
        errore.campi = campi or {}
        errore.non_partita = non_partita
        return errore


# Gli errori che nascono prima di mandare un solo byte della richiesta: il
# nome che non si trova, la porta chiusa, il certificato rifiutato.
PRIMA_DI_PARTIRE = (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError)


# I 401 di Lichess che parlano davvero del token. Gli altri, come "This user
# cannot edit this swiss", sono rifiuti dell'operazione, e rifare il login
# non serve (issue 57).
MOTIVI_DEL_TOKEN = ("no such token", "missing authorization header", "no such user", "login required")
PERMESSO_MANCANTE = "missing scope:"
PERMESSO_DI_CHI_GUIDA = "team:lead"


def _scopo_del_permesso(permesso):
    """A cosa serve un permesso del token, dentro la frase che lo nomina."""
    return {
        "team:read": _("leggere le tue squadre"),
        "team:write": _("entrare nelle squadre e uscirne"),
        "tournament:write": _("iscriverti ai tornei e crearli"),
    }.get(permesso)


def frase_del_permesso(permesso):
    """La frase che dice quale permesso manca al token, a cosa serve e come
    si rimedia."""
    if permesso == PERMESSO_DI_CHI_GUIDA:
        # Il login di tutti non lo chiede: rifarlo non servirebbe.
        return _(
            "Al tuo token manca il permesso team:lead, che serve per scrivere ai membri della "
            "tua squadra. Lo chiede la voce messaggio, nel menu organizza di una squadra che guidi."
        )
    scopo = _scopo_del_permesso(permesso)
    if scopo:
        return _(
            "Al tuo token manca il permesso {permesso}, che serve per {scopo}. Fai "
            "logout e poi login in Orolichess: la pagina di Lichess si apre coi "
            "permessi gia' spuntati."
        ).format(permesso=permesso, scopo=scopo)
    return _(
        "Al tuo token manca il permesso {permesso}. Fai logout e poi login in "
        "Orolichess: la pagina di Lichess si apre coi permessi gia' spuntati."
    ).format(permesso=permesso)


def _rifiuto_delle_credenziali(codice, motivo):
    """La frase di un 401 o di un 403. Il motivo di Lichess prima si perdeva:
    ogni 401 mandava a rifare il login, e ogni 403 accusava il token, anche
    per una password sbagliata (issue 57)."""
    minuscolo = motivo.lower()
    if minuscolo.startswith(PERMESSO_MANCANTE):
        # Di piu' permessi, separati da due barre, ne basta uno: si dice il
        # primo che un'applicazione per giocatori puo' chiedere.
        permessi = [p.strip() for p in motivo[len(PERMESSO_MANCANTE):].split("||") if p.strip()]
        if permessi:
            return frase_del_permesso(next((p for p in permessi if not p.startswith(("bot:", "web:"))), permessi[0]))
    if codice == 401 and (not motivo or minuscolo.startswith(MOTIVI_DEL_TOKEN)):
        return _("Il token di accesso non e' piu' valido: rifai il login a Lichess.")
    if not motivo:
        return _("Il tuo token non ha i permessi necessari per questa operazione.")
    return _("Lichess non ti permette questa operazione: {motivo}").format(motivo=motivo)


def _errore_http(errore):
    """L'errore HTTP pronto per chi chiama: la frase, il codice, il motivo di
    Lichess e i campi del modulo rifiutato."""
    motivo, campi = "", {}
    if errore.code != 429 and e_di_lichess(getattr(errore, "url", "") or "", solo_https=False):
        motivo, campi = _dettaglio_lichess(errore)
    return ErroreDiRete(_messaggio_http(errore, motivo), errore.code, motivo, campi)


def _messaggio_http(errore, dettaglio=None):
    """Traduce un errore HTTP in una frase comprensibile. Le frasi e il
    freno di Lichess valgono solo per Lichess: un limite di GitHub diventava
    "il tuo token non ha i permessi", e frenava anche Lichess (R35). Il
    dettaglio e' il motivo di Lichess, se il corpo e' gia' stato letto: si
    legge una volta sola."""
    codice = errore.code
    if not e_di_lichess(getattr(errore, "url", "") or "", solo_https=False):
        if codice == 429:
            return _("Il server sta limitando le richieste: riprova piu' tardi.")
        return _("Il server ha risposto con l'errore {c}.").format(c=codice)
    # Il 429 per primo: con un corpo, il ramo del dettaglio usciva prima, il
    # freno non si registrava e Orologic continuava a chiedere (R35).
    if codice == 429:
        _segna_limite_raggiunto(errore)
        return _(
            "Lichess sta limitando le richieste. Aspetto {n} secondi prima di riprovare."
        ).format(n=int(attesa_residua()) or int(ATTESA_PREDEFINITA))
    if dettaglio is None:
        dettaglio, _campi = _dettaglio_lichess(errore)
    # Per i problemi di credenziali il consiglio pratico vale piu' della frase
    # del server, che dice soltanto che il token non esiste.
    if codice in (401, 403):
        return _rifiuto_delle_credenziali(codice, dettaglio)
    # Un errore del server non e' un rifiuto, anche col suo motivo: prima il
    # dettaglio veniva prima, e la riga diceva insieme che la mossa non era
    # arrivata e che Lichess l'aveva rifiutata (R217).
    if 500 <= codice < 600:
        return _(
            "Lichess ha un problema momentaneo (errore {c}). Riprova piu' tardi."
        ).format(c=codice)
    if dettaglio:
        return _("Lichess ha rifiutato la richiesta: {motivo}").format(motivo=dettaglio)
    if codice == 404:
        return _("Non trovato: l'indirizzo richiesto non esiste su Lichess.")
    return _("Lichess ha risposto con l'errore {c}.").format(c=codice)


def _messaggio_urlerror(errore, secondi):
    """Traduce un errore di connessione in una frase comprensibile."""
    motivo = getattr(errore, "reason", errore)
    if isinstance(motivo, TimeoutError):
        return _("Nessuna risposta entro {n} secondi.").format(n=int(secondi))
    if isinstance(motivo, socket.gaierror):
        return _("Server non raggiungibile: controlla la connessione a internet.")
    if isinstance(motivo, ssl.SSLCertVerificationError):
        return _("Il certificato del server non e' stato accettato: {motivo}").format(
            motivo=getattr(motivo, "verify_message", motivo)
        )
    return _("Connessione non riuscita: {motivo}").format(motivo=motivo)


def apri(
    url,
    token=None,
    metodo="GET",
    dati=None,
    timeout=TIMEOUT,
    accetta=None,
    dati_json=None,
    testo=None,
):
    """Apre una connessione e restituisce la coppia (risposta, errore).

    La risposta va usata come contesto e chiusa dal chiamante; serve per gli
    stream e per le letture a blocchi. Se errore non e' None, la risposta e'
    None e il messaggio e' gia' pronto da mostrare all'utente.
    I dati si passano come dizionario da codificare in forma classica, oppure
    con dati_json quando il servizio pretende un corpo JSON, o con testo
    quando vuole un testo semplice, come gli identificativi separati da
    virgole dell'esportazione in blocco di Lichess (issue 84).
    """
    # Il freno del 429 e' di Lichess: prima fermava per un minuto anche le
    # richieste a GitHub, con la frase di Lichess (R137).
    fermi = attesa_residua() if e_di_lichess(url, solo_https=False) else 0
    if fermi > 0:
        # Lichess ha chiesto di rallentare: non si insiste, si aspetta.
        messaggio = _("Lichess sta limitando le richieste: riprova fra {n} secondi.").format(n=int(fermi) + 1)
        return None, ErroreDiRete(messaggio, non_partita=True)
    try:
        # Anche la preparazione: un indirizzo che non si prepara sollevava
        # fuori da ogni try (R137).
        richiesta = prepara(url, token=token, metodo=metodo, accetta=accetta)
        if dati_json is not None:
            corpo = json.dumps(dati_json).encode("utf-8")
            richiesta.add_header("Content-Type", "application/json")
        elif testo is not None:
            corpo = testo.encode("utf-8")
            richiesta.add_header("Content-Type", "text/plain; charset=utf-8")
        else:
            corpo = urllib.parse.urlencode(dati).encode("utf-8") if dati else None
        # Il contesto di GBUtils verifica con l'archivio di sistema e con
        # certifi insieme: con il solo archivio, su un PC dove Windows non
        # aveva ancora scaricato la radice di GitHub, il controllo del motore
        # falliva con un errore di certificato.
        return apri_richiesta(richiesta, corpo, timeout), None
    except urllib.error.HTTPError as e:
        return None, _errore_http(e)
    except urllib.error.URLError as e:
        return None, ErroreDiRete(_messaggio_urlerror(e, timeout), non_partita=isinstance(e.reason, PRIMA_DI_PARTIRE))
    except TimeoutError:
        return None, _("Nessuna risposta entro {n} secondi.").format(n=int(timeout))
    # Anche gli errori del protocollo e degli indirizzi non validi: prima
    # facevano chiudere il programma, o morire i fili di servizio (R34).
    except (OSError, http.client.HTTPException, ValueError) as e:
        return None, _("Connessione non riuscita: {motivo}").format(motivo=e)


def leggi(url, token=None, metodo="GET", dati=None, timeout=TIMEOUT, accetta=None, testo=None):
    """Scarica una risorsa e ne restituisce il testo, con (testo, errore)."""
    risposta, errore = apri(
        url, token=token, metodo=metodo, dati=dati, timeout=timeout, accetta=accetta, testo=testo
    )
    if errore:
        return None, errore
    try:
        with risposta:
            return risposta.read().decode("utf-8", errors="replace"), None
    except TimeoutError:
        return None, _("Nessuna risposta entro {n} secondi.").format(n=int(timeout))
    except (OSError, http.client.HTTPException) as e:
        return None, _("Lettura interrotta: {motivo}").format(motivo=e)


def leggi_json(url, token=None, metodo="GET", dati=None, timeout=TIMEOUT):
    """Scarica e interpreta una risposta JSON, con (dati, errore)."""
    testo, errore = leggi(
        url,
        token=token,
        metodo=metodo,
        dati=dati,
        timeout=timeout,
        accetta="application/json",
    )
    if errore:
        return None, errore
    if not testo or not testo.strip():
        return None, _("Il server ha risposto senza dati.")
    try:
        return json.loads(testo), None
    except ValueError:
        return None, _("La risposta del server non e' comprensibile.")


def leggi_righe_json(url, token=None, timeout=TIMEOUT):
    """Scarica un elenco in formato ndjson e restituisce (lista, errore).

    Le righe illeggibili vengono saltate: il formato prevede un oggetto per
    riga e una riga corrotta non deve far perdere tutte le altre.
    """
    testo, errore = leggi(
        url, token=token, timeout=timeout, accetta="application/x-ndjson"
    )
    if errore:
        return None, errore
    elementi = []
    for riga in testo.splitlines():
        riga = riga.strip()
        if not riga:
            continue
        try:
            elementi.append(json.loads(riga))
        except ValueError:
            continue
    return elementi, None


def invia(url, token=None, dati=None, timeout=TIMEOUT, dati_json=None):
    """Esegue una richiesta POST e restituisce (riuscita, errore).

    Diversamente dal semplice vero o falso, in caso di rifiuto il messaggio
    dice perche': token scaduto, mossa non accettata, limite di frequenza.
    """
    risposta, errore = apri(
        url,
        token=token,
        metodo="POST",
        dati=dati,
        timeout=timeout,
        dati_json=dati_json,
    )
    if errore:
        return False, errore
    with risposta:
        if 200 <= risposta.status < 300:
            return True, None
        return False, _("Lichess ha risposto con l'errore {c}.").format(
            c=risposta.status
        )


URL_DEI_PERMESSI = "https://lichess.org/api/token/test"
# I permessi letti in questa sessione, per token: solo in memoria.
_permessi_letti = {}


def permessi_del_token(token):
    """I permessi del token come insieme, con (permessi, errore). Li dice
    Lichess, a cui il token va nel corpo della richiesta come testo semplice.
    Si chiede una volta per sessione: i permessi di un token non cambiano
    (issue 57)."""
    if token in _permessi_letti:
        return _permessi_letti[token], None
    testo, errore = leggi(URL_DEI_PERMESSI, metodo="POST", testo=token)
    if errore:
        return None, errore
    try:
        dati = json.loads(testo)
        if dati[token] is None:
            return None, _("Il token di accesso non e' piu' valido: rifai il login a Lichess.")
        permessi = frozenset(p.strip() for p in dati[token]["scopes"].split(",") if p.strip())
    except (ValueError, KeyError, TypeError, AttributeError):
        return None, _("La risposta del server non e' comprensibile.")
    _permessi_letti[token] = permessi
    return permessi, None


def manca_il_permesso(token, permesso):
    """La frase da dire se al token manca il permesso, o None se c'e'. Se
    Lichess non risponde si prova lo stesso: un rifiuto, poi, si spiega da
    se'."""
    permessi, errore = permessi_del_token(token)
    if errore or permesso in permessi:
        return None
    return frase_del_permesso(permesso)
