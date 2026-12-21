# Orologic, prove della guardia delle varianti in Easyfish (issue 91).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, UltraCode).

"""Easyfish sa giocare solo gli scacchi e gli scacchi 960: una partita di
Crazyhouse, Atomic o di un'altra variante non si apre, lo si dice, e resta
aperta la partita di prima. Prima la scacchiera degli scacchi si costruiva
dal FEN della variante: con Crazyhouse cadeva, con Atomic aveva le regole
sbagliate."""

import io

import chess.pgn
import pytest
from conftest import pompa
from test_easyfish_finestra import _premi, partita

from orologic_modules import compat_chess, lettura_pgn
from orologic_modules import engine as orologic_engine
from orologic_modules.easyfish import easyfish_app, posizione

MOSSE = "1. e4 e5 2. Nf3 Nc6 *"


def _di(variante):
    intestazione = f'[Variant "{variante}"]\n\n' if variante is not None else ""
    return chess.pgn.read_game(io.StringIO(intestazione + MOSSE))


@pytest.mark.parametrize("variante", [None, "Standard", "standard", "Chess", "From Position", "Chess960", "Fischerandom"])
def test_gli_scacchi_e_i_960_si_aprono(variante):
    assert posizione.variante_da_non_aprire(_di(variante)) is None


@pytest.mark.parametrize("variante", ["Crazyhouse", "Atomic", "Antichess", "Three-check", "King of the Hill", "Racing Kings", "Horde"])
def test_le_varianti_non_si_aprono(variante):
    assert posizione.variante_da_non_aprire(_di(variante)) == variante


def test_una_variante_sconosciuta_non_si_apre():
    """Un nome che python-chess non conosce, come Bughouse: anche lui e' una
    variante, e il nome resta quello dell'intestazione."""
    game = chess.pgn.Game()
    game.headers["Variant"] = "Bughouse"
    assert posizione.variante_da_non_aprire(game) == "Bughouse"
    game.headers["Variant"] = " Crazyhouse "
    assert posizione.variante_da_non_aprire(game) == "Crazyhouse"


@pytest.mark.parametrize("variante", ["", " ", " Standard ", "Standard ", " Chess960", "chess960 ", " wild/1"])
def test_le_intestazioni_scritte_male_si_ripuliscono_e_si_aprono(variante):
    """Revisione della 9.14.8: con [Variant ""] o [Variant "Standard "]
    python-chess legge le mosse ma non sa costruire la scacchiera, e la
    guardia le lasciava passare verso una caduta. Sono partite di scacchi:
    l'intestazione si ripulisce, e la partita si apre."""
    game = _di(variante)
    with pytest.raises(ValueError):
        game.board()
    assert easyfish_app._partita_rifiutata(game) is False
    assert game.headers.get("Variant") == (variante.strip() or None)
    board = posizione.scacchiera_del_nodo(game, game.end())
    assert len(board.move_stack) == 4
    assert board.chess960 == ("960" in variante)


def test_la_copia_della_ricerca_va_dopo_la_ripulitura():
    """Dalla ricerca la partita arriva a Easyfish con CopyPgnGame, che la
    esporta: con l'intestazione scritta male l'esportazione cade, per questo
    pgn_search la ripulisce prima della copia."""
    from orologic_modules import board_utils

    game = _di("Standard ")
    with pytest.raises(ValueError):
        board_utils.CopyPgnGame(game)
    lettura_pgn.ripulisci_la_variante(game)
    assert len(list(board_utils.CopyPgnGame(game).mainline_moves())) == 4


