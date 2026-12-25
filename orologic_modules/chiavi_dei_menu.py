# Orologic: le chiavi dei menu nella lingua di chi usa la finestra.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le chiavi dei menu, tradotte per la plancia.

Le chiavi dei menu sono parole italiane, gioca, impostazioni, amici: nel
terminale sono i comandi da scrivere, e restano come sono, perche' il
terminale riceve solo correzioni. Nella finestra invece la plancia le
mostrava davanti alla descrizione tradotta, e chi usa Orologic in un'altra
lingua sentiva la sintesi leggere una parola italiana con la sua pronuncia,
e poi la frase nella sua lingua: prima in italiano e poi nella lingua
scelta, come diceva Yeter Orhan il 13 dicembre 2026, che il 15 ha indicato
la causa. Qui le chiavi passano da gettext, col contesto "chiave di menu",
che le tiene separate dalle frasi con le stesse parole; la plancia mostra
la parola tradotta, e la risposta al menu resta la chiave italiana.

Lo stesso vale per i segnaposto dei comandi di partita, piu' sotto.

MENU raccoglie le chiavi per menu: le prove controllano che in ogni lingua
le parole tradotte di uno stesso menu siano tutte diverse. Le chiavi che
non sono qui, come i numeri, i nomi degli orologi, dei giocatori e dei
tornei, o le lettere dei comandi, restano come sono.
"""

CONTESTO = "chiave di menu"

MENU = {
    "principale": (
        "analizza",
        "aperture",
        "arbitra",
        "archivi",
        "easyfish",
        "gioca",
        "impostazioni",
        "lichess",
        "manuale",
        "memoboard",
        "novita",
        "orologi",
        "ricerca",
        "tempo",
    ),
    "orologi": ("crea", "vedi", "elimina"),
    "impostazioni": ("analisi", "motore", "nomi", "giocatore", "prompt", "salvataggio", "stile", "volume"),
    "gioca": ("carriera", "libero"),
    "carriera": ("gioca", "statistiche", "modello", "record", "sonifica", "inizializza"),
    "modello": ("uguale", "delta", "casuale", "inseguimento"),
    "memoboard": ("cavalli", "alfieri", "colori", "mista", "classifiche"),
    "filtri": ("bianco", "nero", "giocatore", "risultato", "evento", "anno_dal", "anno_al", "eco"),
    "risultato": ("qualsiasi",),
    "lichess": (
        "amici",
        "broadcast",
        "cerca",
        "consulta",
        "gioca",
        "guarda",
        "login",
        "logout",
        "messaggi",
        "profilo",
        "puzzle",
        "riprendi",
        "sfide",
        "squadre",
        "statistiche",
        "storia",
        "tornei",
    ),
    "amici": ("vedi", "cerca"),
    "guarda": ("id", "giocatore", "amico", "tv"),
    "gioca_su_lichess": ("cerca", "bot", "amico", "accetta", "riprendi"),
    "puzzle": ("giorno", "nuovo"),
    "giocatore_di_lichess": ("profilo", "messaggio", "sfida", "scarica", "ricerca_pgn", "storia", "segnala", "smetti", "segui"),
    "tornei": ("tutte",),
    "scheda_del_torneo": ("iscriviti", "attesa", "ritirati", "classifica", "link"),
    "squadre": ("mie", "cerca", "proposte", "organizza"),
    "elenco_delle_squadre": ("avanti", "indietro"),
    "scheda_della_squadra": ("entra", "esci", "svizzeri", "arene", "organizza", "link"),
    "organizza": ("crea", "messaggio"),
    "tornei_della_squadra": ("in_corso", "in_arrivo", "finiti"),
    "scheda_dello_svizzero": ("iscriviti", "attesa", "ritirati", "classifica", "gestisci", "link"),
    "gestisci_lo_svizzero": ("modifica", "chiudi", "messaggio"),
    "domanda": ("INVIO",),
}


def pgettext(contesto, testo):
    """Il pgettext del catalogo di Orologic. In italiano la funzione di
    traduzione di polipo non ha un catalogo dietro, e il testo resta lui."""
    from .config import _

    traduzione = getattr(_, "__self__", None)
    if traduzione is None:
        return testo
    return traduzione.pgettext(contesto, testo)


def _nomi():
    """Le chiavi e le loro traduzioni. Le chiamate sono scritte per intero,
    una per chiave, perche' pybabel le trovi e le metta in messages.pot."""
    return {
        "accetta": pgettext("chiave di menu", "accetta"),
        "alfieri": pgettext("chiave di menu", "alfieri"),
        "amici": pgettext("chiave di menu", "amici"),
        "amico": pgettext("chiave di menu", "amico"),
        "analisi": pgettext("chiave di menu", "analisi"),
        "analizza": pgettext("chiave di menu", "analizza"),
        "anno_al": pgettext("chiave di menu", "anno_al"),
        "anno_dal": pgettext("chiave di menu", "anno_dal"),
        "aperture": pgettext("chiave di menu", "aperture"),
        "arbitra": pgettext("chiave di menu", "arbitra"),
        "archivi": pgettext("chiave di menu", "archivi"),
        "arene": pgettext("chiave di menu", "arene"),
        "attesa": pgettext("chiave di menu", "attesa"),
        "avanti": pgettext("chiave di menu", "avanti"),
        "bianco": pgettext("chiave di menu", "bianco"),
        "bot": pgettext("chiave di menu", "bot"),
        "broadcast": pgettext("chiave di menu", "broadcast"),
        "carriera": pgettext("chiave di menu", "carriera"),
        "casuale": pgettext("chiave di menu", "casuale"),
        "cavalli": pgettext("chiave di menu", "cavalli"),
        "cerca": pgettext("chiave di menu", "cerca"),
        "chiudi": pgettext("chiave di menu", "chiudi"),
        "classifica": pgettext("chiave di menu", "classifica"),
        "classifiche": pgettext("chiave di menu", "classifiche"),
        "colori": pgettext("chiave di menu", "colori"),
        "consulta": pgettext("chiave di menu", "consulta"),
        "crea": pgettext("chiave di menu", "crea"),
        "delta": pgettext("chiave di menu", "delta"),
        "easyfish": pgettext("chiave di menu", "easyfish"),
        "eco": pgettext("chiave di menu", "eco"),
        "elimina": pgettext("chiave di menu", "elimina"),
        "entra": pgettext("chiave di menu", "entra"),
        "esci": pgettext("chiave di menu", "esci"),
        "evento": pgettext("chiave di menu", "evento"),
        "finiti": pgettext("chiave di menu", "finiti"),
        "gestisci": pgettext("chiave di menu", "gestisci"),
        "gioca": pgettext("chiave di menu", "gioca"),
        "giocatore": pgettext("chiave di menu", "giocatore"),
        "giorno": pgettext("chiave di menu", "giorno"),
        "guarda": pgettext("chiave di menu", "guarda"),
        "id": pgettext("chiave di menu", "id"),
        "impostazioni": pgettext("chiave di menu", "impostazioni"),
        "in_arrivo": pgettext("chiave di menu", "in_arrivo"),
        "in_corso": pgettext("chiave di menu", "in_corso"),
        "indietro": pgettext("chiave di menu", "indietro"),
        "inizializza": pgettext("chiave di menu", "inizializza"),
        "inseguimento": pgettext("chiave di menu", "inseguimento"),
        "iscriviti": pgettext("chiave di menu", "iscriviti"),
        "libero": pgettext("chiave di menu", "libero"),
        "lichess": pgettext("chiave di menu", "lichess"),
        "link": pgettext("chiave di menu", "link"),
        "login": pgettext("chiave di menu", "login"),
        "logout": pgettext("chiave di menu", "logout"),
        "manuale": pgettext("chiave di menu", "manuale"),
        "memoboard": pgettext("chiave di menu", "memoboard"),
        "messaggi": pgettext("chiave di menu", "messaggi"),
        "messaggio": pgettext("chiave di menu", "messaggio"),
        "mie": pgettext("chiave di menu", "mie"),
        "mista": pgettext("chiave di menu", "mista"),
        "modello": pgettext("chiave di menu", "modello"),
        "modifica": pgettext("chiave di menu", "modifica"),
        "motore": pgettext("chiave di menu", "motore"),
        "nero": pgettext("chiave di menu", "nero"),
        "nomi": pgettext("chiave di menu", "nomi"),
        "novita": pgettext("chiave di menu", "novita"),
        "nuovo": pgettext("chiave di menu", "nuovo"),
        "organizza": pgettext("chiave di menu", "organizza"),
        "orologi": pgettext("chiave di menu", "orologi"),
        "profilo": pgettext("chiave di menu", "profilo"),
        "prompt": pgettext("chiave di menu", "prompt"),
        "proposte": pgettext("chiave di menu", "proposte"),
        "puzzle": pgettext("chiave di menu", "puzzle"),
        "qualsiasi": pgettext("chiave di menu", "qualsiasi"),
        "record": pgettext("chiave di menu", "record"),
        "ricerca": pgettext("chiave di menu", "ricerca"),
        "ricerca_pgn": pgettext("chiave di menu", "ricerca_pgn"),
        "riprendi": pgettext("chiave di menu", "riprendi"),
        "risultato": pgettext("chiave di menu", "risultato"),
        "ritirati": pgettext("chiave di menu", "ritirati"),
        "salvataggio": pgettext("chiave di menu", "salvataggio"),
        "scarica": pgettext("chiave di menu", "scarica"),
        "segnala": pgettext("chiave di menu", "segnala"),
        "segui": pgettext("chiave di menu", "segui"),
        "sfida": pgettext("chiave di menu", "sfida"),
        "sfide": pgettext("chiave di menu", "sfide"),
        "smetti": pgettext("chiave di menu", "smetti"),
        "sonifica": pgettext("chiave di menu", "sonifica"),
        "squadre": pgettext("chiave di menu", "squadre"),
        "statistiche": pgettext("chiave di menu", "statistiche"),
        "stile": pgettext("chiave di menu", "stile"),
        "storia": pgettext("chiave di menu", "storia"),
        "svizzeri": pgettext("chiave di menu", "svizzeri"),
        "tempo": pgettext("chiave di menu", "tempo"),
        "tornei": pgettext("chiave di menu", "tornei"),
        "tutte": pgettext("chiave di menu", "tutte"),
        "tv": pgettext("chiave di menu", "tv"),
        "uguale": pgettext("chiave di menu", "uguale"),
        "vedi": pgettext("chiave di menu", "vedi"),
        "volume": pgettext("chiave di menu", "volume"),
        "INVIO": pgettext("chiave di menu", "INVIO"),
    }


