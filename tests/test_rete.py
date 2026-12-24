# Orologic, prove degli strumenti di rete (rilievi R34 e R35 della revisione
# 2, 26 novembre 2026).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Niente rete vera: gli indirizzi si controllano nella richiesta preparata,
e gli errori si fingono sostituendo rete.apri_richiesta, l'unico punto da cui
Orologic apre un indirizzo."""

import email.message
import http.client
import io
import socket
import urllib.error

import pytest

from orologic_modules import rete


@pytest.fixture(autouse=True)
def senza_freno():
    rete.azzera_limite()
    yield
    rete.azzera_limite()


def test_i_nomi_con_spazi_e_accenti_si_codificano():
    richiesta = rete.prepara("https://lichess.org/api/user/Mario Rossè?x=1&y=a%20b")
    assert richiesta.full_url == "https://lichess.org/api/user/Mario%20Ross%C3%A8?x=1&y=a%20b"


def test_il_429_con_un_corpo_mette_il_freno():
    corpo = io.BytesIO(b'{"error": "Too many requests"}')
    errore = urllib.error.HTTPError("https://lichess.org/api/x", 429, "Too Many Requests", email.message.Message(), corpo)
    messaggio = rete._messaggio_http(errore)
    assert "limitando le richieste" in messaggio
    assert rete.attesa_residua() > 0


@pytest.mark.parametrize("errore", [http.client.IncompleteRead(b""), http.client.InvalidURL("x"), UnicodeEncodeError("ascii", "è", 0, 1, "no")])
def test_gli_errori_del_protocollo_non_fanno_cadere(monkeypatch, errore):
    def guasto(*a, **k):
        raise errore

    monkeypatch.setattr(rete, "apri_richiesta", guasto)
    risposta, messaggio = rete.apri("https://lichess.org/api/x")
    assert risposta is None and messaggio.startswith("Connessione non riuscita")


@pytest.mark.parametrize(
    ("motivo", "non_partita"),
    [(socket.gaierror(11001, "x"), True), (ConnectionRefusedError(), True), (TimeoutError(), False), (ConnectionResetError(), False)],
)
def test_la_richiesta_che_non_e_partita(monkeypatch, motivo, non_partita):
    """Chi crea un torneo puo' riprovare senza paura solo se la richiesta non
    e' arrivata di sicuro (issue 57)."""

    def guasto(*a, **k):
        raise urllib.error.URLError(motivo)

    monkeypatch.setattr(rete, "apri_richiesta", guasto)
    _risposta, errore = rete.apri("https://lichess.org/api/x")
    assert errore.non_partita == non_partita and errore.codice is None and str(errore)


def test_col_freno_acceso_la_richiesta_non_parte(monkeypatch):
    monkeypatch.setattr(rete, "attesa_residua", lambda: 42.0)
    _risposta, errore = rete.apri("https://lichess.org/api/x")
    assert errore.non_partita and "riprova fra 43 secondi" in errore


def test_una_lettura_interrotta_a_meta(monkeypatch):
    class Risposta:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            raise http.client.IncompleteRead(b"mezzo")

    monkeypatch.setattr(rete, "apri_richiesta", lambda *a, **k: Risposta())
    testo, messaggio = rete.leggi("https://lichess.org/api/x")
    assert testo is None and messaggio.startswith("Lettura interrotta")


def test_gli_errori_degli_altri_server_non_parlano_di_lichess():
    errore = urllib.error.HTTPError("https://api.github.com/repos/x", 403, "Forbidden", email.message.Message(), io.BytesIO(b""))
    assert rete._messaggio_http(errore) == "Il server ha risposto con l'errore 403."
    errore = urllib.error.HTTPError("https://api.github.com/repos/x", 429, "Too Many", email.message.Message(), io.BytesIO(b""))
    rete._messaggio_http(errore)
    assert rete.attesa_residua() == 0


@pytest.mark.parametrize(
    ("indirizzo", "atteso"),
    [
        ("https://lichess.org/api/games/user/x", True),
        ("https://www.lichess.org/abc", True),
        ("https://lichess.org.altro.example/x", False),
        ("http://lichess.org/x", False),
        ("https://altro.example/?lichess.org", False),
    ],
)
def test_il_token_solo_a_lichess(indirizzo, atteso):
    assert rete.e_di_lichess(indirizzo) is atteso


