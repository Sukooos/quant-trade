import ssl, socket

host = "api.bybit.com"
ctx = ssl.create_default_context()

# bypass verifikasi cuma buat NGINTIP cert (bukan buat dipakai produksi)
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

with socket.create_connection((host, 443), timeout=10) as sock:
    with ctx.wrap_socket(sock, server_hostname=host) as ssock:
        cert = ssock.getpeercert()
        print("Subject:", cert.get("subject"))
        print("Issuer:", cert.get("issuer"))
        print("SAN:", cert.get("subjectAltName"))