def nome(chiave):
    """La chiave come la mostra la plancia: tradotta se e' una delle chiavi
    di MENU, se no com'e'."""
    if not isinstance(chiave, str):
        return chiave
    return _nomi().get(chiave, chiave)


# I segnaposto dei comandi di partita, come -[col|trv|casa] o ,[pezzo], e
# la parola oppure fra due forme: nella finestra, nella plancia e
# nell'aiuto, anche loro nella lingua scelta. Il comando che si scrive non
# cambia, perche' al posto del segnaposto va la colonna, la casa o il pezzo.

SEGNAPOSTO = ("col", "trv", "casa", "pezzo", "colonna", "riga", "pezzo_casa", "mossa", "commento", "oppure")


def _segnaposto():
    return {
        "col": pgettext("segnaposto di comando", "col"),
        "trv": pgettext("segnaposto di comando", "trv"),
        "casa": pgettext("segnaposto di comando", "casa"),
        "pezzo": pgettext("segnaposto di comando", "pezzo"),
        "colonna": pgettext("segnaposto di comando", "colonna"),
        "riga": pgettext("segnaposto di comando", "riga"),
        "pezzo_casa": pgettext("segnaposto di comando", "pezzo_casa"),
        "mossa": pgettext("segnaposto di comando", "mossa"),
        "commento": pgettext("segnaposto di comando", "commento"),
        "oppure": pgettext("segnaposto di comando", "oppure"),
    }


