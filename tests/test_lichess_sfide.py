# Orologic, prove delle sfide e delle varianti di Lichess (rilievi R20 e
# R125 della revisione 2).
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.6, UltraCode).

"""Orologic su Lichess gioca gli scacchi standard, Chess960 e, dalla 9.15.0,
le sette varianti di varianti.py (issue 77): prima, per scelta di Gabriele
del 26 novembre 2026 (R20), restavano fuori. Una sfida ricevuta in una
variante che Orologic non conosce, o con una cadenza che la Board API non
gioca, si rifiuta con un messaggio prima di accettarla (R125). La rete non
si tocca: le risposte di Lichess sono finte."""

import pytest

from orologic_modules import lichess_app, lichess_board


def _sfida(variante="standard", limite=600, incremento=0, nome=None):
    return {
        "id": "abcd1234",
        "variant": {"key": variante, "name": nome or variante},
        "speed": "rapid",
        "timeControl": {"type": "clock", "limit": limite, "increment": incremento, "show": f"{limite // 60}+{incremento}"},
        "challenger": {"name": "Rossi"},
        "rated": False,
    }


def test_le_sfide_che_orologic_non_gioca():
    perche = lichess_app.perche_non_si_gioca
    assert perche(_sfida()) is None
    assert perche(_sfida("chess960", 300, 3)) is None
    for variante in ("crazyhouse", "antichess", "atomic", "horde", "kingOfTheHill", "racingKings", "threeCheck"):
        assert perche(_sfida(variante)) is None
    frase, motivo = perche(_sfida("nuovissima", nome="Nuovissima"))
    assert motivo == "variant" and "Nuovissima" in frase
    frase, motivo = perche(_sfida(limite=60))
    assert motivo == "tooFast" and "bullet" in frase
    corrispondenza = {"id": "x", "variant": {"key": "standard"}, "timeControl": {"type": "correspondence", "daysPerTurn": 2}}
    assert perche(corrispondenza) is None


@pytest.mark.parametrize(("sfida", "motivo"), [(_sfida("nuovissima", nome="Nuovissima"), "variant"), (_sfida(limite=30), "tooFast")])
def test_la_sfida_che_non_si_gioca_si_rifiuta_prima_di_accettarla(monkeypatch, sfida, motivo):
    monkeypatch.setattr(lichess_app, "get_challenges", lambda *_argomenti, **_opzioni: ([sfida], []))
    scelte = iter(["1", "."])
    monkeypatch.setattr(lichess_app, "menu", lambda *_argomenti, **_opzioni: next(scelte))
    monkeypatch.setattr(lichess_app, "key", lambda *_argomenti, **_opzioni: "\r")
    monkeypatch.setattr(lichess_app, "accept_challenge", lambda *_argomenti: pytest.fail("la sfida non si accetta"))
    monkeypatch.setattr(lichess_board, "play_game", lambda *_argomenti: pytest.fail("la partita non parte"))
    rifiutate = []
    monkeypatch.setattr(lichess_app, "decline_challenge", lambda token, sfida_id, motivo=None: rifiutate.append((token, sfida_id, motivo)) or True)
    lichess_app.rispondi_alle_sfide("token", "prova")
    assert rifiutate == [("token", "abcd1234", motivo)]


def test_il_rifiuto_dice_il_motivo_a_lichess(monkeypatch):
    mandate = []
    monkeypatch.setattr(lichess_app.rete, "invia", lambda url, token=None, dati=None, **_opzioni: mandate.append((url, dati)) or (True, None))
    assert lichess_app.decline_challenge("token", "abcd1234", "variant")
    assert mandate == [("https://lichess.org/api/challenge/abcd1234/decline", {"reason": "variant"})]


def test_la_partita_standard_non_chiede_la_variante(monkeypatch):
    monkeypatch.setattr(lichess_app, "dgt", lambda *_argomenti, **_opzioni: "10+0")
    risposte = iter([True, False])
    monkeypatch.setattr(lichess_app, "enter_escape", lambda *_argomenti, **_opzioni: next(risposte))
    menu_mostrati = []

    def menu(voci, **_opzioni):
        menu_mostrati.append(dict(voci))
        return "1"

    monkeypatch.setattr(lichess_app, "menu", menu)
    parametri = lichess_app.get_game_params()
    assert parametri["variant"] == "standard"
    # L'unico menu e' quello del colore: l'elenco delle varianti esce solo a
    # chi non vuole una partita standard.
    assert len(menu_mostrati) == 1 and "chess960" not in menu_mostrati[0]


