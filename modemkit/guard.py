"""AT konsolunun qoruması: yalnız təhlükəsiz bilinən əmrlər keçir, qalan hər şey bağlıdır."""
from __future__ import annotations
import re

# Adı belə olan əmrlərin hətta oxunuşu da bağlıdır (NV, yükləyici, kilid məlumatı, RF test, sistem)
DANGER = re.compile(r"[+^](NV\w*|\w*LOAD|RESET|\w*REBOOT|SECUBOOT\w*|SIMLOCK\w*|PHONE\w*|PHYNUM|DATALOCK|SHELL|HUK|"
                    r"FAC\w*|IDENTIFY\w*|INFORBU|SFM|TMODE|NANDBBC|RSF[RW]|\w*PWORD|WUPWD|PORT\w*|SETPORT|"
                    r"F(CHAN|TXON|DAC|RXON|PA|LNA|WAVE)|USBSWITCH|CIMEI|EGMR)", re.I)
QUERY = re.compile(r"AT[+^]\w+=?\?", re.I)
EXEC = {"AT", "ATI", "ATE0", "AT^SYSINFO", "AT^SYSINFOEX", "AT^HCSQ", "AT^HWVER", "AT^HVER", "AT^FHVER", "AT^SWVER",
        "AT^VERSION", "AT^PFVER", "AT^HGMR", "AT^ICCID", "AT^DSFLOWQRY", "AT^CELLINFO", "AT^CARDMODE", "AT^SPN",
        "AT^NWTIME", "AT+CSQ", "AT+CGMI", "AT+CGMM", "AT+CGMR", "AT+CGSN", "AT+GMI", "AT+GMM", "AT+GMR", "AT+GSN",
        "AT+CIMI", "AT+CNUM", "AT+CLCC", "AT+CLAC", "AT+CPAS", "AT+CBC", "AT+GCAP", "AT+CMGL", "AT+CGPADDR",
        "AT+CHUP"}
SET = re.compile(r"AT(\+(CMGF|CSCS|CMGL|CMGR|CPMS|CPBS|CPBR|CMEE|CREG|CGREG|CLIP|CUSD|CNMI|CGDCONT|CSDH)=[^;]*"
                 r"|\+COPS=(0|3,[0-2])|\+CCFC=[0-5],2|\^(CURC|STSF)=[0-2]|\^STGI=\d+,\d+"
                 r"|\^SYSCFG=(2|13|14),[0-3],[0-9A-F]{1,8},[0-2],[0-4])", re.I)


def allowed(cmd: str) -> bool:
    if DANGER.match(cmd[2:]):
        return False
    return cmd.upper() in EXEC or bool(QUERY.fullmatch(cmd)) or bool(SET.fullmatch(cmd))
