# Orologic, prove della finestra dei tag PGN di Easyfish.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Gabriele, 30 novembre 2026: nella finestra .pt di Easyfish apre la
finestra Tag PGN, con l'elenco completo dei tag nelle caselle di Windows.
Spazio mette e toglie, ma non i sette obbligatori; Invio chiede il valore,
e su un tag non inserito prima lo inserisce; Annulla non cambia niente, OK
salva. ECO, Opening, Variation e SubVariation non ci sono: li calcola
Easyfish quando salva, con le aperture di Lichess. Le partite nuove hanno
Annotator, come quelle arbitrate e quelle col motore."""

import io

import chess
import chess.pgn
import pytest
import wx
from conftest import pompa

from orologic_modules import (
    board_utils,
    compat_chess,
    dialoghi,
    finestra_tag,
    strato,
    version,
)
from orologic_modules.easyfish import easyfish_app, pgn_handler, posizione

PARTITA = (
    '[Event "Rapid Roma"]\n[Site "Roma"]\n[Date "2026.11.30"]\n[Round "4"]\n'
    '[White "Romano, Michele"]\n[Black "Battaglia, Gabriele"]\n[Result "0-1"]\n'
    '[Annotator "Orologic"]\n[ECO "B20"]\n[Opening "Sicilian Defense"]\n[LichessURL "https://lichess.org/abc"]\n\n'
    "1. e4 c5 *"
)


def partita(testo=PARTITA):
    return chess.pgn.read_game(io.StringIO(testo))


# L'elenco e i valori.


def test_le_voci_dell_elenco():
    voci = finestra_tag.voci_della_partita(partita().headers)
    tag = [voce.tag for voce in voci]
    # Prima l'elenco completo, poi i tag in piu' della partita; ECO e Opening
    # li calcola Easyfish, e non ci sono.
    assert tag == [*finestra_tag.TAG_DELL_ELENCO, "LichessURL"]
    assert tag[:7] == ["Event", "Site", "Date", "Round", "White", "Black", "Result"]
    assert not set(finestra_tag.TAG_DI_OROLOGIC) & set(tag)
    for nome in ("TimeControl", "Annotator", "WhiteFideId", "BlackTeam", "WhiteUSCF", "Mode"):
        assert nome in tag
    inserite = {voce.tag: voce.valore for voce in voci if voce.inserita}
    assert inserite == {
        "Event": "Rapid Roma", "Site": "Roma", "Date": "2026.11.30", "Round": "4", "White": "Romano, Michele",
        "Black": "Battaglia, Gabriele", "Result": "0-1", "Annotator": "Orologic", "LichessURL": "https://lichess.org/abc",
    }


def test_la_riga_dell_elenco():
    voci = {voce.tag: voce for voce in finestra_tag.voci_della_partita(partita().headers)}
    assert finestra_tag.riga(voci["Event"]) == "Event: Rapid Roma"
    assert finestra_tag.riga(voci["TimeControl"]) == "TimeControl"


@pytest.mark.parametrize(
    ("tag", "testo", "atteso"),
    [
        ("Result", "1-0", "1-0"),
        ("Result", " 1/2-1/2 ", "1/2-1/2"),
        ("Date", "2026.11.??", "2026.11.??"),
        ("EventDate", "2026.??.??", "2026.??.??"),
        ("WhiteElo", "2400", "2400"),
        ("White", "mario rossi", "Mario Rossi"),
        ("White", "McDonald, Neil", "McDonald, Neil"),
        ("TimeControl", "  600+5 ", "600+5"),
        ("TimeControl", "", "?"),
        ("Date", "", "????.??.??"),
        ("Result", "", "*"),
        # R188: l'Elo sconosciuto, che la finestra stessa propone.
        ("WhiteElo", "?", "?"),
        ("BlackElo", "-", "-"),
    ],
)
def test_i_valori_buoni(tag, testo, atteso):
    assert finestra_tag.controlla(tag, testo) == (atteso, None)


@pytest.mark.parametrize(
    ("tag", "testo"),
    [
        ("Result", "2-0"), ("Date", "30/11/2026"), ("UTCDate", "2026.1.3"), ("BlackElo", "2400a"), ("WhiteElo", "24²"),
        # R189: una regola sola con la ricerca PGN, e mese e giorno veri.
        ("Date", "202?.11.30"), ("Date", "2026.13.01"), ("EventDate", "2026.02.32"), ("Date", "2026.00.10"),
        # R182: rompevano il file salvato.
        ("Event", 'Memorial "Mario Rossi"'), ("Site", "Circolo\\"), ("Event", "Girone { 3"), ("Annotator", "fine}"),
    ],
)
def test_i_valori_sbagliati(tag, testo):
    valore, motivo = finestra_tag.controlla(tag, testo)
    assert valore is None and motivo


def test_applica_mette_toglie_e_dice_se_cambia():
    game = partita()
    voci = {voce.tag: voce for voce in finestra_tag.voci_della_partita(game.headers)}
    assert not finestra_tag.applica(game.headers, list(voci.values()))
    voci["TimeControl"].inserita, voci["TimeControl"].valore = True, "600+5"
    voci["Annotator"].inserita = False
    voci["Event"].valore = "Rapid Roma 2026"
    assert finestra_tag.applica(game.headers, list(voci.values()))
    assert game.headers["TimeControl"] == "600+5" and game.headers["Event"] == "Rapid Roma 2026"
    assert "Annotator" not in game.headers
    # Quelli che calcola Easyfish restano come sono.
    assert game.headers["ECO"] == "B20" and game.headers["LichessURL"] == "https://lichess.org/abc"


# La finestra.


class Prova:
    """La finestra aperta senza ShowModal, coi valori da scrivere in coda:
    risposte e' la fila di quello che la casella restituisce, None per
    Annulla."""

    def __init__(self, game):
        self.risposte = []
        self.domande = []
        self.detti = []
        self.suoni = []
        self.dialogo = finestra_tag.FinestraTag(None, game, self.chiedi, self.detti.extend)
        self.dialogo.Show()
        pompa(lambda: False, 0.05)

    def chiedi(self, _genitore, titolo, domanda, valore):
        self.domande.append((titolo, domanda, valore))
        return self.risposte.pop(0)

    def riga(self, tag):
        indice = self.indice(tag)
        return self.dialogo.elenco.GetItemText(indice), self.dialogo.elenco.IsItemChecked(indice)

    def indice(self, tag):
        return [voce.tag for voce in self.dialogo.voci].index(tag)


@pytest.fixture
def aperta(app, monkeypatch):
    prove = []

    def apri(game):
        prova = Prova(game)
        prove.append(prova)
        return prova

    suoni = []
    monkeypatch.setattr(finestra_tag, "suona", suoni.append)
    yield apri, suoni
    for prova in reversed(prove):
        prova.dialogo.Destroy()
    pompa(lambda: False, 0.05)


def test_la_finestra_mostra_l_elenco_con_le_caselle(aperta):
    apri, _suoni = aperta
    prova = apri(partita())
    elenco = prova.dialogo.elenco
    assert prova.dialogo.GetTitle() == "Tag PGN"
    assert elenco.GetName() == "Tag della partita"
    assert elenco.HasCheckBoxes()
    assert elenco.GetItemCount() == len(finestra_tag.TAG_DELL_ELENCO) + 1
    assert prova.riga("Event") == ("Event: Rapid Roma", True)
    assert prova.riga("TimeControl") == ("TimeControl", False)
    assert prova.riga("LichessURL") == ("LichessURL: https://lichess.org/abc", True)
    assert elenco.GetFirstSelected() == 0
    pulsanti = {figlio.GetId(): figlio.GetLabel() for figlio in prova.dialogo.GetChildren()[0].GetChildren() if isinstance(figlio, wx.Button)}
    assert pulsanti == {wx.ID_OK: "&OK", wx.ID_CANCEL: "&Annulla"}


def test_spazio_mette_e_toglie_ma_non_gli_obbligatori(aperta):
    apri, suoni = aperta
    prova = apri(partita())
    elenco = prova.dialogo.elenco
    # Il tag messo senza valore prende quello di sconosciuto.
    elenco.CheckItem(prova.indice("TimeControl"), True)
    pompa(lambda: False, 0.05)
    assert prova.riga("TimeControl") == ("TimeControl: ?", True)
    elenco.CheckItem(prova.indice("Annotator"), False)
    pompa(lambda: False, 0.05)
    assert prova.riga("Annotator") == ("Annotator: Orologic", False)
    # Un obbligatorio resta: il no e la ragione.
    elenco.CheckItem(prova.indice("Event"), False)
    assert pompa(lambda: elenco.IsItemChecked(prova.indice("Event")))
    assert suoni == ["no"] and "Event" in prova.detti[-1]


def test_invio_chiede_il_valore_e_lo_controlla(aperta):
    apri, suoni = aperta
    prova = apri(partita())
    prova.risposte = ["Rapid Roma 2026"]
    prova.dialogo.attiva(prova.indice("Event"))
    assert prova.domande == [("Tag PGN", "Event: ", "Rapid Roma")]
    assert prova.riga("Event") == ("Event: Rapid Roma 2026", True)
    # Un risultato sbagliato: il no, e la casella si riapre con quello che si
    # era scritto e la ragione nell'etichetta, che NVDA legge sempre.
    prova.risposte = ["2-0", "1-0"]
    prova.dialogo.attiva(prova.indice("Result"))
    _valore, motivo = finestra_tag.controlla("Result", "2-0")
    assert suoni == ["no"] and prova.detti == []
    assert prova.domande[-1] == ("Tag PGN", f"{motivo} Result: ", "2-0")
    assert prova.riga("Result") == ("Result: 1-0", True)
    assert prova.dialogo.risultato_confermato


def test_un_risultato_contro_il_matto_si_rifiuta(aperta):
    """R192: la finestra accettava un Result che contraddice una fine che
    chiude da sola, e al giro dopo Easyfish lo rimetteva in silenzio
    (decisione di Gabriele, 1 dicembre 2026). La triplice non conta."""
    apri, suoni = aperta
    matto = chess.pgn.read_game(io.StringIO("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# *"))
    prova = apri(matto)
    prova.risposte = ["1/2-1/2", "1-0"]
    prova.dialogo.attiva(prova.indice("Result"))
    assert suoni == ["no"]
    assert prova.domande[-1] == ("Tag PGN", "La partita finisce col matto: il risultato e' 1-0. Result: ", "1/2-1/2")
    assert prova.riga("Result") == ("Result: 1-0", True)
    ripetuta = chess.pgn.read_game(io.StringIO("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 *"))
    prova = apri(ripetuta)
    prova.risposte = ["1-0"]
    prova.dialogo.attiva(prova.indice("Result"))
    assert suoni == ["no"]
    assert prova.riga("Result") == ("Result: 1-0", True)


def _invio(dialogo):
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_RETURN)
    dialogo._tasto_dell_elenco(evento)


def test_invio_nell_elenco_e_la_sua_difesa(aperta):
    apri, _suoni = aperta
    prova = apri(partita())
    # L'Invio di .pt tenuto giu' arriva subito: non apre niente.
    _invio(prova.dialogo)
    assert prova.domande == []
    prova.dialogo.guardia.ultimo = 0
    prova.risposte = ["Rapid Roma"]
    prova.dialogo.elenco.Select(0)
    _invio(prova.dialogo)
    assert prova.domande == [("Tag PGN", "Event: ", "Rapid Roma")]
    # R195: il fuoco su Date e la selezione rimasta su Event, come dopo Ctrl
    # con le frecce: Invio apre il tag che NVDA ha letto.
    prova.dialogo.guardia.ultimo = 0
    prova.risposte = [None]
    prova.dialogo.elenco.Focus(prova.indice("Date"))
    assert prova.dialogo.elenco.GetFirstSelected() == 0
    _invio(prova.dialogo)
    assert prova.domande[-1][1] == "Date: "


def test_invio_su_un_tag_non_inserito_lo_inserisce(aperta):
    apri, _suoni = aperta
    prova = apri(partita())
    prova.risposte = ["600+5"]
    prova.dialogo.attiva(prova.indice("TimeControl"))
    assert prova.domande == [("Tag PGN", "TimeControl: ", "?")]
    assert prova.riga("TimeControl") == ("TimeControl: 600+5", True)
    # Annulla nella casella: il tag inserito da Invio torna fuori.
    prova.risposte = [None]
    prova.dialogo.attiva(prova.indice("WhiteElo"))
    assert prova.riga("WhiteElo") == ("WhiteElo", False)


def test_la_partita_cambia_solo_con_ok(aperta):
    apri, _suoni = aperta
    game = partita()
    prova = apri(game)
    prova.risposte = ["600+5"]
    prova.dialogo.attiva(prova.indice("TimeControl"))
    # Annulla: la partita non e' toccata, finche' non si conferma.
    assert "TimeControl" not in game.headers
    assert prova.dialogo.applica() == (True, False)
    assert game.headers["TimeControl"] == "600+5"


def test_modifica_con_annulla_non_cambia_niente(app, monkeypatch):
    monkeypatch.setattr(finestra_tag.FinestraTag, "ShowModal", lambda _self: wx.ID_CANCEL)
    game = partita()
    prima = dict(game.headers)
    assert finestra_tag.modifica(None, game, lambda *_a: None, lambda _r: None) == (False, False)
    assert dict(game.headers) == prima


def test_modifica_con_ok_scrive_i_tag(app, monkeypatch):
    """R226: il ramo OK di modifica non girava in nessuna prova. Qui la
    finestra vera, con Invio sul risultato e OK."""
    risposte = ["1-0"]

    def ok(dialogo):
        dialogo.attiva(next(i for i, voce in enumerate(dialogo.voci) if voce.tag == "Result"))
        return wx.ID_OK

    monkeypatch.setattr(finestra_tag.FinestraTag, "ShowModal", ok)
    game = partita()
    cambiata, confermato = finestra_tag.modifica(None, game, lambda *_argomenti: risposte.pop(0), lambda _righe: None)
    assert (cambiata, confermato) == (True, True)
    assert game.headers["Result"] == "1-0"


def test_dal_nucleo_e_nel_terminale(finestra, monkeypatch):
    aperte = []
    monkeypatch.setattr(finestra_tag, "modifica", lambda _genitore, game, _chiedi, _annuncia: (aperte.append(game), (True, False))[1])
    game = partita()
    esiti = []
    finestra.avvia_il_nucleo(lambda: esiti.append(strato.tag_pgn(game)))
    assert pompa(lambda: esiti == [(True, False)])
    assert aperte == [game]


def test_pt_nel_terminale_e_nella_finestra(monkeypatch):
    game = partita()
    domande = []
    dimenticati = []
    monkeypatch.setattr(easyfish_app, "AddingPGNTAGS", domande.append)
    monkeypatch.setattr(posizione, "dimentica_il_risultato", dimenticati.append)
    # Nel terminale le domande di sempre, che confermano anche il risultato.
    monkeypatch.setattr(strato, "tag_pgn", lambda _game: None)
    assert easyfish_app._tag_della_partita(game)
    assert domande == [game] and dimenticati == [game]
    # Nella finestra l'esito della finestra.
    monkeypatch.setattr(strato, "tag_pgn", lambda _game: (False, False))
    assert not easyfish_app._tag_della_partita(game)
    assert dimenticati == [game]
    monkeypatch.setattr(strato, "tag_pgn", lambda _game: (True, True))
    assert easyfish_app._tag_della_partita(game)
    assert dimenticati == [game, game]


def test_la_casella_del_valore_non_si_conferma_con_l_invio_che_la_apre(app):
    dialogo = dialoghi.FinestraValore(None, "Tag PGN", "Event: ", "Rapid Roma")
    chiusure = []
    dialogo.EndModal = chiusure.append
    try:
        invio = wx.CommandEvent(wx.wxEVT_TEXT_ENTER, dialogo.campo.GetId())
        dialogo.campo.ProcessWindowEvent(invio)
        assert chiusure == []
        dialogo.guardia.ultimo = 0
        dialogo.campo.ProcessWindowEvent(invio)
        assert chiusure == [wx.ID_OK]
    finally:
        dialogo.Destroy()


def test_la_scelta_non_si_conferma_con_l_invio_che_la_apre(app):
    """R223: la finestra delle scelte non aveva la difesa dall'Invio tenuto
    giu': dalle impostazioni si confermava e si riapriva in giro, e sulla
    promozione confermava la donna. Dopo un altro tasto l'Invio vale."""
    dialogo = dialoghi.FinestraScelta(None, "Promozione", ["Donna", "Torre"])
    chiusure = []
    dialogo.EndModal = chiusure.append

    def tasto(codice):
        evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        evento.SetKeyCode(codice)
        evento.SetEventObject(dialogo.lista)
        dialogo._tasto(evento)

    try:
        tasto(wx.WXK_RETURN)
        assert chiusure == []
        tasto(wx.WXK_DOWN)
        tasto(wx.WXK_RETURN)
        assert chiusure == [wx.ID_OK]
    finally:
        dialogo.Destroy()


