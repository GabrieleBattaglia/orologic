# Orologic, prove delle impostazioni degli annunci (tappa T3 della GUI).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Le impostazioni degli annunci: i valori, il database e la finestra che
annuncia secondo le impostazioni, sul desktop nascosto di conftest.py, con
la voce sostituita dal registro."""

import pytest
import wx
from conftest import pompa
from GBsintesi import AUTOMATICA

from orologic_modules import annunci, dialoghi, storage


@pytest.fixture
def database_pulito():
    """Le prove che salvano tolgono poi la chiave dal database delle prove."""
    yield
    storage.UpdateDB(lambda db: db.pop(annunci.CHIAVE, None))


def test_i_predefiniti_e_i_valori_sbagliati():
    assert annunci.normalizza(None) == annunci.PREDEFINITE
    sbagliati = {"attivi": 1, "uscita": "dolphin", "destinazione": "altrove", "tasti_interrompono": "si", "sconosciuta": 3}
    assert annunci.normalizza(sbagliati) == annunci.PREDEFINITE
    giusti = {"attivi": False, "uscita": "nvda", "destinazione": "braille", "tasti_interrompono": False, "testo_interrompe": True}
    assert annunci.normalizza(giusti) == giusti


def test_di_partenza_i_tasti_interrompono_e_il_resto_si_accoda():
    valori = annunci.normalizza({})
    assert annunci.interrompe(valori, dal_tasto=True)
    assert not annunci.interrompe(valori, dal_tasto=False)
    assert valori["uscita"] == AUTOMATICA


def test_le_impostazioni_si_salvano_nel_database(database_pulito):
    valori = annunci.normalizza({"destinazione": "entrambi", "testo_interrompe": True})
    annunci.salva(valori)
    assert annunci.carica() == valori
    assert storage.LoadDB()["volume"] == 0.0


def test_le_righe_delle_impostazioni():
    valori = annunci.normalizza({})
    assert annunci.riga("attivi", valori) == "Annunci: sì"
    assert annunci.riga("destinazione", valori) == "Destinazione degli annunci: solo la sintesi"
    assert annunci.riga("tasti_interrompono", valori) == "La risposta a un tasto: interrompe l'annuncio in corso"
    assert annunci.riga("testo_interrompe", valori) == "Il testo che arriva da sé: si accoda all'annuncio in corso"
    for voce in annunci.VOCI:
        nomi = [annunci.nome_della_scelta(voce, scelta) for scelta in annunci.SCELTE[voce]]
        assert len(set(nomi)) == len(nomi), voce


# La finestra.


def _annuncia(finestra, testo, causa):
    prima = len(finestra.sintesi.chiamate)
    finestra.faccia.scrivi(testo, causa)
    # La finestra mostra e annuncia nello stesso giro.
    assert pompa(lambda: testo.strip() in finestra.area.GetValue())
    return finestra.sintesi.chiamate[prima:]


def test_la_finestra_annuncia_secondo_le_impostazioni(finestra):
    assert _annuncia(finestra, "Tocca a te.\n", "tasto") == [("Tocca a te.", AUTOMATICA, "sintesi", True)]
    assert _annuncia(finestra, "Il nero ha mosso.\n", None) == [("Il nero ha mosso.", AUTOMATICA, "sintesi", False)]
    finestra.annunci = annunci.normalizza(
        {"uscita": "nvda", "destinazione": "entrambi", "tasti_interrompono": False, "testo_interrompe": True}
    )
    # Alla voce e, per la coda del braille, alla barra (R89).
    assert _annuncia(finestra, "Tocca ancora a te.\n", "tasto") == [("Tocca ancora a te.", "nvda", "sintesi", False), ("Tocca ancora a te.", "nvda", "braille", False)]
    assert _annuncia(finestra, "Il bianco ha mosso.\n", None) == [("Il bianco ha mosso.", "nvda", "sintesi", True), ("Il bianco ha mosso.", "nvda", "braille", False)]
    finestra.annunci = annunci.normalizza({"attivi": False})
    assert _annuncia(finestra, "Silenzio.\n", "tasto") == []
    assert "Silenzio." in finestra.area.GetValue()


def test_la_finestra_delle_impostazioni_cambia_e_salva(finestra, monkeypatch, database_pulito):
    proposte = []

    def scegli(genitore, titolo, voci, scelta):
        proposte.append((titolo, voci, scelta))
        return voci.index("sintesi e braille")

    monkeypatch.setattr(finestra, "scegli", scegli)
    voci = [(voce, annunci.riga(voce, finestra.annunci)) for voce in annunci.VOCI]
    dialogo = dialoghi.FinestraImpostazioni(finestra, voci, finestra.gestore.cambia)
    try:
        assert dialogo.lista.GetName() == "Impostazioni"
        assert dialogo.lista.GetCount() == len(annunci.VOCI)
        dialogo.lista.SetSelection(annunci.VOCI.index("destinazione"))
        dialogo.cambia()
        assert proposte == [("Destinazione degli annunci", ["sintesi e braille", "solo la sintesi", "solo il braille"], 1)]
        assert dialogo.lista.GetString(2) == "Destinazione degli annunci: sintesi e braille"
        assert dialogo.lista.GetSelection() == 2
        assert finestra.annunci["destinazione"] == "entrambi"
        assert annunci.carica()["destinazione"] == "entrambi"
        # Annullare la scelta non cambia niente.
        monkeypatch.setattr(finestra, "scegli", lambda *_argomenti: None)
        dialogo.cambia()
        assert finestra.annunci["destinazione"] == "entrambi"
    finally:
        dialogo.Destroy()


def test_ctrl_virgola_apre_le_impostazioni_e_il_fuoco_torna_all_area(finestra):
    """La finestra vera, modale, con il nucleo fermo: si chiude da sola
    poco dopo, come con Esc, e il fuoco torna alla console."""
    viste = []

    def chiudi():
        for aperta in wx.GetTopLevelWindows():
            if isinstance(aperta, dialoghi.FinestraImpostazioni) and aperta.IsModal():
                viste.append((aperta.GetTitle(), aperta.IsMaximized(), aperta.lista.GetString(0)))
                aperta.EndModal(wx.ID_CANCEL)
                return
        wx.CallLater(50, chiudi)

    wx.CallLater(50, chiudi)
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(ord(","))
    evento.SetControlDown(True)
    finestra._tasto_della_finestra(evento)
    assert viste == [("Impostazioni", True, "Tempo analisi default (sec): 1.0")]
    pompa(lambda: False, 0.1)
    assert wx.Window.FindFocus() is finestra.area


def test_il_filtro_delle_impostazioni(app):
    voci = [("a", "Annunci: sì"), ("b", "Volume dei suoni: 40%"), ("c", "Destinazione degli annunci: solo la sintesi")]
    cambiate = []
    dialogo = dialoghi.FinestraImpostazioni(None, voci, lambda chiave, _dialogo: cambiate.append(chiave))
    try:
        assert dialogo.filtro.GetName() == "Filtro delle voci"
        dialogo.filtro.ChangeValue("annùnci")
        dialogo.filtra()
        assert [dialogo.lista.GetString(i) for i in range(dialogo.lista.GetCount())] == ["Annunci: sì", "Destinazione degli annunci: solo la sintesi"]
        dialogo.lista.SetSelection(1)
        dialogo.cambia()
        assert cambiate == ["c"]
        # Il filtro guarda solo il nome, la parte prima dei due punti.
        dialogo.filtro.ChangeValue("sintesi")
        dialogo.filtra()
        assert dialogo.lista.GetString(0) == "Nessuna voce contiene sintesi."
        dialogo.cambia()
        assert cambiate == ["c"]
        dialogo.filtro.ChangeValue("")
        dialogo.filtra()
        assert dialogo.lista.GetCount() == 3
        assert dialogo.lista.GetStringSelection() == "Destinazione degli annunci: solo la sintesi"
    finally:
        dialogo.Destroy()


def test_le_righe_di_un_annuncio_passano_tutte_dalla_barra(finestra, monkeypatch):
    """R89, dal collaudo di Gabriele: con gli annunci al solo braille, di un
    annuncio di piu' righe restava sulla barra l'ultima. Le righe passano
    dalla coda, una dopo l'altra."""
    from orologic_modules import finestra as modulo_finestra

    monkeypatch.setattr(modulo_finestra, "MINIMO_DEL_BRAILLE", 0.05)
    finestra.annunci = annunci.normalizza({"uscita": "nvda", "destinazione": "braille", "testo_interrompe": False})
    prima = len(finestra.sintesi.chiamate)
    finestra.faccia.scrivi("Prima riga.\nSeconda riga.\nTerza riga.\n", None)

    def alla_barra():
        return [testo for testo, _chiave, dove, _interrompi in finestra.sintesi.chiamate[prima:] if dove == "braille"]

    assert pompa(lambda: len(alla_barra()) >= 3, 3)
    assert alla_barra()[:3] == ["Prima riga.", "Seconda riga.", "Terza riga."]
    assert not [chiamata for chiamata in finestra.sintesi.chiamate[prima:] if chiamata[2] == "sintesi"]


