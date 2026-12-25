# Orologic, la partita di un torneo di Tornello nella finestra.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""La partita che arriva da Tornello (issue 115 di Tornello), nella finestra
vera col nucleo vero: il riepilogo, l'orologio, il via, la partita, la domanda
in fondo e la consegna; e tutti i modi di non arrivarci. Tornello e' finto: un
filo che scrive la ricevuta, o nessuno."""

import copy
import json
import os
import pathlib
import threading
import time

import pytest
import wx
from conftest import attiva, pompa

import orologic
from orologic_modules import (
    clock,
    config,
    engine,
    finestra_orologi,
    game_flow,
    incarico,
    partita_di_tornello,
    storage,
    strato,
)

CONTRATTO = pathlib.Path(__file__).parent / "contratto_tornello_orologic.json"
TORNEO = "Città d'Autunno"


def _orologio(nome, minuti=45, incremento=15, **cambi):
    fase = {"white_time": minuti * 60, "black_time": minuti * 60, "white_inc": incremento, "black_inc": incremento, "moves": 0}
    fase.update(cambi)
    return {"name": nome, "same_time": True, "phases": [fase], "alarms": []}


class Banco:
    """Un incarico in una cartella di scambio, e la finestra che lo arbitra."""

    def __init__(self, finestra, cartella):
        self.finestra = finestra
        self.dati = json.loads(CONTRATTO.read_text(encoding="utf-8"))["incarico"]
        self.percorso = str(cartella / f"{self.dati['id']}{incarico.SEGNO_DELL_INCARICO}")
        self.finita = threading.Event()
        self.usciti = []

    def scrivi(self):
        pathlib.Path(self.percorso).write_text(json.dumps(self.dati, ensure_ascii=False), encoding="utf-8")

    def file(self, tipo):
        return incarico.leggi_json(incarico.risposta_accanto(self.percorso, tipo))

    def parte(self):
        self.scrivi()

        def corpo():
            try:
                partita_di_tornello.arbitra(self.percorso)
                self.usciti.append("aperto")
            except SystemExit:
                self.usciti.append("chiuso")
                raise

        self.finestra.avvia_il_nucleo(corpo)

    def tornello_risponde(self, finestra=65552):
        """Un Tornello che scrive la ricevuta appena vede l'esito."""

        def filo():
            while not self.finita.wait(0.02):
                if self.file("esito") is not None:
                    incarico.scrivi_una_volta(incarico.risposta_accanto(self.percorso, "ricevuto"), {"finestra": finestra})
                    return

        threading.Thread(target=filo, daemon=True).start()

    def domanda(self, parola):
        """Aspetta la domanda Invio o Esc con quella parola."""
        assert pompa(lambda: self.finestra.attesa.tipo == "sino" and parola in self.finestra.attesa.prompt), self.testo()[-600:]
        # La guardia di solo_i_tasti_nuovi ferma l'Invio appena nata.
        self.finestra.faccia._guardia = None

    def premi(self, testo):
        for tasto in testo:
            self.finestra.faccia.premi(tasto)

    def al_via(self):
        self.domanda("INVIO fa partire")
        self.premi("\r")
        assert pompa(lambda: self.finestra.fornitore is not None)
        assert pompa(lambda: self.finestra.attesa.mosse)

    def mossa(self, testo):
        prima = len(self._stato_mosse())
        self.premi(testo + "\r")
        assert pompa(lambda: len(self._stato_mosse()) == prima + 1), testo

    def _stato_mosse(self):
        return list(self.finestra.fornitore()["board"].move_stack)

    def testo(self):
        return self.finestra.area.GetValue()

    def nel_dialogo(self, azione):
        """Fa girare azione(dialogo) dentro la finestra degli orologi aperta
        con ShowModal, che ha un ciclo di eventi suo: da fuori non si
        potrebbe. Un'asserzione caduta chiude la finestra e si rilancia."""
        errori, fatto = [], []

        def guarda():
            dialogo = self.finestra.dialogo_orologi
            if dialogo is None or not dialogo.IsModal():
                wx.CallLater(30, guarda)
                return
            try:
                azione(dialogo)
            except BaseException as errore:  # noqa: BLE001 - si rilancia fuori dal dialogo
                errori.append(errore)
            if dialogo.IsModal():
                dialogo.EndModal(wx.ID_CANCEL)
            fatto.append(True)

        wx.CallLater(30, guarda)
        assert pompa(lambda: bool(fatto) and self.finestra.dialogo_orologi is None), self.testo()[-600:]
        if errori:
            raise errori[0]

    def tornato(self):
        assert pompa(lambda: bool(self.usciti)), self.testo()[-600:]
        return self.usciti[0]


