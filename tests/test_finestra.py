# Orologic, prove della finestra (tappa T2 della GUI).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""La finestra con l'area unica: il terminale imitato, la faccia dello
strato, e poi la finestra vera, sul desktop nascosto di conftest.py, con un
nucleo finto e infine con Orologic intero. La voce e' sostituita da un
registro: niente sintesi, niente braille, niente suoni."""

import threading
import time

import pytest
from conftest import attiva, pompa, righe_dell_area
from GBUtils import dgt, key

from orologic_modules import game_flow, strato
from orologic_modules.finestra import FacciaFinestra, Terminale

# Il terminale imitato.


def test_il_terminale_chiude_le_righe_e_riscrive():
    terminale = Terminale()
    assert terminale.applica("uno\ndue") == ["uno"]
    assert terminale.visibile() == "due"
    assert terminale.applica("\rtre") == []
    assert terminale.visibile() == "tre"


def test_il_terminale_imita_pulisci_riga_e_il_cursore_dopo_la_mossa():
    terminale = Terminale()
    terminale.applica("1. e4 Nf 04:59 0%")
    terminale.applica("\r" + " " * 299 + "\r")
    assert terminale.visibile() == ""
    terminale.applica("1. e4  04:58 0%" + "\b" * 9)
    assert terminale.visibile() == "1. e4  04:58 0%"
    assert terminale.colonna == 6
    terminale.applica("N")
    assert terminale.visibile() == "1. e4 N04:58 0%"


def test_il_backspace_del_ciclo_d_attesa():
    terminale = Terminale()
    terminale.applica("> Nf3\b \b")
    assert terminale.visibile() == "> Nf"
    assert terminale.colonna == 4


# La faccia, senza finestra.


def _testo(faccia):
    """Il testo messo in fila, senza le attese della plancia."""
    return [(testo, causa) for testo, causa in faccia.prendi_il_testo() if isinstance(testo, str)]


def test_leggi_riga_fa_l_eco_cancella_e_svuota():
    faccia = FacciaFinestra()
    for tasto in ["a", "b", "\x08", "c", "\x1b", "d", "e", "\r"]:
        faccia.premi(tasto)
    assert faccia.leggi_riga() == "de"
    pezzi = _testo(faccia)
    assert "".join(testo for testo, _causa in pezzi) == "ab\b \bc\b \b\b \bde\n"
    assert all(causa == "eco" for testo, causa in pezzi if testo != "\n")
    assert pezzi[-1] == ("\n", "tasto")


def test_leggi_riga_senza_eco_per_le_password():
    faccia = FacciaFinestra()
    for tasto in "segreto\r":
        faccia.premi(tasto)
    assert faccia.leggi_riga(eco=False) == "segreto"
    assert [testo for testo, _causa in _testo(faccia)] == ["\n"]


def test_la_sorgente_di_key_scade_e_risponde():
    faccia = FacciaFinestra()
    inizio = time.monotonic()
    assert faccia.tasto_per_key(0.2) is None
    assert time.monotonic() - inizio < 1.0
    faccia.premi("x")
    assert faccia.tasto_per_key(None) == "x"
    faccia.scrivi("risposta")
    assert _testo(faccia) == [("risposta", "tasto")]


def test_l_eco_dei_cicli_dura_poco():
    faccia = FacciaFinestra()
    faccia.premi("N")
    assert faccia.getwch() == "N"
    faccia.scrivi("N")
    time.sleep(0.05)
    faccia.scrivi("rinfresco")
    assert _testo(faccia) == [("N", "eco"), ("rinfresco", None)]


def test_la_chiusura_interrompe_ogni_lettura():
    faccia = FacciaFinestra()
    faccia.chiudi()
    for lettura in (faccia.kbhit, faccia.getwch, faccia.leggi_riga, lambda: faccia.tasto_per_key(None)):
        with pytest.raises(KeyboardInterrupt):
            lettura()


# La finestra, con un nucleo finto.


def test_un_nucleo_finto_nella_finestra(finestra):
    """print, dgt, key e il ciclo d'attesa dell'arbitraggio, tutti dalla
    stessa area; gli annunci senza l'eco."""
    esiti = {}

    def nucleo():
        print("Benvenuto nella prova.")
        esiti["nome"] = dgt("Come ti chiami? ")
        esiti["tasto"] = key("Premi un tasto: ")
        print(f"Ciao {esiti['nome']}, hai premuto {esiti['tasto']}.")
        stato = type("Stato", (), {"flag_fallen": False, "ignore_clock": False, "refresh_interval": 0, "vista_ferma": False})()
        esiti["mossa"] = game_flow.async_arbitration_input(stato, lambda: "1. e4 ")
        print("Fine della prova.")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: "Come ti chiami?" in finestra.area.GetValue())
    for tasto in "Gabry\r":
        finestra.faccia.premi(tasto)
    assert pompa(lambda: "Premi un tasto:" in finestra.area.GetValue())
    finestra.faccia.premi("x")
    assert pompa(lambda: righe_dell_area(finestra)[-1].startswith("1. e4"))
    for tasto in "Nf3\r":
        finestra.faccia.premi(tasto)
    assert pompa(lambda: not finestra.nucleo.is_alive() and "Fine della prova." in finestra.area.GetValue())
    assert esiti == {"nome": "Gabry", "tasto": "x", "mossa": "Nf3"}
    # key non fa l'eco del tasto, come nel terminale: la risposta continua
    # la riga del prompt.
    assert righe_dell_area(finestra)[:5] == [
        "Benvenuto nella prova.",
        "Come ti chiami? Gabry",
        "Premi un tasto: Ciao Gabry, hai premuto x.",
        "1. e4 Nf3",
        "Fine della prova.",
    ]
    # Si dice il nuovo, mai l'eco di cio' che si scrive, che NVDA dice da
    # se'; di una riga che continua il prompt, solo la parte nuova; la
    # risposta a un tasto interrompe la voce.
    assert finestra.sintesi.detti == [
        ("Benvenuto nella prova.", False),
        ("Come ti chiami?", False),
        ("Premi un tasto:", True),
        ("Ciao Gabry, hai premuto x.", True),
        ("1. e4", False),
        ("Fine della prova.", True),
    ]


