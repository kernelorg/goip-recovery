# Zdalne odzyskiwanie GoIP przez reverse shell DHCP (`rvsh`)

Zdalne odzyskanie **zablokowanej / restartującej się w pętli bramki GSM
Hybertone/DBLTek GoIP** (stara gałąź `GS-4.01`, także `GST1610`) **bez konsoli
szeregowej**, z użyciem funkcji reverse shell obecnej już w fabrycznym firmware i
wyzwalanej jedną opcją DHCP. Następnie przeflashowanie sprawdzonego firmware przez
HTTP.

> ⚠️ **Ostrzeżenie bezpieczeństwa.** Poniższy mechanizm (opcja DHCP **168** → root
> reverse shell przy każdym starcie) to w praktyce **backdoor**: każdy, kto kontroluje
> lub podszywa się pod DHCP w sieci bramki, dostaje powłokę root na urządzeniu.
> Włączaj go **tylko tymczasowo do odzyskiwania**, w sieci pod Twoją kontrolą, i
> **usuń po zakończeniu**. Trzymaj takie bramki w izolowanym VLAN.

**Języki:** [English](README.md) · [Русский](README.ru.md) · [Українська](README.uk.md) · **Polski**

## Jak to działa

Fabryczny firmware używa BusyBox `udhcpc`. Jego skrypt obsługi dzierżawy
(`/etc/udhcpc/default.bound`) zawiera:

```sh
if [ -n "$cmdsvr" ]; then
    setsyscfg CMD_SVR="$cmdsvr"
    rvsh $cmdsvr
fi
```

- `cmdsvr` to **niestandardowa opcja DHCP, kod 168** (zadeklarowana w
  `/etc/dhcp.options` urządzenia jako `cmdsvr 168 string`).
- `rvsh` to aplet odwrotnej powłoki (reverse shell) firmowej powłoki: wykonuje
  `connect_to_host("host:port")`, przez `dup2()` podpina gniazdo do stdin/stdout i
  uruchamia interaktywną powłokę po TCP — **zwykły reverse shell, bez dodatkowego
  opakowania** (uzgadnianie `ISH/*` należy do innego apletu — `ish`).
- Skrypt działa w **systemie bazowym**, który zawiera `/bin/update` i `/sbin/up`,
  więc można przeflashować **nawet przy uszkodzonej partycji aplikacji (`/usr`)**,
  gdy interfejs WWW i telnet się nie podnoszą.

Czyli: podać urządzeniu opcję DHCP 168 = `twój_host:port`, przechwycić reverse
shell i wydać polecenie przeflashowania.

## Wymagania

- Host w **tej samej sieci LAN** co bramka.
- Kontrola nad **serwerem DHCP** obsługującym bramkę (przykład dla MikroTik).
- Sprawdzony firmware `.pkg` udostępniony przez **HTTP** (`update` na urządzeniu
  obsługuje http/ftp/tftp).

## Kroki

**1. Udostępnij firmware przez HTTP** (port nieuprzywilejowany wystarczy):

```sh
mkdir fwsrv && cp GS-4.01-102.pkg fwsrv/
cd fwsrv && python3 -m http.server 8080 --bind 0.0.0.0
```

**2. Uruchom nasłuch reverse shell** ([`recover_listener.py`](recover_listener.py)).
Po połączeniu sam wysyła polecenie odzyskiwania, przesyła wyjście i kończy na EOF:

```sh
python3 recover_listener.py 17000 "update http://TWÓJ_HOST:8080/GS-4.01-102.pkg" rvsh.log
```

Szybka alternatywa przez `netcat`:

```sh
{ sleep 2; echo "update http://TWÓJ_HOST:8080/GS-4.01-102.pkg"; cat; } | nc -lp 17000
```

**3. Zmuś serwer DHCP do wysłania opcji 168 = `TWÓJ_HOST:17000`.**
Urządzenie **nie żąda** tej opcji, więc trzeba ją wysłać **wymuszenie (force)**.
MikroTik RouterOS (dla `force=yes` wymagana v7.1rc5+):

```rsc
/ip dhcp-server option add name=cmdsvr code=168 value="'TWÓJ_HOST:17000'"
/ip dhcp-server option set [find name=cmdsvr] force=yes
/ip dhcp-server lease add address=GW_IP mac-address=GW_MAC server=TWÓJ_DHCP dhcp-option=cmdsvr
```

(Jeśli dynamiczna dzierżawa już istnieje: `make-static [find mac-address=GW_MAC]`,
następnie `set [find mac-address=GW_MAC] dhcp-option=cmdsvr`.)

