# Orologic, Easyfish: lettura e scrittura dei PGN.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5, modalita' auto).

import contextlib
import datetime
import io
import os
import re
from collections import Counter

import chess
import chess.pgn
import pyperclip
from GBUtils import Acusticator, dgt, key, menu

from .. import board_utils, compat_chess, strato, ui, version
from ..board_utils import format_pgn_comments, validate_and_clean_pgn
from ..config import (
    _,
    e_un_numero,
    maiuscole_nomi,
    percorso_salvataggio,
    sanitize_filename,
)
from ..lettura_pgn import VIETATI_NEI_TAG, LettoreRipulito, RighePGN
from . import posizione
from .constants import (
    DEFAULT_BLACK_SURENAME,
    DEFAULT_EVENT,
    DEFAULT_ROUND,
    DEFAULT_SITE,
    DEFAULT_WHITE_SURENAME,
)


def CopyPGNToClipboard(game):
    """Copia la partita corrente negli appunti in formato PGN."""
    exporter = compat_chess.Esportatore(headers=True, variations=True, comments=True)
    game.accept(exporter)
    ui.copia_negli_appunti(str(exporter), _("PGN copiato negli appunti."))


def PastePGNFromClipboard():
    """Incolla una partita dagli appunti in formato PGN."""
    pgn_string = ui.leggi_dagli_appunti()
    if not pgn_string or not pgn_string.strip():
        return None
    try:
        games, is_corrupted, is_corrected, err_msg, cleaned_text = (
            validate_and_clean_pgn(pgn_string)
        )

        # Una partita di variante non si apre comunque: la si restituisce
        # perche' la guardia di .pg dica di quale variante si tratta. Con un
        # nome che python-chess non conosce, come Shogi, la lettura lascia un
        # errore, e prima arrivava l'errore inglese del PGN corrotto. Lo
        # stesso per la FEN che non si legge, come in Analizza (revisione
        # della 9.14.21).
        if games and (posizione.variante_da_non_aprire(games[0]) is not None or posizione.scacchiera_illeggibile(games[0])):
            return games[0], False

        if is_corrupted:
            from ..config import VOLUME

            Acusticator(["d3", 0.5, 0, VOLUME], kind=3)
            print(_("\n[Errore] PGN non valido:"))
            print(err_msg)
            return None

        if is_corrected:
            pyperclip.copy(cleaned_text)
            print(
                _(
                    "\n[Info] Il PGN presentava lievi imperfezioni di layout ed e' stato corretto e aggiornato negli appunti."
                )
            )
            from ..config import VOLUME

            Acusticator(["c5", 0.1, 0, VOLUME, "e5", 0.1, 0, VOLUME], kind=1)

        if not games:
            return None
        return games[0], is_corrected
    # Rete di sicurezza: un errore qui non deve fermare il programma.
    except Exception:  # noqa: BLE001
        return None


def _leggi_intestazioni(percorso):
    """Le intestazioni di ogni partita del file, con la posizione da cui
    rileggerla per intero. Le mosse non si leggono: un database scaricato da
    Lichess ne ha centinaia, e per elencarle bastano i tag."""
    voci = []
    righe = RighePGN(_testo_del_file(percorso))
    while True:
        posizione = righe.tell()
        intestazioni = chess.pgn.read_headers(righe)
        if intestazioni is None:
            break
        voci.append((posizione, intestazioni))
    return voci


def _testo_del_file(percorso):
    """Il testo del file; le posizioni di _leggi_intestazioni valgono qui."""
    with open(percorso, encoding="utf-8-sig", errors="replace") as f:
        return f.read()


def _istante_del_file(nome, intestazioni):
    """La chiave per ordinare i file dal piu' recente: la data, e l'ora se
    c'e', che Orologic scrive nel nome di ogni file che salva; per gli altri
    file la data della prima partita."""
    trovati = re.findall(r"(\d{8})(?:_?(\d{6}))?", nome)
    if trovati:
        data, ora = trovati[-1]
        return data + (ora or "000000")
    data = re.sub(r"[^0-9?]", "", intestazioni.get("Date", "")).replace("?", "0")
    return data[:8].ljust(8, "0") + "000000"


def _descrivi_partita(intestazioni):
    """Una riga per l'elenco: giocatori, risultato e data."""
    return _("{w} contro {b}, {res}, {data}").format(
        w=intestazioni.get("White", "?"),
        b=intestazioni.get("Black", "?"),
        res=intestazioni.get("Result", "*"),
        data=intestazioni.get("Date", "?"),
    )


