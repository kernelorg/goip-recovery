# GoIP remote recovery via DHCP reverse shell (`rvsh`)

Remotely recover a **bricked / boot-looping Hybertone/DBLTek GoIP GSM gateway**
(old `GS-4.01` branch, also `GST1610`) **without a serial console**, using a
reverse-shell feature that already exists in the stock firmware and is triggered
by a single DHCP option. Then reflash a known-good firmware over HTTP.

> ⚠️ **Security warning.** The mechanism below (DHCP option **168** → root reverse
> shell on every boot) is effectively a **backdoor**: anyone who controls or spoofs
> DHCP on the gateway's network gets a root shell on the device. Enable it **only
> temporarily for recovery**, on a network you control, and **remove it afterwards**.
> Keep such gateways in an isolated VLAN.

**Languages:** **English** · [Русский](README.ru.md) · [Українська](README.uk.md) · [Polski](README.pl.md)

## How it works

The stock firmware runs BusyBox `udhcpc`. Its bound handler
(`/etc/udhcpc/default.bound`) contains:

```sh
if [ -n "$cmdsvr" ]; then
    setsyscfg CMD_SVR="$cmdsvr"
    rvsh $cmdsvr
fi
```

- `cmdsvr` is a **custom DHCP option, code 168** (declared in the device's
  `/etc/dhcp.options` as `cmdsvr 168 string`).
- `rvsh` is a reverse-shell applet of the vendor shell: it does
  `connect_to_host("host:port")`, `dup2()`s the socket onto stdin/stdout and runs
  an interactive shell over the TCP connection — **a plain reverse shell, no extra
  framing** (the `ISH/*` handshake belongs to a different applet, `ish`).
- This handler runs in the **base system**, which contains `/bin/update` and
  `/sbin/up`, so you can reflash **even when the main application partition
  (`/usr`) is broken** and the web UI / telnet never come up.

So: feed the device DHCP option 168 = `your_host:port`, catch the reverse shell,
and tell it to flash.

## Requirements

- A host on the **same LAN** as the gateway.
- Control of the **DHCP server** that serves the gateway (MikroTik example below).
- A known-good firmware `.pkg` served over **HTTP** (the device's `update`
  supports http/ftp/tftp).

## Steps

**1. Serve the firmware over HTTP** (unprivileged port is fine):

```sh
mkdir fwsrv && cp GS-4.01-102.pkg fwsrv/
cd fwsrv && python3 -m http.server 8080 --bind 0.0.0.0
```

**2. Start the reverse-shell listener** ([`recover_listener.py`](recover_listener.py)).
On connect it sends the recovery command, streams the output and exits on EOF:

```sh
python3 recover_listener.py 17000 "update http://YOUR_HOST:8080/GS-4.01-102.pkg" rvsh.log
```

Quick `netcat` alternative:

```sh
{ sleep 2; echo "update http://YOUR_HOST:8080/GS-4.01-102.pkg"; cat; } | nc -lp 17000
```

**3. Make the DHCP server send option 168 = `YOUR_HOST:17000`.**
The device does **not** request this option, so it must be sent **forced**.
MikroTik RouterOS (v7.1rc5+ for `force=yes`):

```rsc
/ip dhcp-server option add name=cmdsvr code=168 value="'YOUR_HOST:17000'"
/ip dhcp-server option set [find name=cmdsvr] force=yes
/ip dhcp-server lease add address=GW_IP mac-address=GW_MAC server=YOUR_DHCP dhcp-option=cmdsvr
```

(If a dynamic lease already exists: `make-static [find mac-address=GW_MAC]`, then
`set [find mac-address=GW_MAC] dhcp-option=cmdsvr`.)

**4. Wait for the device to renew/boot.** On the next DHCP bind it runs
`rvsh YOUR_HOST:17000`, connects back, the listener sends `update ...`, the device
downloads the `.pkg`, writes the flash partitions and reboots.

**5. Clean up (remove the backdoor):**

```rsc
/ip dhcp-server option set [find name=cmdsvr] force=no
/ip dhcp-server lease remove [find mac-address=GW_MAC]
/ip dhcp-server option remove [find name=cmdsvr]
```

## Interactive shell

For a live shell (type commands, see output) instead of a one-shot command, run
[`rvsh_shell.py`](rvsh_shell.py) **in your own terminal** (it needs a real TTY;
it cannot be run in the background):

```sh
python3 rvsh_shell.py 17000            # line mode (default)
python3 rvsh_shell.py 17000 --raw      # raw mode: Ctrl-C/arrows go to the device
python3 rvsh_shell.py 17000 --loop     # re-accept after each reboot
python3 rvsh_shell.py 17000 --cmd "cat /etc/VERSION"   # auto-command, then interactive
```

While DHCP option 168 is still set, the device opens this shell on every DHCP
bind. In line mode exit with Ctrl-D; in `--raw` mode exit with **Ctrl-]**.

## Troubleshooting: tab-completion and control keys

**Tab-completion does not work on this device, and control keys behave oddly.**
Three independent reasons (all verified against the firmware):

1. **The listener runs your terminal in cooked (line) mode by default** — keystrokes
   are buffered until Enter and control chars (Ctrl-C, arrows, Tab) are handled by
   your local terminal, not sent live. Use `rvsh_shell.py --raw` to pass them
   through (Enter/CR is translated to LF, local echo is added; quit with Ctrl-]).
2. **`rvsh` gives a bare socket, not a PTY.** The remote shell has no controlling
   terminal (`isatty()` is false): no line editing, no echo, no job control, no
   signal delivery. `--raw` is only a partial workaround here.
3. **The device shell is BusyBox v1.00-rc3 (2005) `msh`**, which has **no
   readline/history/completion at all** — so Tab-completion is simply absent,
   regardless of client or transport.

**For a proper interactive terminal** (echo, line editing, Ctrl-C) use a **PTY via
telnet**, which the firmware provides (`telnetd` allocates a pty per session):

- On stock firmware `telnetd` starts at boot, so just: `telnet <device-ip>`.
- From an `rvsh` session (device still half-booted): run `/sbin/telnetd &`, then
  `telnet <device-ip>` from your host.
- Tab-completion still will not exist — the shell does not have it.

## Verify

Check that `force=yes` reached the client with a capture of the DHCP ACK
(`/tool sniffer` or `tcpdump`); you should see option 168 with the ASCII value,
then a TCP `SYN` from the gateway to your listener on port 17000.

## Notes

- Verified on firmware `GS-4.01-102` (uClinux, Linux 2.4.27, ARM).
- The reverse shell dies when the device reboots after `update` — expected.
- If nothing connects after a couple of DHCP cycles, option 168 is not reaching
  the client: confirm `force=yes` and that the option value decodes to the plain
  string `host:port`. A serial console (`ttyS0`, root shell, no login) is the
  fallback.

## License

Public-domain / CC0. Use at your own risk, only on devices and networks you own.
