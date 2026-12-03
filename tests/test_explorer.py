# Orologic, prove di Consulta database: l'explorer di Lichess.
# Autori: Gabriele Battaglia (IZ4APU) & ClaudIA (Claude Opus 5.5, modalita' auto).

"""Consulta database, issue 84, parte A: i filtri e le loro parole, le
domande all'explorer, la memoria, il passo delle richieste, il token solo
dove serve, le voci dell'albero, la raccolta del ramo a fette e il file.
Tutto su risposte finte: la rete vera non si tocca."""

import datetime
import urllib.parse

import chess
import pytest

from orologic_modules import explorer, rete

# Un token finto: quello vero non entra mai nelle prove.
FINTO = "token-finto"


def _risposta(mosse=(("e2e4", "e4", 40, 20, 0, 2300), ("d2d4", "d4", 20, 10, 10, 2250)), migliori=("g1",), recenti=("g2",), apertura=None):
    return {
        "white": 60, "draws": 30, "black": 10,
        "moves": [{"uci": u, "san": s, "white": w, "draws": d, "black": b, "averageRating": e} for u, s, w, d, b, e in mosse],
        "topGames": [_partita(i) for i in migliori],
        "recentGames": [_partita(i) for i in recenti],
        "opening": apertura,
    }


def _partita(identificativo, vincitore="white", cadenza="rapid"):
    return {"id": identificativo, "winner": vincitore, "speed": cadenza, "white": {"name": "Alfa", "rating": 2400},
            "black": {"name": "Beta", "rating": 2300}, "year": 2024, "month": "2024-03"}


class Finta(explorer.Consultazione):
    """Risposte finte, un orologio finto e le domande registrate."""

    def __init__(self, token=FINTO, risposte=None, testi=None):
        super().__init__(token)
        self.domande = []
        self.letture = []
        self.dormite = []
        self.orologio = 1000.0
        self.risposte = risposte or (lambda _url: (_risposta(), None))
        self.testi = testi or (lambda _url, _testo: ("[Event \"x\"]\n\n1. e4 1-0", None))

    def leggi_json(self, url, token=None):
        self.domande.append((url, token))
        return self.risposte(url)

    def leggi(self, url, metodo="GET", accetta=None, testo=None):
        self.letture.append((url, metodo, accetta, testo))
        return self.testi(url, testo)

    def dormi(self, secondi):
        self.dormite.append(secondi)
        self.orologio += secondi

    def adesso(self):
        return self.orologio


def _parametri(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True))


# I filtri.


def test_filtri_preimpostati_di_gabriele():
    filtri = explorer.Filtri()
    assert filtri.fonte == "lichess"
    assert filtri.cadenze == ("blitz", "rapid", "classical")
    assert filtri.fasce == (2200, 2500)


def test_filtri_salvati_tornano_uguali_e_i_valori_sbagliati_al_preimpostato():
    filtri = explorer.Filtri(fonte="masters", cadenze=("rapid",), fasce=(2500,), dal_mese="2020-01", all_anno="2024")
    assert explorer.Filtri.da_dizionario(filtri.come_dizionario()) == filtri
    strani = explorer.Filtri.da_dizionario({"fonte": "altro", "cadenze": "rapid", "fasce": [2200, 1234], "dal_mese": "2020", "dall_anno": 2020})
    assert strani.fonte == "lichess"
    assert strani.cadenze == explorer.CADENZE_PREIMPOSTATE
    assert strani.fasce == (2200,)
    assert strani.dal_mese == "" and strani.dall_anno == ""
    assert explorer.Filtri.da_dizionario(None) == explorer.Filtri()


def test_controlla_dice_cosa_non_va():
    assert explorer.controlla(explorer.Filtri()) is None
    assert "cadenza" in explorer.controlla(explorer.Filtri(cadenze=()))
    assert "fascia" in explorer.controlla(explorer.Filtri(fasce=()))
    assert "2024-13" in explorer.controlla(explorer.Filtri(dal_mese="2024-13"))
    assert "marzo non va" in explorer.controlla(explorer.Filtri(al_mese="marzo"))
    assert explorer.controlla(explorer.Filtri(dal_mese="2025-01", al_mese="2024-12")) is not None
    # Per i Maestri le cadenze non contano, gli anni si'.
    assert explorer.controlla(explorer.Filtri(fonte="masters", cadenze=())) is None
    assert "20" in explorer.controlla(explorer.Filtri(fonte="masters", dall_anno="20"))
    assert explorer.controlla(explorer.Filtri(fonte="masters", dall_anno="2024", all_anno="2020")) is not None