def test_la_ricerca_manda_il_token_solo_a_lichess(monkeypatch):
    """R39: la ricerca PGN aggiungeva il token a ogni indirizzo con la
    scritta lichess.org."""
    from orologic_modules import lichess_app, pgn_search

    richieste = []
    monkeypatch.setattr(lichess_app, "load_secrets", lambda: {"lichess_token": "segreto"})
    monkeypatch.setattr(rete, "apri_richiesta", lambda richiesta, **k: richieste.append(richiesta))
    pgn_search._apri_indirizzo("https://lichess.org.altro.example/partite.pgn")
    pgn_search._apri_indirizzo("https://lichess.org/api/games/user/x")
    assert [r.get_header("Authorization") for r in richieste] == [None, "Bearer segreto"]


# R38: le credenziali di Lichess.


def test_le_credenziali_si_scrivono_solo_se_cambiano(tmp_path, monkeypatch):
    from orologic_modules import lichess_app, storage

    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(tmp_path / "secrets.json"))
    scritture = []
    vera = storage.scrivi_json
    monkeypatch.setattr(storage, "scrivi_json", lambda percorso, dati, **k: (scritture.append(dati), vera(percorso, dati, **k)))
    lichess_app.save_secrets({"lichess_token": "t", "lichess_username": "u"})
    lichess_app.save_secrets({"lichess_token": "t", "lichess_username": "u"})
    assert len(scritture) == 1
    assert lichess_app.load_secrets() == {"lichess_token": "t", "lichess_username": "u"}


def test_le_credenziali_guaste_vanno_da_parte(tmp_path, monkeypatch, capsys):
    from orologic_modules import lichess_app

    file = tmp_path / "secrets.json"
    file.write_text("{ guasto", encoding="utf-8")
    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(file))
    assert lichess_app.load_secrets() == {}
    assert "messe da parte" in capsys.readouterr().out
    assert any(p.name.startswith("secrets.json.danneggiato-") for p in tmp_path.iterdir())
    assert lichess_app.load_secrets() == {}


# R58: i punteggi di Memoboard.


def test_un_record_guasto_non_fa_perdere_le_classifiche(tmp_path, monkeypatch):
    import json

    from orologic_modules import memoboard_app

    file = tmp_path / "memoboard_scores.json"
    dati = {"colors": [{"username": "gabry", "net_per_minute": 12.5}, {"username": "rotto", "net_per_minute": "tanti"}], "knights": [], "bishops": [], "mixed": []}
    file.write_text(json.dumps(dati), encoding="utf-8")
    monkeypatch.setattr(memoboard_app, "SCORES_FILE", str(file))
    punteggi = memoboard_app.load_scores()
    assert [r["username"] for r in punteggi["colors"]] == ["Gabry"]
    assert [p.name for p in tmp_path.iterdir()] == ["memoboard_scores.json"]


def test_senza_copia_il_file_dei_punteggi_non_si_copre(tmp_path, monkeypatch):
    from orologic_modules import memoboard_app, storage

    file = tmp_path / "memoboard_scores.json"
    file.write_text("{ guasto", encoding="utf-8")
    monkeypatch.setattr(memoboard_app, "SCORES_FILE", str(file))
    monkeypatch.setattr(storage, "metti_da_parte", lambda percorso: None)
    monkeypatch.setitem(memoboard_app._PUNTEGGI, "non_letti", False)
    memoboard_app.save_scores(memoboard_app.load_scores())
    assert file.read_text(encoding="utf-8") == "{ guasto"


def test_l_alfiere_sorteggia_prima_la_casa():
    """R59: le diagonali da due case uscivano nel 15% delle domande."""
    import random

    from orologic_modules import memoboard_app

    random.seed(59)
    corte = {"A7", "B8", "G1", "H2", "A2", "B1", "G8", "H7"}
    domande = [memoboard_app.case_dell_alfiere() for _volta in range(4000)]
    for sq1, sq2, sono in domande:
        stessa = any(sq1 in linea and sq2 in linea for linea in memoboard_app.diagonals.values())
        assert sq1 != sq2 and stessa == sono
    gia_corte = sum(1 for sq1, sq2, sono in domande if sono and {sq1, sq2} <= corte)
    assert gia_corte / 4000 < 0.03