def test_chi_rilegge_piu_su_non_viene_spostato(finestra):
    via = threading.Event()

    def nucleo():
        print("Prima riga.")
        print("Seconda riga.")
        via.wait(10)
        print("Terza riga.")
        key("Ancora un tasto: ")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: "Seconda riga." in finestra.area.GetValue())
    finestra._vai(0, 3)
    via.set()
    assert pompa(lambda: "Ancora un tasto:" in finestra.area.GetValue())
    assert finestra._riga_e_colonna() == (0, 3)
    finestra._manda("z")
    assert finestra._riga_e_colonna()[0] == len(finestra.righe)
    assert pompa(lambda: not finestra.nucleo.is_alive())


def test_la_chiusura_ferma_il_nucleo(finestra):
    def nucleo():
        while True:
            key("Aspetto per sempre: ")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: "Aspetto per sempre:" in finestra.area.GetValue())
    finestra.faccia.chiudi()
    assert pompa(lambda: not finestra.nucleo.is_alive(), 3)


def test_lo_strato_e_collegato_alla_finestra(finestra):
    assert strato.faccia() is finestra.faccia


# Orologic intero, nella finestra.


def test_orologic_parte_e_si_chiude_nella_finestra(finestra, monkeypatch):
    """Il motore vero non parte, e con lui nessun controllo in rete degli
    aggiornamenti di Stockfish: la prova non deve toccare niente fuori."""
    import orologic
    from orologic_modules import engine

    monkeypatch.setattr(engine, "InitEngine", lambda: False)
    finestra.avvia_il_nucleo(lambda: orologic.esegui(con_la_finestra=True))
    # Il menu principale e' nella plancia, non nell'area.
    assert pompa(lambda: finestra.attesa.tipo == "menu", 30)
    assert "Esci" not in finestra.area.GetValue()
    attiva(finestra, ".: Esci")
    assert pompa(lambda: "Premi un tasto per uscire" in finestra.area.GetValue(), 15)
    testo = finestra.area.GetValue()
    assert "Benvenuto, sono Orologic" in testo
    assert "Arrivederci da Orologic" in testo
    assert any("Arrivederci da Orologic" in detto for detto in finestra.sintesi.testi())
    # Nella finestra l'invito al caffe' non c'e': sta in un menu.
    finestra.faccia.premi("x")
    assert pompa(lambda: not finestra.nucleo.is_alive(), 10)
    # Finito il nucleo, la finestra si chiude da sola.
    assert pompa(lambda: not finestra, 2)


