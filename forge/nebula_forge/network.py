"""The private network of Nebula, the same on every installation (CLAUDE.md, role wireguard): one source for the Forge.

    SERVER_ADDRESS   10.8.0.1, the server on WireGuard (wg0), where SSH, the Observatory and code-server listen
    SSH_PORT         22: SSH listens on this port alone, of WireGuard alone once switched (ssh_switch.py)
    SSH_ENDPOINT     10.8.0.1:22, as sshd -T writes its ListenAddress
    SSH_SOCKET       ssh.socket, which starts SSH on Ubuntu 26.04 LTS: the switch moves its addresses
"""

SERVER_ADDRESS = "10.8.0.1"
SSH_PORT = "22"
SSH_ENDPOINT = f"{SERVER_ADDRESS}:{SSH_PORT}"
SSH_SOCKET = "ssh.socket"