def _solo_braille(finestra, monkeypatch, minimo=0.05):
    from orologic_modules import finestra as modulo_finestra

    monkeypatch.setattr(modulo_finestra, "MINIMO_DEL_BRAILLE", minimo)
    finestra.annunci = annunci.normalizza({"uscita": "nvda", "destinazione": "braille", "testo_interrompe": False})
    prima = len(finestra.sintesi.chiamate)

    def alla_barra():
        return [testo for testo, _chiave, dove, _interrompi in finestra.sintesi.chiamate[prima:] if dove == "braille"]

    return alla_barra


def test_la_coda_della_barra_ha_un_tetto(finestra, monkeypatch):
    """R127: la coda del braille non aveva tetto, e dopo un'uscita di trenta
    righe la barra riceveva un messaggio ogni due secondi per un minuto. Ora
    la coda tiene poche righe, e una riga dice quante ne restano nell'area.
    R156: oltre il tetto se ne vanno le righe piu' vecchie in fila, non le
    piu' nuove; la prima e' gia' sulla barra."""
    from orologic_modules import finestra as modulo_finestra

    alla_barra = _solo_braille(finestra, monkeypatch)
    massimo = modulo_finestra.MASSIMO_DEL_BRAILLE
    finestra.faccia.scrivi("".join(f"Riga {numero}.\n" for numero in range(1, 31)), None)
    assert pompa(lambda: len(alla_barra()) >= massimo + 1, 5)
    pompa(lambda: False, 0.3)
    tenute = [f"Riga {numero}." for numero in range(30 - massimo + 2, 31)]
    assert alla_barra() == ["Riga 1.", *tenute, f"Altre {30 - massimo} righe nell'area."]