# R80: il flusso degli eventi di Lichess.


def test_il_token_revocato_ferma_l_ascolto_e_si_dice(monkeypatch, capsys):
    import threading

    from orologic_modules import lichess_eventi
    from orologic_modules.config import _

    chiamate = []
    revocato = lichess_eventi.rete.ErroreDiRete(_("Il token di accesso non e' piu' valido: rifai il login a Lichess."), 401)
    monkeypatch.setattr(lichess_eventi.rete, "apri", lambda *a, **k: chiamate.append(1) or (None, revocato))
    monkeypatch.setattr(lichess_eventi, "ATTESA_DOPO_ERRORE", 0)
    filo = threading.Thread(target=lichess_eventi._ascolta, args=("token", "io", threading.Event()))
    filo.start()
    filo.join(3)
    assert not filo.is_alive() and chiamate == [1]
    assert "non arrivano piu'" in capsys.readouterr().out


def test_dopo_una_chiusura_pulita_si_riparte_subito(monkeypatch):
    """R80, con R122: dopo un flusso rimasto aperto, qui finto con una durata
    minima di zero secondi."""
    import contextlib
    import threading
    import time

    from orologic_modules import lichess_eventi

    monkeypatch.setattr(lichess_eventi, "FLUSSO_DURATO", 0)
    aperture = []
    ferma = threading.Event()

    def apri(*a, **k):
        aperture.append(time.monotonic())
        if len(aperture) == 2:
            ferma.set()
        return contextlib.nullcontext(iter([])), None

    monkeypatch.setattr(lichess_eventi.rete, "apri", apri)
    monkeypatch.setattr(lichess_eventi, "ATTESA_DOPO_LA_CHIUSURA", 0.05)
    filo = threading.Thread(target=lichess_eventi._ascolta, args=("token", "io", ferma))
    filo.start()
    filo.join(5)
    assert len(aperture) == 2 and aperture[1] - aperture[0] < 2


def test_gli_amici_hanno_lo_stato_online(monkeypatch):
    """R82: l'elenco dei seguiti non porta il campo online, e tutti
    risultavano sempre Offline."""
    from orologic_modules import lichess_app

    monkeypatch.setattr(lichess_app.rete, "leggi_righe_json", lambda *a, **k: ([{"id": "gabry", "username": "Gabry"}, {"id": "anna", "username": "Anna"}], None))
    chiesti = []

    def stato(indirizzo, **k):
        chiesti.append(indirizzo)
        return [{"id": "gabry", "online": True, "playingId": "AbCd1234"}, {"id": "anna"}], None

    monkeypatch.setattr(lichess_app.rete, "leggi_json", stato)
    amici = lichess_app.fetch_following("token")
    assert chiesti[0].endswith("ids=gabry,anna")
    assert amici[0]["online"] and amici[0]["playing"] == "https://lichess.org/AbCd1234"
    assert not amici[1]["online"] and "playing" not in amici[1]
    assert lichess_app.id_della_partita(amici[0]["playing"]) == "AbCd1234"


# R81: le squadre di una battaglia a squadre.


def test_le_squadre_nelle_varie_forme():
    from orologic_modules import lichess_tornei

    trova = lichess_tornei.squadre_del_torneo
    assert trova({"teamBattle": {"teams": {"a": "Alfa"}}}) == {"a": "Alfa"}
    assert trova({"teamBattle": {"teams": [["a", "Alfa"], ["b", "Beta"]]}}) == {"a": "Alfa", "b": "Beta"}
    assert trova({"teamBattle": {"teams": ["a", "b"]}}) == {"a": "a", "b": "b"}
    assert trova({"teamBattle": {"teams": [{"id": "a", "name": "Alfa"}]}}) == {"a": "Alfa"}
    assert trova({}) == {}


