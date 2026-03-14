from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth import CognitoTokenVerifier
from app.config import Settings


def test_cognito_verifier_validates_id_token_with_jwks_client():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    settings = Settings(
        cognito_region="us-east-1",
        cognito_user_pool_id="pool-123",
        cognito_app_client_id="client-123",
        allow_dev_tokens=False,
    )
    verifier = CognitoTokenVerifier(settings)
    verifier._jwks_client = lambda: SimpleNamespace(  # type: ignore[method-assign]
        get_signing_key_from_jwt=lambda token: SimpleNamespace(key=public_key)
    )

    token = jwt.encode(
        {
            "sub": "user-1",
            "iss": verifier.issuer,
            "token_use": "id",
            "aud": "client-123",
            "iat": 1_700_000_000,
            "exp": 4_700_000_000,
            "cognito:groups": ["admin"],
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "kid-1"},
    )

    claims = verifier.verify(token)
    assert claims["sub"] == "user-1"
    assert claims["aud"] == "client-123"