# R140: la finestra.


def test_l_errore_dopo_alt_f4_resta_da_leggere(finestra, monkeypatch):
    """R140: dopo Alt+F4, se il nucleo moriva con un'eccezione, la finestra
    dell'errore veniva distrutta cento millesimi dopo essere nata."""
    import os
    import types

    from orologic_modules import dialoghi, strato
    from orologic_modules import finestra as modulo_finestra

    monkeypatch.setattr(os, "_exit", lambda _codice: None)
    monkeypatch.setattr(finestra, "mostra_l_errore", types.MethodType(modulo_finestra.Finestra.mostra_l_errore, finestra))
    durante = []

    def da_leggere(genitore, titolo, righe, *_altro):
        # Come un ciclo modale: gli eventi girano, e la chiusura con loro.
        pompa(lambda: False, 0.6)
        durante.append(bool(genitore))

    monkeypatch.setattr(dialoghi, "da_leggere", da_leggere)

    def corpo():
        try:
            strato.getwch()
        except KeyboardInterrupt:
            raise RuntimeError("guasto alla chiusura") from None

    finestra.avvia_il_nucleo(corpo)
    assert pompa(lambda: finestra.attesa.tipo is not None or finestra.nucleo.is_alive(), 2)
    finestra.Close()
    assert pompa(lambda: durante, 10)
    assert durante == [True]


def test_un_pezzo_di_applica_che_cade_non_ferma_gli_altri(finestra, monkeypatch):
    """R140: _senza_cadere proteggeva solo due pezzi di _applica, e un errore
    negli altri lasciava indietro quello che veniva dopo, come l'attesa del
    nucleo."""
    from orologic_modules import finestra as modulo_finestra

    cadute = []

    def mostra(*_argomenti):
        cadute.append(1)
        raise RuntimeError("guasto di prova")

    monkeypatch.setattr(finestra, "_mostra_nella_forma", mostra)
    attesa = modulo_finestra.Attesa("sino", prompt="Va bene?")
    monkeypatch.setattr(finestra.faccia, "prendi_il_testo", lambda: [("una riga\n", None), (attesa, None)])
    finestra._applica()
    assert cadute and finestra.attesa is attesa


def test_due_dialoghi_fratelli_si_chiudono_dal_piu_recente(monkeypatch):
    """R140: con due dialoghi modali fratelli la chiusura andava prima a
    quello esterno, che wx non chiude se il suo ciclo non e' quello attivo,
    e il giro non finiva."""
    from orologic_modules import dialoghi

    chiusi = []

    class Dialogo:
        def __init__(self, nome):
            self.nome = nome

        def EndModal(self, _codice):
            chiusi.append(self.nome)

    primo, secondo = Dialogo("primo"), Dialogo("secondo")
    monkeypatch.setattr(dialoghi, "modali_sopra", lambda _finestra: [primo, secondo])
    monkeypatch.setattr(dialoghi, "discende", lambda _finestra, _antenato: False)
    monkeypatch.setattr(dialoghi.wx, "CallLater", lambda *_argomenti: None)
    gia_chiusi = []
    assert dialoghi.chiudi_i_modali_sopra(object(), gia_chiusi, lambda: None)
    assert chiusi == ["secondo"]
    assert dialoghi.chiudi_i_modali_sopra(object(), gia_chiusi, lambda: None)
    assert chiusi == ["secondo", "primo"]