@pytest.fixture
def banco(finestra, tmp_path, monkeypatch, impostazioni_rimesse):
    monkeypatch.setattr(engine, "InitEngine", lambda: False)
    # Il conto alla rovescia dura tre secondi e mezzo, anche muto.
    monkeypatch.setattr(game_flow, "Acusticator", lambda *_argomenti, **_opzioni: None)
    davanti = []
    monkeypatch.setattr(partita_di_tornello, "porta_davanti", davanti.append)
    monkeypatch.setattr(partita_di_tornello, "ATTESA_DELLA_RICEVUTA", 5.0)
    monkeypatch.setattr(partita_di_tornello, "tornello_aperto", lambda: True)
    storage.SetValue("clocks", [_orologio(TORNEO)])
    vero = Banco(finestra, tmp_path)
    vero.davanti = davanti
    yield vero
    vero.finita.set()


def test_la_partita_intera_fino_alla_consegna(banco):
    predefiniti = storage.LoadDB().get("default_pgn")
    storage.SetValue("autosave_enabled", True)
    sospesa = pathlib.Path(config.percorso_salvataggio("settings")) / "autosave.json"
    sospesa.write_bytes(b'{"una partita vera": 1}')
    banco.tornello_risponde()
    banco.parte()
    banco.domanda("INVIO fa partire")
    presa = banco.file("presa")
    assert presa["processo"] == os.getpid() and presa["finestra"] == banco.finestra.GetHandle()
    assert banco.finestra.GetTitle() == "Scacchiera 2.1, Rossi, Anna contro Müller, Jörg, Orologic"
    testo = banco.testo()
    for riga in (
        "Città d'Autunno, turno 3, scacchiera 2.1",
        "Incontro 2, Bianco Alfieri & Torri, Nero Pedoni",
        "Bianco: Rossi, Anna, Elo 1505",
        # Un trattino non e' un Elo da leggere.
        "Nero: Müller, Jörg",
        "Tempo: 45 minuti piu' 15 secondi di incremento",
        "In programma: sabato 26 dicembre 2026, ore 18:00",
        "Sala: WhatsApp",
        "Arbitro: Gabry",
        "Orologio: Città d'Autunno, 45 minuti piu' 15 secondi di incremento",
    ):
        assert riga in testo.splitlines(), riga
    # Niente variante, niente domande dei tag: il primo tasto e' il via.
    banco.al_via()
    assert "Città d'Autunno, turno 3, scacchiera 2.1" in [t for _s, t in banco.finestra.mostrate]
    for mossa in ("f3", "e5", "g4"):
        banco.mossa(mossa)
    banco.premi("Qh4\r")
    banco.domanda("Vuoi salvare in Tornello il risultato 0-1?")
    assert banco.file("esito") is None
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    assert "Il risultato 0-1 e' arrivato a Tornello." in banco.testo()
    esito = banco.file("esito")
    assert (esito["risultato"], esito["semimosse"], esito["confermato"]) == ("0-1", 4, True)
    assert esito["partita"] == banco.dati["partita"]
    for riga in ('[White "Rossi, Anna"]', '[Black "Müller, Jörg"]', '[Round "3"]', '[Event "Città d\'Autunno"]', '[TimeControl "2700+15"]', '[Result "0-1"]'):
        assert riga in esito["pgn"], riga
    assert banco.davanti == []
    banco.premi("\r")
    assert banco.tornato() == "chiuso"
    assert banco.davanti == [65552]
    assert banco.file("chiuso") is None
    # Quello che e' delle altre partite resta com'era.
    assert sospesa.read_bytes() == b'{"una partita vera": 1}'
    assert storage.LoadDB().get("default_pgn") == predefiniti
    assert pompa(lambda: banco.finestra.GetTitle().startswith("Orologic "))


def test_restare_aperti_dopo_la_consegna(banco):
    banco.tornello_risponde()
    banco.parte()
    banco.al_via()
    banco.premi(".1-0\r")
    banco.domanda("risultato 1-0?")
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    # Zero mosse: decide Tornello che forfait e'.
    assert banco.file("esito")["semimosse"] == 0
    banco.premi("\x1b")
    assert banco.tornato() == "aperto"
    assert banco.davanti == [65552]


def test_dire_no_non_manda_niente(banco):
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".1/2\r")
    banco.domanda("risultato 1/2-1/2?")
    banco.premi("\x1b")
    assert banco.tornato() == "aperto"
    assert banco.file("esito") is None and banco.file("chiuso")["motivo"] == "non_salvata"
    assert banco.davanti == []