def _incolla(monkeypatch, testo):
    """PastePGNFromClipboard con gli appunti finti: niente appunti veri,
    niente suoni."""
    from orologic_modules.easyfish import pgn_handler

    monkeypatch.setattr(pgn_handler.ui, "leggi_dagli_appunti", lambda: testo)
    monkeypatch.setattr(pgn_handler.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(pgn_handler, "Acusticator", lambda *_a, **_k: None)
    return pgn_handler.PastePGNFromClipboard()


@pytest.mark.parametrize("variante", ["", " ", "Standard ", " Chess960"])
def test_pg_con_l_intestazione_scritta_male_la_apre(monkeypatch, variante):
    """Seconda revisione della 9.14.8: con .pg la lettura di [Variant
    "Standard "] lasciava un errore, e il PGN sembrava corrotto. Ora il
    lettore di Easyfish ripulisce l'intestazione prima della scacchiera."""
    res = _incolla(monkeypatch, f'[Variant "{variante}"]\n\n1. e4 e5 2. Nf3 Nc6 *\n')
    assert res is not None
    game, _corretta = res
    assert game.errors == []
    assert game.headers.get("Variant") == (variante.strip() or None)
    assert easyfish_app._partita_rifiutata(game) is False
    assert len(game.end().board().move_stack) == 4


@pytest.mark.parametrize(("variante", "nome"), [("Shogi", "Shogi"), (" Atomic ", "Atomic"), ("Crazyhouse", "Crazyhouse")])
def test_pg_con_una_variante_dice_la_variante(monkeypatch, capsys, variante, nome):
    """Un nome che python-chess non conosce lascia un errore in lettura:
    prima arrivava l'errore inglese del PGN corrotto, ora la frase della
    variante, come per le varianti conosciute."""
    res = _incolla(monkeypatch, f'[Variant "{variante}"]\n\n1. e4 e5 *\n')
    assert res is not None
    game, corretta = res
    assert corretta is False
    assert easyfish_app._partita_rifiutata(game) is True
    uscita = capsys.readouterr().out
    assert _avviso(nome) in uscita
    assert "PGN non valido" not in uscita


def test_pg_corrotto_resta_corrotto(monkeypatch, capsys):
    """La frase della variante non copre un PGN davvero corrotto."""
    assert _incolla(monkeypatch, "[Event \"Prova\"]\n\n1. e4 e5 2. Qxf7 *\n") is None
    assert "PGN non valido" in capsys.readouterr().out


def test_pa_legge_la_partita_col_lettore_che_ripulisce(monkeypatch, tmp_path):
    """Con .pa la partita della cartella si legge col lettore di Easyfish:
    l'intestazione e' gia' pulita, e la lettura non lascia errori."""
    from orologic_modules.easyfish import pgn_handler

    (tmp_path / "prova.pgn").write_text('[Event "Prova"]\n[Variant "Standard "]\n[Result "*"]\n\n1. e4 e5 2. Nf3 Nc6 *\n', encoding="utf-8")
    monkeypatch.setattr(pgn_handler, "percorso_salvataggio", lambda _tipo: str(tmp_path))
    monkeypatch.setattr(pgn_handler, "dgt", lambda *_a, **_k: "")
    monkeypatch.setattr(pgn_handler, "menu", lambda voci, **_k: next(iter(voci)))
    game = pgn_handler.ScegliPartitaDallaCartella()
    assert game is not None and game.errors == []
    assert game.headers["Variant"] == "Standard"
    assert len(game.end().board().move_stack) == 4


def test_la_ricerca_nel_terminale_tiene_e_costruisce_la_partita():
    """Terza revisione della 9.14.8: nel terminale la ricerca PGN teneva
    [Variant "Standard "] fra le buone, e poi l'albero cadeva costruendo
    la scacchiera, e Orologic si chiudeva."""
    from orologic_modules import pgn_search

    testo = '[Event "A"]\n[White "Neri"]\n[Result "*"]\n[Variant "Standard "]\n\n1. e4 e5 2. Nf3 Nc6 *\n\n[Event "B"]\n[Variant ""]\n[Result "*"]\n\n1. d4 d5 *\n'
    games, escluse = pgn_search.leggi_le_partite(testo)
    assert len(games) == 2 and escluse == 0
    assert [g.headers.get("Variant") for g in games] == ["Standard", None]
    assert all(g.errors == [] for g in games)
    info = pgn_search.estrai_info(games)
    rami = pgn_search._calcola_rami(games, [0, 1], [], info)
    assert sorted(ramo[0] for ramo in rami) == ["d4", "e4"]
    assert pgn_search._calcola_rami(games, [0], ["e4"], info)[0][0] == "e5"


def test_analizza_dagli_appunti_apre_la_partita(monkeypatch):
    """Terza revisione della 9.14.8: Analizza e il comando l leggono gli
    appunti con lo stesso controllo di .pg, che rifiutava [Variant
    "Standard "] come PGN corrotto."""
    monkeypatch.setattr(orologic_engine.pyperclip, "paste", lambda: '[Event "Prova"]\n[Variant "Standard "]\n[Result "*"]\n\n1. e4 e5 2. Nf3 Nc6 *\n')
    monkeypatch.setattr(orologic_engine.pyperclip, "copy", lambda _testo: None)
    monkeypatch.setattr(orologic_engine, "Acusticator", lambda *_a, **_k: None)
    res = orologic_engine.LoadPGNFromClipboard()
    assert res is not None
    game, _corretta = res
    assert game.errors == [] and game.headers["Variant"] == "Standard"
    assert len(game.end().board().move_stack) == 4


def test_la_lettura_non_scrive_nel_registro(monkeypatch, capsys, caplog):
    """Terza revisione della 9.14.8: con Shogi, prima della frase della
    variante, la console riceveva la riga inglese del registro di
    python-chess, col nome interno della partita."""
    with caplog.at_level("DEBUG", logger="chess.pgn"):
        res = _incolla(monkeypatch, '[Variant "Shogi"]\n\n1. e4 e5 *\n')
        assert res is not None and easyfish_app._partita_rifiutata(res[0]) is True
    assert [r for r in caplog.records if r.name == "chess.pgn"] == []
    uscita = capsys.readouterr()
    assert _avviso("Shogi") in uscita.out and uscita.err == ""
    assert [str(e) for e in res[0].errors] == ["unsupported variant: Shogi"]


def test_ripulire_non_tocca_le_intestazioni_giuste():
    for variante in (None, "Standard", "Crazyhouse"):
        game = _di(variante)
        lettura_pgn.ripulisci_la_variante(game)
        assert game.headers.get("Variant") == variante


def _profilo(pgn):
    return [{"pgn": pgn, "players": {"white": {"user": {"name": "a"}}, "black": {"user": {"name": "b"}}}}]


def test_dal_profilo_la_variante_non_chiede_e_tiene_l_elenco(monkeypatch, capsys):
    """Revisione della 9.14.8: la domanda arrivava anche per una partita di
    variante, e dopo il rifiuto di Easyfish l'elenco scaricato si perdeva.
    Ora lo si dice subito, e l'elenco torna: qui lo si lascia con Esc."""
    from orologic_modules import lichess_profiler

    scelte = iter(["1", None])
    menu_mostrati = []

    def menu(*_argomenti, **_opzioni):
        menu_mostrati.append(1)
        return next(scelte)

    def domanda(*_argomenti, **_opzioni):
        raise AssertionError("la domanda di Easyfish per una partita di variante")

    def apri(*_argomenti, **_opzioni):
        raise AssertionError("Easyfish aperto con una partita di variante")

    monkeypatch.setattr(lichess_profiler, "menu", menu)
    monkeypatch.setattr(lichess_profiler, "enter_escape", domanda)
    monkeypatch.setattr(easyfish_app, "run", apri)
    import pyperclip

    monkeypatch.setattr(pyperclip, "copy", lambda _testo: None)
    lichess_profiler.choose_game_for_analysis(_profilo('[Variant "Crazyhouse"]\n\n1. e4 e5 *'))
    assert len(menu_mostrati) == 2
    assert _avviso("Crazyhouse") in capsys.readouterr().out


def test_dal_profilo_gli_scacchi_si_aprono_come_prima(monkeypatch):
    from orologic_modules import lichess_profiler

    aperte = []
    monkeypatch.setattr(lichess_profiler, "menu", lambda *_a, **_k: "1")
    monkeypatch.setattr(lichess_profiler, "enter_escape", lambda *_a, **_k: True)
    monkeypatch.setattr(easyfish_app, "run", aperte.append)
    import pyperclip

    monkeypatch.setattr(pyperclip, "copy", lambda _testo: None)
    lichess_profiler.choose_game_for_analysis(_profilo("1. e4 e5 *"))
    assert len(aperte) == 1 and [m.uci() for m in aperte[0].mainline_moves()] == ["e2e4", "e7e5"]


def _avviso(variante):
    return f"Questa partita e' di {variante}. Easyfish apre solo partite di scacchi e di Chess960: non la apro."


def test_dal_profilo_la_variante_non_apre_easyfish(finestra, monkeypatch):
    """Come una partita di Crazyhouse scelta nel profilo di Lichess: Easyfish
    non parte, e si torna da dove si e' venuti."""
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=_di("Crazyhouse")))
    assert pompa(lambda: not finestra.nucleo.is_alive())
    testo = finestra.area.GetValue()
    assert _avviso("Crazyhouse") in testo
    assert "Benvenuto in Easyfish" not in testo