def _data_filtro(testo):
    """La data scritta dall'utente nella forma delle date PGN, 2026.10.01.

    Vanno bene l'anno da solo, anno e mese o la data intera, con l'anno in
    testa come nel PGN o in coda come si scrive di solito, 1/10/2026, e con
    punti, trattini, barre o spazi in mezzo. Restituisce la stringa vuota per
    un campo vuoto e None per una data che non si capisce.
    """
    testo = testo.strip()
    if not testo:
        return ""
    parti = re.split(r"[./\-\s]+", testo)
    if len(parti) > 3 or not all(e_un_numero(p) for p in parti):
        return None
    if len(parti[0]) != 4:
        parti.reverse()
    anno, *resto = parti
    if len(anno) != 4:
        return None
    for valore, limite in zip(resto, (12, 31), strict=False):
        if not 1 <= int(valore) <= limite:
            return None
    return ".".join([anno] + [v.zfill(2) for v in resto])


def _chiedi_data(prompt):
    """Chiede una data finche' non se ne scrive una che si capisce."""
    while True:
        data = _data_filtro(dgt(prompt, kind="s", smin=0, smax=20))
        if data is not None:
            return data
        print(_("Data non capita. Esempi: 2026.10.01, 2026.10, 2026, 1/10/2026."))


def _filtra_partite(voci):
    """Il filtro a piu' passi per i file da molte partite: bianco, nero,
    risultato e intervallo di date, dove un campo vuoto vale per tutte.
    Restituisce le voci che passano."""
    from ..pgn_search import applica_filtri, estrai_info

    filtri = {}
    bianco = dgt(_("Nome giocatore Bianco (vuoto=qualsiasi): "), kind="s", smin=0)
    if bianco.strip():
        filtri["white"] = bianco.strip()
    nero = dgt(_("Nome giocatore Nero (vuoto=qualsiasi): "), kind="s", smin=0)
    if nero.strip():
        filtri["black"] = nero.strip()
    risultati = {
        "1-0": _("Vittoria Bianco (1-0)"),
        "0-1": _("Vittoria Nero (0-1)"),
        "1/2-1/2": _("Patta (1/2-1/2)"),
        "qualsiasi": _("Qualsiasi risultato"),
    }
    risultato = menu(
        risultati, show=True, p=_("Scegli risultato: "), empty_enter="qualsiasi"
    )
    if risultato and risultato != "qualsiasi":
        filtri["result"] = risultato
    dal = _chiedi_data(_("Dalla data, per esempio 2026.10.01 (vuoto=qualsiasi): "))
    if dal:
        filtri["date_from"] = dal
    al = _chiedi_data(_("Alla data, per esempio 2026.10.31 (vuoto=qualsiasi): "))
    if al:
        filtri["date_to"] = al
    indici = applica_filtri(estrai_info([h for _p, h in voci]), filtri)
    totale = len(voci)
    print(
        _("Partite corrispondenti: {n} di {tot} ({pct:.2f}%)").format(
            n=len(indici), tot=totale, pct=len(indici) / totale * 100
        )
    )
    return [voci[i] for i in indici]


def _scegli(voci, prompt):
    """Sceglie una voce da un elenco numerato, nell'ordine dato. Con una
    voce sola menu la restituirebbe in silenzio: qui la si dice."""
    if len(voci) == 1:
        print(next(iter(voci.values())))
    return menu(voci, show=True, p=prompt, numbered=True, ordered=False)