def test_la_riga_delle_altre_aspetta_il_suo_turno(finestra, monkeypatch):
    """R156: la riga Altre n righe nell'area. usciva appena mostrata
    l'ultima, e la copriva: l'ultima restava zero secondi invece del suo
    tempo. Con una riga sola diceva Altre 1 righe."""
    import itertools
    import time

    from orologic_modules import finestra as modulo_finestra

    minimo = 0.25
    monkeypatch.setattr(modulo_finestra, "MINIMO_DEL_BRAILLE", minimo)
    finestra.annunci = annunci.normalizza({"uscita": "nvda", "destinazione": "braille", "testo_interrompe": False})
    tempi = []
    vera = finestra.sintesi.dici

    def dici(testo, chiave=None, dove="entrambi", interrompi=False):
        if dove == "braille":
            tempi.append((testo, time.monotonic()))
        return vera(testo, chiave, dove, interrompi)

    monkeypatch.setattr(finestra.sintesi, "dici", dici)
    righe = modulo_finestra.MASSIMO_DEL_BRAILLE + 1
    finestra.faccia.scrivi("".join(f"Riga {numero}.\n" for numero in range(1, righe + 1)), None)
    assert pompa(lambda: len(tempi) >= righe, 10)
    pompa(lambda: False, minimo * 2)
    attesi = ["Riga 1.", *[f"Riga {numero}." for numero in range(3, righe + 1)], "Un'altra riga nell'area."]
    assert [testo for testo, _ora in tempi] == attesi
    for (_prima, ora), (_dopo, poi) in itertools.pairwise(tempi):
        assert poi - ora >= minimo - 0.05


def test_dopo_un_tasto_la_riga_del_cursore_torna_subito_alla_barra(finestra, monkeypatch):
    """R156: dopo un tasto la coda si svuotava, ma la riga del cursore
    aspettava ancora il tempo dell'ultimo blocco mostrato, due secondi,
    prima di tornare alla barra."""
    import wx

    alla_barra = _solo_braille(finestra, monkeypatch, minimo=2.0)
    finestra.faccia.scrivi("Prima.\nSeconda.\n", None)
    assert pompa(lambda: alla_barra() == ["Prima."], 3)
    finestra.area.SetFocus()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.area, 2)
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_DOWN)
    finestra._tasto_della_finestra(evento)
    finestra.area.SetInsertionPoint(0)
    finestra.braille_indietro = True
    mandati = len(finestra.al_braille_mandati)
    finestra._ripassa_il_braille()
    assert len(finestra.al_braille_mandati) == mandati + 1