def test_l_asterisco_non_e_un_risultato_per_tornello(banco):
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".*\r")
    assert banco.tornato() == "aperto"
    assert banco.file("esito") is None and banco.file("chiuso")["motivo"] == "senza_risultato"
    assert "a Tornello non arriva niente" in banco.testo()


def test_chiudere_alla_domanda_consegna_senza_conferma(banco):
    """Gabriele, 25 dicembre 2026: il risultato vero non sparisce, arriva
    come proposta."""
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".0-1\r")
    banco.domanda("Vuoi salvare in Tornello")
    banco.finestra.faccia.chiudi()
    banco.finestra.nucleo.join(5)
    esito = banco.file("esito")
    assert (esito["risultato"], esito["semimosse"], esito["confermato"]) == ("0-1", 1, False)
    assert '[Result "0-1"]' in esito["pgn"]
    assert banco.file("chiuso") is None


def test_la_sessione_di_windows_finisce_alla_domanda(banco):
    """Il salvataggio arriva dal filo della finestra, col nucleo ancora vivo;
    la risposta dopo non cambia niente."""
    banco.tornello_risponde()
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".0-1\r")
    banco.domanda("Vuoi salvare in Tornello")
    strato.salva_le_partite_aperte()
    assert banco.file("esito")["confermato"] is False
    banco.premi("\x1b")
    assert banco.tornato() == "aperto"
    assert banco.file("chiuso") is None


def test_chiudere_a_partita_in_corso(banco):
    prima = set(os.listdir(config.percorso_salvataggio("pgn"))) if os.path.isdir(config.percorso_salvataggio("pgn")) else set()
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.finestra.faccia.chiudi()
    banco.finestra.nucleo.join(5)
    assert banco.file("esito") is None and banco.file("chiuso")["motivo"] == "interrotta"
    nuovi = set(os.listdir(config.percorso_salvataggio("pgn"))) - prima
    assert len(nuovi) == 1 and "interrotta" in nuovi.pop()


def test_chiudere_prima_del_via(banco):
    banco.parte()
    banco.domanda("INVIO fa partire")
    banco.finestra.faccia.chiudi()
    banco.finestra.nucleo.join(5)
    assert banco.file("chiuso")["motivo"] == "interrotta"


def test_rinunciare_al_via(banco):
    banco.parte()
    banco.domanda("INVIO fa partire")
    banco.premi("\x1b")
    assert banco.tornato() == "aperto"
    assert banco.file("chiuso")["motivo"] == "rinuncia"
    assert banco.finestra.fornitore is None


def test_un_nucleo_che_cade_a_partita_finita_consegna_lo_stesso(banco, monkeypatch):
    """L'analisi che cade non si porta via il risultato."""

    def cade(_stato, _autosave):
        raise RuntimeError("analisi")

    monkeypatch.setattr(game_flow, "_finalizza_partita", cade)
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".1-0\r")
    banco.finestra.nucleo.join(5)
    assert banco.file("esito")["confermato"] is False


def test_tornello_non_risponde(banco, monkeypatch):
    monkeypatch.setattr(partita_di_tornello, "ATTESA_DELLA_RICEVUTA", 0.3)
    banco.parte()
    banco.al_via()
    banco.premi(".1-0\r")
    banco.domanda("Vuoi salvare in Tornello")
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    assert "Tornello non risponde: il risultato e' al sicuro" in banco.testo()
    assert banco.file("esito") is not None
    banco.premi("\x1b")
    assert banco.tornato() == "aperto" and banco.davanti == []


def test_tornello_e_chiuso_e_non_si_aspetta(banco, monkeypatch):
    """Undici virgola undici della issue: se Tornello e' chiuso Orologic lo
    dice, subito."""
    monkeypatch.setattr(partita_di_tornello, "ATTESA_DELLA_RICEVUTA", 60.0)
    monkeypatch.setattr(partita_di_tornello, "tornello_aperto", lambda: False)
    banco.parte()
    banco.al_via()
    banco.premi(".1-0\r")
    banco.domanda("Vuoi salvare in Tornello")
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    assert "Tornello e' chiuso: il risultato e' al sicuro" in banco.testo()


def test_il_mutex_di_tornello_si_guarda_e_non_si_crea(monkeypatch):
    import ctypes

    nome = f"tornello_finto_{os.getpid()}"
    monkeypatch.setattr(partita_di_tornello, "MUTEX_DI_TORNELLO", nome)
    assert partita_di_tornello.tornello_aperto() is False
    assert partita_di_tornello.tornello_aperto() is False
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    maniglia = kernel32.CreateMutexW(None, False, nome)
    try:
        assert partita_di_tornello.tornello_aperto() is True
    finally:
        kernel32.CloseHandle(maniglia)


