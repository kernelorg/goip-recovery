#!/usr/bin/env python3
"""Приёмник reverse shell от GoIP (апплет rvsh).

GoIP при получении DHCP-опции cmdsvr (код 168) = "<наш_ip>:<port>" выполняет
`rvsh <ip:port>` — коннектится сюда и даёт шелл вендорского sh (stdin/stdout = сокет),
в контексте базовой системы fs1 (есть /bin/update, /sbin/up).

Слушатель принимает ОДНО соединение (это и есть событие — блокируемся на accept,
без опроса/таймеров), шлёт команду восстановления (перешивка стока по HTTP),
стримит вывод в лог и выходит по EOF/простою. Привилегии не нужны (высокий порт).

Запуск:
  python3 -I recover_listener.py <port> "<command>" <logfile>
"""
import sys, socket, time, os

def main():
    port = int(sys.argv[1])
    cmd  = sys.argv[2].encode() + b"\n"
    logf = sys.argv[3]
    idle_limit = 180  # сек тишины после последнего байта -> выходим

    log = open(logf, "ab", buffering=0)
    def w(s):
        line = ("[%s] %s\n" % (time.strftime("%H:%M:%S"), s)).encode()
        log.write(line); os.write(1, line)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(1)
    w("listening on 0.0.0.0:%d, жду reverse shell от GoIP..." % port)

    conn, peer = srv.accept()            # событие: устройство подключилось
    w("CONNECT от %s:%d" % peer)
    conn.settimeout(idle_limit)

    # дать шеллу проснуться, сбросить возможный prompt, затем команда
    try:
        conn.sendall(b"\n")
        time.sleep(0.5)
        conn.sendall(cmd)
        w("отправлена команда: %r" % cmd)
    except Exception as e:
        w("ошибка отправки команды: %r" % e)

    total = 0
    try:
        while True:
            data = conn.recv(4096)
            if not data:
                w("EOF (соединение закрыто устройством — вероятно, ушло в ребут после update)")
                break
            total += len(data)
            log.write(data); os.write(1, data)
    except socket.timeout:
        w("простой %d с без данных — выходим" % idle_limit)
    except Exception as e:
        w("ошибка recv: %r" % e)
    finally:
        try: conn.close()
        except Exception: pass
        srv.close()
        w("получено %d байт вывода. Готово." % total)

if __name__ == "__main__":
    main()