def test_eco_si_carica_senza_scambiare_lo_schermo_di_tutti(finestra, monkeypatch):
    """R140: due redirect_stdout erano rimasti sul percorso della finestra,
    col meccanismo di R84: scambiavano sys.stdout di tutti i fili. Nella
    finestra la raccolta e' del solo filo che chiama."""
    import contextlib

    from orologic_modules import aperture, archivio_pgn

    def vietato(*_argomenti):
        raise AssertionError("redirect_stdout scambia lo schermo di tutti i fili")

    monkeypatch.setattr(contextlib, "redirect_stdout", vietato)
    assert aperture.carica() is not None
    assert archivio_pgn.carica_le_aperture() is not None


def test_la_voce_che_si_importa_non_zittisce_il_nucleo(finestra):
    """R84: il primo import delle librerie della voce zittiva lo schermo di
    tutti i fili, e le righe che il nucleo scriveva intanto si perdevano; la
    finestra le importava in anticipo per evitarlo. Dalla V319 di GBUtils,
    GBsintesi 1.0.7, il silenzio e' del solo filo che importa, e l'anticipo
    non c'e' piu' (issue 65 di GBUtils)."""
    import sys

    import GBsintesi

    from orologic_modules import finestra as modulo

    assert not hasattr(modulo, "_prepara_le_uscite_della_voce")
    dentro, esci, scritta = threading.Event(), threading.Event(), threading.Event()
    visti = {}

    def voce():
        # Come il primo import della voce: zittito, e scrive in console.
        with GBsintesi._console_muta():
            print("Riga della libreria.")
            dentro.set()
            scritta.wait(10)
            visti["durante"] = sys.stdout
            esci.wait(10)

    def nucleo():
        dentro.wait(10)
        print("Riga del nucleo.")
        scritta.set()

    filo = threading.Thread(target=voce, name="voce di prova", daemon=True)
    filo.start()
    finestra.avvia_il_nucleo(nucleo)
    try:
        assert pompa(lambda: "Riga del nucleo." in finestra.area.GetValue())
    finally:
        scritta.set()
        esci.set()
        filo.join(10)
    assert "Riga della libreria." not in finestra.area.GetValue()
    # Durante il silenzio c'era il filtro di GBsintesi; dopo, lo schermo
    # della finestra e' tornato al suo posto.
    assert not isinstance(visti["durante"], modulo.UscitaFinestra)
    assert isinstance(sys.stdout, modulo.UscitaFinestra)


def test_l_analisi_del_navigatore_si_ferma_alla_chiusura(monkeypatch):
    """R140: chiuso il navigatore, l'analisi continuava sul motore fino a
    1800 secondi."""
    import threading
    import time

    import chess.engine

    from orologic_modules import engine as orologic_engine
    from orologic_modules import finestra_navigatore

    fermate = []

    class Corsa:
        def __init__(self):
            self.finita = threading.Event()
            self.multipv = []

        def __enter__(self):
            return self

        def __exit__(self, *_errore):
            self.stop()
            return False

        def wait(self):
            self.finita.wait(30)

        def stop(self):
            fermate.append(1)
            self.finita.set()

    class Motore:
        def __init__(self):
            self.id = {"name": "Finto"}

        def analysis(self, *_argomenti, **_opzioni):
            return Corsa()

    monkeypatch.setattr(orologic_engine, "ENGINE", Motore())
    ferma = threading.Event()
    threading.Timer(0.3, ferma.set).start()
    inizio = time.monotonic()
    finestra_navigatore.analisi_fermabile(ferma).analyse(chess.Board(), chess.engine.Limit(time=1800), multipv=1)
    assert time.monotonic() - inizio < 5 and fermate