def ScegliPartitaDallaCartella():
    """Comando .pa: sceglie una partita fra i file della cartella pgn.

    I file si filtrano per nome e si elencano dal piu' recente. Un file da
    una partita sola la consegna subito; per quelli da molte, come i database
    scaricati da Lichess, c'e' prima il filtro a piu' passi. Restituisce la
    partita letta, o None se non se ne sceglie nessuna.
    """
    cartella = percorso_salvataggio("pgn")
    filtro = dgt(_("Parte del nome del file (vuoto=tutti): "), kind="s", smin=0)
    filtro = filtro.strip().lower()
    try:
        nomi = [
            n
            for n in os.listdir(cartella)
            if n.lower().endswith(".pgn") and filtro in n.lower()
        ]
    except OSError:
        nomi = []
    file_trovati = []
    for nome in nomi:
        percorso = os.path.join(cartella, nome)
        try:
            voci = _leggi_intestazioni(percorso)
        except OSError:
            continue
        if voci:
            file_trovati.append((_istante_del_file(nome, voci[0][1]), percorso, voci))
    if not file_trovati:
        print(_("Nessun file trovato nella cartella pgn."))
        return None
    file_trovati.sort(key=lambda t: (t[0], t[1]), reverse=True)
    elenco = {}
    per_percorso = {}
    for _istante, percorso, voci in file_trovati:
        nome = os.path.splitext(os.path.basename(percorso))[0]
        if len(voci) == 1:
            elenco[percorso] = _descrivi_partita(voci[0][1])
        else:
            elenco[percorso] = _("{nome}, {n} partite").format(nome=nome, n=len(voci))
        per_percorso[percorso] = voci
    # Una partita e la sua analisi automatica hanno gli stessi tag: solo
    # allora il nome del file, che le distingue, entra nella riga.
    ripetute = Counter(elenco.values())
    for percorso, riga in elenco.items():
        if ripetute[riga] > 1:
            nome = os.path.splitext(os.path.basename(percorso))[0]
            elenco[percorso] = f"{riga}, {nome}"
    percorso = _scegli(elenco, _("Scegli un file (ESC per annullare): "))
    if percorso is None:
        return None
    voci = per_percorso[percorso]
    if len(voci) > 1:
        voci = _filtra_partite(voci)
        if not voci:
            print(_("Nessuna partita corrisponde ai criteri di ricerca."))
            return None
        partite = {str(i): _descrivi_partita(h) for i, (_p, h) in enumerate(voci)}
        scelta = _scegli(partite, _("Scegli una partita (ESC per annullare): "))
        if scelta is None:
            return None
        voci = [voci[int(scelta)]]
    return chess.pgn.read_game(RighePGN(_testo_del_file(percorso), voci[0][0]), Visitor=LettoreRipulito)


def InitNewPGN(board=None, tags=None):
    """Inizializza una nuova partita PGN con header di default e posizione iniziale."""
    game = chess.pgn.Game()

    # Se board è specificata e non è la posizione standard, impostiamo FEN e SetUp
    if board and board.fen() != chess.STARTING_FEN:
        game.headers["SetUp"] = "1"
        game.headers["FEN"] = board.fen()
        # Se stiamo iniziando una partita da una posizione personalizzata, la board deve essere passata a setup
        game.setup(board)

    game.headers["Event"] = DEFAULT_EVENT
    game.headers["Site"] = DEFAULT_SITE
    game.headers["Date"] = datetime.datetime.now().strftime("%Y.%m.%d")
    game.headers["Round"] = DEFAULT_ROUND

    # Se tags personalizzati sono passati (es. nomi giocatori), usali
    if tags:
        for k, v in tags.items():
            game.headers[k] = v
    else:
        game.headers["White"] = DEFAULT_WHITE_SURENAME
        game.headers["Black"] = DEFAULT_BLACK_SURENAME

    game.headers["Result"] = "*"
    # La paternita' del file, come nell'arbitraggio e nella partita col
    # motore (Gabriele, 30 novembre 2026).
    game.headers["Annotator"] = f"Orologic V{version.VERSION} by {version.PROGRAMMER}"

    # Il nodo corrente per le variazioni è l'inizio del gioco
    node = game
    return game, node


def _chiedi_il_tag(**domanda):
    """Il valore di un tag nel terminale, chiesto di nuovo finche' non ha
    virgolette doppie, barra rovesciata o graffe, che rompono il file
    salvato (R182)."""
    while True:
        valore = dgt(kind="s", **domanda)
        if not VIETATI_NEI_TAG.intersection(valore):
            return valore
        print(_("Nel valore non possono stare le virgolette doppie, la barra rovesciata e le parentesi graffe."))


def AddingPGNTAGS(game):
    """Permette all'utente di modificare i tag PGN."""
    print(
        _(
            "Modifica i tag della partita corrente. Premi Invio per accettare i valori attuali."
        )
    )

    current_event = game.headers.get("Event", DEFAULT_EVENT)
    event = _chiedi_il_tag(
        prompt=_("Evento [{d}]: ").format(d=current_event),
        smax=128,
        default=current_event,
    )

    current_site = game.headers.get("Site", DEFAULT_SITE)
    site = _chiedi_il_tag(
        prompt=_("Luogo [{d}]: ").format(d=current_site),
        smax=128,
        default=current_site,
    )

    current_round = game.headers.get("Round", DEFAULT_ROUND)
    round_number = _chiedi_il_tag(
        prompt=_("Round [{d}]: ").format(d=current_round),
        smin=1,
        smax=5,
        default=current_round,
    )

    current_white = game.headers.get("White", DEFAULT_WHITE_SURENAME)
    white_player = _chiedi_il_tag(
        prompt=_("Giocatore Bianco [{d}]: ").format(d=current_white),
        smin=2,
        smax=64,
        default=current_white,
    )
    white_player = maiuscole_nomi(white_player)

    current_black = game.headers.get("Black", DEFAULT_BLACK_SURENAME)
    black_player = _chiedi_il_tag(
        prompt=_("Giocatore Nero [{d}]: ").format(d=current_black),
        smin=2,
        smax=64,
        default=current_black,
    )
    black_player = maiuscole_nomi(black_player)

    result_prompt = _("Risultato: [W]Bianco, [B]Nero, [D]Patta, [U]Sconosciuto.")
    print(result_prompt)
    while True:
        select_result = key().lower()
        if select_result in "wbdu":
            break
        else:
            print(result_prompt)

    if select_result == "w":
        result = "1-0"
    elif select_result == "b":
        result = "0-1"
    elif select_result == "d":
        result = "1/2-1/2"
    elif select_result == "u":
        result = "*"

    game.headers["Event"] = event
    game.headers["Site"] = site
    game.headers["Round"] = round_number
    game.headers["White"] = white_player
    game.headers["Black"] = black_player
    game.headers["Result"] = result

    print(_("Tag aggiornati."))


