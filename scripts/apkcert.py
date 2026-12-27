"""First signer certificate (DER) of an APK: from the v3/v2 signing block, else from v1 META-INF/*.RSA|DSA|EC."""
import struct, zipfile, subprocess, hashlib, sys

def _blocks(data):
    eocd = data.rfind(b'PK\x05\x06')
    if eocd < 0: return {}
    cd_off = struct.unpack_from('<I', data, eocd + 16)[0]
    if data[cd_off - 16:cd_off] != b'APK Sig Block 42': return {}
    size = struct.unpack_from('<Q', data, cd_off - 24)[0]
    start = cd_off - size - 8
    p, end, out = start + 8, cd_off - 24, {}
    while p < end:
        ln, bid = struct.unpack_from('<QI', data, p)
        out[bid] = data[p + 12:p + 8 + ln]
        p += 8 + ln
    return out

def _lp(b, p):
    n = struct.unpack_from('<I', b, p)[0]
    return b[p + 4:p + 4 + n], p + 4 + n

def _first_cert(block):
    signers, _ = _lp(block, 0)
    signer, _ = _lp(signers, 0)
    signed, _ = _lp(signer, 0)
    digests, p = _lp(signed, 0)
    certs, _ = _lp(signed, p)
    cert, _ = _lp(certs, 0)
    return cert

def cert_der(path):
    with open(path, 'rb') as f: data = f.read()
    bl = _blocks(data)
    for bid in (0xf05368c0, 0x7109871a):
        if bid in bl:
            return _first_cert(bl[bid])
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.startswith('META-INF/') and n.upper().rsplit('.', 1)[-1] in ('RSA', 'DSA', 'EC'):
                pem = subprocess.run(['openssl', 'pkcs7', '-inform', 'DER', '-print_certs'], input=z.read(n), capture_output=True).stdout
                der = subprocess.run(['openssl', 'x509', '-outform', 'DER'], input=pem, capture_output=True).stdout
                return der or None
    return None

if __name__ == '__main__':
    for a in sys.argv[1:]:
        c = cert_der(a)
        print(hashlib.sha256(c).hexdigest() if c else 'NONE', a)