def test_chiudere_durante_il_conto_alla_rovescia(banco, monkeypatch):
    """Fra il via e la prima mossa il nucleo suona e non legge tasti: anche
    li' Tornello ha la sua risposta."""

    def cade(_stato):
        raise KeyboardInterrupt

    monkeypatch.setattr(game_flow.controlli, "inizio_partita", cade)
    banco.parte()
    banco.domanda("INVIO fa partire")
    banco.premi("\r")
    banco.finestra.nucleo.join(5)
    assert banco.file("chiuso")["motivo"] == "interrotta" and banco.file("esito") is None


def test_tornello_ha_annullato_nel_frattempo(banco):
    banco.parte()
    banco.al_via()
    banco.premi(".1-0\r")
    banco.domanda("Vuoi salvare in Tornello")
    incarico.scrivi_una_volta(incarico.risposta_accanto(banco.percorso, "annullato"), {})
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    assert "e' stata annullata" in banco.testo()


def test_una_consegna_che_non_si_scrive_si_ripete(banco, monkeypatch):
    vera = incarico.scrivi_una_volta
    rifiuti = []

    def una_volta_no(percorso, dati):
        if dati.get("tipo") == "esito" and not rifiuti:
            rifiuti.append(percorso)
            raise PermissionError(13, "Accesso negato")
        return vera(percorso, dati)

    monkeypatch.setattr(incarico, "scrivi_una_volta", una_volta_no)
    banco.tornello_risponde()
    banco.parte()
    banco.al_via()
    banco.premi(".1-0\r")
    banco.domanda("Vuoi salvare in Tornello")
    banco.premi("\r")
    assert pompa(lambda: "Non riesco a scrivere" in banco.testo())
    banco.domanda("Vuoi salvare in Tornello")
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    assert banco.file("esito")["confermato"] is True


# L'orologio.


def test_l_orologio_col_nome_quasi_uguale_si_prende_da_solo(banco):
    storage.SetValue("clocks", [_orologio("Altro"), _orologio("citta d'autunno")])
    banco.parte()
    banco.domanda("INVIO fa partire")
    assert "Orologio: citta d'autunno, 45 minuti" in banco.testo()


def test_si_sceglie_fra_gli_orologi_con_lo_stesso_tempo(banco):
    """Quello di un altro nome non si prende mai senza chiedere, nemmeno se
    e' l'unico, e quelli con un altro tempo non ci sono."""
    storage.SetValue("clocks", [_orologio("Lungo", 90, 30), _orologio("Altro"), _orologio(TORNEO, 60, 0)])
    banco.parte()
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu")
    assert [voce[0] for voce in banco.finestra.attesa.voci] == ["Altro", "Crea nuovo"]
    attiva(banco.finestra, "Altro: 45 minuti piu' 15 secondi di incremento")
    banco.domanda("INVIO fa partire")
    assert "Orologio: Altro" in banco.testo()


def test_l_orologio_nuovo_si_controlla_prima_di_salvarlo(banco, monkeypatch):
    """Col tempo sbagliato si dice che cosa non va, l'orologio non entra nella
    collezione, e i campi restano scritti."""
    storage.SetValue("clocks", [])
    monkeypatch.setattr(finestra_orologi, "suona", lambda _evento: None)
    avvisi = []
    monkeypatch.setattr(banco.finestra, "avvisa", lambda _genitore, testo: avvisi.append(testo))

    def compila(dialogo):
        assert dialogo.GetTitle() == "Nuovo orologio per il torneo"
        assert dialogo.nome.GetValue() == TORNEO
        assert not dialogo.elenco.IsShown() and not dialogo.pulsante_modifica.IsShown() and not dialogo.scheda.IsShown()
        campi = dialogo.gruppi["white"]
        assert (campi["ore"].valore, campi["minuti"].valore, campi["secondi"].valore, campi["inc"].valore) == (0, 45, 0, 15)
        campi["minuti"].valore = 40
        dialogo.salva()
        assert "Il Bianco ha 40 minuti: il torneo vuole 45 minuti." in avvisi[0]
        assert storage.LoadDB()["clocks"] == [] and dialogo.bozza is not None and dialogo.nome.GetValue() == TORNEO
        campi["minuti"].valore = 45
        dialogo.aggiungi_un_allarme()
        dialogo.tipologie.SetSelection(1)
        dialogo._tipologia_cambiata()
        dialogo.salva()
        assert dialogo.GetReturnCode() == wx.ID_OK

    banco.parte()
    banco.nel_dialogo(compila)
    assert len(avvisi) == 1
    banco.domanda("INVIO fa partire")
    salvato = storage.LoadDB()["clocks"]
    assert [o["name"] for o in salvato] == [TORNEO]
    assert salvato[0]["alarms"] == [60] and salvato[0]["phases"][0]["tipo"] == "prima"