def test_dopo_un_altro_tasto_l_invio_conferma_subito(app):
    """R193: la guardia contava solo il tempo, e chi apriva la casella,
    scriveva una cifra e Invio in fretta restava nella casella senza un
    segnale. Dopo un tasto diverso da Invio, l'Invio vale subito."""
    dialogo = dialoghi.FinestraValore(None, "Impostazioni", "Secondi: ", "5")
    chiusure = []
    dialogo.EndModal = chiusure.append
    try:
        tasto = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        tasto.SetKeyCode(ord("3"))
        dialogo._tasto(tasto)
        dialogo.campo.ProcessWindowEvent(wx.CommandEvent(wx.wxEVT_TEXT_ENTER, dialogo.campo.GetId()))
        assert chiusure == [wx.ID_OK]
    finally:
        dialogo.Destroy()


# La partita nuova e il salvataggio.


def test_le_partite_nuove_hanno_annotator():
    game, _nodo = pgn_handler.InitNewPGN(chess.Board())
    assert game.headers["Annotator"] == f"Orologic V{version.VERSION} by {version.PROGRAMMER}"


def _voce(eco, opening, mosse, variation="", sub=""):
    board = chess.Board()
    for san in mosse.split():
        board.push_san(san)
    return {"eco": eco, "opening": opening, "variation": variation, "subvariation": sub, "moves": mosse.split(), "fen": board.epd(), "ply": len(mosse.split())}