def segnaposto(parola):
    """Un segnaposto da solo, come i rami col, trv e casa della plancia."""
    return _segnaposto().get(parola, parola)


def comando(testo):
    """Il comando, o la riga dell'aiuto che comincia col comando, coi
    segnaposto fra parentesi quadre e la parola oppure tradotti. Le lettere
    dei pezzi, come [P,N,B,R,Q,K], restano come sono."""
    import re

    if not isinstance(testo, str):
        return testo
    nomi = _segnaposto()

    def dentro(parentesi):
        return "[" + re.sub(r"[a-z_]+", lambda parola: nomi.get(parola.group(0), parola.group(0)), parentesi.group(1)) + "]"

    testo = re.sub(r"\[([^\]]*)\]", dentro, testo)
    return testo.replace(" oppure ", f" {nomi['oppure']} ")


def aiuto(comandi):
    """L'elenco dei comandi da stampare con menu(show_only=True): nella
    finestra coi segnaposto tradotti, nel terminale com'e'."""
    from . import strato

    if not strato.con_la_plancia():
        return comandi
    return {comando(chiave): descrizione for chiave, descrizione in comandi.items()}


def righe_dell_aiuto(righe):
    """Le righe dell'aiuto da stampare una per una: nella finestra coi
    segnaposto tradotti, nel terminale come sono."""
    from . import strato

    if not strato.con_la_plancia():
        return righe
    return [comando(riga) for riga in righe]
