# Orologic, prove della finestra Consulta database.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""La finestra Consulta database, issue 84, parte A: l'albero che si
riempie dal filo, le partite d'esempio, l'uscita verso l'analisi, la
fonte senza token, i filtri, l'errore da riprovare, la raccolta del ramo e
il giro del nucleo. Su risposte finte: la rete vera non si tocca, e le
impostazioni nemmeno."""

import os

import pytest
from conftest import pompa
from test_explorer import FINTO, Finta, _risposta

from orologic_modules import explorer, finestra_consulta

FIGLI = {
    (): _risposta(apertura=None),
    ("e2e4",): _risposta(mosse=(("c7c5", "c5", 30, 10, 20, 2350),), migliori=("s1",), recenti=("s2",),
                         apertura={"eco": "B00", "name": "King's Pawn Game"}),
}


def _risposte(url):
    mosse = tuple(m for m in explorer.urllib.parse.parse_qs(explorer.urllib.parse.urlsplit(url).query).get("play", [""])[0].split(",") if m)
    return FIGLI.get(mosse, _risposta(mosse=(), migliori=(), recenti=())), None


class Prova:
    def __init__(self, monkeypatch, tmp_path, token=FINTO, stato=None, risposte=_risposte):
        self.suoni = []
        self.detti = []
        self.avvisi = []
        self.domande = []
        self.predefiniti = []
        self.risposta = True
        self.partite = []
        self.azione = "manuale"
        self.salvati = []
        monkeypatch.setattr(finestra_consulta, "suona", self.suoni.append)
        monkeypatch.setattr(finestra_consulta, "mostra_la_partita", self._partita)
        monkeypatch.setattr(finestra_consulta, "salva", self.salvati.append)
        monkeypatch.setattr(finestra_consulta, "contatori_salvati", lambda: {"posizioni": 10, "partite_aperte": 1, "partite_raccolte": 0})
        monkeypatch.setattr(finestra_consulta, "cartella_dei_pgn", lambda: str(tmp_path / "pgn"))
        self.stato = stato or explorer.Stato(Finta(token=token, risposte=risposte), explorer.Filtri())
        self.dialogo = finestra_consulta.FinestraConsulta(None, self.stato, self._conferma, lambda _g, testo: self.avvisi.append(testo), self.detti.extend)
        self.dialogo.Show()

    def _conferma(self, _genitore, testo, si=False):
        self.domande.append(testo)
        self.predefiniti.append(si)
        return self.risposta

    def _partita(self, _genitore, testo, _chiedi_conferma, _avvisa):
        self.partite.append(testo)
        return self.azione

    def chiudi(self):
        if self.dialogo:
            self.dialogo.Destroy()
        pompa(lambda: False, 0.05)


@pytest.fixture
def aperta(app, monkeypatch, tmp_path):
    aperte = []

    def apri(**opzioni):
        prova = Prova(monkeypatch, tmp_path, **opzioni)
        aperte.append(prova)
        return prova

    yield apri
    for prova in reversed(aperte):
        prova.chiudi()


def _testi(dialogo, voce=None):
    albero = dialogo.albero
    voce = voce or albero.GetRootItem()
    testi = []
    figlio, cookie = albero.GetFirstChild(voce)
    while figlio.IsOk():
        testi.append(albero.GetItemText(figlio))
        figlio, cookie = albero.GetNextChild(voce, cookie)
    return testi


def _voce(dialogo, inizio, voce=None):
    albero = dialogo.albero
    voce = voce or albero.GetRootItem()
    figlio, cookie = albero.GetFirstChild(voce)
    while figlio.IsOk():
        if albero.GetItemText(figlio).startswith(inizio) or inizio in albero.GetItemText(figlio):
            return figlio
        figlio, cookie = albero.GetNextChild(voce, cookie)
    raise AssertionError(inizio)


def _pronta(dialogo):
    assert pompa(lambda: any("(e4)" in testo for testo in _testi(dialogo)))


def test_la_radice_si_riempie_dal_filo(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    _pronta(dialogo)
    testi = _testi(dialogo)
    assert "(e4): 60 partite, 60.0%, B:67% P:33% N:0%, Elo medio 2300" in testi[0]
    assert testi[-1] == "Partite d'esempio: 2"
    # La prima mossa scelta, e il riepilogo.
    _voce, dati = dialogo.selezionata()
    assert dati.mosse == ["e2e4"]
    riepilogo = dialogo.riepilogo.GetValue().split("\n")
    assert riepilogo[0].startswith("Tutto Lichess; cadenze Blitz, Rapid, Classica; fasce Elo 2200, 2500")
    assert riepilogo[1] == "Posizione: 1. e4, 60 partite"
    assert riepilogo[2] == "Finora: 11 posizioni consultate, 1 partite aperte, 0 partite raccolte."
    assert prova.stato.consultazione.domande[0][1] == FINTO


def test_un_ramo_si_apre_e_le_partite_d_esempio(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    _pronta(dialogo)
    e4 = _voce(dialogo, "")
    dialogo.attiva(e4)
    assert pompa(lambda: any("(c5)" in testo for testo in _testi(dialogo, e4)))
    assert dialogo.albero.IsExpanded(e4)
    figli = _testi(dialogo, e4)
    assert "(c5): 60 partite, 100.0%" in figli[0]
    esempi = _voce(dialogo, "Partite d'esempio", e4)
    assert _testi(dialogo, esempi) == ["Alfa (2400) - Beta (2300), 1-0, Rapid, 2024-03", "Alfa (2400) - Beta (2300), 1-0, Rapid, 2024-03, recente"]
    # Il riepilogo ora sa l'apertura della posizione.
    dialogo.albero.SelectItem(e4)
    assert "Posizione: 1. e4, 100 partite, B00 King's Pawn Game" in dialogo.riepilogo.GetValue()
    dialogo.percorso()
    assert prova.detti[-1] == "1. e4, B00 King's Pawn Game"
    # Tornando sul ramo, niente domanda nuova.
    domande = len(prova.stato.consultazione.domande)
    dialogo.attiva(e4)
    dialogo.attiva(e4)
    assert len(prova.stato.consultazione.domande) == domande


def test_una_partita_d_esempio_va_all_analisi(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    _pronta(dialogo)
    esempi = _voce(dialogo, "Partite d'esempio")
    dialogo.attiva(esempi)
    partita = _voce(dialogo, "Alfa", esempi)
    dialogo.albero.SelectItem(partita)
    dialogo.attiva()
    assert pompa(lambda: dialogo.uscita is not None)
    azione, game = dialogo.uscita
    assert azione == "manuale"
    assert game.headers["Event"] == "x"
    assert prova.partite == ["[Event \"x\"]\n\n1. e4 1-0"]
    assert prova.stato.consultazione.letture[0][0] == "https://lichess.org/game/export/g1"
    assert prova.detti[0] == "Scarico la partita..."
    # Contatori e filtri salvati alla chiusura.
    assert prova.salvati == [prova.stato]
    assert prova.stato.consultazione.partite_aperte == 1


def test_chiudendo_la_vista_si_resta(aperta):
    prova = aperta()
    prova.azione = None
    dialogo = prova.dialogo
    _pronta(dialogo)
    esempi = _voce(dialogo, "Partite d'esempio")
    dialogo.attiva(esempi)
    dialogo.attiva(_voce(dialogo, "Alfa", esempi))
    assert pompa(lambda: prova.partite)
    assert dialogo.uscita is None and dialogo.IsShown()


def test_senza_token_solo_i_maestri(aperta):
    prova = aperta(token=None)
    dialogo = prova.dialogo
    _pronta(dialogo)
    assert dialogo.fonti == ["masters"]
    assert dialogo.fonte.GetCount() == 1 and dialogo.fonte.GetString(0) == "Maestri"
    assert prova.stato.filtri.fonte == "masters"
    url, token = prova.stato.consultazione.domande[0]
    assert url.startswith("https://explorer.lichess.org/masters?") and token is None
    assert "Senza login a Lichess si consultano solo i Maestri." in dialogo.riepilogo.GetValue()
    # I filtri di Tutto Lichess spenti, quelli dei Maestri accesi.
    assert not dialogo.cadenze["rapid"].IsEnabled() and not dialogo.campi["dal_mese"].IsEnabled()
    assert dialogo.campi["dall_anno"].IsEnabled()


def test_i_filtri_si_controllano_e_si_applicano(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    _pronta(dialogo)
    assert dialogo.cadenze["blitz"].GetValue() and dialogo.fasce[2500].GetValue() and not dialogo.fasce[2000].GetValue()
    dialogo.campi["dal_mese"].ChangeValue("2024-13")
    dialogo.applica()
    assert prova.suoni == ["no"] and "2024-13" in prova.avvisi[0]
    dialogo.campi["dal_mese"].ChangeValue("2024-01")
    dialogo.cadenze["blitz"].SetValue(False)
    dialogo.applica()
    assert prova.stato.filtri.cadenze == ("rapid", "classical") and prova.stato.filtri.dal_mese == "2024-01"
    assert prova.detti[-1].startswith("Filtri applicati: Tutto Lichess; cadenze Rapid, Classica")
    _pronta(dialogo)
    ultima = prova.stato.consultazione.domande[-1][0]
    assert "speeds=rapid%2Cclassical" in ultima and "since=2024-01" in ultima
    # La fonte Maestri spegne i filtri di Lichess; Azzera torna ai preimpostati.
    dialogo.fonte.SetSelection(1)
    dialogo._accendi_i_filtri()
    assert not dialogo.fasce[2200].IsEnabled()
    dialogo.applica()
    _pronta(dialogo)
    assert prova.stato.consultazione.domande[-1][0].startswith("https://explorer.lichess.org/masters?")
    dialogo.azzera()
    assert prova.stato.filtri == explorer.Filtri()


def test_un_errore_si_riprova_con_invio(aperta):
    errori = [1]

    def risposte(url):
        if errori:
            errori.pop()
            return None, "Server non raggiungibile: controlla la connessione a internet."
        return _risposte(url)

    prova = aperta(risposte=risposte)
    dialogo = prova.dialogo
    assert pompa(lambda: prova.suoni == ["no"])
    assert _testi(dialogo) == ["Server non raggiungibile: controlla la connessione a internet. Invio per riprovare."]
    assert prova.detti[-1] == "Server non raggiungibile: controlla la connessione a internet."
    dialogo.albero.SelectItem(_voce(dialogo, "Server"))
    dialogo.attiva()
    _pronta(dialogo)


def test_la_finestra_si_riapre_allo_stesso_punto(aperta):
    prova = aperta()
    dialogo = prova.dialogo
    _pronta(dialogo)
    e4 = _voce(dialogo, "")
    dialogo.attiva(e4)
    assert pompa(lambda: any("(c5)" in testo for testo in _testi(dialogo, e4)))
    dialogo.albero.SelectItem(_voce(dialogo, "(c5)", e4))
    assert prova.stato.mosse == ["e2e4", "c7c5"]
    dialogo.chiudi()
    di_nuovo = aperta(stato=prova.stato)
    voce, dati = di_nuovo.dialogo.selezionata()
    assert dati.mosse == ["e2e4", "c7c5"]
    assert "(c5)" in di_nuovo.dialogo.albero.GetItemText(voce)


def test_scarica_le_partite_del_ramo(aperta, monkeypatch):
    numeri = iter(range(10000))

    def risposte(url):
        dati, errore = _risposte(url)
        nuove = tuple(f"r{next(numeri)}" for _n in range(4))
        return {**dati, "topGames": [_partita_finta(i) for i in nuove], "recentGames": []}, errore

    def _partita_finta(identificativo):
        return {"id": identificativo, "winner": "black", "white": {"name": "A"}, "black": {"name": "B"}, "year": 2024, "month": "2024-01"}

    def testi(_url, corpo):
        return "\n\n".join(f"[Event \"{i}\"]\n\n0-1" for i in corpo.split(",")), None

    prova = aperta(risposte=risposte)
    prova.stato.consultazione.testi = testi
    dialogo = prova.dialogo
    _pronta(dialogo)
    dialogo.scarica()
    assert prova.predefiniti == [True] and prova.domande[0].startswith("Raccolgo fino a 100 partite")
    assert pompa(lambda: dialogo.uscita is not None)
    azione, percorso = dialogo.uscita
    assert azione == "ricerca"
    assert os.path.basename(percorso).startswith("Consulta database, Tutto Lichess, 1. e4, ")
    with open(percorso, encoding="utf-8") as file:
        assert file.read().count("[Event ") == 100
    assert "Ho scritto 100 partite nel file" in prova.domande[1] and prova.domande[1].endswith("Lo apro nella ricerca PGN?")
    blocco = prova.stato.consultazione.letture[-1]
    assert blocco[0] == "https://lichess.org/api/games/export/_ids" and blocco[1] == "POST"
    assert prova.stato.consultazione.partite_raccolte == 100


def test_scarica_rinunciata_e_senza_posizione(aperta):
    prova = aperta()
    prova.risposta = False
    dialogo = prova.dialogo
    _pronta(dialogo)
    dialogo.scarica()
    pompa(lambda: False, 0.1)
    assert dialogo.uscita is None and len(prova.domande) == 1


def test_raccogli_e_scrivi_dei_maestri_e_la_seconda_fermata(tmp_path):
    finta = Finta(token=None)
    detti = []
    # La seconda fermata dopo due partite scaricate.
    percorso, n, errore = finestra_consulta.raccogli_e_scrivi(
        finta, [], explorer.Filtri(fonte="masters", dall_anno="2025", all_anno="2025"), "masters", detti.append,
        lambda: False, lambda: len(finta.letture) >= 2, cartella=str(tmp_path))
    assert errore is None
    # Due partite scaricate, una alla volta dall'explorer, poi la fermata.
    assert n == 2
    assert [lettura[0] for lettura in finta.letture] == ["https://explorer.lichess.org/masters/pgn/g1", "https://explorer.lichess.org/masters/pgn/g2"]
    assert os.path.dirname(percorso) == str(tmp_path)
    assert detti[-1] == "Scaricate 2 partite su 2."


def test_run_passa_la_partita_e_il_file(monkeypatch):
    from orologic_modules import pgn_search, strato
    from orologic_modules.easyfish import easyfish_app

    partita = explorer.partita_dal_pgn("[Event \"x\"]\n\n1. e4 e5 *")
    uscite = iter([("automatica", partita), ("easyfish", partita), ("ricerca", "C:\\pgn\\file.pgn"), None])
    stati = []
    monkeypatch.setattr(strato, "consulta_database", lambda stato: stati.append(stato) or next(uscite))
    monkeypatch.setattr(explorer, "filtri_salvati", lambda: explorer.Filtri(fonte="masters"))
    fatti = []
    monkeypatch.setattr(pgn_search, "_avvia_analisi", lambda game, automatica=None: fatti.append(("analisi", automatica, game)))
    monkeypatch.setattr(pgn_search, "run", lambda indirizzo=None: fatti.append(("ricerca", indirizzo)))
    monkeypatch.setattr(easyfish_app, "run", lambda partita=None: fatti.append(("easyfish", partita)))
    explorer.run(FINTO)
    assert [fatto[0] for fatto in fatti] == ["analisi", "easyfish", "ricerca"]
    assert fatti[0][1] is True and fatti[0][2] is partita
    assert fatti[2][1] == "C:\\pgn\\file.pgn"
    assert len(stati) == 4 and stati[0] is stati[3]
    assert stati[0].consultazione.token == FINTO and stati[0].filtri.fonte == "masters"


def test_nel_terminale_non_c_e():
    from orologic_modules import strato

    assert strato.faccia().consulta_database(None) is None