def SaveGameToFile(game):
    """Salva la partita corrente su un file PGN singolo nella cartella pgn/.
    Restituisce vero se e' andata. La scrittura e' quella di
    game_flow.salva_pgn_partita, col ripiego nella cartella personale: prima
    SaveGameToFile non diceva se era riuscita, e chi la chiamava buttava
    subito la partita (R52). Il PGN va prima negli appunti, cosi' resta
    anche quando il disco lo rifiuta. Prima del salvataggio l'apertura,
    ECO, Opening, Variation e SubVariation, dalle aperture di Lichess: al
    termine della partita e all'uscita da Easyfish, ogni volta che Easyfish
    salva (Gabriele, 30 novembre 2026). Il PGN ufficiale di Orolichess, che
    passa da salva_la_partita, resta com'e'. Le aperture si caricano senza
    la riga che LoadEcoDatabase stampa nell'area: nel salvataggio sarebbe
    rumore."""
    with strato.raccogli(io.StringIO()):
        aperture = board_utils.LoadEcoDatabaseWithFEN("eco.pgn")
    board_utils.metti_l_apertura(game, aperture)
    # PlyCount, se la partita lo ha, si conta: restava quello di quando la
    # partita era stata aperta, anche dopo mosse nuove (R194).
    if "PlyCount" in game.headers:
        game.headers["PlyCount"] = str(sum(1 for _mossa in game.mainline_moves()))
    return salva_la_partita(game) is not None


def salva_la_partita(game, percorso=None, suona=True):
    """Come SaveGameToFile, ma restituisce il percorso scritto, o None.
    percorso, se c'e', e' il file da riscrivere invece di uno nuovo col nome
    della partita: Orolichess ci mette il PGN ufficiale al posto della
    ricostruzione locale salvata prima (R107); se non si riscrive, la
    partita va in un file nuovo. suona falso: senza il suono d'errore, che
    dice chi chiama (R177)."""
    # La data sconosciuta resta sconosciuta: prima diventava quella di oggi,
    # anche tolta di proposito nella finestra Tag o arrivata cosi' da un file
    # (R190, Gabriele, 1 dicembre 2026). Le partite nuove la data di oggi
    # l'hanno da InitNewPGN.
    exporter = compat_chess.Esportatore(headers=True, variations=True, comments=True)
    game.accept(exporter)
    pgn_str = str(exporter)
    pgn_str = format_pgn_comments(pgn_str)

    # Generazione Nome File
    white = game.headers.get("White", "White")
    black = game.headers.get("Black", "Black")
    result = game.headers.get("Result", "*")
    timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")

    base_filename = f"{white}-{black}-{result}-{timestamp}.pgn"
    sanitized_name = sanitize_filename(base_filename)

    from ..game_flow import salva_pgn_partita

    # Copia negli appunti (filosofia Orologic)
    try:
        pyperclip.copy(pgn_str)
        print(_("PGN copiato automaticamente negli appunti."))
    # Rete di sicurezza: un errore qui non deve fermare il programma.
    except Exception:  # noqa: BLE001, S110
        pass
    if percorso:
        temporaneo = percorso + ".orologic"
        try:
            with open(temporaneo, "w", encoding="utf-8") as file:
                file.write(pgn_str)
            os.replace(temporaneo, percorso)
            print(_("PGN salvato come {percorso}.").format(percorso=percorso))
            return percorso
        except OSError:
            with contextlib.suppress(OSError):
                os.remove(temporaneo)
    return salva_pgn_partita(pgn_str, sanitized_name, suona=suona)