def test_le_cadenze_della_board_api():
    """R75: le sfide non controllavano la cadenza, mentre la Board API
    gioca solo rapid, classica e corrispondenza, e il blitz nelle sfide
    dirette."""
    from orologic_modules import lichess_app

    motivo = lichess_app.motivo_della_cadenza
    assert motivo(600, 0, True) is None
    assert motivo(300, 3, True) is not None
    assert motivo(300, 3, False) is None
    assert motivo(60, 0, False) is not None and "bullet" in motivo(60, 0, False)
    assert motivo(120, 2, False) is None


# R94: il ciclo comune degli esercizi di Memoboard.


@pytest.mark.parametrize("esercizio", ["ExKnights", "ExBishops", "ExColors"])
def test_gli_esercizi_a_due_risposte_col_ciclo_comune(monkeypatch, esercizio):
    from orologic_modules import memoboard_app

    monkeypatch.setattr(memoboard_app.strato, "svuota_tastiera", lambda: None)
    monkeypatch.setattr(memoboard_app, "key", lambda: "\r")
    monkeypatch.setattr(memoboard_app.time, "sleep", lambda _secondi: None)
    monkeypatch.setattr(memoboard_app, "Acusticator", lambda *_a, **_k: None)
    _punti, _elenco, _durata, tempi, giuste, errori, esiti = getattr(memoboard_app, esercizio)(20)
    assert len(tempi) == len(esiti) == 20
    assert giuste == esiti.count(True) and len(errori) == esiti.count(False)
    # Invio dice si': gli errori sono le domande dove la risposta era no.
    for errore in errori:
        assert errore["user_answer"] in ("y", "Bianco") and errore["correct_answer"] in ("n", "Nero")


def test_i_punteggi_dopo_un_file_che_non_si_leggeva(tmp_path, monkeypatch):
    """R114: la bandiera dei punteggi non letti non tornava mai falsa: da li'
    ogni salvataggio usciva in silenzio, e Memoboard diceva comunque che il
    risultato era salvato. save_scores ora dice se ha scritto."""
    from orologic_modules import memoboard_app, storage

    file = tmp_path / "memoboard_scores.json"
    file.write_text("{ guasto", encoding="utf-8")
    monkeypatch.setattr(memoboard_app, "SCORES_FILE", str(file))
    monkeypatch.setattr(storage, "metti_da_parte", lambda percorso: None)
    monkeypatch.setitem(memoboard_app._PUNTEGGI, "non_letti", False)
    assert memoboard_app.save_scores(memoboard_app.load_scores()) is False
    # Il file torna buono: la lettura dopo azzera la bandiera.
    file.write_text('{"colors": [], "knights": [], "bishops": [], "mixed": []}', encoding="utf-8")
    punteggi = memoboard_app.load_scores()
    punteggi["colors"].append({"username": "gabry", "net_per_minute": 3.0})
    assert memoboard_app.save_scores(punteggi) is True
    assert "Gabry" in file.read_text(encoding="utf-8")


def test_una_misura_scritta_come_testo_non_fa_mettere_da_parte_il_file(tmp_path, monkeypatch):
    """R114: una misura come "12.5" passava il controllo, poi l'ordinamento
    falliva fra testo e numero, e l'intero file andava da parte come guasto."""
    import json

    from orologic_modules import memoboard_app

    file = tmp_path / "memoboard_scores.json"
    dati = {"colors": [{"username": "gabry", "net_per_minute": "12.5"}, {"username": "cris", "net_per_minute": 7.0}], "knights": [], "bishops": [], "mixed": []}
    file.write_text(json.dumps(dati), encoding="utf-8")
    monkeypatch.setattr(memoboard_app, "SCORES_FILE", str(file))
    punteggi = memoboard_app.load_scores()
    assert [r["username"] for r in punteggi["colors"]] == ["Gabry", "Cris"]
    assert [p.name for p in tmp_path.iterdir()] == ["memoboard_scores.json"]