def _messaggio_vero(controllo, messaggio, tasto, *modificatori):
    """Un messaggio di tastiera di Windows mandato al controllo, col filo
    che tiene premuti i modificatori: lo stato dei tasti e' quello del solo
    filo delle prove, e la tastiera vera non si tocca."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    stato = (ctypes.c_ubyte * 256)()
    user32.GetKeyboardState(stato)
    prima = bytes(stato)
    codici = {"alt": 0x12, "ctrl": 0x11}
    for modificatore in modificatori:
        stato[codici[modificatore]] = 0x80
    user32.SetKeyboardState(stato)
    try:
        parametro = 1 | (user32.MapVirtualKeyW(tasto, 0) << 16) | (0x20000000 if "alt" in modificatori else 0)
        user32.SendMessageW(controllo.GetHandle(), messaggio, tasto, parametro)
        if messaggio in (0x0100, 0x0104):
            carattere = {0x20: " "}.get(tasto)
            if carattere and "ctrl" in modificatori:
                user32.SendMessageW(controllo.GetHandle(), 0x0102, ord(carattere), parametro)
    finally:
        ripristino = (ctypes.c_ubyte * 256).from_buffer_copy(prima)
        user32.SetKeyboardState(ripristino)
    pompa(lambda: False, 0.1)


def test_alt_x_e_ctrl_spazio_non_cambiano_l_area(finestra):
    """R155: nell'area restavano due tasti che cambiano il testo alle
    spalle del nucleo: Alt+X, che trasforma in carattere il codice
    esadecimale prima del cursore, e e4 diventa a con la dieresi, e
    Ctrl+Spazio, che inserisce uno spazio. Ora l'area ha l'elenco dei tasti
    permessi. Coi messaggi veri di Windows, non con eventi finti di wx."""
    import wx

    finestra.area.SetValue("La mossa e4")
    finestra.area.SetFocus()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.area, 2)
    finestra.area.SetInsertionPointEnd()
    _messaggio_vero(finestra.area, 0x0104, ord("X"), "alt")
    assert finestra.area.GetValue() == "La mossa e4"
    _messaggio_vero(finestra.area, 0x0100, 0x20, "ctrl")
    assert finestra.area.GetValue() == "La mossa e4"


def test_ctrl_tab_e_maiusc_ins_del_tastierino_non_cambiano_l_area(finestra, monkeypatch):
    """R171, residuo di R155: l'elenco dei tasti permessi lasciava passare
    Ctrl+Tab, che scrive una tabulazione nell'area, e Maiusc+Ins del
    tastierino col blocco numerico spento, che incolla dagli appunti nel
    controllo senza passare dal nucleo. Ctrl+Tab col messaggio vero di
    Windows; Maiusc+Ins con l'evento di wx, perche' col messaggio vero il
    controllo leggerebbe gli appunti veri: qui l'incolla di Orologic e'
    sostituito, e si guarda che sia lui a ricevere il tasto."""
    import wx

    finestra.area.SetValue("La mossa e4")
    finestra.area.SetFocus()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.area, 2)
    finestra.area.SetInsertionPointEnd()
    _messaggio_vero(finestra.area, 0x0100, 0x09, "ctrl")
    assert finestra.area.GetValue() == "La mossa e4"
    incollati = []
    monkeypatch.setattr(finestra, "_incolla", lambda: incollati.append(True))
    evento = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
    evento.SetKeyCode(wx.WXK_NUMPAD_INSERT)
    evento.SetShiftDown(True)
    finestra._tasto_giu(evento)
    assert incollati == [True] and not evento.GetSkipped()


def test_uno_sguardo_alla_tastiera_non_cambia_come_si_annuncia(finestra):
    """Issue 57: dopo un'attesa vera senza tasti quello che il nucleo scrive
    si accoda; l'analisi automatica, che guarda la tastiera un istante prima di
    ogni riga, continua a interrompere la riga di prima."""
    from GBUtils import key

    def nucleo():
        key("Via: ")
        for numero in range(3):
            key(attesa=0.002)
            print(f"Semimossa {numero}")
        key(attesa=0.3)
        print("Arrivato da solo")
        key("Fine: ")

    finestra.avvia_il_nucleo(nucleo)
    assert pompa(lambda: "Via:" in finestra.area.GetValue())
    finestra.faccia.premi("x")
    assert pompa(lambda: any("Arrivato da solo" in testo for testo in finestra.sintesi.testi()))
    detti = {testo.strip(): interrompi for testo, interrompi in finestra.sintesi.detti}
    assert detti["Arrivato da solo"] is False
    assert any(interrompi for testo, interrompi in detti.items() if "Semimossa" in testo)
    finestra.faccia.premi("x")
    assert pompa(lambda: not finestra.nucleo.is_alive())