@pytest.mark.parametrize("comando", [".pa", ".pg"])
def test_pa_e_pg_con_una_variante_lasciano_la_partita_aperta(finestra, monkeypatch, comando):
    """La partita aperta, cambiata, non si salva e non si chiude: la
    variante si rifiuta prima di tutto."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    atomic = _di("Atomic")
    monkeypatch.setattr(easyfish_app, "ScegliPartitaDallaCartella", lambda: atomic)
    monkeypatch.setattr(easyfish_app, "PastePGNFromClipboard", lambda: (atomic, False))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    _premi(finestra, comando + "\r")
    assert pompa(lambda: _avviso("Atomic") in finestra.area.GetValue())
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    assert salvate == []
    assert len(finestra.fornitore()["board"].move_stack) == 5
    assert "Nuova partita caricata." not in finestra.area.GetValue().split(_avviso("Atomic"))[-1]
    # Si esce: la partita cambiata, quella di prima, si salva.
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game]
    assert finestra.errori_mostrati == []


def test_pa_con_l_intestazione_scritta_male_apre_la_partita(finestra, monkeypatch):
    """Revisione della 9.14.8: con [Variant "Standard "] .pa salvava la
    partita di prima e poi cadeva costruendo la scacchiera. Ora la partita
    si apre, ripulita."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    scritta_male = _di("Standard ")
    monkeypatch.setattr(easyfish_app, "ScegliPartitaDallaCartella", lambda: scritta_male)
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    _premi(finestra, ".pa\r")
    assert pompa(lambda: "Nuova partita caricata." in finestra.area.GetValue())
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    assert salvate == [game]
    assert len(finestra.fornitore()["board"].move_stack) == 4
    assert scritta_male.headers["Variant"] == "Standard"
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert finestra.errori_mostrati == []