def test_il_file_dei_punteggi_che_non_si_lascia_leggere_non_e_guasto(tmp_path, monkeypatch):
    """R114: un file buono che in quel momento non si lasciava leggere, per
    un antivirus o una sincronizzazione, andava da parte come guasto, come il
    database di R7. Ora resta com'e', e la sessione non lo copre."""
    import builtins

    from orologic_modules import memoboard_app

    file = tmp_path / "memoboard_scores.json"
    file.write_text('{"colors": [{"username": "Gabry", "net_per_minute": 3.0}], "knights": [], "bishops": [], "mixed": []}', encoding="utf-8")
    monkeypatch.setattr(memoboard_app, "SCORES_FILE", str(file))
    vera = builtins.open

    def bloccata(percorso, *argomenti, **opzioni):
        if str(percorso) == str(file):
            raise PermissionError("tenuto da un altro programma")
        return vera(percorso, *argomenti, **opzioni)

    monkeypatch.setattr(builtins, "open", bloccata)
    punteggi = memoboard_app.load_scores()
    monkeypatch.setattr(builtins, "open", vera)
    assert [p.name for p in tmp_path.iterdir()] == ["memoboard_scores.json"]
    assert memoboard_app.save_scores(punteggi) is False
    assert "Gabry" in file.read_text(encoding="utf-8")


def test_un_flusso_degli_eventi_chiuso_subito_aspetta(monkeypatch):
    """R122: dopo una chiusura pulita il flusso degli eventi si riapriva ogni
    secondo: due Orologic sullo stesso token si chiudevano a vicenda una
    volta al secondo, e il 429 che ne veniva fermava anche le mosse. Ora il
    respiro breve vale solo per un flusso rimasto aperto."""
    import contextlib
    import threading
    import time

    from orologic_modules import lichess_eventi

    aperture = []
    ferma = threading.Event()

    def apri(*a, **k):
        aperture.append(time.monotonic())
        if len(aperture) == 2:
            ferma.set()
        return contextlib.nullcontext(iter([])), None

    monkeypatch.setattr(lichess_eventi.rete, "apri", apri)
    monkeypatch.setattr(lichess_eventi, "ATTESA_DOPO_LA_CHIUSURA", 0.05)
    monkeypatch.setattr(lichess_eventi, "ATTESA_DOPO_ERRORE", 0.6)
    filo = threading.Thread(target=lichess_eventi._ascolta, args=("token", "io", ferma))
    filo.start()
    filo.join(5)
    assert len(aperture) == 2 and aperture[1] - aperture[0] >= 0.5


@pytest.mark.parametrize("codice", [401, 403])
def test_il_token_respinto_si_dice_una_volta(monkeypatch, capsys, codice):
    """R122: il 403 di un token senza il permesso si ritentava per sempre
    senza dirlo, e l'avviso del token revocato tornava a ogni giro del menu,
    perche' ogni giro faceva ripartire l'ascolto."""
    from orologic_modules import lichess_eventi

    chiamate = []
    errore = lichess_eventi.rete.ErroreDiRete("respinto", codice)
    monkeypatch.setattr(lichess_eventi.rete, "apri", lambda *a, **k: chiamate.append(1) or (None, errore))
    monkeypatch.setattr(lichess_eventi, "ATTESA_DOPO_ERRORE", 0)
    monkeypatch.setitem(lichess_eventi._stato, "respinto", None)
    for _giro in range(3):
        lichess_eventi.avvia("token", "io")
        lichess_eventi._stato["thread"].join(3) if lichess_eventi._stato["thread"] else None
    lichess_eventi.ferma()
    assert chiamate == [1]
    assert capsys.readouterr().out.count("non arrivano piu'") == 1


def test_le_squadre_nella_forma_vera_di_lichess():
    """R124: la scheda vera di una battaglia a squadre manda le squadre come
    oggetto da id a coppia di nome e simbolo, e la voce del menu diventava
    "['21Community', 'objects.coin']". Qui la forma del JSON vero di un
    torneo del 26 novembre 2026."""
    from orologic_modules import lichess_tornei

    torneo = {"teamBattle": {"teams": {"21community": ["21Community", "objects.coin"], "lichess-swiss": ["Lichess Swiss", None]}, "nbLeaders": 5}}
    assert lichess_tornei.squadre_del_torneo(torneo) == {"21community": "21Community", "lichess-swiss": "Lichess Swiss"}