def test_rinunciare_all_orologio_nuovo(banco, monkeypatch):
    """Il nome del torneo e' di un orologio con un altro tempo: se ne propone
    un altro. Un Esc solo chiude la finestra e lascia la partita."""
    storage.SetValue("clocks", [_orologio(TORNEO, 60, 0)])
    monkeypatch.setattr(finestra_orologi, "suona", lambda _evento: None)

    def rinuncia(dialogo):
        assert dialogo.nome.GetValue() == f"{TORNEO} 45+15"
        evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        evento.SetKeyCode(wx.WXK_ESCAPE)
        evento.SetEventObject(dialogo.nome)
        dialogo._tasto(evento)
        assert dialogo.GetReturnCode() == wx.ID_CANCEL

    banco.parte()
    banco.nel_dialogo(rinuncia)
    assert banco.tornato() == "aperto"
    assert f"L'orologio {TORNEO} ha un altro tempo" in banco.testo()
    assert banco.file("chiuso")["motivo"] == "rinuncia"
    assert [o["name"] for o in storage.LoadDB()["clocks"]] == [TORNEO]


def test_un_nome_quasi_uguale_con_un_altro_tempo_non_fa_un_doppione(banco, monkeypatch):
    """Primavera2 e Primavera 2 a orecchio sono lo stesso nome: il nuovo ha il
    tempo in coda."""
    banco.dati["tag"]["Event"] = "Primavera 2"
    storage.SetValue("clocks", [_orologio("Primavera2", 30, 0)])
    monkeypatch.setattr(finestra_orologi, "suona", lambda _evento: None)
    nomi = []
    banco.parte()
    banco.nel_dialogo(lambda dialogo: nomi.append(dialogo.nome.GetValue()))
    assert nomi == ["Primavera 2 45+15"]
    assert "L'orologio Primavera2 ha un altro tempo" in banco.testo()


def test_un_torneo_dal_nome_lunghissimo_ritrova_il_suo_orologio(banco):
    banco.dati["tag"]["Event"] = "Torneo sociale di primavera della Città di Ferrara, memorial Mario Rossi 2027"
    storage.SetValue("clocks", [_orologio("Altro"), _orologio(banco.dati["tag"]["Event"][:60].rstrip())])
    banco.parte()
    banco.domanda("INVIO fa partire")
    assert "Orologio: Torneo sociale di primavera" in banco.testo()


def test_la_finestra_degli_orologi_di_sempre_non_cambia(finestra, monkeypatch, impostazioni_rimesse):
    monkeypatch.setattr(finestra_orologi, "suona", lambda _evento: None)
    dialogo = finestra_orologi.FinestraOrologi(finestra, lambda *_a: True, lambda *_a: None)
    try:
        assert dialogo.GetTitle() == "Orologi" and dialogo.elenco.IsShown() and dialogo.scheda.IsShown()
        dialogo.crea()
        dialogo.annulla()
        assert dialogo.bozza is None and dialogo.esito is None
    finally:
        dialogo.Destroy()


def test_il_tachimetro_sale_come_sempre(banco, monkeypatch):
    corse = []
    monkeypatch.setattr(clock, "registra_corsa", corse.append)
    banco.parte()
    banco.al_via()
    banco.premi(".1-0\r")
    banco.domanda("Vuoi salvare in Tornello")
    assert len(corse) == 1 and corse[0].clock_config["name"] == TORNEO


# Un incarico che non si apre.


def test_un_incarico_rovinato_si_dice_e_si_rifiuta(banco):
    banco.dati["formato"] = 99
    banco.parte()
    assert banco.tornato() == "aperto"
    assert "aggiorna i due programmi" in banco.testo()
    assert banco.file("chiuso")["motivo"] == "non_valido" and banco.file("presa") is None


def test_un_incarico_annullato_o_gia_preso_non_parte(banco):
    banco.scrivi()
    incarico.scrivi_una_volta(incarico.risposta_accanto(banco.percorso, "presa"), {})
    banco.parte()
    assert banco.tornato() == "aperto"
    assert "un altro Orologic" in banco.testo() and banco.file("chiuso") is None
    incarico.scrivi_una_volta(incarico.risposta_accanto(banco.percorso, "annullato"), {})
    partita_di_tornello.arbitra(banco.percorso)
    assert pompa(lambda: "e' stata annullata" in banco.testo())


# Orologic gia' aperto.