def test_descrizione_dei_filtri():
    testo = explorer.descrizione_dei_filtri(explorer.Filtri(dal_mese="2020-01"))
    assert testo.startswith("Tutto Lichess")
    assert "Blitz, Rapid, Classica" in testo
    assert "2200, 2500" in testo
    assert "2020-01" in testo
    assert explorer.descrizione_dei_filtri(explorer.Filtri(fonte="masters")) == "Maestri; tutto il periodo"
    assert "fino a 2010" in explorer.descrizione_dei_filtri(explorer.Filtri(fonte="masters", all_anno="2010"))


def test_nomi_delle_fasce():
    assert explorer.nome_della_fascia(0) == "da 0 a 999"
    assert explorer.nome_della_fascia(2200) == "da 2200 a 2499"
    assert explorer.nome_della_fascia(2500) == "da 2500 in su"


# Le domande.


def test_parametri_di_tutto_lichess_e_dei_maestri():
    valori = explorer.parametri(["e2e4", "c7c5"], explorer.Filtri(dal_mese="2020-01", al_mese="2024-12"))
    assert valori["play"] == "e2e4,c7c5"
    assert valori["speeds"] == "blitz,rapid,classical"
    assert valori["ratings"] == "2200,2500"
    assert valori["since"] == "2020-01" and valori["until"] == "2024-12"
    assert valori["topGames"] == valori["recentGames"] == 4
    maestri = explorer.parametri([], explorer.Filtri(fonte="masters", dall_anno="2000"))
    assert maestri["topGames"] == 15
    assert maestri["since"] == "2000"
    assert "speeds" not in maestri and "ratings" not in maestri and "until" not in maestri
    assert explorer.indirizzo([], explorer.Filtri(fonte="masters")).startswith("https://explorer.lichess.org/masters?")


def test_la_memoria_non_interroga_due_volte():
    finta = Finta()
    filtri = explorer.Filtri()
    primo, errore = finta.posizione(["e2e4"], filtri)
    assert errore is None
    secondo, _errore = finta.posizione(["e2e4"], filtri)
    assert secondo is primo
    assert len(finta.domande) == 1
    assert finta.posizioni_consultate == 1
    # Filtri diversi, domanda nuova.
    finta.posizione(["e2e4"], explorer.Filtri(fasce=(2500,)))
    assert len(finta.domande) == 2


def test_il_token_solo_a_tutto_lichess():
    finta = Finta()
    finta.posizione([], explorer.Filtri())
    finta.posizione([], explorer.Filtri(fonte="masters"))
    (url_lichess, token_lichess), (url_maestri, token_maestri) = finta.domande
    assert url_lichess.startswith("https://explorer.lichess.org/lichess?")
    assert token_lichess == FINTO
    assert url_maestri.startswith("https://explorer.lichess.org/masters?")
    assert token_maestri is None


def test_senza_token_tutto_lichess_non_si_interroga():
    finta = Finta(token=None)
    dati, errore = finta.posizione([], explorer.Filtri())
    assert dati is None
    assert "login" in errore
    assert finta.domande == []
    dati, errore = finta.posizione([], explorer.Filtri(fonte="masters"))
    assert errore is None and dati["moves"]


def test_errori_della_rete_e_risposte_strane():
    finta = Finta(risposte=lambda _url: (None, rete.ErroreDiRete("Lichess sta limitando le richieste.", 429)))
    dati, errore = finta.posizione([], explorer.Filtri())
    assert dati is None and errore == "Lichess sta limitando le richieste."
    assert finta.in_memoria([], explorer.Filtri()) is None
    finta.risposte = lambda _url: ({"altro": 1}, None)
    assert finta.posizione([], explorer.Filtri())[1] == "La risposta del server non e' comprensibile."


def test_il_passo_delle_richieste():
    finta = Finta()
    filtri = explorer.Filtri()
    finta.posizione(["e2e4"], filtri, intervallo=2.0)
    assert finta.dormite == []
    finta.posizione(["d2d4"], filtri, intervallo=2.0)
    assert sum(finta.dormite) == pytest.approx(2.0)
    # Una fermata durante l'attesa: niente domanda.
    dati, errore = finta.posizione(["c2c4"], filtri, intervallo=2.0, fermato=lambda: True)
    assert dati is None and errore is None
    assert len(finta.domande) == 2


# Le partite.


def test_pgn_della_partita_senza_token():
    finta = Finta()
    testo, errore = finta.pgn_della_partita("masters", "abc123")
    assert errore is None and testo.startswith("[Event")
    testo, errore = finta.pgn_della_partita("lichess", "XyZ98765")
    assert [lettura[0] for lettura in finta.letture] == ["https://explorer.lichess.org/masters/pgn/abc123", "https://lichess.org/game/export/XyZ98765"]
    assert all(lettura[2] == "application/x-chess-pgn" for lettura in finta.letture)
    assert finta.pgn_della_partita("lichess", "../altro")[1] == "La partita non ha un identificativo valido."
    finta.testi = lambda _url, _testo: ("  ", None)
    assert finta.pgn_della_partita("lichess", "abc")[1] == "Il server ha risposto senza dati."