# Issue 92: l'analisi non apre le partite di variante.


def _avviso_dell_analisi(variante):
    return f"Questa partita e' di {variante}. L'analisi apre solo partite di scacchi e di Chess960: non la apro."


def _appunti(monkeypatch, testo):
    copiati = []
    monkeypatch.setattr(orologic_engine.pyperclip, "paste", lambda: testo)
    monkeypatch.setattr(orologic_engine.pyperclip, "copy", copiati.append)
    monkeypatch.setattr(orologic_engine, "Acusticator", lambda *_a, **_k: None)
    return copiati


@pytest.mark.parametrize(("intestazione", "nome"), [("Atomic", "Atomic"), (" Crazyhouse ", "Crazyhouse"), ("Shogi", "Shogi")])
def test_analizza_e_l_rifiutano_la_variante(monkeypatch, capsys, intestazione, nome):
    """Analizza e il comando l leggono gli appunti con LoadPGNFromClipboard:
    la partita di variante non si apre e si dice quale variante e', anche
    con un nome che python-chess non conosce, che prima sembrava un PGN
    corrotto. Gli appunti restano come erano."""
    copiati = _appunti(monkeypatch, f'[Event "Prova"]\n[Variant "{intestazione}"]\n[Result "*"]\n\n{MOSSE}\n')
    assert orologic_engine.LoadPGNFromClipboard() is None
    uscita = capsys.readouterr().out
    assert _avviso_dell_analisi(nome) in uscita
    assert "PGN non valido" not in uscita
    assert copiati == []