**4. Poczekaj na odnowienie dzierżawy / restart.** Przy kolejnym przydziale
dzierżawy urządzenie wykona `rvsh TWÓJ_HOST:17000`, połączy się zwrotnie, nasłuch
wyśle `update ...`, urządzenie pobierze `.pkg`, zapisze partycje flash i uruchomi
się ponownie.

**5. Posprzątaj po sobie (usuń backdoor):**

```rsc
/ip dhcp-server option set [find name=cmdsvr] force=no
/ip dhcp-server lease remove [find mac-address=GW_MAC]
/ip dhcp-server option remove [find name=cmdsvr]
```

## Powłoka interaktywna

Aby uzyskać żywą powłokę (wpisywać polecenia i widzieć wyjście) zamiast jednego
polecenia, uruchom [`rvsh_shell.py`](rvsh_shell.py) **we własnym terminalu**
(wymaga prawdziwego TTY; nie działa w tle):

```sh
python3 rvsh_shell.py 17000            # tryb liniowy (domyślny)
python3 rvsh_shell.py 17000 --raw      # tryb surowy: Ctrl-C/strzałki idą do urządzenia
python3 rvsh_shell.py 17000 --loop     # ponowne przyjmowanie po każdym restarcie
python3 rvsh_shell.py 17000 --cmd "cat /etc/VERSION"   # auto-polecenie, potem interaktyw
```

Dopóki opcja 168 jest ustawiona, urządzenie otwiera tę powłokę przy każdym
przydziale DHCP. W trybie liniowym wyjście: Ctrl-D; w trybie `--raw` wyjście: **Ctrl-]**.

## Dlaczego nie działa dopełnianie Tab i klawisze sterujące

**Dopełnianie Tab nie działa na tym urządzeniu, a klawisze sterujące zachowują się
dziwnie.** Trzy niezależne przyczyny (wszystkie potwierdzone na firmware):

1. **Nasłuch domyślnie trzyma Twój terminal w trybie liniowym (cooked)** —
   naciśnięcia są buforowane do Enter, a znaki sterujące (Ctrl-C, strzałki, Tab)
   obsługuje lokalny terminal, nie urządzenie. Użyj `rvsh_shell.py --raw`, aby
   przechodziły bezpośrednio (Enter/CR jest tłumaczony na LF, dodano lokalne echo;
   wyjście: Ctrl-]).
2. **`rvsh` daje surowe gniazdo, a nie PTY.** Zdalna powłoka nie ma terminala
   sterującego (`isatty()` = false): brak edycji linii, echa, kontroli zadań,
   dostarczania sygnałów. `--raw` to tu tylko półśrodek.
3. **Powłoka urządzenia to BusyBox v1.00-rc3 (2005) `msh`**, która **nie ma w
   ogóle readline/historii/dopełniania** — więc dopełnianie Tab po prostu nie
   istnieje, niezależnie od klienta i transportu.

**Dla pełnoprawnego terminala** (echo, edycja linii, Ctrl-C) użyj **PTY przez
telnet**, który zapewnia firmware (`telnetd` przydziela pty na sesję):

- Na fabrycznym firmware `telnetd` startuje przy rozruchu, więc wystarczy:
  `telnet <ip-urządzenia>`.
- Z sesji `rvsh` (urządzenie wciąż na wpół uruchomione): wykonaj `/sbin/telnetd &`,
  następnie `telnet <ip-urządzenia>` z Twojego hosta.
- Dopełnianie Tab i tak nie będzie dostępne — powłoka go nie ma.

## Weryfikacja

Sprawdź, że opcja dotarła do klienta, przechwytując pakiet DHCP ACK
(`/tool sniffer` lub `tcpdump`): powinna w nim być opcja 168 z wartością ASCII, a
następnie TCP `SYN` od bramki do Twojego nasłuchu na porcie 17000.

## Uwagi

- Zweryfikowane na firmware `GS-4.01-102` (uClinux, Linux 2.4.27, ARM).
- Reverse shell zamyka się, gdy urządzenie restartuje po `update` — to normalne.
- Jeśli po kilku cyklach DHCP nic się nie połączy, opcja 168 nie dociera do
  klienta: sprawdź `force=yes` oraz że wartość dekoduje się do zwykłego ciągu
  `host:port`. Awaryjnie — konsola szeregowa (`ttyS0`, powłoka root bez logowania).

## Licencja

Public-domain / CC0. Używaj na własne ryzyko, tylko na urządzeniach i w sieciach, które posiadasz.