def test_le_credenziali_col_bom_si_leggono(tmp_path, monkeypatch):
    """R106: un secrets.json salvato dal Blocco note con la marca BOM si
    prendeva per guasto, e andava da parte col token dentro, in chiaro."""
    import codecs
    import json

    from orologic_modules import lichess_app

    file = tmp_path / "secrets.json"
    file.write_bytes(codecs.BOM_UTF8 + json.dumps({"lichess_token": "finto"}).encode("utf-8"))
    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(file))
    assert lichess_app.load_secrets() == {"lichess_token": "finto"}
    assert [p.name for p in tmp_path.iterdir()] == ["secrets.json"]


@pytest.mark.parametrize("col_token", [True, False])
def test_il_logout_toglie_anche_le_copie_messe_da_parte(tmp_path, monkeypatch, col_token):
    """R106: al logout restavano le copie di secrets.json messe da parte,
    col token di Lichess in chiaro."""
    import json

    from orologic_modules import lichess_app

    file = tmp_path / "secrets.json"
    file.write_text(json.dumps({"lichess_token": "finto", "lichess_username": "io"} if col_token else {}), encoding="utf-8")
    (tmp_path / "secrets.json.danneggiato-20261126-120000").write_text('{"lichess_token": "vecchio"}', encoding="utf-8")
    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(file))
    monkeypatch.setattr(lichess_app, "enter_escape", lambda *_argomenti: True)
    lichess_app.menu_logout({})
    assert [p.name for p in tmp_path.iterdir()] == ["secrets.json"]
    assert "lichess_token" not in json.loads(file.read_text(encoding="utf-8"))


def test_il_freno_di_lichess_non_ferma_gli_altri_server(monkeypatch):
    """R137: il freno del 429 di Lichess fermava per un minuto anche le
    richieste a GitHub, con la frase di Lichess."""
    errore = urllib.error.HTTPError("https://lichess.org/api/x", 429, "Too Many Requests", email.message.Message(), io.BytesIO(b""))
    rete._messaggio_http(errore)
    assert rete.attesa_residua() > 0
    aperte = []
    monkeypatch.setattr(rete, "apri_richiesta", lambda richiesta, dati=None, timeout=None: aperte.append(richiesta.full_url) or "risposta")
    try:
        assert rete.apri("https://api.github.com/repos/x") == ("risposta", None)
        risposta, messaggio = rete.apri("https://lichess.org/api/x")
        assert risposta is None and "Lichess" in messaggio
        assert aperte == ["https://api.github.com/repos/x"]
    finally:
        rete.azzera_limite()


def test_un_indirizzo_che_non_si_prepara_non_fa_cadere():
    """R137: prepara stava fuori dal try, e un indirizzo senza schema
    sollevava ValueError."""
    risposta, messaggio = rete.apri("indirizzo senza schema")
    assert risposta is None and messaggio.startswith("Connessione non riuscita")


def test_i_rinvii_non_portano_il_token_fuori_da_lichess():
    """R137, sicurezza: il token si decideva sull'indirizzo di partenza, ma
    urllib seguiva i rinvii portandosi l'intestazione Authorization anche
    verso un host che non e' Lichess."""
    gestore = rete._RinviiSenzaToken()
    finto = "segreto"
    richiesta = rete.prepara("https://lichess.org/api/games/user/x", token=finto)
    altrove = gestore.redirect_request(richiesta, None, 302, "Found", email.message.Message(), "https://altro.example/partite.pgn")
    assert altrove.get_header("Authorization") is None
    a_lichess = gestore.redirect_request(richiesta, None, 302, "Found", email.message.Message(), "https://lichess.org/api/games/user/y")
    assert a_lichess.get_header("Authorization") == "Bearer segreto"


def test_il_sito_di_pgn_extract_non_fa_cadere_su_un_errore_del_protocollo(monkeypatch):
    """R137: la seconda copia dell'apertura, quella del sito di pgn-extract,
    prendeva solo la famiglia OSError."""
    from orologic_modules import pgn_extract

    def tagliata(*_argomenti, **_opzioni):
        raise http.client.IncompleteRead(b"")

    monkeypatch.setattr(rete, "apri_richiesta", tagliata)
    risposta, messaggio = pgn_extract._apri("https://www.cs.kent.ac.uk/people/staff/djb/pgn-extract/", 5)
    assert risposta is None and messaggio


