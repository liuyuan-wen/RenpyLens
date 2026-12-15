"""Private update signature verification. Trust is always supplied explicitly."""
import base64
import re

from Crypto.Signature import eddsa

from update_manifest import read_json

DOMAINS = {'latest': b'RenpyLens/latest/v1\0', 'manifest': b'RenpyLens/portable-manifest/v2\0'}


def decode64(value, length=None):
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as error:
        raise ValueError('Invalid Base64') from error
    if base64.b64encode(raw).decode() != value or length is not None and len(raw) != length:
        raise ValueError('Invalid canonical Base64 length')
    return raw


def validate_trust(trust):
    if (not isinstance(trust, dict) or set(trust) != {'schema_version', 'keys'} or
            type(trust['schema_version']) is not int or trust['schema_version'] != 1 or
            not isinstance(trust['keys'], list)):
        raise ValueError('Invalid update trust store')
    keys = {}
    for item in trust['keys']:
        if (not isinstance(item, dict) or set(item) != {'key_id', 'public_key'} or
                not isinstance(item['key_id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', item['key_id']) or
                item['key_id'] in keys):
            raise ValueError('Invalid or duplicate key ID')
        keys[item['key_id']] = decode64(item['public_key'], 32)
    return keys


def verify_signature(kind, raw, signature, trust):
    if kind not in DOMAINS or not isinstance(raw, bytes):
        raise ValueError('Invalid signed message')
    if isinstance(signature, bytes):
        signature = read_json(signature)
    if not isinstance(signature, dict) or set(signature) != {'key_id', 'signature'}:
        raise ValueError('Invalid signature envelope')
    keys = validate_trust(trust)
    key = keys.get(signature['key_id'])
    if key is None:
        raise ValueError('Unknown update signing key')
    sig = decode64(signature['signature'], 64)
    # Reject noncanonical encodings and scalars before the library verification.
    p = 2 ** 255 - 19
    order = 2 ** 252 + 27742317777372353535851937790883648493
    if int.from_bytes(sig[32:], 'little') >= order:
        raise ValueError('Noncanonical Ed25519 scalar')
    for encoded in (key, sig[:32]):
        if (int.from_bytes(encoded, 'little') & (2 ** 255 - 1)) >= p:
            raise ValueError('Noncanonical Ed25519 point')
        point = eddsa.import_public_key(encoded).pointQ
        if point.is_point_at_infinity() or not (point * order).is_point_at_infinity():
            raise ValueError('Weak Ed25519 point')
    eddsa.new(eddsa.import_public_key(key), 'rfc8032').verify(DOMAINS[kind] + raw, sig)
    return signature['key_id']
