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
    """Estrae la spiegazione che Lichess mette nel corpo della risposta."""
    try:
        corpo = errore.read().decode("utf-8", errors="replace")
    except (OSError, AttributeError):
        return ""
    if not corpo:
        return ""
    try:
        dati = json.loads(corpo)
    except ValueError:
        return ""
    testo = dati.get("error") if isinstance(dati, dict) else None
    if isinstance(testo, dict):
        testo = ", ".join(f"{k}: {v}" for k, v in testo.items())
    return str(testo) if testo else ""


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
    errori che passano riprovando da quelli che non passano (R120). Per
    tutti gli altri resta il testo di sempre."""

    def __new__(cls, messaggio, codice=None):
        errore = super().__new__(cls, messaggio)
        errore.codice = codice
        return errore


def _messaggio_http(errore):
    """Traduce un errore HTTP in una frase comprensibile. Le frasi e il
    freno di Lichess valgono solo per Lichess: un limite di GitHub diventava
    "il tuo token non ha i permessi", e frenava anche Lichess (R35)."""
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
    dettaglio = _dettaglio_lichess(errore)
    # Per i problemi di credenziali il consiglio pratico vale piu' della frase
    # del server, che dice soltanto che il token non esiste.
    if codice == 401:
        return _("Il token di accesso non e' piu' valido: rifai il login a Lichess.")
    if codice == 403:
        return _("Il tuo token non ha i permessi necessari per questa operazione.")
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
        return None, _(
            "Lichess sta limitando le richieste: riprova fra {n} secondi."
        ).format(n=int(fermi) + 1)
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
        return None, ErroreDiRete(_messaggio_http(e), e.code)
    except urllib.error.URLError as e:
        return None, _messaggio_urlerror(e, timeout)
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