def test_l_attesa_del_torneo_parla_quando_cambiano_posto_punti_o_stato():
    """R139, scelta di Gabriele del 26 novembre 2026: nell'attesa del torneo
    la voce tace sui secondi e dice la riga quando cambiano il posto in
    classifica, i punti o lo stato. Prima il confronto toglieva tutte le
    cifre, e taceva anche sul posto."""
    from orologic_modules import lichess_tornei

    def vista(secondi, posto, punti=None, iniziato=True):
        giocatori = [{"name": "Prova", "rank": posto, "score": punti}] if punti is not None else []
        return {"isStarted": iniziato, "secondsToFinish": secondi, "me": {"rank": posto}, "standing": {"players": giocatori}}

    stato = lichess_tornei.stato_dell_attesa
    assert stato(vista(300, 12), "prova") == stato(vista(299, 12), "prova")
    assert stato(vista(300, 12), "prova") != stato(vista(300, 11), "prova")
    assert stato(vista(300, 12, 4), "prova") != stato(vista(300, 12, 6), "prova")
    assert stato(vista(300, 12, iniziato=False), "prova") != stato(vista(300, 12), "prova")


def test_un_indirizzo_malformato_non_fa_cadere_la_rete():
    """R163: e_di_lichess stava fuori dal try di rete.apri, e un indirizzo
    malformato sollevava invece di dare l'errore."""
    assert rete.e_di_lichess("http://[::1") is False
    risposta, errore = rete.apri("http://[::1")
    assert risposta is None and errore


def test_il_logout_che_non_si_salva_non_dice_il_falso(tmp_path, monkeypatch, capsys):
    """R163: Logout effettuato con successo, Token rimosso si diceva anche
    quando il salvataggio falliva e il token restava; e il provvisorio dei
    segreti, col token in chiaro, restava dopo il logout."""
    import json

    from orologic_modules import lichess_app, storage

    file = tmp_path / "secrets.json"
    file.write_text(json.dumps({"lichess_token": "finto"}), encoding="utf-8")
    (tmp_path / "secrets.json.abc123.tmp").write_text('{"lichess_token": "finto"}', encoding="utf-8")
    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(file))
    monkeypatch.setattr(lichess_app, "enter_escape", lambda *_argomenti: True)
    vera = storage.scrivi_json

    def rifiuta(*_argomenti, **_opzioni):
        raise OSError("disco in sola lettura")

    monkeypatch.setattr(storage, "scrivi_json", rifiuta)
    capsys.readouterr()
    lichess_app.menu_logout({})
    assert "Logout effettuato con successo" not in capsys.readouterr().out
    assert json.loads(file.read_text(encoding="utf-8")) == {"lichess_token": "finto"}
    monkeypatch.setattr(storage, "scrivi_json", vera)
    lichess_app.menu_logout({})
    assert [percorso.name for percorso in tmp_path.iterdir()] == ["secrets.json"]


# Issue 57: i permessi del token, e i motivi dei rifiuti.


def _lichess_rifiuta(monkeypatch, codice, corpo):
    """Lichess finto che risponde a tutto con quel codice e quel corpo."""

    def rifiuta(richiesta, *_a, **_k):
        raise urllib.error.HTTPError(richiesta.full_url, codice, "no", email.message.Message(), io.BytesIO(corpo.encode("utf-8")))

    monkeypatch.setattr(rete, "apri_richiesta", rifiuta)


RIFAI_IL_LOGIN = "Il token di accesso non e' piu' valido: rifai il login a Lichess."