def test_pgn_in_blocco_a_trecento_per_volta():
    finta = Finta(testi=lambda _url, testo: (f"[Event \"{testo.count(',') + 1}\"]\n\n1-0\n", None))
    identificativi = [f"id{n}" for n in range(450)]
    testo, errore = finta.pgn_in_blocco(identificativi)
    assert errore is None
    assert [lettura[0] for lettura in finta.letture] == ["https://lichess.org/api/games/export/_ids"] * 2
    assert all(lettura[1] == "POST" for lettura in finta.letture)
    assert finta.letture[0][3] == ",".join(identificativi[:300])
    assert '[Event "300"]' in testo and '[Event "150"]' in testo


def test_voce_della_mossa():
    board = chess.Board()
    mossa = {"uci": "e2e4", "san": "e4", "white": 40, "draws": 20, "black": 0, "averageRating": 2300}
    voce = explorer.voce_della_mossa(board, mossa, 100)
    assert "(e4): 60 partite, 60.0%, B:67% P:33% N:0%, Elo medio 2300" in voce
    assert "Qui finiscono" not in voce
    sola = explorer.voce_della_mossa(board, {"uci": "e2e4", "white": 1, "draws": 0, "black": 0}, 1)
    assert "(e4): 1 partita, 100.0%" in sola and "Elo medio" not in sola
    profonda = chess.Board()
    for _n in range(12):
        for uci in ("g1f3", "g8f6", "f3g1", "f6g8"):
            profonda.push_uci(uci)
    profonda.push_uci("g1f3")
    assert profonda.ply() == explorer.SEMIMOSSE_MASSIME - 1
    assert "Qui finiscono i dati dell'explorer" in explorer.voce_della_mossa(profonda, {"uci": "g8f6", "white": 1, "draws": 0, "black": 0}, 1)


def test_voce_della_partita_e_partite_d_esempio():
    dati = _risposta(migliori=("g1", "g2"), recenti=("g2", "g3"))
    partite = explorer.partite_d_esempio(dati)
    assert [(p["id"], p["recente"]) for p in partite] == [("g1", False), ("g2", False), ("g3", True)]
    assert explorer.voce_della_partita(partite[0]) == "Alfa (2400) - Beta (2300), 1-0, Rapid, 2024-03"
    assert explorer.voce_della_partita(partite[2], recente=True).endswith(", recente")
    patta = {"id": "m1", "winner": None, "white": {"name": "Carlsen, M."}, "black": {"name": "Caruana, F.", "rating": 2800}, "year": 2019}
    assert explorer.voce_della_partita(patta) == "Carlsen, M. - Caruana, F. (2800), 1/2-1/2, 2019"
    assert explorer.partite_d_esempio({"moves": []}) == []


def test_nome_dell_apertura_e_linea():
    assert explorer.nome_dell_apertura({"opening": {"eco": "B20", "name": "Sicilian Defense"}}) == "B20 Sicilian Defense"
    assert explorer.nome_dell_apertura({"opening": None}) == ""
    assert explorer.nome_dell_apertura(None) == ""
    assert explorer.linea(["e2e4", "c7c5", "g1f3"]) == "1. e4 c5 2. Nf3"
    assert explorer.linea([]) == "(radice)"


# La raccolta.


def test_fette_di_tutto_lichess():
    finta = Finta()
    filtri = explorer.Filtri(dal_mese="2024-11", al_mese="2025-02")
    finta.posizione(["e2e4"], filtri)
    fette = list(explorer.fette(["e2e4"], filtri, finta, datetime.date(2026, 12, 3)))
    assert fette[0] == (["e2e4"], filtri)
    assert [m for m, _f in fette[1:3]] == [["e2e4", "e2e4"], ["e2e4", "d2d4"]]
    periodi = [(f.dal_mese, f.al_mese) for _m, f in fette[3:]]
    assert periodi == [("2025-01", "2025-02"), ("2024-11", "2024-12"),
                       ("2025-02", "2025-02"), ("2025-01", "2025-01"), ("2024-12", "2024-12"), ("2024-11", "2024-11")]


def test_fette_dei_maestri_per_anno_dal_piu_recente():
    finta = Finta()
    filtri = explorer.Filtri(fonte="masters", dall_anno="2023")
    fette = list(explorer.fette([], filtri, finta, datetime.date(2025, 6, 1)))
    # La posizione non e' in memoria: niente mosse figlie.
    assert [(f.dall_anno, f.all_anno) for _m, f in fette[1:]] == [("2025", "2025"), ("2024", "2024"), ("2023", "2023")]