NAJDORF = "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6"
DB = {}
for _v in (
    _voce("B20", "Sicilian Defense", "e4 c5"),
    _voce("B90", "Sicilian Defense", NAJDORF, "Najdorf Variation"),
    _voce("B90", "Sicilian Defense", NAJDORF + " Be3", "Najdorf Variation", "English Attack"),
):
    DB.setdefault(_v["fen"], []).append(_v)


def test_il_salvataggio_di_easyfish_scrive_l_apertura(monkeypatch):
    monkeypatch.setattr(board_utils, "LoadEcoDatabaseWithFEN", lambda _nome="eco.pgn": DB)
    salvate = []
    monkeypatch.setattr(pgn_handler, "salva_la_partita", lambda game: (salvate.append(dict(game.headers)), "file.pgn")[1])
    # Le intestazioni vecchie che la voce non ha se ne vanno.
    game = chess.pgn.read_game(io.StringIO('[White "A"]\n[Black "B"]\n[SubVariation "Vecchia"]\n\n1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. h3 *'))
    assert pgn_handler.SaveGameToFile(game)
    assert {tag: salvate[0].get(tag) for tag in board_utils.TAG_DELL_APERTURA} == {
        "ECO": "B90", "Opening": "Sicilian Defense", "Variation": "Najdorf Variation", "SubVariation": None,
    }
    # Una partita da una posizione di studio resta com'e'.
    studio = chess.pgn.read_game(io.StringIO('[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/8/4K3 w - - 0 1"]\n[ECO "A00"]\n\n1. Kd2 *'))
    assert pgn_handler.SaveGameToFile(studio)
    assert salvate[1]["ECO"] == "A00"