@pytest.mark.parametrize(
    ("codice", "motivo", "attesa"),
    [
        (401, "No such token", RIFAI_IL_LOGIN),
        (401, "Missing authorization header", RIFAI_IL_LOGIN),
        (401, "", RIFAI_IL_LOGIN),
        (401, "This user cannot edit this swiss", "Lichess non ti permette questa operazione: This user cannot edit this swiss"),
        (403, "", "Il tuo token non ha i permessi necessari per questa operazione."),
        (403, "Wrong entry code", "Lichess non ti permette questa operazione: Wrong entry code"),
        (
            403,
            "Missing scope: team:read",
            "Al tuo token manca il permesso team:read, che serve per leggere le tue squadre. Fai logout e poi "
            "login in Orolichess: la pagina di Lichess si apre coi permessi gia' spuntati.",
        ),
        (
            403,
            "Missing scope: bot:play || board:play",
            "Al tuo token manca il permesso board:play. Fai logout e poi login in Orolichess: la pagina di "
            "Lichess si apre coi permessi gia' spuntati.",
        ),
    ],
)
def test_i_rifiuti_401_e_403_dicono_il_motivo(monkeypatch, codice, motivo, attesa):
    """Il motivo di Lichess si perdeva: ogni 401 mandava a rifare il login, e
    ogni 403 accusava il token."""
    import json

    _lichess_rifiuta(monkeypatch, codice, json.dumps({"error": motivo}) if motivo else "")
    dati, errore = rete.leggi_json("https://lichess.org/api/x", "finto")
    assert dati is None and errore == attesa
    assert errore.codice == codice and errore.motivo == motivo and errore.campi == {}


@pytest.mark.parametrize("codice", [400, 403])
def test_il_rifiuto_di_un_modulo_porta_i_campi(monkeypatch, codice):
    """La password sbagliata di una squadra arriva col testo tradotto da
    Lichess: chi chiede la riconosce dal nome del campo."""
    _lichess_rifiuta(monkeypatch, codice, '{"error": {"password": ["Codice errato"]}}')
    _dati, errore = rete.leggi_json("https://lichess.org/api/x", "finto")
    assert errore.campi == {"password": "Codice errato"}
    assert errore.motivo == "password: Codice errato" and errore.endswith("password: Codice errato")


@pytest.fixture
def lichess_dei_permessi(monkeypatch):
    """Lichess finto che conosce tre token, e si segna le richieste."""
    import json

    monkeypatch.setattr(rete, "_permessi_letti", {})
    conosciuti = {"vecchio": "board:play,tournament:write", "nuovo": "board:play,team:read,team:write", "nudo": ""}
    chieste = []

    def risponde(richiesta, dati=None, timeout=None):
        chieste.append((richiesta, dati))
        token = dati.decode("utf-8")
        esito = {"userId": "io", "scopes": conosciuti[token], "expires": None} if token in conosciuti else None
        return io.BytesIO(json.dumps({token: esito}).encode("utf-8"))

    monkeypatch.setattr(rete, "apri_richiesta", risponde)
    return chieste


def test_il_token_vecchio_si_riconosce_prima_di_provare(lichess_dei_permessi):
    assert rete.permessi_del_token("vecchio") == ({"board:play", "tournament:write"}, None)
    assert "team:read, che serve per leggere le tue squadre" in rete.manca_il_permesso("vecchio", "team:read")
    assert rete.manca_il_permesso("vecchio", "tournament:write") is None
    # Una domanda sola per sessione, solo a Lichess, col token nel corpo come
    # testo semplice.
    assert len(lichess_dei_permessi) == 1
    richiesta, dati = lichess_dei_permessi[0]
    assert richiesta.full_url == "https://lichess.org/api/token/test" and richiesta.get_method() == "POST"
    assert dati == b"vecchio" and richiesta.get_header("Content-type").startswith("text/plain")
    assert richiesta.get_header("Authorization") is None
    assert rete.manca_il_permesso("nuovo", "team:write") is None
    assert rete.manca_il_permesso("nudo", "team:write") is not None


def test_senza_risposta_sui_permessi_si_prova_lo_stesso(lichess_dei_permessi, monkeypatch):
    # Un token che Lichess non conosce piu': il rifiuto della richiesta dira'
    # di rifare il login.
    assert rete.permessi_del_token("revocato") == (None, RIFAI_IL_LOGIN)
    assert rete.manca_il_permesso("revocato", "team:read") is None
    _lichess_rifiuta(monkeypatch, 503, "")
    assert rete.manca_il_permesso("vecchio", "team:read") is None