def test_un_tasto_svuota_la_coda_della_barra(finestra, monkeypatch):
    """R127: la coda si svuotava solo con un annuncio che interrompe, non
    quando si preme un tasto: si rileggeva con le frecce e la barra riceveva
    ancora i messaggi vecchi."""
    import wx

    alla_barra = _solo_braille(finestra, monkeypatch, minimo=0.5)
    finestra.faccia.scrivi("Prima.\nSeconda.\nTerza.\nQuarta.\n", None)
    assert pompa(lambda: alla_barra() == ["Prima."], 3)
    evento = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
    evento.SetKeyCode(wx.WXK_DOWN)
    finestra._tasto_della_finestra(evento)
    assert finestra.coda_del_braille.in_fila == 0
    pompa(lambda: False, 1.2)
    assert alla_barra() == ["Prima."]


def test_all_apertura_di_un_dialogo_la_coda_si_svuota_e_i_suoi_annunci_passano(finestra, monkeypatch):
    """R127: con la scacchiera o un dialogo aperto i messaggi vecchi della
    coda coprivano quello che si leggeva. R144: la coda si svuotava a ogni
    riga finche' il dialogo restava aperto, e gli annunci chiesti dal
    dialogo stesso con annuncia, come Partita salvata nell'archivio., non
    arrivavano piu' alla barra. Ora la coda si svuota una volta,
    all'apertura, e gli annunci di dopo passano. Il dialogo e' vero, sul
    desktop nascosto: la prova di prima fingeva di riconoscerlo."""
    import wx

    alla_barra = _solo_braille(finestra, monkeypatch, minimo=0.5)
    finestra.faccia.scrivi("Prima.\nSeconda.\nTerza.\n", None)
    assert pompa(lambda: alla_barra() == ["Prima."], 3)
    dialogo = wx.Dialog(finestra, title="Prova")

    def dentro():
        finestra.annuncia(["Partita salvata nell'archivio."])
        wx.CallLater(1500, dialogo.EndModal, wx.ID_OK)

    wx.CallLater(50, dentro)
    try:
        dialogo.ShowModal()
    finally:
        dialogo.Destroy()
    assert alla_barra() == ["Prima.", "Partita salvata nell'archivio."]


def test_l_ultima_riga_della_coda_ha_il_suo_tempo(finestra, monkeypatch):
    """R127: finita la coda, il ripasso rimandava subito la riga del cursore,
    e l'ultima riga di un annuncio poteva restare sulla barra un secondo."""
    import wx

    alla_barra = _solo_braille(finestra, monkeypatch, minimo=0.6)
    finestra.faccia.scrivi("Prima.\nUltima.\n", None)
    assert pompa(lambda: alla_barra() == ["Prima.", "Ultima."], 3)
    finestra.area.SetFocus()
    assert pompa(lambda: wx.Window.FindFocus() is finestra.area, 2)
    finestra.area.SetInsertionPoint(0)
    finestra.braille_indietro = True
    mandati = len(finestra.al_braille_mandati)
    finestra._ripassa_il_braille()
    assert len(finestra.al_braille_mandati) == mandati
    # Passato il suo tempo, la riga del cursore torna alla barra.
    pompa(lambda: False, 0.7)
    finestra.braille_indietro = True
    finestra._ripassa_il_braille()
    assert len(finestra.al_braille_mandati) == mandati + 1


def _nel_dialogo(finestra, quando, azione, dopo=1500, prima=None, finche=None):
    """Un dialogo modale vero, sul desktop nascosto: azione dopo quando
    millesimi, e la chiusura dopo altri dopo. Con prima, l'azione aspetta
    anche che prima() sia vera; con finche, la chiusura aspetta che
    finche() sia vera, al piu' cinque secondi. Le attese a tempo fisso
    avevano margini di 150-250 millesimi, e su una macchina carica le prove
    potevano fallire senza difetto (R226)."""
    import time

    import wx

    dialogo = wx.Dialog(finestra, title="Prova")
    limite = {}

    def chiudi_quando_si_puo():
        if finche() or time.monotonic() > limite["chiusura"]:
            dialogo.EndModal(wx.ID_OK)
        else:
            wx.CallLater(20, chiudi_quando_si_puo)

    def dentro():
        if prima is not None and not prima() and time.monotonic() < limite["azione"]:
            wx.CallLater(20, dentro)
            return
        azione()
        if finche is None:
            wx.CallLater(dopo, dialogo.EndModal, wx.ID_OK)
        else:
            limite["chiusura"] = time.monotonic() + 5
            wx.CallLater(20, chiudi_quando_si_puo)

    limite["azione"] = time.monotonic() + 5
    wx.CallLater(quando, dentro)
    try:
        dialogo.ShowModal()
    finally:
        dialogo.Destroy()