def test_ok_senza_toccare_niente_non_cambia_i_tag_vuoti():
    """R191: un tag facoltativo col valore vuoto, come [WhiteElo ""], che
    due archivi di Gabriele hanno a migliaia, diventava il punto di domanda,
    e OK senza toccare niente segnava la partita come cambiata."""
    game = chess.pgn.read_game(io.StringIO('[White "A"]\n[Black "B"]\n[WhiteElo ""]\n[BlackElo ""]\n[Mio ""]\n\n1. e4 *'))
    prima = dict(game.headers)
    assert not finestra_tag.applica(game.headers, finestra_tag.voci_della_partita(game.headers))
    assert dict(game.headers) == prima


def test_una_graffa_in_un_tag_non_rompe_il_file():
    """R182: format_pgn_comments passava anche sulle intestazioni, e una
    graffa nel valore di un tag spezzava la riga: la partita salvata non si
    rileggeva piu'. I commenti delle mosse restano su righe loro."""
    game = chess.pgn.read_game(io.StringIO('[Event "Girone { 3"]\n[Site "x}"]\n\n1. e4 { buona } e5 { anche } *'))
    testo = board_utils.format_pgn_comments(str(game))
    assert '[Event "Girone { 3"]' in testo.splitlines()
    assert "{\nbuona\n}" in testo and "{\nanche\n}" in testo
    riletta = chess.pgn.read_game(io.StringIO(testo))
    assert riletta.headers["Event"] == "Girone { 3"
    assert [m.uci() for m in riletta.mainline_moves()] == ["e2e4", "e7e5"]
    assert compat_chess.leggi_commento(riletta.variations[0]).strip() == "buona"


