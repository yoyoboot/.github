import hmac, io, os, sys, tarfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def derive(run):
    key = os.environ['SIGNING_KEY'].encode()
    if not key:
        raise ValueError('Missing reporting key')
    return hmac.digest(key, f'rider-quality-pages-v1:{run}'.encode(), 'sha256')

def read(path, run, name):
    data = path.read_bytes()
    raw = AESGCM(derive(run)).decrypt(data[:12], data[12:], name.encode())
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
        return {x.name: archive.extractfile(x).read() for x in archive if x.isfile()}

if __name__ == '__main__':
    env = os.environ
    key = Path(env['RUNNER_TEMP'])/'pages.key'
    if sys.argv[1] == 'prepare':
        key.write_bytes(derive(env['GITHUB_RUN_ID']))
    else:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode='w:gz') as archive:
            for path in Path('evidence').rglob('*'):
                if path.is_file() and not path.is_symlink() and path.suffix != '.log':
                    archive.add(path, arcname=str(path.relative_to('evidence')), recursive=False)
        nonce = os.urandom(12)
        name = 'pages-{REVISION}-{PART}-{GITHUB_RUN_ATTEMPT}'.format(**env)
        Path('evidence.idx').write_bytes(nonce + AESGCM(key.read_bytes()).encrypt(nonce, buf.getvalue(), name.encode()))