def test_una_partita_in_una_variante_sconosciuta_non_si_gioca():
    """R20: una partita aperta da Lichess in una variante, per esempio
    cominciata dal sito, faceva cadere Orologic alla prima mossa, perche' la
    scacchiera era sempre quella standard. Ora ogni variante di Lichess ha
    la sua, e la guardia resta per quelle che nasceranno."""
    assert lichess_board.variante_giocabile("standard")
    assert lichess_board.variante_giocabile("chess960")
    assert lichess_board.variante_giocabile("crazyhouse")
    assert not lichess_board.variante_giocabile("nuovissima")
    # Da una posizione data le regole sono quelle standard.
    assert lichess_board.variante_giocabile("fromPosition")
    assert lichess_app.perche_non_si_gioca(_sfida("fromPosition")) is None


PARAMETRI_DELLA_RICERCA = {"color": "random", "variant": "standard", "rated": False, "clock_limit": 600, "clock_increment": 0, "days": None, "rating_range": ""}


def _ricerca_finta(monkeypatch, letture):
    """La ricerca di un avversario con Lichess finto: letture e' l'elenco
    delle risposte alle partite in corso, una per lettura; il flusso della
    richiesta si chiude subito. Restituisce le richieste mandate."""
    from orologic_modules import strato

    class FlussoVuoto:
        """Come la risposta vera: un contesto che si legge riga per riga."""

        def __enter__(self):
            return self

        def __exit__(self, *_errore):
            return False

        def __iter__(self):
            return iter([])

    letture = list(letture)
    lette = []

    def leggi_json(indirizzo, **_opzioni):
        lette.append(indirizzo)
        return letture.pop(0) if len(letture) > 1 else letture[0]

    richieste = []

    def apri(indirizzo, **_opzioni):
        richieste.append(indirizzo)
        return FlussoVuoto(), None

    monkeypatch.setattr(lichess_app.rete, "leggi_json", leggi_json)
    monkeypatch.setattr(lichess_app.rete, "apri", apri)
    monkeypatch.setattr(lichess_app, "Acusticator", lambda *_a, **_k: None)
    monkeypatch.setattr(strato, "kbhit", lambda: False)
    return richieste, lette


def test_la_ricerca_non_parte_se_le_partite_in_corso_non_si_leggono(monkeypatch, capsys):
    """R123: se la prima lettura delle partite in corso falliva, l'elenco
    vuoto faceva prendere una partita vecchia per Avversario trovato."""
    richieste, _lette = _ricerca_finta(monkeypatch, [(None, "senza rete")])
    assert lichess_app.seek_game("token", PARAMETRI_DELLA_RICERCA) is None
    assert richieste == []
    assert "senza rete" in capsys.readouterr().out


def test_la_partita_abbinata_si_vede_appena_il_flusso_si_chiude(monkeypatch):
    """R123: dopo l'abbinamento la richiesta si ripubblicava prima che il
    sondaggio vedesse la partita. Ora la partita si cerca appena il flusso
    della richiesta si chiude; e le partite in corso si chiedono fino a
    cinquanta, perche' con piu' di nove una vecchia passava per nuova."""
    vecchie = {"nowPlaying": [{"gameId": f"vecchia{numero}"} for numero in range(12)]}
    con_la_nuova = {"nowPlaying": [*vecchie["nowPlaying"], {"gameId": "nuova"}]}
    richieste, lette = _ricerca_finta(monkeypatch, [(vecchie, None), (con_la_nuova, None)])
    assert lichess_app.seek_game("token", PARAMETRI_DELLA_RICERCA) == "nuova"
    assert len(richieste) == 1
    assert all("nb=50" in indirizzo for indirizzo in lette)