def test_le_domande_del_terminale_rifiutano_i_caratteri_che_rompono_il_file(monkeypatch):
    """R182 nel terminale: la domanda si ripete finche' il valore non ha
    virgolette, barra rovesciata o graffe."""
    risposte = iter(['Memorial "Rossi"', "Memorial Rossi"])
    monkeypatch.setattr(pgn_handler, "dgt", lambda **_domanda: next(risposte))
    detti = []
    monkeypatch.setattr("builtins.print", lambda *a, **_k: detti.append(" ".join(map(str, a))))
    assert pgn_handler._chiedi_il_tag(prompt="Evento: ", default="?") == "Memorial Rossi"
    assert detti == ["Nel valore non possono stare le virgolette doppie, la barra rovesciata e le parentesi graffe."]


def test_la_data_sconosciuta_resta_sconosciuta(monkeypatch):
    """R190: il salvataggio metteva la data di oggi al posto di quella
    sconosciuta, anche tolta di proposito nella finestra Tag (decisione di
    Gabriele, 1 dicembre 2026)."""
    from orologic_modules import game_flow

    scritti = []
    monkeypatch.setattr(game_flow, "salva_pgn_partita", lambda testo, _nome, **_opzioni: scritti.append(testo) or "file.pgn")
    game = chess.pgn.read_game(io.StringIO('[Date "????.??.??"]\n\n1. e4 *'))
    assert pgn_handler.salva_la_partita(game) == "file.pgn"
    assert '[Date "????.??.??"]' in scritti[0]


