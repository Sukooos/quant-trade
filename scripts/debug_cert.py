import ssl, socket

host = "api.bybit.com"
ctx = ssl.create_default_context()

with socket.create_connection((host, 443), timeout=10) as sock:
    with ctx.wrap_socket(sock, server_hostname=host) as ssock:
        cert = ssock.getpeercert()
        print("subject:", cert.get("subject"))
        print("issuer:", cert.get("issuer"))
        print("SAN:", cert.get("subjectAltName"))