def test_dopo_l_abbinamento_la_partita_si_aspetta_prima_di_ripubblicare(monkeypatch):
    """R162: chiuso il flusso della richiesta, se la partita non era ancora
    fra quelle in corso la richiesta si ripubblicava dopo un secondo, e
    poteva aprirne un'altra. Ora la partita si cerca per qualche secondo."""
    vecchie = {"nowPlaying": [{"gameId": "vecchia"}]}
    con_la_nuova = {"nowPlaying": [{"gameId": "vecchia"}, {"gameId": "nuova"}]}
    richieste, _lette = _ricerca_finta(monkeypatch, [(vecchie, None), (vecchie, None), (con_la_nuova, None)])
    assert lichess_app.seek_game("token", PARAMETRI_DELLA_RICERCA) == "nuova"
    assert len(richieste) == 1


def test_la_pagina_del_token_gia_compilata():
    """Il login apre la creazione del token coi permessi di Orologic gia'
    spuntati e la descrizione scritta (Gabriele, 4 dicembre 2026)."""
    indirizzo = lichess_app.indirizzo_del_token()
    assert indirizzo.startswith("https://lichess.org/account/oauth/token/create?")
    assert indirizzo.endswith("&description=Orologic")
    for permesso in ("challenge:read", "challenge:write", "board:play", "puzzle:read", "puzzle:write",
                     "follow:read", "follow:write", "msg:write", "tournament:write", "team:read", "team:write"):
        assert f"scopes%5B%5D={permesso}&" in indirizzo
    # Permette anche di allontanare i membri: lo chiedera' solo chi
    # organizza (Gabriele, 22 dicembre 2026).
    assert "team:lead" not in indirizzo


@pytest.mark.parametrize("mancante", [None, "team:read"])
def test_il_login_dice_i_permessi_che_mancano_al_token(monkeypatch, tmp_path, capsys, mancante):
    """Issue 57: un token creato a mano puo' avere meno permessi di quelli
    che Orologic usa, e si scopriva solo al primo rifiuto."""
    permessi = frozenset(p for p in lichess_app.PERMESSI_DEL_TOKEN if p != mancante)
    monkeypatch.setattr(lichess_app, "SECRETS_FILE", str(tmp_path / "secrets.json"))
    monkeypatch.setattr(lichess_app, "key", lambda *_a, **_o: "\r")
    monkeypatch.setattr(lichess_app.webbrowser, "open", lambda _indirizzo: True)
    monkeypatch.setattr(lichess_app, "dgt", lambda *_a, **_o: "finto")
    monkeypatch.setattr(lichess_app, "fetch_profile_info", lambda _token: {"username": "io"})
    monkeypatch.setattr(lichess_app.rete, "permessi_del_token", lambda _token: (permessi, None))
    assert lichess_app.menu_login({}) == {"username": "io"}
    detto = capsys.readouterr().out
    assert "Benvenuto, io" in detto
    assert ("A questo token mancano dei permessi: team:read." in detto) == (mancante is not None)


def test_la_voce_delle_sfide_non_ripete_la_chiave():
    voce = lichess_app.voce_delle_sfide([{"challenger": {"name": "Mario"}}], [])
    assert not voce.startswith("Sfide")
    assert "Mario" in voce


def test_una_partita_di_torneo_non_e_l_avversario_cercato(monkeypatch):
    """Issue 57: la partita di un'arena o di uno svizzero che comincia mentre
    si cerca un avversario si apriva come se fosse quella cercata."""
    vecchie = {"nowPlaying": [{"gameId": "vecchia"}]}
    di_torneo = {"nowPlaying": [{"gameId": "vecchia"}, {"gameId": "svizzera", "swissId": "s1"}, {"gameId": "arena", "tournamentId": "t1"}]}
    con_la_nuova = {"nowPlaying": [*di_torneo["nowPlaying"], {"gameId": "nuova"}]}
    _richieste, lette = _ricerca_finta(monkeypatch, [(vecchie, None), (di_torneo, None), (con_la_nuova, None)])
    assert lichess_app.seek_game("token", PARAMETRI_DELLA_RICERCA) == "nuova"
    assert len(lette) >= 3