@pytest.fixture
def al_menu(banco, monkeypatch):
    """Orologic intero, fermo al menu principale."""
    monkeypatch.setattr(orologic, "gestisci_aggiornamento", lambda *_a, **_o: False)
    monkeypatch.setattr(orologic.aperture_lichess, "controlla_ogni_trenta_giorni", lambda: None)
    monkeypatch.setattr(orologic.aperture_lichess, "mostra_l_esito", lambda: None)
    monkeypatch.setattr(orologic.cleaner, "ci_sono_vecchi", lambda _giorni: False)
    monkeypatch.setattr(orologic, "SchermataIniziale", lambda: None)
    banco.venuta_davanti = []
    monkeypatch.setattr(banco.finestra, "vieni_davanti", lambda: banco.venuta_davanti.append(True))
    banco.scrivi()
    banco.finestra.avvia_il_nucleo(orologic.Main)
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu", 30)
    return banco


def test_un_orologic_fermo_al_menu_riceve_la_partita(al_menu):
    banco = al_menu
    banco.finestra.arriva_da_tornello({"incarico": banco.percorso})
    banco.domanda("INVIO fa partire")
    assert banco.venuta_davanti == [True]
    assert banco.file("presa") is not None and banco.file("chiuso") is None
    banco.premi("\x1b")
    # Il menu principale torna, coi suoi rami, e puo' riceverne un'altra.
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu" and banco.finestra.attesa.alla_radice)
    altro = copy.deepcopy(banco.dati)
    altro["id"] = "un-altro"
    percorso = os.path.join(os.path.dirname(banco.percorso), f"un-altro{incarico.SEGNO_DELL_INCARICO}")
    pathlib.Path(percorso).write_text(json.dumps(altro), encoding="utf-8")
    banco.finestra.arriva_da_tornello({"incarico": percorso})
    banco.domanda("INVIO fa partire")


def test_un_orologic_occupato_lo_dice(al_menu):
    """In un sottomenu il nucleo non e' al menu principale: la partita non
    aspetta, si rifiuta subito."""
    banco = al_menu
    banco.finestra.faccia.scegli("gioca")
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu" and not banco.finestra.attesa.alla_radice)
    banco.finestra.arriva_da_tornello({"incarico": banco.percorso})
    assert banco.file("chiuso")["motivo"] == "occupato"
    assert banco.venuta_davanti == [] and banco.file("presa") is None


def test_con_una_finestra_aperta_sopra_il_menu_orologic_e_occupato(al_menu, monkeypatch):
    from orologic_modules import finestra as modulo

    monkeypatch.setattr(modulo, "_dialoghi_aperti", lambda: frozenset({1}))
    al_menu.finestra.arriva_da_tornello({"incarico": al_menu.percorso})
    assert al_menu.file("chiuso")["motivo"] == "occupato"


def test_una_voce_scelta_nello_stesso_istante_vince(al_menu):
    """La partita offerta mentre l'arbitro ha gia' scelto si rifiuta, invece
    di partire piu' tardi, al ritorno al menu."""
    banco = al_menu
    banco.finestra.faccia._interruttore = None
    assert partita_di_tornello.SPORTELLO.offri(banco.percorso)
    banco.finestra.faccia.scegli("gioca")
    assert pompa(lambda: banco.file("chiuso") is not None)
    assert banco.file("chiuso")["motivo"] == "occupato"


def test_un_messaggio_storto_non_fa_niente(al_menu):
    for messaggio in ({}, {"incarico": 3}, {"altro": "x"}):
        al_menu.finestra.arriva_da_tornello(messaggio)
    assert al_menu.finestra.attesa.tipo == "menu"


def test_lanciato_con_una_partita_va_dritto_a_quella(banco, monkeypatch):
    from orologic_modules import avvio

    def mai(*_argomenti, **_opzioni):
        raise AssertionError("un passo dell'avvio normale")

    for modulo, nome in (
        (orologic, "gestisci_aggiornamento"),
        (orologic, "SchermataIniziale"),
        (orologic.cleaner, "ci_sono_vecchi"),
        (orologic.aperture_lichess, "controlla_ogni_trenta_giorni"),
    ):
        monkeypatch.setattr(modulo, nome, mai)
    banco.scrivi()
    monkeypatch.setitem(avvio._TORNELLO, "incarico", banco.percorso)
    assert avvio.con_una_partita()
    banco.finestra.avvia_il_nucleo(orologic.Main)
    banco.domanda("INVIO fa partire")
    banco.premi("\x1b")
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu" and banco.finestra.attesa.alla_radice)
    assert not avvio.con_una_partita()