def test_raccogli_fino_a_cento_senza_doppioni():
    contatore = iter(range(10000))

    def risposte(_url):
        # Ogni domanda: una partita gia' vista e tre nuove.
        nuove = [f"n{next(contatore)}" for _n in range(3)]
        return _risposta(migliori=("vista", *nuove), recenti=()), None

    finta = Finta(risposte=risposte)
    passi = []
    partite, errore = finta.raccogli(["e2e4"], explorer.Filtri(), oggi=datetime.date(2026, 12, 3), avanzamento=lambda n, r: passi.append((n, r)))
    assert errore is None
    identificativi = [p["id"] for p in partite]
    assert len(identificativi) == explorer.PARTITE_DA_RACCOGLIERE == len(set(identificativi))
    assert passi[-1][0] == 100
    # Una ogni due secondi, nelle serie.
    assert all(secondi <= explorer.INTERVALLO_DELLE_SERIE for secondi in finta.dormite)
    assert sum(finta.dormite) == pytest.approx(explorer.INTERVALLO_DELLE_SERIE * (len(finta.domande) - 1))


def test_raccogli_si_ferma_alle_richieste_massime_e_con_l_errore():
    finta = Finta(risposte=lambda _url: (_risposta(migliori=("sempre",), recenti=()), None))
    partite, errore = finta.raccogli([], explorer.Filtri(), oggi=datetime.date(2026, 12, 3))
    assert [p["id"] for p in partite] == ["sempre"]
    assert len(finta.domande) == explorer.RICHIESTE_DELLA_RACCOLTA
    domande = iter(range(100))

    def poi_errore(_url):
        if next(domande) < 2:
            return _risposta(migliori=(f"a{len(finta.domande)}",), recenti=()), None
        return None, "Server non raggiungibile."

    finta = Finta(risposte=poi_errore)
    partite, errore = finta.raccogli([], explorer.Filtri(), oggi=datetime.date(2026, 12, 3))
    assert errore == "Server non raggiungibile."
    assert len(partite) == 2


def test_raccogli_fermata():
    finta = Finta()
    partite, errore = finta.raccogli([], explorer.Filtri(), fermato=lambda: True)
    assert partite == [] and errore is None
    assert finta.domande == []


def test_nome_del_file():
    nome = explorer.nome_del_file("masters", '1. e4 c5 "?"', datetime.datetime(2026, 12, 3, 21, 30))
    assert nome == "Consulta database, Maestri, 1. e4 c5, 2026-12-03 21.30.pgn"
    lungo = explorer.nome_del_file("lichess", "1. e4 " * 30, datetime.datetime(2026, 12, 3, 21, 30))
    assert lungo.startswith("Consulta database, Tutto Lichess, 1. e4") and "..." in lungo


def test_scrivi_il_file(tmp_path):
    percorso = explorer.scrivi_il_file(str(tmp_path / "pgn"), "prova.pgn", "\n[Event \"x\"]\n\n1-0\n\n")
    with open(percorso, encoding="utf-8") as file:
        assert file.read() == "[Event \"x\"]\n\n1-0\n"


def test_salva_filtri_e_contatori(impostazioni_rimesse):
    finta = Finta()
    finta.posizioni_consultate, finta.partite_aperte, finta.partite_raccolte = 3, 2, 100
    filtri = explorer.Filtri(fonte="masters", dall_anno="2000")
    explorer.salva(filtri, finta)
    explorer.salva(filtri, finta)
    assert explorer.filtri_salvati() == filtri
    assert explorer.contatori() == {"posizioni": 3, "partite_aperte": 2, "partite_raccolte": 100}
    finta.posizioni_consultate = 1
    explorer.salva(filtri, finta)
    assert explorer.contatori()["posizioni"] == 4
    assert finta.posizioni_consultate == 0
    assert "4 posizioni consultate" in explorer.riga_dei_contatori(explorer.contatori())


# La rete.


def test_rete_manda_il_testo_semplice(monkeypatch):
    mandate = []

    class Risposta:
        def __enter__(self):
            return self

        def __exit__(self, *_argomenti):
            return False

        def read(self):
            return b"[Event \"x\"]"

    def apri_richiesta(richiesta, corpo=None, timeout=None):
        mandate.append((richiesta, corpo))
        return Risposta()

    monkeypatch.setattr(rete, "apri_richiesta", apri_richiesta)
    testo, errore = rete.leggi("https://lichess.org/api/games/export/_ids", metodo="POST", accetta="application/x-chess-pgn", testo="a,b")
    assert errore is None and testo == "[Event \"x\"]"
    richiesta, corpo = mandate[0]
    assert corpo == b"a,b"
    assert richiesta.get_header("Content-type") == "text/plain; charset=utf-8"
    assert richiesta.get_method() == "POST"
    assert richiesta.get_header("Authorization") is None
