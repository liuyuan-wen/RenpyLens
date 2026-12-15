"""Internal Ed25519 release key generation, signing and verification."""
from __future__ import annotations

import argparse
import base64
import csv
import getpass
import io
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from Crypto.PublicKey import ECC
from Crypto.Signature import eddsa
from update_crypto import DOMAINS, decode64, validate_trust, verify_signature
from update_manifest import checked_stat, json_bytes, read_json


def default_key_path():
    base = Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local'))
    return base/'RenpyLens/release-signing/update-ed25519.pem'


def load_signing_key(trust, *, environ=None, passphrase=None):
    environ = os.environ if environ is None else environ
    file = environ.get('RENPYLENS_UPDATE_SIGNING_KEY_FILE')
    encoded = environ.get('RENPYLENS_UPDATE_SIGNING_KEY_B64')
    if not file and not encoded:
        file = str(default_key_path())
        if not Path(file).is_file():
            raise ValueError('Update signing key missing. Run python scripts/update_signing.py setup once.')
    if bool(file) == bool(encoded):
        raise ValueError('Set exactly one update signing key source')
    if file:
        path = Path(file).expanduser().resolve()
        if path.is_relative_to(ROOT):
            raise ValueError('Signing private key must be outside the repository')
        raw = path.read_bytes()
    else:
        raw = decode64(encoded)
    key = ECC.import_key(raw, passphrase=passphrase)
    if key.curve != 'Ed25519' or not key.has_private():
        raise ValueError('Expected Ed25519 private key')
    public = key.public_key().export_key(format='raw')
    matches = [key_id for key_id, value in validate_trust(trust).items() if value == public]
    if len(matches) != 1:
        raise ValueError('Signing key does not uniquely match the trust store')
    return matches[0], key


def sign_bytes(kind, raw, key_id, key, trust):
    signature = eddsa.new(key, 'rfc8032').sign(DOMAINS[kind] + raw)
    envelope = {'key_id': key_id, 'signature': base64.b64encode(signature).decode()}
    verify_signature(kind, raw, envelope, trust)
    return json_bytes(envelope)


def generate_key(destination, key_id, *, register=None, passphrase=None):
    destination = Path(destination).expanduser().absolute()
    resolved = destination.resolve()
    if resolved.is_relative_to(ROOT):
        raise ValueError('Private key destination must be outside the repository')
    for parent in destination.parents:
        checked_stat(parent)
    key = ECC.generate(curve='Ed25519')
    options = {'passphrase': passphrase, 'protection': 'PBKDF2WithHMAC-SHA512AndAES256-CBC'} if passphrase else {}
    pem = key.export_key(format='PEM', use_pkcs8=True, **options).encode()
    public = {'key_id': key_id, 'public_key': base64.b64encode(key.public_key().export_key(format='raw')).decode()}
    validate_trust({'schema_version': 1, 'keys': [public]})
    with os.fdopen(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
        if os.name == 'nt':
            reply = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh'], text=True)
            sid = next(csv.reader(io.StringIO(reply.strip())))[-1]
            # The newly created file is still empty. Drop explicit default ACLs
            # before removing inherited entries and granting this user access.
            subprocess.run(['icacls', str(destination), '/reset'], check=True, capture_output=True)
            subprocess.run(['icacls', str(destination), '/inheritance:r', '/grant:r', '*' + sid + ':F'],
                           check=True, capture_output=True)
        stream.write(pem)
        stream.flush()
        os.fsync(stream.fileno())
    if register:
        path = Path(register)
        trust = read_json(path.read_bytes())
        keys = validate_trust(trust)
        if key_id in keys:
            raise ValueError('Key ID already registered')
        trust['keys'].append(public)
        temporary = path.with_name(path.name + '.tmp')
        with temporary.open('xb') as stream:
            stream.write(json_bytes(trust))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    return public


def setup_signing(destination=None, trust_path=None):
    """Prepare one local signing identity, never silently replace a trusted key."""
    destination = Path(destination) if destination is not None else default_key_path()
    if destination.resolve().is_relative_to(ROOT):
        raise ValueError('Signing private key must be outside the repository')
    trust_path = Path(trust_path) if trust_path is not None else ROOT/'assets/update-trust.json'
    trust = read_json(trust_path.read_bytes())
    keys = validate_trust(trust)
    if destination.exists():
        key = ECC.import_key(destination.read_bytes())
        if key.curve != 'Ed25519' or not key.has_private():
            raise ValueError('Expected an Ed25519 signing private key')
        raw = key.public_key().export_key(format='raw')
        matches = [key_id for key_id, value in keys.items() if value == raw]
        if len(matches) == 1:
            return {'key_id':matches[0], 'public_key':base64.b64encode(raw).decode()}
        raise ValueError('Existing signing key does not match the trust store; keep the original signing identity')
    if keys:
        raise ValueError('Restore the existing signing private key; setup will not rotate the release identity')
    destination.parent.mkdir(parents=True, exist_ok=True)
    return generate_key(destination, 'release', register=trust_path)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    setup = commands.add_parser('setup', help='Prepare the local release signing identity once')
    setup.add_argument('--output', type=Path, default=default_key_path())
    setup.add_argument('--trust-store', type=Path, default=ROOT/'assets/update-trust.json')
    keygen = commands.add_parser('keygen')
    keygen.add_argument('--output', type=Path, required=True)
    keygen.add_argument('--key-id', required=True)
    keygen.add_argument('--encrypt', action='store_true')
    keygen.add_argument('--register', nargs='?', type=Path, const=ROOT / 'assets/update-trust.json')
    for name in ('sign', 'verify'):
        command = commands.add_parser(name)
        command.add_argument('kind', choices=DOMAINS)
        command.add_argument('input', type=Path)
        command.add_argument('--signature', type=Path, required=True)
        command.add_argument('--trust-store', type=Path, default=ROOT / 'assets/update-trust.json')
        if name == 'sign':
            command.add_argument('--passphrase-env', help='Environment variable containing the key passphrase')
    args = parser.parse_args(arguments)
    try:
        if args.command == 'setup':
            public = setup_signing(args.output, args.trust_store)
            print(f"Update signing ready: {public['key_id']} (private key kept outside the repository)")
        elif args.command == 'keygen':
            phrase = getpass.getpass('Private key passphrase: ') if args.encrypt else None
            if args.encrypt and not phrase:
                raise ValueError('Passphrase must be nonempty')
            print(json_bytes(generate_key(args.output, args.key_id, register=args.register, passphrase=phrase)).decode(), end='')
        else:
            trust = read_json(args.trust_store.read_bytes())
            raw = args.input.read_bytes()
            if args.command == 'verify':
                verify_signature(args.kind, raw, args.signature.read_bytes(), trust)
                print('Signature verified')
            else:
                phrase = os.environ[args.passphrase_env] if args.passphrase_env else None
                key_id, key = load_signing_key(trust, passphrase=phrase)
                with args.signature.open('xb') as stream:
                    stream.write(sign_bytes(args.kind, raw, key_id, key, trust))
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        # Private-key parsing and filesystem errors can include secret material or paths.
        print('Update signing failed. Check the key source, trust store and destination permissions.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
