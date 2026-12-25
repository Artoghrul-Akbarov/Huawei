from modemkit import debuglog as d


def u(s):
    return s.encode("utf-16-be").hex().upper()


def test_secrets_are_masked():
    d.on, _ = True, d.lines.clear()
    d.tx('AT^STGR=3,1,1,"4821"')
    d.tx("ATD+994501234567;")
    d.tx(f'AT+CMGS="{u("+994501234567")}"')
    d.tx('AT+CPIN="1234"')
    d.rx(f'+CMGL: 1,"REC READ","{u("+994501234567")}",,"26/12/25,05:00:00+16"\n{u("gizli mesaj")}\nOK')
    d.rx(f'+CLIP: "{u("+994501234567")}",145\n353412345678901\n+CUSD: 0,"Balans 5 AZN",15')
    d.rx(f'^STGI: "{u("Nomre +994501234567")}",8')
    out = "\n".join(d.lines)
    for secret in ("4821", "1234", "994501234567", u("+994501234567"), u("gizli mesaj"), "Balans", "353412345678901", u("Nomre +994501234567")):
        assert secret not in out, secret


def test_stk_lines_stay_readable():
    assert d.mask_tx("AT^STGR=0,0,1,2") == "AT^STGR=0,0,1,2"
    assert d.mask_rx("^STIN: 5, 0, 0") == "^STIN: 5, 0, 0"
    assert d.mask_rx("+CME ERROR: 14") == "+CME ERROR: 14"
    assert "kodu 7106" in d.mask_rx(f'^STGI: "{u("Yoxlama kodu 7106")}",8')


def test_sms_body_that_looks_like_a_reply_is_hidden():
    for line in ("> " + u("gizli"), "OK, sabah gorusek", "+5 AZN qaldi", "RING me later"):
        assert d.mask_rx(line).startswith("<gizlədildi"), line


def test_ucs2_text_full_of_digits_is_not_taken_for_a_number():
    assert "Asan Imza" in d.mask_rx(f'^STGI:0,2,"{u("Asan Imza")}"')


def test_gsm_hex_text_is_readable_but_numbers_stay_hidden():
    assert "«Asan Imza»" in d.mask_rx('^STGI:0,2,"4173616E20496D7A61"')
    assert d.mask_rx('^STGI:"' + "Zeng: 0501234567".encode().hex().upper() + '",4,1') == '^STGI:"<nömrə>",4,1'
    assert "5051234567" not in d.mask_rx("^X: 5051234567")