def test_analizza_con_piu_partite_rifiuta_la_variante_scelta(monkeypatch, capsys):
    testo = (
        '[Event "Uno"]\n[White "A"]\n[Black "B"]\n[Result "*"]\n\n1. e4 e5 *\n\n'
        '[Event "Due"]\n[White "C"]\n[Black "D"]\n[Result "*"]\n[Variant "Atomic"]\n\n1. e4 e5 *\n'
    )
    _appunti(monkeypatch, testo)
    scelte = iter(["2", "1"])
    monkeypatch.setattr(orologic_engine, "menu", lambda *_a, **_k: next(scelte))
    assert orologic_engine.LoadPGNFromClipboard() is None
    assert _avviso_dell_analisi("Atomic") in capsys.readouterr().out
    game, _corretta = orologic_engine.LoadPGNFromClipboard()
    assert game.headers["Event"] == "Uno"
    assert _avviso_dell_analisi("Atomic") not in capsys.readouterr().out


@pytest.mark.parametrize("variante", ["Standard", "Chess960"])
def test_analizza_apre_gli_scacchi_e_i_960(monkeypatch, capsys, variante):
    _appunti(monkeypatch, f'[Event "Prova"]\n[Variant "{variante}"]\n[Result "*"]\n\n{MOSSE}\n')
    res = orologic_engine.LoadPGNFromClipboard()
    assert res is not None and res[0].headers["Variant"] == variante
    assert "L'analisi apre solo" not in capsys.readouterr().out


def test_la_ricerca_non_manda_la_variante_all_analisi(monkeypatch, capsys):
    """La ricerca del terminale, l'esploratore e le aperture passano da
    _avvia_analisi: con una partita di variante non parte niente."""
    from orologic_modules import pgn_search

    def mai(*_a, **_k):
        raise AssertionError("l'analisi non doveva partire")

    monkeypatch.setattr(orologic_engine, "InitEngine", mai)
    monkeypatch.setattr(orologic_engine, "AnalisiAutomatica", mai)
    monkeypatch.setattr(orologic_engine, "AnalyzeGame", mai)
    for automatica in (True, False, None):
        pgn_search._avvia_analisi(_di("Atomic"), automatica=automatica)
        uscita = capsys.readouterr().out
        assert _avviso_dell_analisi("Atomic") in uscita
        assert "Partita selezionata" not in uscita


# Issue 93: la partita con la FEN che non si legge non si apre.

FEN_SBAGLIATA = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNX w KQkq - 0 1"
AVVISO_DELLA_FEN = "L'intestazione FEN di questa partita non si legge: non la apro."


def _con_la_fen(fen, variante=None):
    intestazioni = f'[Variant "{variante}"]\n' if variante is not None else ""
    return chess.pgn.read_game(io.StringIO(f'[SetUp "1"]\n[FEN "{fen}"]\n{intestazioni}\n{MOSSE}'))


@pytest.mark.parametrize("analisi", [False, True])
def test_la_fen_che_non_si_legge_non_si_apre(analisi):
    game = _con_la_fen(FEN_SBAGLIATA)
    assert game.errors
    assert posizione.scacchiera_illeggibile(game) is True
    assert posizione.avviso_della_partita(game, analisi=analisi) == AVVISO_DELLA_FEN