def test_la_partita_in_sospeso_aspetta_la_voce_arbitra(banco, monkeypatch):
    """Dalla revisione: dopo la partita di Tornello un Esc di troppo, premuto
    mentre il motore parte, cancellava il salvataggio di una partita vera, e
    con quella domanda aperta Orologic restava occupato."""
    from orologic_modules import avvio

    storage.SetValue("autosave_enabled", True)
    sospesa = pathlib.Path(config.percorso_salvataggio("settings")) / "autosave.json"
    sospesa.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(orologic.aperture_lichess, "mostra_l_esito", lambda: None)
    monkeypatch.setattr(orologic.engine, "InitEngine", lambda: time.sleep(0.5))
    riprese = []
    monkeypatch.setattr(orologic, "riprendi_dal_salvataggio", riprese.append)
    banco.scrivi()
    monkeypatch.setitem(avvio._TORNELLO, "incarico", banco.percorso)
    banco.finestra.avvia_il_nucleo(orologic.Main)
    banco.domanda("INVIO fa partire")
    banco.premi("\x1b\x1b\x1b")
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu" and banco.finestra.attesa.alla_radice)
    assert sospesa.exists() and riprese == []
    # La voce arbitra la coprirebbe: qui si chiede, una volta sola.
    banco.finestra.faccia.scegli("arbitra")
    banco.domanda("partita di arbitraggio in sospeso")
    banco.premi("\r")
    assert pompa(lambda: banco.finestra.attesa.tipo == "menu" and banco.finestra.attesa.alla_radice)
    assert riprese == [str(sospesa)]


def test_un_esc_tenuto_giu_non_risponde_no_a_tornello(banco):
    """Dalla revisione: l'Esc del no all'analisi, ripetuto dalla tastiera,
    chiudeva l'incarico senza rimedio."""
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".1-0\r")
    assert pompa(lambda: banco.finestra.attesa.tipo == "sino" and "Vuoi salvare" in banco.finestra.attesa.prompt)

    class Esc:
        def __init__(self, ripetuto):
            self.ripetuto = ripetuto

        def GetKeyCode(self):
            return wx.WXK_ESCAPE

        def HasAnyModifiers(self):
            return False

        def IsAutoRepeat(self):
            return self.ripetuto

        def Skip(self):
            pass

    for gestore in (banco.finestra._tasto_giu, banco.finestra._tasto_della_plancia):
        gestore(Esc(True))
    pompa(lambda: False, 0.3)
    assert banco.file("chiuso") is None and banco.finestra.attesa.tipo == "sino"
    # Rilasciato, un Esc vero vale.
    banco.finestra.faccia._guardia.ultimo = 0
    banco.finestra._tasto_giu(Esc(False))
    assert banco.tornato() == "aperto" and banco.file("chiuso")["motivo"] == "non_salvata"


def test_l_analisi_manuale_non_cambia_quello_che_va_a_tornello(banco, monkeypatch):
    """Dalla revisione: una variante messa dopo l'ultima mossa allunga la linea
    della partita, e il conto delle semimosse non era piu' quello del PGN."""

    def analizza(stato, _autosave):
        stato.testo_del_pgn = commissione_pgn(stato)
        stato.pgn_salvato = True
        stato.pgn_game.end().add_line([stato.board.parse_san("d5")])

    def commissione_pgn(stato):
        from orologic_modules import compat_chess

        return compat_chess.testo_pgn(stato.pgn_game)

    monkeypatch.setattr(game_flow, "_finalizza_partita", analizza)
    banco.tornello_risponde()
    banco.parte()
    banco.al_via()
    banco.mossa("e4")
    banco.premi(".1-0\r")
    banco.domanda("Vuoi salvare in Tornello")
    banco.premi("\r")
    banco.domanda("INVIO chiude Orologic")
    assert banco.file("esito")["semimosse"] == 1 and "d5" not in banco.file("esito")["pgn"]


def test_chiudere_mentre_la_partita_arriva_la_rifiuta(al_menu):
    """L'offerta c'e' gia' e il nucleo non l'ha ancora vista."""
    banco = al_menu
    banco.finestra.faccia._interruttore = None
    assert partita_di_tornello.SPORTELLO.offri(banco.percorso)
    banco.finestra.faccia.chiudi()
    banco.finestra.nucleo.join(5)
    assert banco.file("chiuso")["motivo"] == "occupato"


def test_nel_terminale_non_c_e_niente():
    faccia = strato.FacciaTerminale()
    assert faccia.maniglia() is None and faccia.titolo("x") is None
    assert faccia.orologio_del_torneo("x", 60, 0, None) is None


# L'ascolto, prima della finestra.