def test_plycount_si_conta_e_nic_se_ne_va(monkeypatch):
    """R194: PlyCount restava quello di quando la partita era stata aperta,
    e NIC, dell'apertura di prima, restava accanto a quella nuova; dalla
    finestra Tag non si vedono."""
    monkeypatch.setattr(board_utils, "LoadEcoDatabaseWithFEN", lambda _nome="eco.pgn": DB)
    salvate = []
    monkeypatch.setattr(pgn_handler, "salva_la_partita", lambda game: (salvate.append(dict(game.headers)), "file.pgn")[1])
    game = chess.pgn.read_game(io.StringIO('[PlyCount "2"]\n[NIC "SI 14"]\n\n1. e4 c5 2. Nf3 d6 3. d4 cxd4 *'))
    assert pgn_handler.SaveGameToFile(game)
    assert salvate[0]["PlyCount"] == "6" and "NIC" not in salvate[0]
    # Una partita senza PlyCount non lo riceve.
    assert pgn_handler.SaveGameToFile(chess.pgn.read_game(io.StringIO("1. e4 *")))
    assert "PlyCount" not in salvate[1]


def test_metti_l_apertura():
    game = chess.pgn.read_game(io.StringIO("1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Be3 *"))
    assert board_utils.metti_l_apertura(game, DB)
    assert game.headers["SubVariation"] == "English Attack"
    assert not board_utils.metti_l_apertura(chess.pgn.read_game(io.StringIO("1. a3 *")), DB)