def test_nel_dialogo_un_annuncio_prende_il_posto_di_quelli_in_fila(finestra, monkeypatch):
    """R172: nei dialoghi gli annunci si accodavano a due secondi l'uno, e
    nessun tasto li toglieva: scorrendo in fretta dodici voci la
    spiegazione di quella su cui ci si ferma arrivava dopo dodici secondi,
    e poi usciva "Un'altra riga nell'area.", che in un dialogo e' falsa. Ora
    un annuncio del dialogo toglie quelli dello stesso dialogo ancora in
    fila, senza la riga delle altre."""
    import time

    minimo = 0.5
    alla_barra = _solo_braille(finestra, monkeypatch, minimo=minimo)
    arrivi = {}

    def scorri():
        for numero in range(1, 13):
            finestra.annuncia([f"Voce {numero}."])
        arrivi["fine"] = time.monotonic()

    _nel_dialogo(finestra, 50, scorri, finche=lambda: "Voce 12." in alla_barra())
    assert "Voce 12." in alla_barra()
    assert not any("nell'area" in testo for testo in alla_barra())


def test_la_riga_delle_altre_resta_anche_se_arrivano_altre_righe(finestra, monkeypatch):
    """R172: la riga Altre n righe nell'area. entrava in fila come le
    altre, e se intanto arrivavano righe nuove il tetto buttava lei, e il
    numero finale era sbagliato. Ora resta, col suo numero."""
    from orologic_modules import finestra as modulo_finestra

    alla_barra = _solo_braille(finestra, monkeypatch, minimo=0.4)
    massimo = modulo_finestra.MASSIMO_DEL_BRAILLE
    finestra.faccia.scrivi("".join(f"Riga {numero}.\n" for numero in range(1, 31)), None)
    assert pompa(lambda: "Riga 30." in alla_barra(), 10)
    assert pompa(lambda: finestra.coda_del_braille.in_fila == 1, 1)
    finestra.faccia.scrivi("".join(f"Nuova {numero}.\n" for numero in range(1, massimo + 2)), None)
    assert pompa(lambda: f"Altre {30 - massimo} righe nell'area." in alla_barra(), 10)


def test_il_primo_annuncio_del_dialogo_non_aspetta_il_blocco_saltato(finestra, monkeypatch):
    """R172: quando era il blocco della coda a vedere il dialogo nuovo, la
    coda si svuotava, ma il primo annuncio del dialogo aspettava ancora il
    tempo del blocco saltato, due secondi."""
    import time

    minimo = 1.0
    alla_barra = _solo_braille(finestra, monkeypatch, minimo=minimo)
    tempi = {}
    vera = finestra.sintesi.dici

    def dici(testo, chiave=None, dove="entrambi", interrompi=False):
        if dove == "braille" and testo == "Dal dialogo.":
            tempi["arrivo"] = time.monotonic()
        return vera(testo, chiave, dove, interrompi)

    monkeypatch.setattr(finestra.sintesi, "dici", dici)
    finestra.faccia.scrivi("Prima.\nSeconda.\nTerza.\n", None)
    assert pompa(lambda: alla_barra() == ["Prima."], 3)

    def annuncia():
        tempi["annuncio"] = time.monotonic()
        finestra.annuncia(["Dal dialogo."])

    # Il blocco di Seconda. scatta dopo il minimo, col dialogo aperto, e
    # vede il dialogo nuovo; l'annuncio arriva quando il blocco e' saltato.
    _nel_dialogo(finestra, 50, annuncia, prima=lambda: finestra._barra_da_liberare, finche=lambda: "Dal dialogo." in alla_barra())
    assert alla_barra() == ["Prima.", "Dal dialogo."]
    assert tempi["arrivo"] - tempi["annuncio"] < minimo / 2