class IstanzaFinta:
    """IstanzaUnica di GBUtils senza pipe."""

    prima, attiva = True, True

    def __init__(self, nome):
        self.nome, self.mandati, self.ascolti = nome, [], 0

    def avvia(self, messaggio):
        self.mandati.append(messaggio)
        return self.prima

    def ascolta(self):
        self.ascolti += 1
        return True


@pytest.fixture
def ascolto(monkeypatch):
    import GBUtils

    from orologic_modules import avvio

    monkeypatch.setattr(GBUtils, "IstanzaUnica", IstanzaFinta)
    monkeypatch.setattr(IstanzaFinta, "prima", True)
    monkeypatch.setattr(IstanzaFinta, "attiva", True)
    monkeypatch.setitem(avvio._TORNELLO, "istanza", None)
    monkeypatch.setitem(avvio._TORNELLO, "incarico", None)
    return avvio


def test_un_avvio_normale_ascolta_e_basta(ascolto):
    assert ascolto.ascolta_tornello(["orologic.py"]) is True
    istanza = ascolto._TORNELLO["istanza"]
    assert istanza.nome == "Orologic" and istanza.ascolti == 1 and istanza.mandati == []
    assert not ascolto.con_una_partita()


def test_il_primo_orologic_tiene_la_partita(ascolto, tmp_path):
    percorso = str(tmp_path / "x.incarico.json")
    assert ascolto.ascolta_tornello(["orologic.py", "--incarico", percorso]) is True
    assert ascolto._TORNELLO["istanza"].mandati == [{"incarico": percorso}]
    assert ascolto.partita_dell_avvio() == percorso and ascolto.partita_dell_avvio() is None


def test_il_secondo_orologic_passa_la_partita_e_se_ne_va(ascolto, monkeypatch, tmp_path):
    monkeypatch.setattr(IstanzaFinta, "prima", False)
    assert ascolto.ascolta_tornello(["orologic.py", "--incarico", str(tmp_path / "x.incarico.json")]) is False
    assert not ascolto.con_una_partita()


def test_con_un_orologic_muto_la_partita_si_rifiuta(ascolto, monkeypatch, tmp_path):
    monkeypatch.setattr(IstanzaFinta, "attiva", False)
    percorso = tmp_path / "x.incarico.json"
    percorso.write_text('{"id": "x"}', encoding="utf-8")
    assert ascolto.ascolta_tornello(["orologic.py", "--incarico", str(percorso)]) is False
    assert incarico.leggi_json(str(tmp_path / "x.chiuso.json"))["motivo"] == "occupato"


def test_il_secondo_orologic_ascolta_quando_il_primo_si_chiude(monkeypatch):
    from GBUtils import IstanzaUnica

    from orologic_modules import avvio

    primo, secondo, arrivati = IstanzaUnica("Orologic"), IstanzaUnica("Orologic"), []
    monkeypatch.setitem(avvio._TORNELLO, "istanza", None)
    assert avvio.riprova_l_ascolto(arrivati.append) is True
    assert primo.ascolta() and not secondo.ascolta()
    monkeypatch.setitem(avvio._TORNELLO, "istanza", secondo)
    try:
        assert avvio.riprova_l_ascolto(arrivati.append) is False
        primo.ferma()
        assert avvio.riprova_l_ascolto(arrivati.append) is True
        assert IstanzaUnica("Orologic").manda({"incarico": "x"})
        fine = time.monotonic() + 5
        while not arrivati and time.monotonic() < fine:
            time.sleep(0.01)
        assert arrivati == [{"incarico": "x"}]
    finally:
        primo.ferma()
        secondo.ferma()


def test_l_ascolto_vero_fra_due_istanze(monkeypatch, tmp_path):
    """La pipe vera di IstanzaUnica, col nome che le da' il conftest."""
    from GBUtils import IstanzaUnica

    from orologic_modules import avvio

    monkeypatch.setitem(avvio._TORNELLO, "istanza", None)
    monkeypatch.setitem(avvio._TORNELLO, "incarico", None)
    assert avvio.ascolta_tornello(["orologic.py"]) is True
    istanza = avvio._TORNELLO["istanza"]
    try:
        assert IstanzaUnica("Orologic").manda({"incarico": "prima della finestra"})
        arrivati = []
        fine = time.monotonic() + 5
        while not istanza._in_attesa and time.monotonic() < fine:
            time.sleep(0.01)
        avvio.consegna_a(arrivati.append)
        assert IstanzaUnica("Orologic").manda({"incarico": "dopo"})
        while len(arrivati) < 2 and time.monotonic() < fine:
            time.sleep(0.01)
        assert arrivati == [{"incarico": "prima della finestra"}, {"incarico": "dopo"}]
    finally:
        istanza.ferma()
