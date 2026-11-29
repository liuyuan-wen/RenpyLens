"""Local game-hook control transport owned by the game session."""
import json
import socket


def send_control(port, command, payload, *, control_port=None):
    try:
        destination = control_port if control_port is not None else int(port)+1
        with socket.create_connection(('127.0.0.1',destination),timeout=2) as sock:
            sock.sendall(json.dumps({**payload,'command':command},ensure_ascii=False).encode('utf-8'))
        return [True,None]
    except OSError as error:
        return [False,str(error)]