@pytest.mark.parametrize("analisi", [False, True])
def test_la_fen_giusta_si_apre(analisi):
    game = _con_la_fen("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
    assert posizione.scacchiera_illeggibile(game) is False
    assert posizione.avviso_della_partita(game, analisi=analisi) is None


def test_con_la_variante_e_la_fen_sbagliata_si_dice_la_variante():
    game = _con_la_fen(FEN_SBAGLIATA, "Atomic")
    assert posizione.avviso_della_partita(game) == _avviso("Atomic")
    assert posizione.avviso_della_partita(game, analisi=True) == _avviso_dell_analisi("Atomic")


def test_chess960_con_la_fen_sbagliata_non_si_apre():
    assert posizione.avviso_della_partita(_con_la_fen(FEN_SBAGLIATA, "Chess960")) == AVVISO_DELLA_FEN


def test_analizza_e_l_rifiutano_la_fen_che_non_si_legge(monkeypatch, capsys):
    copiati = _appunti(monkeypatch, f'[Event "Prova"]\n[SetUp "1"]\n[FEN "{FEN_SBAGLIATA}"]\n[Result "*"]\n\n{MOSSE}\n')
    assert orologic_engine.LoadPGNFromClipboard() is None
    assert AVVISO_DELLA_FEN in capsys.readouterr().out
    assert copiati == []


def test_la_ricerca_non_manda_la_fen_sbagliata_all_analisi(monkeypatch, capsys):
    from orologic_modules import pgn_search

    def mai(*_a, **_k):
        raise AssertionError("l'analisi non doveva partire")

    monkeypatch.setattr(orologic_engine, "InitEngine", mai)
    monkeypatch.setattr(orologic_engine, "AnalisiAutomatica", mai)
    monkeypatch.setattr(orologic_engine, "AnalyzeGame", mai)
    for automatica in (True, False, None):
        pgn_search._avvia_analisi(_con_la_fen(FEN_SBAGLIATA), automatica=automatica)
        assert AVVISO_DELLA_FEN in capsys.readouterr().out


def test_easyfish_non_apre_la_fen_che_non_si_legge(finestra, monkeypatch):
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=_con_la_fen(FEN_SBAGLIATA)))
    assert pompa(lambda: not finestra.nucleo.is_alive())
    testo = finestra.area.GetValue()
    assert AVVISO_DELLA_FEN in testo
    assert "Benvenuto in Easyfish" not in testo
    assert finestra.errori_mostrati == []


@pytest.mark.parametrize("comando", [".pa", ".pg"])
def test_pa_e_pg_con_la_fen_sbagliata_lasciano_la_partita_aperta(finestra, monkeypatch, comando):
    """Con .pa Easyfish salvava la partita aperta e poi cadeva costruendo la
    scacchiera di quella nuova: ora la rifiuta prima di tutto."""
    game = partita()
    monkeypatch.setattr(orologic_engine, "ENGINE", object())
    salvate = []
    monkeypatch.setattr(easyfish_app, "SaveGameToFile", lambda g: salvate.append(g) or True)
    sbagliata = _con_la_fen(FEN_SBAGLIATA)
    monkeypatch.setattr(easyfish_app, "ScegliPartitaDallaCartella", lambda: sbagliata)
    monkeypatch.setattr(easyfish_app, "PastePGNFromClipboard", lambda: (sbagliata, False))
    finestra.avvia_il_nucleo(lambda: easyfish_app.run(partita=game))
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    _premi(finestra, "_Bella\r")
    assert pompa(lambda: compat_chess.leggi_commento(game.end()) == "Bella")
    _premi(finestra, comando + "\r")
    assert pompa(lambda: AVVISO_DELLA_FEN in finestra.area.GetValue())
    assert pompa(lambda: finestra.attesa.tipo == "area" and finestra.attesa.gioco)
    assert salvate == []
    assert len(finestra.fornitore()["board"].move_stack) == 5
    _premi(finestra, ".\r")
    assert pompa(lambda: not finestra.nucleo.is_alive())
    assert salvate == [game]
    assert finestra.errori_mostrati == []
